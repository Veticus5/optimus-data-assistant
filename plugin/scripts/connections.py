"""Find how a client repository already reaches its database and tickets, and reuse it.

Two ways to reuse, both started by Claude Code through the workspace's .mcp.json:
- an MCP server the repository already defines is run from there, never copied
- login settings without a server get a small read-only server from this file (Snowflake, Jira)

Credentials stay where they are. They are read when a connection starts; names are shown, values never.
"""
import base64
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import optimus
from optimus import UserError

SCRIPT = "connections.py"
ENV_FILE = re.compile(r"(^|/)(\.env[\w.-]*|[\w-][\w.-]*\.env)$", re.I)
TEMPLATE = re.compile(r"template|example|sample|dist$", re.I)
SECRET = re.compile(r"pass|pwd|secret|token|pat$|key|credential|auth|dsn|conn", re.I)
SERVICES = {
    "Snowflake": (r"SNOWFLAKE|^SF_", r"snowflake\.connector|snowflake-connector|snowflake-sqlalchemy|\bsnowsql\b|\bsnow sql\b"),
    "Jira": (r"JIRA|ATLASSIAN|CONFLUENCE", r"atlassian\.net|/rest/api/[23]|from jira import|atlassian-python-api"),
    "SQL Server": (r"MSSQL|SQLSERVER|SQL_SERVER|AZURE_SQL", r"\bsqlcmd\b|Invoke-Sqlcmd|\bpyodbc\b|\bpymssql\b"),
    "PostgreSQL": (r"^PG[A-Z]+$|POSTGRES", r"\bpsql\b|\bpsycopg"),
    "Databricks": (r"DATABRICKS", r"databricks-sql|databricks\.sql|\bdatabricks (sql|bundle)\b"),
    "BigQuery": (r"BIGQUERY|^GOOGLE_APPLICATION", r"google-cloud-bigquery|google\.cloud import bigquery|\bbq query\b"),
    "Oracle": (r"ORACLE", r"\bsqlplus\b|\boracledb\b|\bcx_Oracle\b"),
    "Redshift": (r"REDSHIFT", r"redshift_connector|redshift-connector"),
}


# ---------------------------------------------------------------- find

def repo_files(repo):
    """Tracked, new and ignored files. Folders that are ignored as a whole, such as a venv, are left out."""
    names = []
    for args in (["-co", "--exclude-standard"], ["-oi", "--exclude-standard", "--directory"]):
        names += optimus.git(repo, "-c", "core.quotePath=false", "ls-files", *args).stdout.splitlines()
    return sorted({n for n in names if n and not n.endswith("/")})


