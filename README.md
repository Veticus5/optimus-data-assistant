# Optimus Data Assistant

A Claude Code plugin that helps a data engineer join an unfamiliar project, work on its tickets with
evidence, and change its SQL safely. It works from the first document you receive and gets better as
access arrives.

The plugin holds the method. Everything about a client stays in a private folder on the machine where
you work for that client, and never in this repository or the client's.

## Install

You need Claude Code 2.1.295 or newer, Git, and Python 3.9 or newer (Python must be on the PATH; no
packages are needed). Install once per machine.

**VS Code.** Type `/plugins` in the Claude panel, add the marketplace
`Veticus5/optimus-data-assistant`, then install `optimus` for your user. The `claude` command is not
needed.

**Desktop app, Code tab.** Uses what you installed in VS Code or the terminal on the same machine, and the
other way round.

**Terminal.** `claude plugin install optimus --marketplace Veticus5/optimus-data-assistant`

This repository is private, so the machine must be able to read it with Git. On a client machine use a
fine-grained GitHub token limited to this repository with read-only Contents access, not your full login.
If the short name fails, because Git on that machine signs in with another account, use the full address
that works for `git clone`, for example `git@<ssh alias>:Veticus5/optimus-data-assistant.git`.
If GitHub is blocked, copy this whole folder to the machine and add the folder's path as the marketplace.

If you keep a separate Claude configuration per client (`CLAUDE_CONFIG_DIR`), install the plugin in each of
them. That separation is worth having: login and session history are then not shared either.

To update, update the plugin in the same place. Client folders pick up the new version the next time
you use a command.

## The first hour on a new project

1. In any Claude conversation type `/optimus:init acme`. It creates `~/OptimusWorkspaces/acme`; you can
   name another folder.
2. In VS Code choose File > Open Workspace from File and pick `acme.code-workspace` in that folder. Trust
   it, open the Claude panel and run `/optimus:init` again. It takes you through four
   short questions, one at a time: repository, documents, database, tickets. Each says what to
   give and why, and "not yet" is always an answer. Before it asks about the database and tickets, it looks in
   the repository for the way your team already connects and proposes to use that.
3. In a new conversation run `/optimus:domains`. Without further questions it goes through the models and
   documents, chooses the main domains (such as patient, visit, payment) and writes a spec for each. On a large
   project this can take long; if it stops, run it again and it continues.
4. Start: `/optimus:ticket ABC-123`, or paste the ticket.

## Daily work with the client's repository

Keep the repository where you cloned it. Do not put the Optimus folder inside it, not even ignored by
Git. Attach it once: `/optimus:init` asks for its path. Then open `acme.code-workspace` every day.
One VS Code window shows both folders:

- **Optimus acme**: notes, findings and plans. Claude starts here because it is the first folder. Leave
  it first; the order decides whether the protections load.
- **Repository**: the client's code. You edit, compare, commit and push as always, in the Source Control
  panel. The protections limit Claude, not you.

When Claude should change code, use `/optimus:change`. After your yes it edits the repository files
directly and you see the diff in Source Control. If Claude is started in the repository alone, Optimus
is not active there.

## Databases and tickets

Optimus reuses what the repository already has. It looks for MCP servers (Claude, Cursor, VS Code, Codex,
Gemini), files with login settings, dbt profiles and scripts that connect.

| Found in the repository | What you get after your yes |
| --- | --- |
| An MCP server | The same server, run from the repository with its own login. Pulls update it; if its definition changes, Optimus asks you to approve it again |
| A Snowflake or Jira login without a server | A small read-only connection made from that login. Snowflake needs a Python with `snowflake-connector-python` |
| Another platform or a script | Optimus uses that command and writes down how, in `playbooks/` |

New tools appear in the next conversation. Logins stay in their files: Optimus stores the name of the file and
of the variables, never the values. A server from a repository is that team's code and runs with your access, so
add it only for repositories you trust. Several servers can write as well; Optimus asks before each write.

## Where you can use it

| Where | What works |
| --- | --- |
| VS Code panel | Everything |
| Desktop app, Code tab, local session on the client's folder | Everything, with the same knowledge. Good for architecture talks too: choose Plan mode and Claude reads and discusses without changing anything |
| Terminal | Everything |
| Desktop app or browser, regular chat | The skills can be installed there, but the protections are not known to run, so do not connect a client's folder. For a general discussion, attach a briefing from `outputs/` if the client allows it |
| Cloud Code sessions | Not supported: they have neither the client's folder nor the plugin |

To bring conclusions from a chat back, paste them or save them to `sources/inbox/` and use
`/optimus:learn`.

## Commands

There are three modes. Setup is for the start and for whatever arrives later. Then you mostly work on tasks.
Onboarding happens only when you ask for it.

| Command | What it does |
| --- | --- |
| **Setup** | |
| `/optimus:init` | Sets up a client folder, connects repository, documents, database and tickets |
| `/optimus:domains` | Chooses the main business domains and writes a spec for each |
| `/optimus:learn` | Adds a document, meeting note, repository or database; reports contradictions and gaps |
| **Tasks** | |
| `/optimus:ticket` | Investigates a ticket or question |
| `/optimus:change` | Changes procedures, tables and SQL with a before and after comparison |
| **Onboarding** | |
| `/optimus:onboarding` | Explains the project, a domain or a ticket step by step |
| `--onboarding` | Added to `ticket` or `change`: does the task and explains it along the way |

You can also just talk: ask about the project, or paste meeting notes.

Optimus writes in the language of your system. To change it, just say so ("answer in English").

## The client folder

| Path | Content |
| --- | --- |
| `openspec/specs/` | One spec per business domain: what the thing is, what counts, exceptions, where it lives |
| `knowledge/` | The map of domains; facts with their source, date and kind; open questions; learnings |
| `sources/` | List of sources, and an `inbox/` for documents |
| `playbooks/` | How this client does recurring jobs. Add a Markdown file to teach Optimus a new one |
| `tasks/` | Findings, plans and checks per ticket |
| `outputs/` | Briefings and other documents |
| `CLAUDE.md` | Your own preferences for this client |

Every fact is `expected` (a document or person says so), `implemented` (the code does so), `observed`
(the data showed it) or `assumed`. Deleting the folder removes what Optimus stored about the client.
Claude Code's own session history is separate, under `~/.claude/projects`.

The specs use the [OpenSpec](https://github.com/Fission-AI/OpenSpec) format. The `openspec` program is optional: if it is
installed, Optimus also validates with it, with its telemetry off. Without it, or without Node.js on the client's
machine, a built-in check applies the same main rules. If the client's repository already has such specs, Optimus uses them
and adds only what is missing.

## What protects the client

A hook checks every tool call in a client folder:

- another client's folder: refused
- writing to a client repository: refused until you agree to a change task, once per task
- SQL that changes data or objects, and posting to Jira or similar: asks you each time
- if the hook itself fails, the call is refused

It also tells you when a repository changed while no change task was open.

The hook reads commands as text. A script or program can do things it does not see, so it is not a
security boundary. For real guarantees use what each client's environment offers: a database account
that cannot write to production, a separate machine per client, and the Claude account the client has
approved. What you show to Claude is sent to the Claude service, wherever the files are stored.

See [docs/design.md](docs/design.md) for the reasons behind the design and how to extend and test it.
