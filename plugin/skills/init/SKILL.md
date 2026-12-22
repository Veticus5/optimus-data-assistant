---
name: init
description: Set up an Optimus workspace for a client step by step and build the basics needed to start on tickets, in about an hour. Use when joining a new data project, or to attach a repository or database that has just become available.
argument-hint: "[client name] [workspace folder]"
---

# Set up a project

The goal is a workspace good enough to start on a real ticket, in about an hour of the user's
time. Depth comes later, from tickets. Request: $ARGUMENTS

## If this folder is not a workspace yet

The session context shows an "Optimus CLI" line when it is. If it does not:

1. Get the client name. If it is missing, ask for it and say that it becomes the folder name. The default
   folder is `~/OptimusWorkspaces/<client>`; use another if the user names one.
2. Run the script below with the first interpreter that works out of `python`, `python3`, `py -3`.
   It needs Python 3.9 or newer.

   `python "${CLAUDE_PLUGIN_ROOT}/scripts/optimus.py" init "<client>" [--path "<folder>"]`
3. Write to the user in the system language it prints, unless they wrote in another. Say in a few lines
   that the folder is ready and how to continue there, for the program they use now. VS Code: File > Open
   Workspace from File, choose `<client>.code-workspace` in that folder, trust it, open the Claude panel,
   type `/optimus:init`. Desktop app: a new local session with that folder. Terminal: `cd` there and run
   `claude`. Stop here: the protections work only in a session started inside the workspace.

## Inside the workspace: a short guided setup

Run `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"` and read `knowledge/profile.md`. Look at
which tools are connected (ticket system, database). Skip every step that is already settled, and when the
user named one thing, do only that.

Open with two or three short lines: we will go through five short steps, every step can be skipped, and
nothing has to be ready today. Then take the steps in order. Each is one question with the picker, asked
as the session rules describe, with the step number in the question ("1/5"). Do the work of a step before
asking the next question. Do not announce the later questions.

| Step | Find out | Why the user should care (say it briefly) | What exactly to provide |
| --- | --- | --- | --- |
| 1/5 Repository | Is the client's code on this computer? Options: on disk, exists but not cloned, not yet | I read how the numbers are really calculated | The full path of the folder that contains `.git`, such as `C:\Projects\warehouse`. Not cloned: the user clones it as usual and gives the path afterwards |
| 2/5 Documents | Is there anything written about the project? Options: I'll put files in the inbox, they are in another folder, not yet | They say how it should work, and I compare that with the code | Word, Excel, PDF, Markdown or text: data descriptions, KPI definitions, table mappings, meeting notes. Give the full path of this workspace's `sources/inbox`, and wait until the user says the files are there |
| 3/5 Database | Which platform? Offer the likely ones, judging by the repository, and "no access yet". When there is access, ask next how the user runs queries today | I check the numbers instead of guessing | The name of the connected tool, or the command that already works in a terminal, and the name of a non-production environment. Never a password or token |
| 4/5 Tickets | How will tickets reach me? If a ticket tool is connected, propose it; otherwise: paste the text, connect Jira later | It decides whether I read tickets myself | One ticket key to try, or nothing when pasting |
| 5/5 First topic | What will the first work be about? Offer two to four areas found in the code or documents, or: I have a ticket, I don't know yet | I learn that area first, not everything | A ticket, a report name or a table name |

What to do with the answers:

- Repository: `<Optimus CLI> repo add <name> "<path>"`; the user confirms the access. Read the
  repository's own CLAUDE.md, README and contribution guide and record its conventions. The repository
  joins the VS Code window opened from the `.code-workspace` file.
- Database: run one harmless query, such as the current date. Recommend a read-only account: the hook
  catches ordinary write statements, but only the database can truly refuse them.
- Tickets: read the one ticket to prove it works.
- Record the results in `knowledge/profile.md`, including the Access table. "Not yet" is a result too.

Then follow `/optimus:learn` for the first topic only: its main terms, the tables and procedures that
carry it and what one row means in each, the route from source to report, and the questions that would
change an answer. List the other areas by name as not examined yet. With no code and no documents, skip
this; do not invent typical content.

Finish in under ten lines: what is connected, what I can already do with it, and one next step that fits
what the user has. Mention that `/optimus:init` picks up where it left off when new access arrives. Keep
gaps and questions for colleagues in the files and offer to show them.