def read_env(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        found = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
        if found:
            value = found[2]
            quoted = re.match(r"(['\"])(.*?)\1", value)
            values[found[1]] = quoted[2] if quoted else re.split(r"(?:^|\s)#", value)[0].strip()
    return values


def mask(words):
    """Command arguments as they may be shown: anything that could be a secret is hidden."""
    shown, hide = [], False
    for word in map(str, words):
        plain = re.fullmatch(r"\$\{[^}]*\}", word)
        if hide and not plain:
            shown.append("***")
        else:
            word = re.sub(r"(://[^/\s:@]*):[^@\s]+@", r"\1:***@", word)
            shown.append(re.sub(r"^(-{0,2}[\w-]*(?:pass|pwd|secret|token|key)[\w-]*[=:]).+", r"\1***", word, flags=re.I))
        hide = bool(re.match(r"-{1,2}[\w-]*(pass|pwd|secret|token|key|header)[\w-]*$", word, re.I))
    return " ".join(shown)


def read_servers(path):
    """MCP servers defined in one configuration file of Claude, Cursor, VS Code, Gemini or Codex."""
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".toml":
        try:
            import tomllib
        except ImportError:
            raise ValueError("reading TOML needs Python 3.11")
        return tomllib.loads(text).get("mcp_servers", {})
    try:
        data = json.loads(text)
    except ValueError:  # VS Code allows comments and trailing commas
        data = json.loads(re.sub(r",(\s*[}\]])", r"\1", re.sub(r"^\s*//.*$", "", text, flags=re.M)))
    servers = data.get("mcpServers") or data.get("servers") or {}
    return {k: v for k, v in servers.items() if isinstance(v, dict)}


def mcp_files(files):
    return [f for f in files if re.search(r"(^|/)(\.?mcp\.json|\.gemini/settings\.json|\.codex/config\.toml)$", f)]


def find(name, repo):
    """Lines that describe every existing way to connect. Never contains a value from a credentials file."""
    files, lines = repo_files(repo), [f"Repository {name}"]
    lines.append("MCP servers defined in the repository:")
    for file in mcp_files(files):
        try:
            servers = read_servers(repo / file)
        except ValueError as error:
            lines.append(f"- {file}: could not be read ({error})")
            continue
        for server, spec in servers.items():
            what = mask([spec["command"], *spec.get("args", [])]) if spec.get("command") else \
                f"remote {mask([spec.get('url') or spec.get('serverUrl') or 'unknown address'])}"
            names = ", ".join(spec.get("env", {}))
            lines.append(f"- {server} ({file}): {what}" + (f"; sets {names}" if names else ""))
    lines.append("Files with login settings (names only):")
    for file in (f for f in files if ENV_FILE.search(f)):
        values = read_env(repo / file)
        for service, (pattern, _) in SERVICES.items():
            used = {k: v for k, v in values.items() if re.search(pattern, k, re.I)}
            if used:
                kind = "template" if TEMPLATE.search(file) else "filled in"
                empty = [k for k, v in used.items() if not v]
                lines.append(f"- {service}: {file} ({kind}): {', '.join(used)}"
                             + (f"; empty: {', '.join(empty)}" if empty and kind == "filled in" else ""))
    for path in [repo / f for f in files if re.search(r"(^|/)profiles\.yml$", f)] + [Path.home() / ".dbt/profiles.yml"]:
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            kinds = sorted(set(re.findall(r"^\s*type:\s*['\"]?(\w+)", text, re.M)))
            lines.append(f"- dbt profile {path.as_posix()}: {', '.join(kinds)}; "
                         f"variables {', '.join(sorted(set(re.findall(r'env_var..([A-Z_0-9]+)', text)))) or 'none'}")
    for path in (Path.home() / ".snowflake/connections.toml", Path.home() / ".snowflake/config.toml"):
        if path.is_file():
            found = re.findall(r"^\s*\[(?:connections\.)?([\w-]+)\]", path.read_text(encoding="utf-8", errors="replace"), re.M)
            lines.append(f"- Snowflake: {path.as_posix()}, named connections: {', '.join(found) or 'none'}")
    lines.append("Code that connects (first files):")
    for service, (_, pattern) in SERVICES.items():
        done = optimus.git(repo, "grep", "-lIP", pattern, "--", ".", ":!*.md", ":!*.mdc")
        hits = done.stdout.splitlines()
        if hits:
            lines.append(f"- {service}: {', '.join(hits[:5])}" + (f" and {len(hits) - 5} more" if len(hits) > 5 else ""))
    return [line if not line.endswith(":") or following.startswith("- ") else f"{line} none"
            for line, following in zip(lines, [*lines[1:], ""])]


# ---------------------------------------------------------------- connect

ROLES = {
    "snowflake": {"account": r"ACCOUNT$", "user": r"USER(NAME)?$", "token": r"(PAT|TOKEN)$", "password": r"(PASSWORD|PWD)$",
                  "authenticator": r"AUTHENTICATOR$", "private_key_file": r"PRIVATE_KEY_(FILE|PATH)$",
                  "private_key_file_pwd": r"PRIVATE_KEY_(PASSPHRASE|FILE_PWD|PWD)$", "role": r"ROLE$",
                  "warehouse": r"WAREHOUSE$", "database": r"DATABASE$", "schema": r"SCHEMA$"},
    "jira": {"url": r"(URL|SERVER|HOST|SITE|INSTANCE)$", "user": r"(USER(NAME)?|EMAIL|LOGIN)$", "token": r"(TOKEN|PAT|KEY|PASSWORD)$"},
}
REQUIRED = {"snowflake": ["account", "user"], "jira": ["url", "token"]}


def digest(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def server_spec(cfg, link):
    repo = cfg["repos"].get(link["repo"])
    if not repo:
        raise UserError(f"Repository {link['repo']} is not attached any more.")
    path = Path(repo["path"]) / link["file"]
    spec = read_servers(path).get(link["server"]) if path.is_file() else None
    if spec is None:
        raise UserError(f"{link['file']} no longer defines the server {link['server']}.")
    return spec, path


def server_folder(path):
    """The folder a server expects to start in: the one the editor would have open."""
    return path.parent.parent if path.parent.name in {".cursor", ".vscode", ".codex", ".gemini"} else path.parent


def expand(text, folder):
    def value(found):
        name, default = found[1], found[2]
        if name in {"workspaceFolder", "CLAUDE_PROJECT_DIR"}:
            return folder.as_posix()
        name = name[4:] if name.startswith("env:") else name
        if os.environ.get(name):
            return os.environ[name]
        if default is None:
            raise UserError(f"The server needs the environment variable {name}, which is not set on this computer.")
        return default
    return re.sub(r"\$\{([\w:]+)(?::-([^}]*))?\}", value, str(text))


def works(python, code="pass"):
    try:
        return subprocess.run([str(python), "-c", code], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def write_mcp(ws):
    """Own the entries of our connections in the workspace's .mcp.json and leave the user's own alone."""
    cfg, path = optimus.load(ws), ws / ".mcp.json"
    data = optimus.read_json(path) if path.exists() else {}
    servers = {k: v for k, v in data.get("mcpServers", {}).items()
               if SCRIPT not in json.dumps(v) and k not in cfg.get("connections", {})}
    for name, link in cfg.get("connections", {}).items():
        servers[name] = link.get("remote") or {
            "type": "stdio", "command": Path(sys.executable).as_posix(),
            "args": [(ws / optimus.RUNTIME / SCRIPT).as_posix(), "run", name]}
    if servers or path.exists():
        optimus.write_json(path, {**data, "mcpServers": servers})


def link_server(cfg, a):
    repo = Path(cfg["repos"][a.repo]["path"])
    found = [f for f in ([a.file] if a.file else mcp_files(repo_files(repo)))
             if (repo / f).is_file() and a.server in read_servers(repo / f)]
    if not found:
        raise UserError(f"No MCP server called {a.server} in {a.repo}. Run connect find.")
    link = {"kind": "server", "repo": a.repo, "file": Path(found[0]).as_posix(), "server": a.server}
    spec, path = server_spec(cfg, link)
    if not spec.get("command"):
        headers = spec.get("headers", {})
        if any("${" not in str(v) for v in headers.values()) or mask([spec.get("url", "")]) != spec.get("url"):
            raise UserError(f"{link['file']} holds a secret in plain text for this remote server. It is not copied. "
                            "Put it in an environment variable and refer to it as ${NAME} there.")
        kind = spec.get("type") or ("sse" if str(spec["url"]).rstrip("/").endswith("/sse") else "http")
        return {**link, "remote": {"type": kind, "url": spec["url"], **({"headers": headers} if headers else {})}}
    command = expand(spec["command"], server_folder(path))
    # On Windows a bare python3 is often a stub that only opens the Microsoft Store.
    if re.fullmatch(r"python[\d.]*(\.exe)?", command, re.I) and not works(command):
        link["command"] = Path(a.python or sys.executable).as_posix()
        print(f"{command} does not run on this computer, using {link['command']} instead.")
    return {**link, "digest": digest(spec)}


def link_login(cfg, a):
    """A read-only connection of our own, from login settings that already exist."""
    link = {"kind": a.type, "vars": {}}
    if a.type == "snowflake" and a.connection:
        link["connection"] = a.connection
    else:
        values = os.environ
        if a.env_file:
            base = Path(cfg["repos"][a.repo]["path"]) if a.repo else Path.cwd()
            path = (base / Path(a.env_file).expanduser()).resolve()
            if not path.is_file():
                raise UserError(f"{path} does not exist.")
            link["env_file"], values = path.as_posix(), read_env(path)
        prefix = SERVICES[{"snowflake": "Snowflake", "jira": "Jira"}[a.type]][0]
        for role, pattern in ROLES[a.type].items():
            name = next((k for k in values if values[k] and re.search(prefix, k, re.I) and re.search(pattern, k, re.I)), None)
            if name:
                link["vars"][role] = name
        for pair in a.set or []:
            role, _, name = pair.partition("=")
            if role not in ROLES[a.type]:
                raise UserError(f"{role} is not one of {', '.join(ROLES[a.type])}.")
            link["vars"][role] = name
        missing = [r for r in REQUIRED[a.type] if not values.get(link["vars"].get(r, ""))]
        if missing:
            raise UserError(f"No filled variable found for {', '.join(missing)}. Name it with --set {missing[0]}=VARIABLE.")
        print("Uses the variables " + ", ".join(f"{v} ({k})" for k, v in link["vars"].items()))
    if a.type == "snowflake":
        homes = [Path(r["path"]) / v / p for r in cfg["repos"].values() for v in (".venv", "venv")
                 for p in ("Scripts/python.exe", "bin/python")]
        options = [a.python] if a.python else [sys.executable, *(h for h in homes if h.is_file()), shutil.which("python") or ""]
        python = next((p for p in options if p and works(p, "import snowflake.connector")), None)
        if not python:
            raise UserError("No Python with the package snowflake-connector-python was found. Install it, or name "
                            "the interpreter that has it with --python.")
        link["python"] = Path(python).as_posix()
    return link


def cmd_connect(a):
    ws = optimus.current_workspace()
    cfg = optimus.load(ws)
    if a.repo and a.repo not in cfg["repos"]:
        raise UserError(f"No repository called {a.repo}. Attached: {', '.join(cfg['repos']) or 'none'}")
    if a.action == "find":
        if not cfg["repos"]:
            raise UserError("Attach a repository first.")
        for name in [a.repo] if a.repo else cfg["repos"]:
            print("\n".join(find(name, Path(cfg["repos"][name]["path"]))))
        return 0
    links = cfg.setdefault("connections", {})
    if a.action == "add":
        if not a.name or bool(a.server) == bool(a.type) or (a.server and not a.repo):
            raise UserError("Use: connect add NAME --repo REPO --server SERVER, or connect add NAME --type snowflake|jira "
                            "[--repo REPO] [--env-file FILE | --connection NAME]")
        name = optimus.slugify(a.name)
        links[name] = link_server(cfg, a) if a.server else link_login(cfg, a)
        print(f"Connection {name} added. Its tools appear in the next conversation. Check it now with: connect test {name}")
    else:
        name = optimus.slugify(a.name or "")
        if name not in links:
            raise UserError(f"No connection called {name}. Known: {', '.join(links) or 'none'}")
        if a.action == "test":
            return test(ws, name, links[name])
        del links[name]
        print(f"Connection {name} removed. Nothing in the repository was touched.")
    optimus.write_json(ws / optimus.MARKER, cfg)
    write_mcp(ws)
    optimus.write_settings(ws)
    return 0


def test(ws, name, link):
    """Start the connection as Claude Code would, list its tools, and log in when the server is ours."""
    if link.get("remote"):
        print("This is a remote server. Claude Code connects to it, and asks for a login if needed, in a new conversation.")
        return 0
    process = subprocess.Popen([sys.executable, str(ws / optimus.RUNTIME / SCRIPT), "run", name], cwd=ws, text=True,
                               encoding="utf-8", errors="replace", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    replies, problems = queue.Queue(), []

    def read():
        for line in process.stdout:
            replies.put(line)
        replies.put(None)

    readers = [threading.Thread(target=read, daemon=True),
               threading.Thread(target=lambda: problems.extend(process.stderr), daemon=True)]
    for reader in readers:
        reader.start()

    def ask(number, method, params):
        send({"id": number, "method": method, "params": params})
        while True:
            line = replies.get(timeout=90)
            if line is None:
                raise EOFError
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if isinstance(reply, dict) and reply.get("id") == number and "method" not in reply:
                return reply.get("result") or {}

    def send(message):
        process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        process.stdin.flush()

    try:
        ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "optimus", "version": optimus.VERSION}})
        send({"method": "notifications/initialized"})
        print("Starts. Tools: " + ", ".join(t["name"] for t in ask(2, "tools/list", {}).get("tools", [])))
        if link["kind"] == "server":
            print("The login is not tested yet: that needs one harmless call in a new conversation.")
            return 0
        result = ask(3, "tools/call", {"name": "check_login", "arguments": {}})
        print(("Login failed: " if result.get("isError") else "Login works: ") + result["content"][0]["text"])
        return int(bool(result.get("isError")))
    except (EOFError, OSError, queue.Empty) as error:
        print("Did not answer in time." if isinstance(error, queue.Empty) else "Stopped before answering.")
        process.kill()
        readers[1].join(5)
        # The last line names the cause. Lines that could carry a secret are not shown.
        tail = [line.strip()[:300] for line in problems if line.strip()][-1:]
        print("\n".join(line if not re.search(r"(password|token|secret|pwd)\W*[=:]", line, re.I)
                        else "(message hidden, it may contain a secret)" for line in tail))
        return 1
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()


# ---------------------------------------------------------------- run

def run(ws, name):
    cfg = optimus.load(ws)
    link = cfg.get("connections", {}).get(name)
    if not link:
        raise UserError(f"No connection called {name}.")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")  # no __pycache__ in the client's repository
    if link["kind"] == "server":
        spec, path = server_spec(cfg, link)
        if digest(spec) != link["digest"]:
            raise UserError(f"{link['file']} changed since this connection was approved. Look at it and run connect add again.")
        folder = server_folder(path)
        for key, value in spec.get("env", {}).items():
            env[key] = expand(value, folder)
        if spec.get("envFile"):
            env.update(read_env(Path(expand(spec["envFile"], folder))))
        command = link.get("command") or expand(spec["command"], folder)
        args = [expand(arg, folder) for arg in spec.get("args", [])]
        cwd = folder / expand(spec.get("cwd") or ".", folder)
        local = cwd / command
        command = str(local) if re.search(r"[\\/]", command) and local.is_file() else shutil.which(command) or command
    else:
        command, cwd = link.get("python") or sys.executable, ws
        args = [str(Path(__file__).resolve()), "serve", name]
    if os.name == "nt":  # exec would detach from Claude Code; the child ends when its input closes
        return subprocess.run([command, *args], cwd=cwd, env=env).returncode
    os.chdir(cwd)
    os.execvpe(command, [command, *args], env)


# ---------------------------------------------------------------- our own read-only server

READ_SQL = re.compile(r"\s*(select|with|show|describe|desc|explain|list|\()", re.I)


class Snowflake:
    tools = [{"name": "query", "description": "Run one read-only SQL statement in Snowflake. Prefer aggregates.",
              "annotations": {"readOnlyHint": True},
              "inputSchema": {"type": "object", "required": ["sql"], "properties": {
                  "sql": {"type": "string"}, "limit": {"type": "integer", "description": "most rows to return, default 200"}}}}]

    def __init__(self, link, values):
        self.connection = None
        self.settings = {k: values[v] for k, v in link["vars"].items() if values.get(v)}
        if link.get("connection"):
            self.settings = {"connection_name": link["connection"]}
        elif "token" in self.settings:
            self.settings.setdefault("authenticator", "PROGRAMMATIC_ACCESS_TOKEN")
            self.settings.pop("password", None)

    def query(self, sql, limit=200):
        plain = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S)
        if not READ_SQL.match(plain) or optimus.sql_writes(sql):
            raise UserError("This connection only reads. Statements that change something are refused.")
        import snowflake.connector
        if self.connection is None or self.connection.is_closed():
            # Long enough to confirm a login on the phone.
            self.connection = snowflake.connector.connect(**self.settings, login_timeout=60, application="Optimus")
        cursor = self.connection.cursor()
        try:
            cursor.execute(sql)
            rows = cursor.fetchmany(limit + 1)
            return {"columns": [c[0] for c in cursor.description or []], "rows": [list(r) for r in rows[:limit]],
                    "more_rows": len(rows) > limit}
        finally:
            cursor.close()

    def check_login(self):
        row = self.query("select current_user(), current_role(), current_database(), current_date()")["rows"][0]
        return "user {}, role {}, database {}, date {}".format(*row)


