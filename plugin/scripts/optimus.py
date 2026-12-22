#!/usr/bin/env python3
"""Optimus workspace CLI and Claude Code hook. Python 3.9+, standard library only.

A workspace is a private folder for one client. It is recognised by the marker
file .optimus/workspace.json. `init` copies this file into the workspace, so the
hooks keep working with a known interpreter and without the plugin's own path.
"""
import argparse
import datetime as dt
import hashlib
import json
import locale
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

VERSION = "0.5.0"
MARKER = Path(".optimus") / "workspace.json"
RUNTIME = Path(".optimus") / "runtime"
DEFAULT_ROOT = "OptimusWorkspaces"
RULES = "session-rules.md"
RUNTIME_FILES = ("optimus.py", "connections.py", RULES)

CLAIM_TYPES = {"expected", "implemented", "observed", "assumed"}
CLAIM_STATUS = {"current", "disputed", "superseded"}
FINDING_STATES = {"confirmed", "contradicted", "unresolved"}
COVERAGE = {"complete", "partial", "blocked"}
OBSERVATION_MAX_AGE_DAYS = 90


class UserError(Exception):
    """A problem the user can fix. Printed without a traceback."""


# ---------------------------------------------------------------- workspace

def today():
    return dt.date.today().isoformat()


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def owner_workspace(path):
    """Return the workspace that contains path, or None."""
    for folder in [path, *path.parents]:
        if (folder / MARKER).is_file():
            return folder
    return None


def current_workspace(start=None):
    ws = owner_workspace(Path(start or os.getcwd()).resolve())
    if not ws:
        raise UserError("This folder is not an Optimus workspace. Run /optimus:init first, "
                        "then start Claude Code inside the new workspace.")
    return ws


def load(ws):
    return read_json(ws / MARKER)


def git(repo, *args):
    """Run a read-only git command. Optional locks stay off so .git/index is not rewritten."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)


def fingerprint(repo):
    """Hash of everything a write to the checkout would change, or None when not a git checkout."""
    parts = []
    for args in (["rev-parse", "HEAD"], ["symbolic-ref", "-q", "HEAD"],
                 ["status", "--porcelain", "--ignored", "-uall"], ["diff", "HEAD"],
                 ["config", "--local", "--list"]):
        result = git(repo, *args)
        if args[0] == "status" and result.returncode:
            return None
        parts.append(result.stdout)
    return hashlib.sha256("\0".join(parts).encode("utf-8", "replace")).hexdigest()


def system_language():
    """Language code of the user's system, so that a bare command is answered in the right language."""
    code = None
    if os.name == "nt":
        import ctypes
        code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    code = code or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "en"
    code = re.split(r"[_.\-@]", code)[0].lower()
    return code if re.fullmatch(r"[a-z]{2,3}", code) else "en"


def cli_command(ws):
    return f'"{Path(sys.executable).as_posix()}" "{(ws / RUNTIME / "optimus.py").as_posix()}"'


# ---------------------------------------------------------------- templates

TEMPLATES = {
    "knowledge/profile.md": """# Project profile

How this project works technically. Write "unknown" instead of guessing.

- Business domain: unknown
- Database platform: unknown
- How to run a read-only query (tool or command): unknown
- Environments and which one is production: unknown
- Where the SQL lives (repo, folder, naming): unknown
- How a change is deployed: unknown
- How a change is tested: unknown
- Ticket system and how to read a ticket: unknown
- Conventions a newcomer would get wrong: unknown

## Access

| What | Status | Since | Note |
| --- | --- | --- | --- |
""",
    "knowledge/overview.md": """# Overview

Claims about the business and the data flow. Format: see any record below or run `check`.
""",
    "knowledge/domains.md": """# Domains

The main things this project is about, one spec each. `/optimus:domains` fills this map.

| Domain | What one is | Main objects | Related to | Spec |
| --- | --- | --- | --- | --- |
""",
    "openspec/config.yaml": """schema: spec-driven

context: |
  Specs of the main business domains of one client's data project. They say what the data
  means, in business terms. The client's repository is elsewhere and is not described here.

rules:
  specs:
    - Requirements say what the data means, not which SQL builds it
    - Every requirement has an "Evidence" line with claim ids from knowledge/
""",
    "knowledge/glossary.md": "# Glossary\n\nBusiness terms, what one of each means, and what it is often confused with.\n",
    "knowledge/data-map.md": "# Data map\n\nTables and procedures: what one row means, keys, filters, what feeds them, what reads them.\n",
    "knowledge/rules.md": "# Business rules\n\nWhat should happen, with scope and exceptions.\n",
    "knowledge/questions.md": "# Open questions\n",
    "knowledge/learnings.md": "# Learnings\n\nTraps and working habits that saved or cost time in this project.\n",
    "sources/index.md": "# Sources\n",
    "playbooks/README.md": """# Playbooks

One Markdown file per recurring job in this project, for example `release-a-procedure.md`.
Start each file with one line that says when to use it. Optimus reads the matching playbook
before it works on a ticket, so this is the place to extend it for this client.
""",
    "CLAUDE.md": """# Workspace notes

Your own standing preferences for this client go here. Optimus never overwrites this file.
""",
}
FOLDERS = ["knowledge", "openspec/specs", "playbooks", "sources/inbox", "tasks", "outputs"]


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise UserError("The client name needs at least one letter or digit.")
    return slug


def inside_git(path):
    return next((p for p in [path, *path.parents] if (p / ".git").exists()), None)


def install_runtime(ws, source):
    """Copy the CLI and the session rules into the workspace."""
    target = ws / RUNTIME
    target.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_FILES:
        shutil.copyfile(source / name, target / name)


