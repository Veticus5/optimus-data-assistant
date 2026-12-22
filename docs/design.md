# Design

## Three parts

| Part | Where | Changes when |
| --- | --- | --- |
| Method: how to learn, investigate and change | `plugin/skills/`, `plugin/scripts/session-rules.md` | the method improves |
| Mechanics: workspace, guard, validation | `plugin/scripts/optimus.py` | Claude Code changes |
| Knowledge of one project | the client's workspace | the project changes |

The method names no database, ticket system or folder convention. Those are facts about a project and
live in `knowledge/profile.md` and `playbooks/`.

## Decisions

**A plugin, not an application.** Claude Code already reads code, runs queries and connects to Jira.
An application would rebuild that and would need upkeep with every change.

**Markdown records, no database or embeddings.** One project's knowledge fits in files that Claude can
search. You can read and correct them, and a small parser can verify them.

**Domain specs on top of claims.** A spec (`openspec/specs/<domain>/spec.md`) is what someone reads to learn what a visit
is; claims are the evidence under it. Each requirement names its claims, so when code or a document changes, `check`
leads from the claim to the spec. The specs live in the workspace, not in the client's repository, and only OpenSpec's
format is required: its program needs a recent Node.js, which a client's machine may lack. OpenSpec's change proposals
are not used for client code, because the client's repository has its own process.

**Onboarding is never a default.** Someone who knows the project should get results, not lessons, so no setting keeps it on.

**Hooks live in the workspace, not in the plugin.** A plugin's hooks run in every session on the
machine, so a missing Python would break unrelated work. `init` writes hooks into the workspace with the
exact interpreter it ran on. They can therefore fail closed without affecting anything else.
The cost is a copy of the script per workspace, refreshed by `status --plugin`.

**Claude starts in the workspace.** The client repository is attached as an extra folder. Session files,
notes and settings then have no reason to land in it. For VS Code, `init` writes a `.code-workspace` file with
the workspace first and the repositories after it, because the extension (read in 2.1.347) works in the first
folder of a window. A side effect is that the repository's own
CLAUDE.md is not loaded automatically; `init` reads it and records its conventions.

**Changing code is a task the user opens.** Asking at each edit trains people to click yes. One question
per task is a decision. Database writes are asked every time, since they often cannot be undone.

**Existing connections are run, not copied.** The workspace's `.mcp.json` points at `connections.py run NAME`, which
reads the repository's current definition and starts it in the repository's folder. A copy would go stale, would
duplicate any secret written in it, and Claude Code's `.mcp.json` has no documented way to set the folder. The hash
of the definition is kept, so a pull cannot silently change which command is started. The code behind the command is not
hashed: it changes with normal work, and the team already trusts it.

**Own connectors only read, and only for Snowflake and Jira.** They exist for repositories that have a login but no
server. For other platforms a command in a playbook does the same without code to maintain. To add one, write a
class with `tools`, the matching methods and `check_login` in `connections.py`.

**Claude's own memory is off in workspaces.** There is one place for client facts, and it can be checked.

**Code claims carry a commit.** `check` compares the file with that commit and lists claims to read again,
so knowledge does not go stale silently.

## Extending

- New job for one client: a file in that workspace's `playbooks/`.
- New job for all clients: a folder in `plugin/skills/` with a `SKILL.md`. Keep client names, schemas and
  examples out of it. Raise the version in `plugin.json` and `optimus.py`.
- New rule about what Claude may touch: `Guard` in `optimus.py`, with a test. A rule that must always
  hold belongs there. Skills are instructions, which a model can miss.
- A lesson from a client that would help everywhere: rewrite it by hand without client details. There is
  deliberately no command that copies from a workspace into the plugin.

When a new Claude model arrives, run the end-to-end test and try removing instructions first.

## Tests

`python -m unittest discover -s tests` checks isolation, read-only repositories, connections, domain specs, SQL detection and
knowledge validation. It needs no Claude account.

`python tests/e2e/guard_live.py [path to claude]` checks that a real Claude session is stopped by the hook
and that the question about a change task reaches the user, in three permission modes. It speaks the same
protocol as the VS Code extension; pass the extension's own `claude.exe` to test that one.

`python tests/e2e/interactive.py [path to claude]` plays a Polish-speaking user through `/optimus:init` and
checks that it asks one question at a time, in Polish, finds the server the invented repository already has, connects it
after a yes without showing the login, and can use it in the next conversation.

`python tests/e2e/run.py` runs real Claude sessions on three invented projects: a clinic with SQL
procedures, an energy grid with Python and SQL models, and a hospital with enough tables to choose domains from. Defects
are planted in all. It also gives the
same tickets to Claude without the plugin. It costs tokens. Text checks in it are approximate, so read
the answers it saves before drawing conclusions.