class Jira:
    tools = [{"name": "get_issue", "description": "Read one Jira ticket with its comments.",
              "annotations": {"readOnlyHint": True},
              "inputSchema": {"type": "object", "required": ["key"], "properties": {"key": {"type": "string"}}}},
             {"name": "search_issues", "description": "Find Jira tickets with JQL.", "annotations": {"readOnlyHint": True},
              "inputSchema": {"type": "object", "required": ["jql"], "properties": {
                  "jql": {"type": "string"}, "limit": {"type": "integer", "description": "default 20"}}}}]

    def __init__(self, link, values):
        settings = {k: values.get(v, "") for k, v in link["vars"].items()}
        self.url = settings["url"].rstrip("/")
        self.url = self.url if "://" in self.url else "https://" + self.url
        if not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", self.url + "/"):
            raise UserError("The Jira address must start with https://, otherwise the token would travel unencrypted.")
        self.auth = "Bearer " + settings["token"]
        if settings.get("user"):
            self.auth = "Basic " + base64.b64encode(f"{settings['user']}:{settings['token']}".encode()).decode()

    def get(self, path, **query):
        request = urllib.request.Request(f"{self.url}/rest/api/2/{path}?{urllib.parse.urlencode(query)}",
                                         headers={"Authorization": self.auth, "Accept": "application/json"})

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *_):  # a redirect would carry the token to another address
                return None

        try:
            with urllib.request.build_opener(Stay).open(request, timeout=30) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            raise UserError(f"Jira answered {error.code} {error.reason}.")

    @staticmethod
    def short(issue):
        f = issue.get("fields", {})
        return {"key": issue.get("key"), "summary": f.get("summary"), "status": (f.get("status") or {}).get("name"),
                "type": (f.get("issuetype") or {}).get("name"), "updated": f.get("updated")}

    def get_issue(self, key):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*-\d+", key):
            raise UserError("Give a ticket key such as ABC-123.")
        issue = self.get(f"issue/{key}", fields="summary,status,issuetype,updated,description,priority,labels,issuelinks,"
                                                "attachment,comment")
        f = issue["fields"]
        links = [{"relation": k.get("type", {}).get("outward" if k.get("outwardIssue") else "inward"),
                  "key": (k.get("outwardIssue") or k.get("inwardIssue") or {}).get("key")} for k in f.get("issuelinks") or []]
        return {**self.short(issue), "priority": (f.get("priority") or {}).get("name"), "labels": f.get("labels"),
                "description": f.get("description"), "links": links,
                "attachments": [x.get("filename") for x in f.get("attachment") or []],
                "comments": [{"author": (c.get("author") or {}).get("displayName"), "created": c.get("created"),
                              "text": c.get("body")} for c in (f.get("comment") or {}).get("comments", [])]}

    def search_issues(self, jql, limit=20):
        cloud = urllib.parse.urlparse(self.url).hostname.endswith(".atlassian.net")
        found = self.get("search/jql" if cloud else "search", jql=jql, maxResults=limit,
                         fields="summary,status,issuetype,updated")
        return [self.short(issue) for issue in found.get("issues", [])]

    def check_login(self):
        return f"signed in to {self.url} as {self.get('myself').get('displayName')}"