def write_settings(ws):
    """Own the hook, memory and directory settings. Leave every other key alone."""
    path = ws / ".claude" / "settings.json"
    path.parent.mkdir(exist_ok=True)
    settings = read_json(path) if path.exists() else {}
    script = (ws / RUNTIME / "optimus.py").as_posix()

    def hook(event, **extra):
        return {"type": "command", "command": Path(sys.executable).as_posix(),
                "args": [script, "hook", event], "timeout": 30, **extra}

    settings["hooks"] = {
        "SessionStart": [{"hooks": [hook("session-start")]}],
        "PreToolUse": [{"matcher": "*", "hooks": [hook("pre-tool", onFailure="block")]}],
        "Stop": [{"hooks": [hook("stop")]}],
    }
    # Client facts belong in knowledge/, not in a store shared by the whole machine.
    settings["autoMemoryEnabled"] = False
    settings.setdefault("permissions", {})["additionalDirectories"] = [
        r["path"] for r in load(ws)["repos"].values()]
    # Each of these was approved by the user when it was added.
    settings["enabledMcpjsonServers"] = sorted(load(ws).get("connections", {}))
    write_json(path, settings)


def write_editor_file(ws):
    """One VS Code window for the workspace and the repositories.

    The workspace comes first: the Claude extension starts in the first folder, which loads the hooks.
    """
    cfg = load(ws)
    path = ws / f"{cfg['client']}.code-workspace"
    try:
        data = read_json(path) if path.exists() else {}
    except ValueError:  # VS Code allows comments; keep a file the user edited by hand
        print(f"{path.name} was edited by hand and is left as it is.")
        return
    data["folders"] = [{"name": f"Optimus {cfg['client']}", "path": "."}] + [
        {"name": f"Repository {name}", "path": repo["path"]} for name, repo in cfg["repos"].items()]
    write_json(path, data)


def write_templates(ws):
    """Create what is missing, also in a workspace made by an earlier version. Never overwrites."""
    for folder in [".optimus", *FOLDERS]:
        (ws / folder).mkdir(parents=True, exist_ok=True)
    for name, text in TEMPLATES.items():
        if not (ws / name).exists():
            (ws / name).write_text(text, encoding="utf-8")


def cmd_init(a):
    slug = slugify(a.client)
    ws = Path(a.path).expanduser() if a.path else Path.home() / DEFAULT_ROOT / slug
    ws = ws.resolve()
    checkout = inside_git(ws)
    if checkout:
        raise UserError(f"{ws} is inside the Git checkout {checkout}. Client knowledge must stay "
                        "outside repositories. Choose another folder.")
    outer = owner_workspace(ws)
    if outer and outer != ws:
        raise UserError(f"{ws} is inside another workspace. Choose another folder.")
    fresh = not (ws / MARKER).exists()
    if fresh and ws.exists() and any((ws / n).exists() for n in (".claude", "CLAUDE.md", "knowledge")):
        raise UserError(f"{ws} already holds Claude or knowledge files. Choose an empty folder.")
    write_templates(ws)
    if fresh:
        write_json(ws / MARKER, {"client": slug, "created": today(), "repos": {}, "task": None})
    install_runtime(ws, Path(__file__).resolve().parent)
    write_settings(ws)
    write_editor_file(ws)
    print(f"Workspace {'created' if fresh else 'updated'}: {ws}")
    print(f"User's system language: {system_language()}")
    if re.search(r"onedrive|dropbox|google drive|icloud", str(ws), re.I):
        print("WARNING: this folder looks cloud-synced. Client knowledge would leave this machine.")
    print("Next: start Claude Code in that folder. In VS Code: File > Open Workspace from File, "
          f"choose {slug}.code-workspace in it, trust it, open the Claude panel. "
          f'In a terminal: cd "{ws}" and run claude.')


def cmd_repo(a):
    ws = current_workspace()
    cfg = load(ws)
    if a.action == "add":
        if not a.path:
            raise UserError("Give the path of the checkout.")
        path = Path(a.path).expanduser().resolve()
        if not path.is_dir():
            raise UserError(f"{path} does not exist.")
        if path == ws or path in ws.parents or ws in path.parents:
            raise UserError("A repository and the workspace cannot contain each other.")
        if owner_workspace(path):
            raise UserError("That folder belongs to another client's workspace.")
        cfg["repos"][a.name] = {"path": path.as_posix(), "fingerprint": fingerprint(path)}
        note = f"Repository {a.name} attached: {path}. Start a new conversation to use it without prompts."
    else:
        if a.name not in cfg["repos"]:
            raise UserError(f"No repository called {a.name}.")
        if cfg["task"] and cfg["task"]["repo"] == a.name:
            raise UserError("Close the open change task first.")
        used = [n for n, c in cfg.get("connections", {}).items() if c.get("repo") == a.name]
        if used:
            raise UserError(f"Remove the connections that run from it first: {', '.join(used)}")
        del cfg["repos"][a.name]
        note = f"Repository {a.name} detached. Its files were not touched."
    write_json(ws / MARKER, cfg)
    write_settings(ws)
    write_editor_file(ws)
    print(note)


def cmd_language(a):
    ws = current_workspace()
    cfg = load(ws)
    cfg["language"] = a.code.lower()
    write_json(ws / MARKER, cfg)
    print(f"Language: {cfg['language']}")


def cmd_connect(a):
    try:
        import connections
    except ModuleNotFoundError:  # versions before 0.4 refresh only the files they know
        raise UserError("The update is not finished. Run the same status --plugin command once more, then repeat this one.")
    return connections.cmd_connect(a)


