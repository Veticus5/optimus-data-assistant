---
name: init
description: Set up an Optimus workspace for a client and build the basics needed to start on tickets, in about an hour. Use when joining a new data project, or to attach a repository or database that has just become available.
argument-hint: "[client name] [workspace folder]"
---

# Set up a project

The goal is a workspace good enough to start on a real ticket, in about an hour of the user's
time. Depth comes later, from tickets. Request: $ARGUMENTS

## If this folder is not a workspace yet

The session context shows an "Optimus CLI" line when it is. If it does not:

1. Get the client name. The default folder is `~/OptimusWorkspaces/<client>`; use another if the
   user names one.
2. Run the script below with the first interpreter that works out of `python`, `python3`, `py -3`.
   It needs Python 3.9 or newer.

   `python "${CLAUDE_PLUGIN_ROOT}/scripts/optimus.py" init "<client>" [--path "<folder>"]`
3. Tell the user to open that folder and continue there with `/optimus:init`. In VS Code: File > Open
   Workspace from File, choose `<client>.code-workspace` in that folder, trust it, open the Claude panel. In the desktop app: a local
   session with that folder. In a terminal: `cd` there and run `claude`. Stop here: the protections work only in a session started inside
   the workspace.

## Inside the workspace

Run `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"`. Then ask what the user already has:
documents, a repository, a database connection, access to tickets. "Nothing yet" is a normal
answer for each. Work with what exists and skip the rest.

1. **Repository.** `<Optimus CLI> repo add <name> "<path>"`. The user confirms this. From the
   next conversation on it is readable without prompts. It also joins the VS Code window opened from the
   `.code-workspace` file, so the user sees the notes and the code side by side.
2. **Database.** Find out how queries run: an MCP server, or a command-line client that is already
   signed in. Never ask for a password. Prefer a read-only account, and say why: the hook catches
   ordinary write statements, but only the database can truly refuse them. Test with a harmless
   query such as the current date.
3. **Tickets.** If a Jira or other ticket tool is connected, read one ticket to prove it works.
   Otherwise tickets are pasted, which works just as well.
4. **Documents.** They go into `sources/inbox/`, or stay where they are.

Fill in `knowledge/profile.md` as you learn these, including the Access table. Read the
repository's own CLAUDE.md, README and contribution guide, if any, and record its conventions.

Then follow `/optimus:learn` for one business area only, preferably the one the first ticket is
about: its main terms, the tables and procedures that carry it and what one row means in each, the
route from source to report, and the questions that would change an answer. List the other areas
by name as not examined yet.

Finish by telling the user what can be done now, what cannot and why, the three most useful
questions for colleagues, and suggest `/optimus:ticket` with a real ticket.