def serve(ws, name):
    """Minimal MCP server over standard input and output, one JSON message per line."""
    link = optimus.load(ws)["connections"][name]
    values = read_env(Path(link["env_file"])) if link.get("env_file") else dict(os.environ)
    service = {"snowflake": Snowflake, "jira": Jira}[link["kind"]](link, values)
    secrets = [values[v] for k, v in link["vars"].items() if k in {"token", "password", "private_key_file_pwd"} and values.get(v)]
    out, sys.stdout = sys.stdout, sys.stderr  # libraries that print must not disturb the protocol
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        method, params, reply = message.get("method"), message.get("params") or {}, {}
        if method == "initialize":
            reply["result"] = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                               "serverInfo": {"name": f"optimus-{name}", "version": optimus.VERSION}}
        elif method == "tools/list":
            reply["result"] = {"tools": service.tools}
        elif method == "tools/call":
            tool, failed = params.get("name"), False
            try:
                if tool not in {"check_login", *(t["name"] for t in service.tools)}:
                    raise UserError(f"No tool called {tool}.")
                answer = getattr(service, tool)(**(params.get("arguments") or {}))
                text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False, default=str)
            except Exception as error:  # the message goes to Claude, the server keeps running
                text, failed = f"{type(error).__name__}: {error}" if not isinstance(error, UserError) else str(error), True
            for secret in secrets:
                text = text.replace(secret, "***")
            reply["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
        elif method == "ping":
            reply["result"] = {}
        else:
            reply["error"] = {"code": -32601, "message": f"Unknown method {method}"}
        out.write(json.dumps({"jsonrpc": "2.0", "id": message["id"], **reply}, ensure_ascii=False) + "\n")
        out.flush()


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit({"run": run, "serve": serve}[sys.argv[1]](Path(__file__).resolve().parents[2], sys.argv[2]))
    except UserError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