def cmd_task(a):
    ws = current_workspace()
    cfg = load(ws)
    if a.action == "open":
        if not a.key or not a.repo:
            raise UserError("Use: task open KEY --repo NAME")
        if a.repo not in cfg["repos"]:
            raise UserError(f"No repository called {a.repo}. Attached: {', '.join(cfg['repos']) or 'none'}")
        if cfg["task"]:
            raise UserError(f"Change task {cfg['task']['key']} is still open. Close it first.")
        cfg["task"] = {"key": a.key, "repo": a.repo, "opened": today()}
        (ws / "tasks" / slugify(a.key)).mkdir(parents=True, exist_ok=True)
        print(f"Change task {a.key} is open. Files in {a.repo} can be edited until it is closed.")
    else:
        if not cfg["task"]:
            raise UserError("No change task is open.")
        repo = cfg["repos"][cfg["task"]["repo"]]
        repo["fingerprint"] = fingerprint(repo["path"])
        print(f"Change task {cfg['task']['key']} closed. The repository is read-only again.")
        cfg["task"] = None
    write_json(ws / MARKER, cfg)


def changed_repos(cfg):
    """Names of checkouts that differ from the last recorded state, outside a change task."""
    writable = cfg["task"]["repo"] if cfg["task"] else None
    return [name for name, repo in cfg["repos"].items()
            if name != writable and repo["fingerprint"]
            and fingerprint(repo["path"]) not in (repo["fingerprint"], None)]


def describe(ws):
    cfg = load(ws)
    records = parse_knowledge(ws)
    claims, questions = records["C"], records["Q"]
    by_type = {t: sum(1 for c in claims.values() if c["type"] == t) for t in sorted(CLAIM_TYPES)}
    lines = [f"Workspace: {ws.as_posix()} (client {cfg['client']}, runtime {VERSION})",
             f"Optimus CLI: {cli_command(ws)}",
             f"Language: {cfg.get('language') or system_language()} (write everything to the user in it, "
             "including questions and their options, unless the user writes in another)"]
    for name, repo in cfg["repos"].items():
        state = "" if Path(repo["path"]).is_dir() else " (MISSING on this machine)"
        lines.append(f"Repository {name}: {repo['path']}{state}")
    if not cfg["repos"]:
        lines.append("Repository: none attached yet")
    links = [f"{n} ({'server from ' + c['repo'] if c['kind'] == 'server' else c['kind'] + ', read-only'})"
             for n, c in cfg.get("connections", {}).items()]
    lines.append(f"Connections: {', '.join(links) or 'none'}" + (
        " (tools mcp__<name>__*, loaded when a conversation starts)" if links else ""))
    lines.append(f"Change task: {cfg['task']['key']} open on {cfg['task']['repo']}" if cfg["task"]
                 else "Change task: none, repositories are read-only")
    own = [name for name, _ in domain_specs(ws)]
    team = [m for m in REPO_REF.findall(read_text(ws / "knowledge/domains.md")) if m[1].endswith(".md")]
    lines.append(f"Domains: {len(own)} specs in openspec/specs ({', '.join(own) or 'none'})"
                 + (f", {len(team)} specs kept by the team, see knowledge/domains.md" if team else "")
                 + ("" if own or team else ". Next step before tickets: /optimus:domains"))
    disputed = sum(1 for c in claims.values() if c.get("status") == "disputed")
    open_q = sum(1 for q in questions.values() if q.get("status") == "open")
    lines.append(f"Knowledge: {len(records['S'])} sources, claims {by_type}, "
                 f"{disputed} disputed, {open_q} open questions")
    return "\n".join(lines)


def cmd_status(a):
    ws = current_workspace()
    if a.plugin:
        source = Path(a.plugin) / "scripts"
        if any(not (ws / RUNTIME / n).is_file() or (source / n).read_bytes() != (ws / RUNTIME / n).read_bytes()
               for n in RUNTIME_FILES):
            install_runtime(ws, source)
            print("Runtime refreshed from the installed plugin.")
            # Let the new version write its own settings and report its own state.
            return subprocess.run([sys.executable, str(ws / RUNTIME / "optimus.py"), "status"], cwd=ws).returncode
    write_templates(ws)
    write_settings(ws)
    write_editor_file(ws)
    print(describe(ws))
    for name in changed_repos(load(ws)):
        print(f"NOTE: {name} changed since Optimus last recorded it (for example a pull or your own edit).")


# ---------------------------------------------------------------- knowledge

RECORD = re.compile(r"^### ([CQS])-(\d+)\s+(.+)$")
FIELD = re.compile(r"^- ([a-z0-9_]+):\s*(.*)$")


def parse_records(path):
    current = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        head = RECORD.match(line)
        if head:
            if current:
                yield current
            current = {"id": f"{head[1]}-{int(head[2]):03d}", "title": head[3].strip(),
                       "where": f"{path.name}:{number}", "type": None}
        elif line.startswith("#"):
            if current:
                yield current
            current = None
        elif current:
            field = FIELD.match(line)
            if field:
                current[field[1]] = field[2].strip()
    if current:
        yield current


def parse_knowledge(ws):
    found = {"C": {}, "Q": {}, "S": {}, "duplicates": []}
    for path in [ws / "sources" / "index.md", *sorted((ws / "knowledge").rglob("*.md"))]:
        if not path.is_file():
            continue
        for record in parse_records(path):
            bucket = found[record["id"][0]]
            if record["id"] in bucket:
                found["duplicates"].append(f"{record['where']}: {record['id']} is used twice")
            bucket[record["id"]] = record
    return found


def refs(text, kind):
    return [f"{kind}-{int(n):03d}" for n in re.findall(rf"\b{kind}-(\d+)\b", text or "")]


REPO_REF = re.compile(r"repo:([^/\s,]+)/([^@,]+)@([0-9a-fA-F]{7,40})")


