# Optimus Data Assistant

A Claude Code plugin that helps a data engineer join an unfamiliar project, work on its tickets with
evidence, and change its SQL safely. It works from the first document you receive and gets better as
access arrives.

The plugin holds the method. Everything about a client stays in a private folder on the machine where
you work for that client, and never in this repository or the client's.

## Install

You need Claude Code 2.1.295 or newer, Git, and Python 3.9 or newer. There are no other dependencies.

```
claude plugin install optimus --marketplace Veticus5/optimus-data-assistant
```

This repository is private, so the machine must be able to read it with Git. On a client machine use a
fine-grained GitHub token limited to this repository with read-only Contents access, not your full login.

If GitHub is blocked, copy the `plugin` folder to the machine and start Claude with
`claude --plugin-dir <path to plugin>`.

Update with `claude plugin update optimus@optimus`. Workspaces pick up the new version by themselves the
next time you use a skill.

## The first hour on a new project

1. Run `claude` anywhere and type `/optimus:init acme`. It creates `~/OptimusWorkspaces/acme`; you can
   name another folder.
2. Open a terminal in that folder, run `claude`, accept the trust prompt and run `/optimus:init` again.
   It asks which documents, repository, database and tickets you can already reach, and connects them.
   Nothing is required.
3. It learns one business area, the one your first ticket is about.
4. Start: `/optimus:ticket ABC-123`, or paste the ticket.

From then on, always start Claude in the client's folder.

| Command | What it does |
| --- | --- |
| `/optimus:init` | Sets up a client folder, attaches a repository or database |
| `/optimus:learn` | Adds a document, meeting note, repository or database; reports contradictions and gaps |
| `/optimus:briefing` | Explains the whole project to a newcomer |
| `/optimus:ticket` | Investigates a ticket or question; add `--onboarding` to be taught along the way |
| `/optimus:change` | Changes procedures, tables and SQL with a before and after comparison |

You can also just talk: ask about the project, or paste meeting notes.

## The client folder

| Path | Content |
| --- | --- |
| `knowledge/` | Facts with their source, date and kind; open questions; learnings |
| `sources/` | List of sources, and an `inbox/` for documents |
| `playbooks/` | How this client does recurring jobs. Add a Markdown file to teach Optimus a new one |
| `tasks/` | Findings, plans and checks per ticket |
| `outputs/` | Briefings and other documents |
| `CLAUDE.md` | Your own preferences for this client |

Every fact is `expected` (a document or person says so), `implemented` (the code does so), `observed`
(the data showed it) or `assumed`. Deleting the folder removes what Optimus stored about the client.
Claude Code's own session history is separate, under `~/.claude/projects`.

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
