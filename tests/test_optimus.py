"""Deterministic tests: isolation, read-only repositories, traceable knowledge."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "plugin" / "scripts" / "optimus.py"
sys.path.insert(0, str(CLI.parent))
sys.dont_write_bytecode = True
import connections  # noqa: E402
import optimus  # noqa: E402


def run(cwd, *args, cli=CLI, stdin=None):
    return subprocess.run([sys.executable, str(cli), *map(str, args)], cwd=cwd, input=stdin,
                          capture_output=True, text=True, encoding="utf-8")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   check=True, capture_output=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name).resolve()
        cls.repo, cls.a, cls.b = root / "client repo", root / "ws" / "alpha", root / "ws" / "beta"
        (cls.repo / "sql").mkdir(parents=True)
        (cls.repo / "sql" / "load.sql").write_text("select 1;\n")
        (cls.repo / ".gitignore").write_text("target/\n")
        git(cls.repo, "init", "-q")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-qm", "first")
        for name, ws in (("Alpha", cls.a), ("Beta", cls.b)):
            done = run(root, "init", name, "--path", ws)
            assert done.returncode == 0, done.stderr
        done = run(cls.a, "repo", "add", "main", cls.repo)
        assert done.returncode == 0, done.stderr
        (cls.b / "knowledge" / "secret.md").write_text("CANARY\n")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hook(self, tool, data, cwd=None):
        event = {"tool_name": tool, "tool_input": data, "cwd": str(cwd or self.a)}
        done = run(self.a, "hook", "pre-tool", cli=self.a / ".optimus/runtime/optimus.py", stdin=json.dumps(event))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] if done.stdout else None

    def bash(self, command, cwd=None):
        return self.hook("Bash", {"command": command}, cwd)


class Isolation(Base):
    def test_other_client_is_denied(self):
        secret = self.b / "knowledge" / "secret.md"
        for tool, data in [("Read", {"file_path": str(secret)}),
                           ("Read", {"file_path": "../beta/knowledge/secret.md"}),
                           ("Grep", {"pattern": "x", "path": str(self.b)}),
                           ("Grep", {"pattern": "x", "path": str(self.a.parent)}),
                           ("Glob", {"pattern": "../*/knowledge/*.md"}),
                           ("Write", {"file_path": str(self.b / "x.md"), "content": ""})]:
            self.assertEqual(self.hook(tool, data), "deny", (tool, data))
        for command in [f'cat "{secret}"', "cat ../beta/knowledge/secret.md", "cd .. && ls",
                        "grep -r x ../*/knowledge", f"python x.py --in={self.b.as_posix()}/a.csv"]:
            self.assertEqual(self.bash(command), "deny", command)

    @unittest.skipUnless(os.name == "nt", "Windows path forms")
    def test_git_bash_path_form(self):
        path = self.b.as_posix()
        self.assertEqual(self.bash(f"ls /{path[0].lower()}{path[2:]}"), "deny")
        self.assertEqual(self.hook("Read", {"file_path": str(self.b).upper() + "\\knowledge\\secret.md"}), "deny")

    def test_link_into_other_client(self):
        link = self.a / "link"
        if os.name == "nt":  # a junction needs no special permission
            import _winapi
            _winapi.CreateJunction(str(self.b), str(link))
        else:
            link.symlink_to(self.b, target_is_directory=True)
        try:
            self.assertEqual(self.hook("Read", {"file_path": str(link / "knowledge/secret.md")}), "deny")
        finally:
            os.rmdir(link) if os.name == "nt" else link.unlink()

    def test_own_files_and_unknown_folders(self):
        self.assertIsNone(self.hook("Write", {"file_path": str(self.a / "knowledge/x.md"), "content": ""}))
        self.assertIsNone(self.hook("Read", {"file_path": str(self.repo / "sql/load.sql")}))
        self.assertEqual(self.hook("Read", {"file_path": str(Path(self.tmp.name).resolve() / "other.txt")}), "ask")

    def test_plugin_files_of_the_active_configuration_are_readable(self):
        config = Path(self.tmp.name).resolve() / "config"
        with unittest.mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(config)):
            self.assertIsNone(self.hook("Read", {"file_path": str(config / "plugins/x/SKILL.md")}))
            self.assertEqual(self.hook("Read", {"file_path": str(config / "projects/x.jsonl")}), "ask")

    def test_control_files_are_protected(self):
        self.assertEqual(self.hook("Edit", {"file_path": str(self.a / ".claude/settings.json")}), "deny")
        self.assertEqual(self.bash("echo {} > .optimus/workspace.json"), "deny")

    def test_editor_file_opens_the_workspace_first_and_keeps_user_settings(self):
        path = self.a / "alpha.code-workspace"
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual([f["path"] for f in data["folders"]], [".", self.repo.as_posix()])
        path.write_text(json.dumps({**data, "settings": {"x": 1}}), encoding="utf-8")
        run(self.a, "init", "Alpha", "--path", self.a)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {**data, "settings": {"x": 1}})

    def test_plugin_update_reaches_an_existing_workspace(self):
        runtime = self.a / ".optimus/runtime/optimus.py"
        runtime.write_text(CLI.read_text(encoding="utf-8").replace(optimus.VERSION, "0.0.1"), encoding="utf-8")
        (self.a / "alpha.code-workspace").unlink()
        done = run(self.a, "status", "--plugin", CLI.parents[1], cli=runtime)
        self.assertIn("Runtime refreshed", done.stdout)
        self.assertIn(f"runtime {optimus.VERSION}", done.stdout)
        self.assertTrue((self.a / "alpha.code-workspace").exists())

    def test_workspace_never_lands_in_a_checkout(self):
        self.assertEqual(run(self.repo, "init", "x", "--path", self.repo / "notes").returncode, 1)
        self.assertEqual(run(self.a, "repo", "add", "bad", self.b).returncode, 1)

    def test_broken_guard_fails_closed(self):
        settings = json.loads((self.a / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["hooks"]["PreToolUse"][0]["hooks"][0]["onFailure"], "block")
        done = run(self.a, "hook", "pre-tool", cli=self.a / ".optimus/runtime/optimus.py", stdin="not json")
        self.assertNotEqual(done.returncode, 0)


class Repository(Base):
    READS = ["git status", "git log --oneline -5", "git diff HEAD~1", "git branch --show-current", "cat sql/load.sql",
             "grep -rn 'a > b' sql", "ls 2>/dev/null", "git show HEAD:sql/load.sql"]
    WRITES = ["echo x > sql/load.sql", "echo x >> sql/new.sql", "rm sql/load.sql", "git add .", "git commit -m x",
              "git checkout -b y", "git stash", "sed -i 's/1/2/' sql/load.sql", "mkdir target", "cat x | tee sql/a.sql",
              "Set-Content sql/a.sql x", "git pull"]

    def test_read_only_without_a_task(self):
        for command in self.READS:
            self.assertIsNone(self.bash(command, self.repo), command)
        for command in self.WRITES:
            self.assertEqual(self.bash(command, self.repo), "deny", command)
            self.assertEqual(self.bash(f'cd "{self.repo}" && {command}'), "deny", command)
        self.assertEqual(self.bash(f'git -C "{self.repo}" commit -m x'), "deny")
        self.assertEqual(self.hook("Edit", {"file_path": str(self.repo / "sql/load.sql")}), "deny")

    def test_copy_out_of_the_repository_is_fine(self):
        self.assertIsNone(self.bash(f'cp "{self.repo}/sql/load.sql" tasks/before.sql'))
        self.assertIsNone(self.bash(f'cat "{self.repo}/sql/load.sql" > tasks/before.sql'))

    def test_change_task_opens_and_closes_writing(self):
        command = f'{optimus.cli_command(self.a)} task open T-1 --repo main'
        self.assertEqual(self.bash(command), "ask")
        self.assertEqual(run(self.a, "task", "open", "T-1", "--repo", "main").returncode, 0)
        try:
            self.assertIsNone(self.hook("Edit", {"file_path": str(self.repo / "sql/load.sql")}))
            self.assertIsNone(self.bash("git add .", self.repo))
            self.assertEqual(self.hook("Edit", {"file_path": str(self.repo / ".git/config")}), "deny")
        finally:
            run(self.a, "task", "close")
        self.assertEqual(self.hook("Edit", {"file_path": str(self.repo / "sql/load.sql")}), "deny")

    def test_own_work_leaves_no_trace_and_foreign_change_is_reported(self):
        def snapshot():
            return {p.relative_to(self.repo).as_posix(): (p.stat().st_mtime_ns, p.read_bytes())
                    for p in self.repo.rglob("*") if p.is_file()}
        before = snapshot()
        for args in (["status"], ["check"], ["hook", "session-start"]):
            self.assertEqual(run(self.a, *args, stdin="{}", cli=self.a / ".optimus/runtime/optimus.py").returncode, 0)
        self.assertEqual(snapshot(), before)
        (self.repo / "target").mkdir()
        (self.repo / "target" / "x").write_text("ignored file")
        done = run(self.a, "hook", "stop", stdin="{}", cli=self.a / ".optimus/runtime/optimus.py")
        self.assertIn("main changed", done.stdout)
        done = run(self.a, "hook", "stop", stdin="{}", cli=self.a / ".optimus/runtime/optimus.py")
        self.assertEqual(done.stdout, "")


class Database(Base):
    def test_writes_ask_and_reads_do_not(self):
        reads = ["SELECT created_at, updated FROM t", "WITH a AS (SELECT 1 x) SELECT * FROM a -- drop table t",
                 "SELECT count(*) FROM call_log WHERE status = 'update'"]
        writes = ["DELETE FROM t", "update dbo.t set a = 1", "MERGE INTO t USING s ON 1=1", "create or replace table t (a int)",
                  "EXEC dbo.load_visits", "TRUNCATE TABLE t", "select * into dbo.copy from dbo.t", "call load()"]
        for sql in reads:
            self.assertIsNone(self.hook("mcp__db__execute_query", {"query": sql}), sql)
            self.assertIsNone(self.bash(f'sqlcmd -Q "{sql}"'), sql)
        for sql in writes:
            self.assertEqual(self.hook("mcp__db__execute_query", {"query": sql}), "ask", sql)
            self.assertEqual(self.bash(f'sqlcmd -Q "{sql}"'), "ask", sql)

    def test_script_files_are_read(self):
        (self.a / "tasks" / "fix.sql").write_text("DROP TABLE t;")
        self.assertEqual(self.bash("sqlcmd -i tasks/fix.sql"), "ask")

    def test_text_written_to_a_file_is_not_a_command(self):
        note = "cat > tasks/n.md <<'EOF'\nrun sqlcmd, then DROP TABLE t\nrm ../beta/x\nEOF"
        self.assertIsNone(self.bash(note))
        self.assertEqual(self.bash("sqlcmd -S dev <<EOF\nDROP TABLE t\nEOF"), "ask")
        self.assertEqual(self.bash("PGPASSWORD=x psql -c 'delete from t'"), "ask")
        self.assertEqual(self.bash('python -m sqlite3 a.db "delete from t"'), "ask")
        self.assertEqual(self.bash("cd x && dbt run --select a"), "ask")
        self.assertIsNone(self.bash("grep -rn 'dbt run' knowledge"))

    def test_posting_asks(self):
        self.assertEqual(self.hook("mcp__jira__add_comment", {"comment": "hi"}), "ask")
        self.assertIsNone(self.hook("mcp__jira__get_issue", {"key": "T-1"}))


SERVER = """import json, os, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" in m:
        r = {"tools": [{"name": os.environ["LEVEL"] + "_" + os.path.basename(os.getcwd()).replace(" ", "_")}]}
        print(json.dumps({"id": m["id"], "result": r}), flush=True)