def read_text(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def domain_specs(ws):
    """(domain, path) of every spec, in the folder layout OpenSpec uses."""
    root = ws / "openspec" / "specs"
    return [(p.parent.relative_to(root).as_posix(), p) for p in sorted(root.rglob("spec.md")) if p.parent != root]


def check_specs(ws, claims, stale):
    """OpenSpec's own rules, so that they hold without its program, and evidence for each requirement."""
    errors, warnings, specs = [], [], domain_specs(ws)
    for name, path in specs:
        text = read_text(path)
        if not re.search(r"^## Purpose\s*\n+(?!#)\S.{49,}", text, re.M | re.S):
            errors.append(f"spec {name}: needs a ## Purpose section of at least a sentence or two")
        part = re.search(r"^## Requirements\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
        requirements = re.split(r"^### Requirement:\s*", part[1], flags=re.M)[1:] if part else []
        if not requirements:
            errors.append(f"spec {name}: needs ## Requirements with at least one ### Requirement: heading")
        for block in requirements:
            at = f"spec {name}, {block.splitlines()[0].strip()!r}"
            body, *scenarios = re.split(r"^#### Scenario:", block, flags=re.M)
            if not re.search(r"\b(SHALL|MUST)\b", "\n".join(body.splitlines()[1:])):
                errors.append(f"{at}: the text needs SHALL or MUST")
            if not scenarios or any("**WHEN**" not in s or "**THEN**" not in s for s in scenarios):
                errors.append(f"{at}: needs a #### Scenario: with **WHEN** and **THEN**")
            cited = refs(" ".join(re.findall(r"^Evidence:(.*)$", body, re.M)), "C")
            if not cited:
                errors.append(f"{at}: needs a line such as Evidence: C-004")
            for cid in cited:
                if cid not in claims:
                    errors.append(f"{at}: {cid} does not exist")
                elif claims[cid].get("status") == "superseded":
                    errors.append(f"{at}: {cid} is superseded, correct the requirement")
                elif cid in stale:
                    warnings.append(f"{at}: rests on {cid}, which has to be checked again")
    program = shutil.which("openspec") if specs else None
    if program:
        env = dict(os.environ, OPENSPEC_TELEMETRY="0", DO_NOT_TRACK="1")  # domain names stay on this computer
        try:
            done = subprocess.run([program, "validate", "--specs", "--strict", "--json", "--no-interactive"], cwd=ws, env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            items = json.loads(done.stdout[done.stdout.index("{"):])["items"]
            errors += [f"openspec {i['id']}: {issue.get('message')}" for i in items if not i["valid"] for issue in i["issues"]]
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            warnings.append("the openspec program did not give a result, only the built-in check ran")
    return errors, warnings


def check_knowledge(ws):
    """Return (errors, warnings). Errors break traceability, warnings mean recheck."""
    cfg, know = load(ws), parse_knowledge(ws)
    errors, warnings = list(know["duplicates"]), []
    for claim in know["C"].values():
        at = f"{claim['where']} {claim['id']}"
        if claim["type"] not in CLAIM_TYPES:
            errors.append(f"{at}: type must be one of {', '.join(sorted(CLAIM_TYPES))}")
        status = claim.get("status")
        if status not in CLAIM_STATUS:
            errors.append(f"{at}: status must be one of {', '.join(sorted(CLAIM_STATUS))}")
        text = claim.get("sources", "")
        cited, code = refs(text, "S"), REPO_REF.findall(text)
        for sid in cited:
            if sid not in know["S"]:
                errors.append(f"{at}: source {sid} does not exist")
        if claim["type"] != "assumed" and not cited and not code:
            errors.append(f"{at}: a claim without a source must have type assumed")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", claim.get("as_of", "")):
            errors.append(f"{at}: as_of must be a date like {today()}")
        elif claim["type"] == "observed" and status == "current":
            age = (dt.date.today() - dt.date.fromisoformat(claim["as_of"])).days
            if age > OBSERVATION_MAX_AGE_DAYS:
                warnings.append(f"{at}: observed {age} days ago, measure again before relying on it")
        others = refs(claim.get("conflicts", ""), "C")
        if status == "disputed" and not others:
            errors.append(f"{at}: a disputed claim must name the other side in conflicts")
        for cid in others:
            if cid not in know["C"]:
                errors.append(f"{at}: conflicts names {cid}, which does not exist")
        if status == "superseded":
            if not refs(claim.get("superseded_by", ""), "C"):
                errors.append(f"{at}: a superseded claim must name superseded_by")
            continue
        for name, path, sha in code:
            repo = cfg["repos"].get(name)
            if not repo or not Path(repo["path"]).is_dir():
                warnings.append(f"{at}: repository {name} is not available, cannot check for changes")
                continue
            path = re.sub(r":\d+(-\d+)?$", "", path)  # drop line numbers
            result = git(repo["path"], "diff", "--quiet", sha, "--", path)
            if result.returncode == 1:
                warnings.append(f"{at}: {path} changed since {sha[:7]}, read it again")
            elif result.returncode > 1:
                errors.append(f"{at}: cannot compare {path} with {sha[:7]}")
    stale = {cid for cid, c in know["C"].items() if any(f"{c['where']} {cid}:" in w for w in warnings)}
    for name, path, sha in REPO_REF.findall(read_text(ws / "knowledge/domains.md")):
        repo = cfg["repos"].get(name)
        if repo and git(repo["path"], "diff", "--quiet", sha, "--", path).returncode:
            warnings.append(f"domains.md: the team's {path} changed since {sha[:7]}, read it again")
    more_errors, more_warnings = check_specs(ws, know["C"], stale)
    errors += more_errors
    warnings += more_warnings
    for source in know["S"].values():
        path, digest = source.get("path"), source.get("sha256")
        if path and digest:
            full = Path(path) if Path(path).is_absolute() else ws / path
            if not full.is_file():
                warnings.append(f"{source['where']} {source['id']}: file is gone ({path})")
            elif sha256(full) != digest:
                warnings.append(f"{source['where']} {source['id']}: file changed, run source add again")
    for question in know["Q"].values():
        if question.get("status") not in {"open", "answered"}:
            errors.append(f"{question['where']} {question['id']}: status must be open or answered")
    return errors, warnings


def check_finding(path):
    """A confirmed statement must point at evidence recorded in the same file."""
    text = path.read_text(encoding="utf-8")
    errors = []
    coverage = re.search(r"^- coverage:\s*(\w+)", text, re.M)
    if not coverage or coverage[1] not in COVERAGE:
        errors.append(f"coverage must be one of {', '.join(sorted(COVERAGE))}")
    evidence = set(re.findall(r"^### (E-\d+)\b", text, re.M))
    rows = re.findall(r"^\|\s*(F-\d+)\s*\|(.*)\|\s*([\w-]+)\s*\|([^|]*)\|\s*$", text, re.M)
    if not rows:
        errors.append("no findings table rows (| F-1 | statement | state | evidence |)")
    for fid, _, state, cited in rows:
        used = re.findall(r"E-\d+", cited)
        if state not in FINDING_STATES:
            errors.append(f"{fid}: state must be one of {', '.join(sorted(FINDING_STATES))}")
        if state != "unresolved" and not used:
            errors.append(f"{fid}: {state} needs evidence")
        errors += [f"{fid}: {e} is not recorded in this file" for e in used if e not in evidence]
    return errors


def cmd_check(a):
    if a.finding:
        errors, warnings = check_finding(Path(a.finding)), []
    else:
        errors, warnings = check_knowledge(current_workspace())
    for line in errors:
        print("ERROR", line)
    for line in warnings:
        print("RECHECK", line)
    print(f"{len(errors)} errors, {len(warnings)} to recheck")
    return 1 if errors else 0


def cmd_ids(a):
    know = parse_knowledge(current_workspace())
    for kind in "SCQ":
        numbers = [int(i[2:]) for i in know[kind]]
        print(f"next {kind}-{max(numbers, default=0) + 1:03d}")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cmd_source(a):
    ws = current_workspace()
    index, know = ws / "sources" / "index.md", parse_knowledge(ws)
    fields, replaced = [f"- kind: {a.kind}", f"- received: {a.date or today()}"], None
    if a.file:
        path = Path(a.file).expanduser().resolve()
        if not path.is_file():
            raise UserError(f"{path} does not exist.")
        digest = sha256(path)
        shown = path.relative_to(ws).as_posix() if ws in path.parents else path.as_posix()
        for source in know["S"].values():
            if source.get("sha256") == digest:
                print(f"Already registered as {source['id']}: {source['title']}. Nothing to add.")
                return 0
            if source.get("path") == shown:
                replaced = source["id"]
        fields += [f"- path: {shown}", f"- sha256: {digest}"]
    if a.origin:
        fields.append(f"- origin: {a.origin}")
    if replaced:
        fields.append(f"- replaces: {replaced}")
    sid = f"S-{max((int(i[2:]) for i in know['S']), default=0) + 1:03d}"
    with index.open("a", encoding="utf-8") as out:
        out.write(f"\n### {sid} {' '.join(a.title.split())}\n" + "\n".join(fields) + "\n")
    print(f"Registered {sid}")
    if replaced:
        users = [c["id"] for c in know["C"].values() if replaced in refs(c.get("sources"), "S")]
        print(f"New version of {replaced}. Claims to compare: {', '.join(users) or 'none'}")
    return 0


# ---------------------------------------------------------------- Office files

def local(tag):
    return tag.rsplit("}", 1)[-1]


def docx_lines(archive):
    body = ET.fromstring(archive.read("word/document.xml"))[0]

    def text(node):
        return "".join(n.text or "" for n in node.iter() if local(n.tag) == "t").strip()

    for node in body:
        if local(node.tag) == "p":
            style = next((v for n in node.iter() if local(n.tag) == "pStyle"
                          for v in n.attrib.values()), "")
            level = re.search(r"(\d)$", style) if "eading" in style else None
            if text(node):
                yield ("#" * int(level[1]) + " " if level else "") + text(node)
        elif local(node.tag) == "tbl":
            for row in (n for n in node.iter() if local(n.tag) == "tr"):
                yield "| " + " | ".join(text(c) for c in row if local(c.tag) == "tc") + " |"


def xlsx_lines(archive):
    names = archive.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = ["".join(t.text or "" for t in item.iter() if local(t.tag) == "t")
                  for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
    rels = {r.get("Id"): r.get("Target") for r in
            ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
    for sheet in (n for n in ET.fromstring(archive.read("xl/workbook.xml")).iter()
                  if local(n.tag) == "sheet"):
        rid = next(v for k, v in sheet.attrib.items() if local(k) == "id")
        target = rels[rid].lstrip("/")
        yield f"## Sheet {sheet.get('name')}"
        for row in (n for n in ET.fromstring(archive.read(
                target if target.startswith("xl/") else "xl/" + target)).iter()
                if local(n.tag) == "row"):
            cells = []
            for cell in row:
                value = next((n.text or "" for n in cell if local(n.tag) == "v"), "")
                if cell.get("t") == "s" and value:
                    value = shared[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(n.text or "" for n in cell.iter() if local(n.tag) == "t")
                if value:
                    cells.append(f"{cell.get('r', '')}={value}")
            if cells:
                yield " | ".join(cells)


def cmd_extract(a):
    path = Path(a.file).expanduser()
    readers = {".docx": docx_lines, ".xlsx": xlsx_lines}
    if path.suffix.lower() not in readers:
        raise UserError("extract reads .docx and .xlsx. Open other formats directly.")
    with zipfile.ZipFile(path) as archive:
        for line in readers[path.suffix.lower()](archive):
            print(line)


# ---------------------------------------------------------------- guard

FILE_WRITES = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
FILE_READS = {"Read", "Grep", "Glob", "LS"}
SHELLS = {"Bash", "PowerShell", "Monitor"}

SQL_WRITE = re.compile(
    r"\b(insert\s+(into|overwrite)|update\s+[\w.\[\]\"`#@]+(\s+(as\s+)?\w+)?\s+set|delete\s+from|delete\s+\w+\s+from|"
    r"merge\s+(into\s+)?[\w.\[\]\"`#]+|(drop|truncate|alter|create|undrop)\s+\w+|grant\s+\w+|revoke\s+\w+|"
    r"call\s+[\w.\"]+\s*\(|exec(ute)?\s+[\w.\[\]@]+|copy\s+into|select\s+.+?\binto\s+(?!@)[\w.\[\]#\"]+\s+from)",
    re.I | re.S)
DB_CLIENTS = {"sqlcmd", "bcp", "snowsql", "snow", "psql", "mysql", "mariadb", "sqlplus", "sqlite3", "duckdb", "bq",
              "databricks", "beeline", "trino", "clickhouse-client", "invoke-sqlcmd"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^\s*\2\s*$|@(['\"])\r?\n.*?^\4@", re.M | re.S)
DB_BUILD = re.compile(r"\bdbt\s+.*?\b(run|build|seed|snapshot|run-operation|clone)\b|"
                      r"\b(flyway|liquibase|sqlmesh|alembic)\b|\bSqlPackage\b", re.I)
SQL_TOOL = re.compile(r"sql|query|statement|execute|warehouse|snowflake|bigquery|databricks|postgres", re.I)
POST_TOOL = re.compile(r"(add|create|update|edit|delete|remove|transition|send|post|publish|assign|move|upload|"
                       r"write|merge|comment|reply)", re.I)
READ_TOOL = re.compile(r"^(get|list|search|read|fetch|find|describe|query|execute|run)", re.I)

GIT_READS = {"status", "log", "diff", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse",
             "rev-list", "cat-file", "shortlog", "describe", "merge-base", "name-rev", "reflog",
             "for-each-ref", "show-ref", "version", "help", "diff-tree", "whatchanged", "count-objects"}
WRITERS = {"rm", "rmdir", "touch", "mkdir", "tee", "truncate", "chmod", "chown", "ln", "dd", "patch", "unzip",
           "del", "erase", "rd", "ren", "set-content", "add-content", "out-file", "new-item", "remove-item",
           "rename-item", "clear-content", "mv", "move", "move-item", "ni", "ri", "sc", "mi"}
COPIERS = {"cp", "copy", "copy-item", "cpi", "xcopy", "robocopy", "rsync", "install"}


# Files that usually hold passwords. Templates of them do not.
LOGIN_FILE = re.compile(r"(^|[\\/])(\.env|[\w-][\w.-]*\.env|\.env\.(?!.*(template|example|sample|dist))[\w.-]+|"
                        r"connections\.toml|\.netrc|\.pgpass|id_rsa|[\w-]+\.(pem|p8))$", re.I)
SHOWS_LOGIN = "This file may hold passwords, and its content would become part of the conversation."


def under(path, folder):
    a, b = os.path.normcase(str(path)), os.path.normcase(str(folder))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def to_path(text, cwd):
    """Resolve a path as typed in a tool call or a shell, on Windows or Unix."""
    home = str(Path.home())
    text = re.sub(r"^(~(?=[\\/]|$)|\$HOME\b|\$\{HOME\}|\$env:USERPROFILE\b|%USERPROFILE%|\$env:HOME\b)",
                  lambda _: home, text, flags=re.I)
    if os.name == "nt":
        text = re.sub(r"^/(?:mnt/|cygdrive/)?([a-zA-Z])(?=/|$)", r"\1:/", text)
    text = re.split(r"[*?\[{]", text)[0] or "."
    try:
        return Path(os.path.join(str(cwd), text)).resolve()
    except (OSError, ValueError):
        return None


class Guard:
    def __init__(self, ws, event):
        self.ws, self.cfg = ws, load(ws)
        self.cwd = Path(event.get("cwd") or ws)
        self.event = event
        self.repos = {n: Path(r["path"]) for n, r in self.cfg["repos"].items()}

    def repo_of(self, path):
        return next((n for n, p in self.repos.items() if under(path, p)), None)

    def foreign(self, path):
        """Reason when path reaches another client's workspace, else None."""
        owner = owner_workspace(path)
        if owner and owner != self.ws:
            return "This path belongs to another client's workspace. Clients stay isolated."
        if path == self.ws.parent and any(
                (p / MARKER).is_file() for p in path.iterdir() if p != self.ws and p.is_dir()):
            return "This folder also holds other clients' workspaces. Use a path inside this workspace."
        return None

    def repo_write(self, name):
        task = self.cfg["task"]
        if task and task["repo"] == name:
            return None
        return (f"Repository {name} is read-only. To change client code, use /optimus:change, "
                "which opens a change task after the user agrees. Notes and drafts belong in the workspace.")

    def control(self, path):
        return any(under(path, self.ws / p) for p in (".optimus", ".claude", ".mcp.json"))

    def known(self, path):
        config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        extra = [self.event.get("scratchpad_dir"), config / "plugins"]
        transcript = self.event.get("transcript_path")
        if transcript:
            extra += [Path(transcript).parent, Path(transcript).with_suffix("")]
        return under(path, self.ws) or self.repo_of(path) or any(
            under(path, Path(e).resolve()) for e in extra if e)

    def file(self, tool, data):
        raw = data.get("file_path") or data.get("notebook_path") or data.get("path") or "."
        paths = [to_path(raw, self.cwd)]
        if tool == "Glob" and data.get("pattern"):
            paths.append(to_path(data["pattern"], paths[0] or self.cwd))
        for path in paths:
            if path is None:
                return "ask", f"Optimus cannot resolve the path {raw}."
            reason = self.foreign(path)
            if reason:
                return "deny", reason
            if tool in FILE_WRITES:
                if self.control(path):
                    return "deny", "Optimus control files change only through the Optimus CLI."
                name = self.repo_of(path)
                if name:
                    if ".git" in path.relative_to(self.repos[name].resolve()).parts:
                        return "deny", "Git's own files are never edited directly."
                    reason = self.repo_write(name)
                    if reason:
                        return "deny", reason
            if tool in {"Read", "Grep"} and LOGIN_FILE.search(str(path)):
                return "ask", SHOWS_LOGIN
            if not self.known(path):
                return "ask", f"{path} is outside this client's workspace and repositories."
        return None

    def shell(self, command):
        if re.search(r"optimus\.py[\"']?\s+(task\s+open|repo\s+add)\b", command):
            return "ask", ("This lets Claude edit files in the client repository until the task is closed."
                           if "task" in command else "This gives Claude access to another folder.")
        if re.search(r"optimus\.py[\"']?\s+connect\s+add\b", command):
            return "ask", ("This lets Claude use an existing login. A server defined in a repository is that "
                           "repository's code and runs with your access.")
        cwd, uses_database, shows_login = self.cwd, False, False
        # Text passed to a command is content, not commands. A database client still gets all of it checked.
        for segment in split_commands(HEREDOC.sub(lambda m: m[3] or "", command)):
            words = tokens(segment)
            while words and re.match(r"\w+=|(sudo|winpty|time)$", words[0]):
                words.pop(0)
            if not words:
                continue
            for word in words:
                for piece in re.split(r"[=,;()]|(?<=\w\w):", word):
                    if re.search(r"[\\/~]|^\.\.$|^\$|^%", piece) and "://" not in word:
                        path = to_path(piece, cwd)
                        reason = path and self.foreign(path)
                        if reason:
                            return "deny", reason
            name = re.split(r"[\\/]", words[0])[-1].lower()
            name = re.sub(r"\.exe$", "", name)
            shows_login |= name not in {"git", "ls", "dir", "test", "echo"} and any(LOGIN_FILE.search(w) for w in words[1:])
            uses_database |= name in DB_CLIENTS or "sqlite3" in words[1:3]
            if DB_BUILD.search(" ".join(words[:6])) and name not in {"echo", "grep", "rg", "cat"}:
                return "ask", "This command changes objects in a database. Check the target environment."
            if name in {"cd", "pushd", "set-location", "sl", "chdir"}:
                args = [w for w in words[1:] if not w.startswith("-")]
                cwd = to_path(args[0], cwd) if args else Path.home()
                cwd = cwd or self.cwd
                continue
            for target in write_targets(name, words, segment, cwd):
                if target is None:
                    continue
                if self.control(target):
                    return "deny", "Optimus control files change only through the Optimus CLI."
                repo = self.repo_of(target)
                reason = repo and self.repo_write(repo)
                if reason:
                    return "deny", reason
        if shows_login:
            return "ask", SHOWS_LOGIN
        if uses_database:
            text = command
            for word in tokens(command):
                path = to_path(word, cwd) if word.lower().endswith((".sql", ".ddl", ".txt")) else None
                if path and path.is_file():
                    text += "\n" + path.read_text(encoding="utf-8", errors="replace")
            if sql_writes(text):
                return "ask", "This SQL changes data or objects. Check the statement and the environment."
        return None

    def mcp(self, tool, data):
        action = tool.split("__")[-1]
        texts = [v for k, v in walk(data) if k.lower() not in {"jql", "cql", "comment", "body", "description"}]
        if SQL_TOOL.search(tool) and any(sql_writes(t) for t in texts):
            return "ask", "This SQL changes data or objects. Check the statement and the environment."
        if POST_TOOL.search(action) and not READ_TOOL.match(action):
            return "ask", "This changes something outside the workspace that other people can see."
        return None

    def decide(self):
        tool, data = self.event.get("tool_name", ""), self.event.get("tool_input") or {}
        if tool in FILE_READS or tool in FILE_WRITES:
            return self.file(tool, data)
        if tool in SHELLS:
            return self.shell(str(data.get("command", "")))
        if tool.startswith("mcp__"):
            return self.mcp(tool, data)
        return None


def walk(value, key=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from walk(v, str(k))
    elif isinstance(value, list):
        for v in value:
            yield from walk(v, key)
    elif isinstance(value, str):
        yield key, value


def sql_writes(text):
    text = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
    return bool(SQL_WRITE.search(re.sub(r"'(?:[^']|'')*'", lambda m: m[0] if SQL_WRITE.search(m[0]) else "''", text)))


def tokens(segment):
    return [a or b or c for a, b, c in
            re.findall(r"\"([^\"]*)\"|'([^']*)'|((?:[^\s\"'|&;<>]|(?<=\\) )+)", segment) if a or b or c]


def split_commands(command):
    """Split on ; | && || and newlines that are outside quotes."""
    parts, quote, current = [], None, ""
    for char in command:
        if quote:
            quote = None if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in ";|\n&" and not (char == "&" and current.endswith((">", "<"))):
            parts.append(current)
            current = ""
            continue
        current += char
    return [p.strip() for p in [*parts, current] if p.strip()]


def write_targets(name, words, segment, cwd):
    """Paths a simple shell command writes to. Scripts and programs are not analysed."""
    plain = re.sub(r"\"[^\"]*\"|'[^']*'", lambda m: m[0].replace(">", " "), segment)
    for target in re.findall(r"(?<![-=])>{1,2}\|?\s*(\"[^\"]+\"|'[^']+'|[^\s&]+)", plain):
        target = target.strip("\"'")
        if target not in {"/dev/null", "$null", "NUL"}:
            yield to_path(target, cwd)
    args = [w for w in words[1:] if not w.startswith("-")]
    if name == "git":
        where, rest = cwd, list(words[1:])
        while rest and rest[0].startswith("-"):
            flag = rest.pop(0)
            if flag in {"-C", "-c", "--git-dir", "--work-tree"} and rest:
                value = rest.pop(0)
                where = to_path(value, cwd) if flag != "-c" else where
        verb = rest[0] if rest else "help"
        listing = verb in {"branch", "tag", "remote", "stash", "worktree", "config"} and (
            len(rest) == 1 and verb != "stash"
            or any(r in {"list", "--list", "-l", "-v", "-vv", "-a", "-r", "show", "--get", "--show-current"}
                   for r in rest[1:2]))
        if verb not in GIT_READS and not listing:
            yield where
            if verb == "clone" and len(args) > 2:
                yield to_path(args[-1], cwd)
    elif name in WRITERS or (name in {"sed", "perl"} and any(re.match(r"-\w*i", w) for w in words[1:])):
        for arg in args:
            yield to_path(arg, cwd)
    elif name in COPIERS and args:
        yield to_path(args[-1], cwd)


# ---------------------------------------------------------------- hooks

def hook_output(event, **fields):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}}, ensure_ascii=False))


def cmd_hook(a):
    event = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    ws = Path(__file__).resolve().parents[2]
    if a.event == "pre-tool":
        decision = Guard(ws, event).decide()
        if decision:
            hook_output("PreToolUse", permissionDecision=decision[0],
                        permissionDecisionReason="Optimus: " + decision[1])
    elif a.event == "session-start":
        cfg = load(ws)
        changed = changed_repos(cfg)
        for repo in cfg["repos"].values():
            repo["fingerprint"] = fingerprint(repo["path"])
        write_json(ws / MARKER, cfg)
        rules = (ws / RUNTIME / RULES).read_text(encoding="utf-8")
        note = f"\nChanged since the last session: {', '.join(changed)}. Run `check`." if changed else ""
        hook_output("SessionStart", additionalContext=f"{rules}\n## Current state\n\n{describe(ws)}{note}")
    elif a.event == "stop":
        cfg = load(ws)
        changed = changed_repos(cfg)
        if changed:
            for name in changed:
                cfg["repos"][name]["fingerprint"] = fingerprint(cfg["repos"][name]["path"])
            write_json(ws / MARKER, cfg)
            print(json.dumps({"systemMessage": f"Optimus: {', '.join(changed)} changed although no change task "
                              "is open. If this was not your own edit or a pull, check git status."}))


# ---------------------------------------------------------------- entry point

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="optimus", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    p = add("init", cmd_init, "create or update a workspace")
    p.add_argument("client")
    p.add_argument("--path", help=f"workspace folder, default ~/{DEFAULT_ROOT}/<client>")
    p = add("repo", cmd_repo, "attach or detach a client repository")
    p.add_argument("action", choices=["add", "remove"])
    p.add_argument("name", type=slugify)
    p.add_argument("path", nargs="?")
    p = add("connect", cmd_connect, "find and reuse the repository's own access to databases and tickets")
    p.add_argument("action", choices=["find", "add", "test", "remove"])
    p.add_argument("name", nargs="?")
    p.add_argument("--repo", help="attached repository")
    p.add_argument("--server", help="add: MCP server defined in the repository")
    p.add_argument("--file", help="add: configuration file, when several define that server")
    p.add_argument("--type", choices=["snowflake", "jira"], help="add: read-only connection from existing login settings")
    p.add_argument("--env-file", help="add: file with the login variables; without it, environment variables")
    p.add_argument("--connection", help="add: name in Snowflake's own connections.toml")
    p.add_argument("--set", action="append", metavar="ROLE=VARIABLE", help="add: which variable holds what")
    p.add_argument("--python", help="add: interpreter to use")
    p = add("language", cmd_language, "remember the language to use with the user")
    p.add_argument("code", help="for example pl or en")
    p = add("task", cmd_task, "allow or stop edits in a client repository")
    p.add_argument("action", choices=["open", "close"])
    p.add_argument("key", nargs="?")
    p.add_argument("--repo")
    p = add("status", cmd_status, "show the workspace state")
    p.add_argument("--plugin", help="plugin folder, to refresh the runtime after an update")
    p = add("source", cmd_source, "register a source of knowledge")
    p.add_argument("action", choices=["add"])
    p.add_argument("title")
    p.add_argument("--file")
    p.add_argument("--kind", default="document",
                   choices=["document", "meeting", "decision", "ticket", "repository", "database", "person"])
    p.add_argument("--origin", help="who or where it came from")
    p.add_argument("--date", help="date of the source, YYYY-MM-DD")
    add("ids", cmd_ids, "show the next free record ids")
    p = add("check", cmd_check, "validate knowledge, or one finding file")
    p.add_argument("--finding")
    p = add("extract", cmd_extract, "print the text of a .docx or .xlsx file")
    p.add_argument("file")
    p = add("hook", cmd_hook, "internal: called by Claude Code")
    p.add_argument("event", choices=["session-start", "pre-tool", "stop"])

    args = parser.parse_args(argv)
    try:
        return args.func(args) or 0
    except UserError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