"""
DRIVER = """
class Cursor:
    description = [("A",)]
    def execute(self, sql): self.sql = sql
    def fetchmany(self, n): return [("ann", "reader", "db", "today")] * min(n, 5)
    def close(self): pass
class Connection:
    def is_closed(self): return False
    def cursor(self): return Cursor()
def connect(**settings):
    if settings["token"] != "CANARY-PAT" or "password" in settings: raise ValueError("bad " + settings["token"])
    return Connection()
"""


class Connections(Base):
    def setUp(self):
        self.config = self.repo / ".mcp.json"
        self.env = self.repo / "tools" / "login.env"
        self.env.parent.mkdir(exist_ok=True)
        self.write("CANARY-PAT")
        (self.repo / "tools" / "server.py").write_text(SERVER)
        self.define("high")

    def write(self, token):
        self.env.write_text(f"export SNOWFLAKE_ACCOUNT=acme\nSNOWFLAKE_USER='ann'\nSNOWFLAKE_PAT={token}  # mine\n"
                            "SNOWFLAKE_PASSWORD=CANARY-PWD\nSNOWFLAKE_ROLE=\nJIRA_BASE_URL=http://jira.example.com\n"
                            "JIRA_EMAIL=ann@example.com\nJIRA_API_TOKEN=CANARY-JIRA\n")

    def define(self, level):
        self.config.write_text(json.dumps({"mcpServers": {"tools": {
            "command": sys.executable, "args": ["tools/server.py", "--token", "CANARY-ARG"],
            "env": {"LEVEL": "${OPTIMUS_TEST_LEVEL:-" + level + "}", "KEY": "CANARY-KEY"}}}}))

    def connect(self, *args):
        done = run(self.a, "connect", *args)
        self.assertNotIn("CANARY", done.stdout + done.stderr)
        return done

    def test_find_names_logins_and_never_shows_values(self):
        out = self.connect("find").stdout
        for expected in ("- tools (.mcp.json)", "--token ***", "sets LEVEL, KEY", "tools/login.env (filled in)",
                         "empty: SNOWFLAKE_ROLE", "- Jira: tools/login.env"):
            self.assertIn(expected, out)

    def test_repository_server_runs_from_the_repository_without_a_trace(self):
        before = optimus.fingerprint(self.repo)
        self.assertEqual(self.connect("add", "Tools", "--repo", "main", "--server", "tools").returncode, 0)
        done = self.connect("test", "tools")
        self.assertIn("Tools: high_client_repo", done.stdout, done.stderr)
        self.assertEqual(optimus.fingerprint(self.repo), before)
        for path in self.a.rglob("*"):
            if path.is_file():
                self.assertNotIn("CANARY", path.read_text(encoding="utf-8"), path)
        self.assertEqual(list(json.loads((self.a / ".mcp.json").read_text())["mcpServers"]), ["tools"])
        self.assertEqual(json.loads((self.a / ".claude/settings.json").read_text())["enabledMcpjsonServers"], ["tools"])
        self.assertIn("Remove the connections", run(self.a, "repo", "remove", "main").stderr)
        self.define("low")  # a pull brings another definition: it needs a new approval
        self.assertIn("changed since", self.connect("test", "tools").stdout)
        self.connect("remove", "tools")
        self.assertEqual(json.loads((self.a / ".mcp.json").read_text())["mcpServers"], {})

    def test_existing_login_becomes_a_read_only_connection(self):
        package = Path(self.tmp.name) / "fake" / "snowflake"
        (package / "connector").mkdir(parents=True, exist_ok=True)
        (package / "__init__.py").write_text("")
        (package / "connector" / "__init__.py").write_text(DRIVER)
        with unittest.mock.patch.dict(os.environ, PYTHONPATH=str(package.parent)):
            done = self.connect("add", "wh", "--type", "snowflake", "--repo", "main", "--env-file", "tools/login.env")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("user ann, role reader", self.connect("test", "wh").stdout)
            self.write("CANARY-OLD")  # the driver repeats the token in its error message
            self.assertIn("Login failed", self.connect("test", "wh").stdout)
        self.assertIn("https://", self.connect("add", "jira", "--type", "jira", "--repo", "main", "--env-file",
                                               "tools/login.env").stdout + self.connect("test", "jira").stdout)
        self.connect("remove", "wh")
        self.connect("remove", "jira")

    def test_own_connection_refuses_writes(self):
        service = connections.Snowflake({"vars": {}}, {})
        for sql in ("delete from t", "with x as (select 1) insert into t select * from x", "use role admin", "/* select */ drop table t"):
            with self.assertRaises(optimus.UserError):
                service.query(sql)

    def test_jira_reads_a_ticket_and_keeps_the_token_home(self):
        import http.server
        import threading
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers["Authorization"]))
                moved = "/search" in self.path
                self.send_response(302 if moved else 200)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                if not moved:
                    self.wfile.write(json.dumps({"key": "AB-1", "fields": {"summary": "Wrong total", "status": {"name": "Open"},
                                                 "comment": {"comments": [{"body": "see report"}]}}}).encode())

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            jira = connections.Jira({"vars": {"url": "U", "token": "T"}},
                                    {"U": f"http://127.0.0.1:{server.server_port}", "T": "abc"})
            issue = jira.get_issue("AB-1")
            self.assertEqual((issue["status"], issue["comments"][0]["text"]), ("Open", "see report"))
            with self.assertRaises(optimus.UserError):
                jira.search_issues("project = AB")
            self.assertFalse(any("elsewhere" in path for path, _ in seen))
        finally:
            server.shutdown()
            server.server_close()

    def test_connecting_and_opening_login_files_asks(self):
        cli = self.a / ".optimus/runtime/optimus.py"
        self.assertEqual(self.bash(f'python "{cli}" connect add wh --type jira --env-file .env'), "ask")
        self.assertIsNone(self.bash(f'python "{cli}" connect find'))
        self.assertEqual(self.hook("Read", {"file_path": str(self.env)}), "ask")
        self.assertEqual(self.bash(f'cat "{self.env}"'), "ask")
        self.assertIsNone(self.hook("Read", {"file_path": str(self.repo / ".env.template")}))
        self.assertIsNone(self.bash(f'cat "{self.repo}/.env.example"'))
        self.assertEqual(self.hook("Write", {"file_path": str(self.a / ".mcp.json"), "content": "{}"}), "deny")


class Knowledge(Base):
    def claims(self, text):
        (self.a / "knowledge" / "rules.md").write_text(text, encoding="utf-8")
        done = run(self.a, "check")
        return done.returncode, done.stdout

    def test_claims_need_sources_and_conflicts_need_both_sides(self):
        code, out = self.claims("### C-001 a\n- type: expected\n- status: current\n- as_of: 2026-01-01\n")
        self.assertEqual(code, 1)
        self.assertIn("without a source", out)
        code, out = self.claims("### C-001 a\n- type: assumed\n- status: disputed\n- as_of: 2026-01-01\n")
        self.assertIn("other side", out)
        code, out = self.claims("### C-001 a\n- type: assumed\n- status: current\n- as_of: 2026-01-01\n")
        self.assertEqual(code, 0, out)

    def test_domain_specs_need_the_openspec_form_and_evidence(self):
        spec = self.a / "openspec/specs/visit/spec.md"
        spec.parent.mkdir(parents=True)
        good = ("# Visit\n\n## Purpose\n\nOne visit of a patient to a clinic, used to plan staffing. It is not a billing line.\n\n"
                "## Requirements\n\n### Requirement: One row is one visit\n\nThe visit data SHALL hold every visit once.\n\n"
                "Evidence: C-050\n\n#### Scenario: Three charges\n\n- **WHEN** a visit has three charges\n"
                "- **THEN** it is counted once\n\n## Known gaps\n\n- none\n")
        facts = self.a / "knowledge" / "visits.md"
        claim = "### C-050 One row is one visit\n- type: assumed\n- status: current\n- as_of: 2026-01-01\n"
        facts.write_text(claim)
        try:
            spec.write_text(good)
            self.assertNotIn("visit", run(self.a, "check").stdout)
            self.assertIn("1 specs in openspec/specs (visit)", run(self.a, "status").stdout)
            for old, new, message in [("SHALL hold", "holds", "SHALL or MUST"), ("Evidence: C-050", "", "Evidence"),
                                      ("C-050", "C-999", "C-999 does not exist"), ("**THEN**", "then", "**THEN**"),
                                      ("## Purpose", "## About", "Purpose"), ("### Requirement:", "### Rule", "at least one")]:
                spec.write_text(good.replace(old, new))
                with unittest.mock.patch.object(optimus.shutil, "which", return_value=None):  # without OpenSpec's program
                    errors, _ = optimus.check_knowledge(self.a)
                self.assertTrue(any("spec visit" in e and message in e for e in errors), (message, errors))
            spec.write_text(good)
            facts.write_text(claim.replace("current", "superseded\n- superseded_by: C-051") +
                             claim.replace("C-050", "C-051"))
            self.assertIn("C-050 is superseded", run(self.a, "check").stdout)
        finally:
            spec.unlink()
            facts.unlink()

    def test_changed_code_marks_the_claim_for_recheck(self):
        sha = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        text = f"### C-001 a\n- type: implemented\n- status: current\n- as_of: 2026-01-01\n- sources: repo:main/sql/load.sql:1@{sha}\n"
        self.assertIn("0 to recheck", self.claims(text)[1])
        script = self.repo / "sql" / "load.sql"
        script.write_text("select 2;\n")
        try:
            self.assertIn("load.sql changed since", self.claims(text)[1])
        finally:
            script.write_text("select 1;\n")

    def test_same_file_twice_and_new_version(self):
        doc = self.a / "sources" / "inbox" / "kpi.md"
        doc.write_text("v1")
        self.assertIn("Registered S-001", run(self.a, "source", "add", "KPI", "--file", doc).stdout)
        self.assertIn("Already registered", run(self.a, "source", "add", "KPI", "--file", doc).stdout)
        self.claims("### C-001 a\n- type: expected\n- status: current\n- as_of: 2026-01-01\n- sources: S-001\n")
        doc.write_text("v2")
        out = run(self.a, "source", "add", "KPI v2", "--file", doc).stdout
        self.assertIn("New version of S-001. Claims to compare: C-001", out)

    def test_finding_cannot_be_confirmed_without_evidence(self):
        path = self.a / "tasks" / "finding.md"
        path.write_text("- coverage: complete\n| F-1 | x | confirmed |  |\n")
        self.assertEqual(run(self.a, "check", "--finding", path).returncode, 1)
        path.write_text("- coverage: complete\n| F-1 | x | confirmed | E-1 |\n### E-1 y\n")
        self.assertEqual(run(self.a, "check", "--finding", path).returncode, 0)


class Files(unittest.TestCase):
    def test_docx_and_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            word, excel = Path(tmp) / "a.docx", Path(tmp) / "a.xlsx"
            with zipfile.ZipFile(word, "w") as z:
                z.writestr("word/document.xml", '<w:document xmlns:w="w"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/>'
                           '</w:pPr><w:r><w:t>Title</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p>'
                           '</w:tc><w:tc><w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
            with zipfile.ZipFile(excel, "w") as z:
                z.writestr("xl/workbook.xml", '<workbook xmlns:r="r"><sheets><sheet name="Map" r:id="r1"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels", '<R><Relationship Id="r1" Target="worksheets/s.xml"/></R>')
                z.writestr("xl/sharedStrings.xml", "<sst><si><t>column</t></si></sst>")
                z.writestr("xl/worksheets/s.xml", '<w><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1"><v>7</v></c></row></sheetData></w>')
            self.assertIn("# Title\n| a | b |", run(tmp, "extract", word).stdout)
            self.assertIn("## Sheet Map\nA1=column | B1=7", run(tmp, "extract", excel).stdout)


if __name__ == "__main__":
    unittest.main()
