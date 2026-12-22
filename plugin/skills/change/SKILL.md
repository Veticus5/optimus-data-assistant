---
name: change
description: Change client code safely - stored procedures, SQL scripts, tables, views or models kept in a repository - with impact analysis and a before and after comparison of the data. Use when the user wants to implement a ticket, fix a bug, create a table or procedure, or check a change before release.
argument-hint: "[ticket key or description] [--onboarding]"
---

# Change client code

Request: $ARGUMENTS

`--onboarding` turns on the teaching style from the session rules for this run only.

If the session context has no "Optimus CLI" line, Claude was not started in a client's workspace and the
protections are off. Say so, explain how to open it (`<client>.code-workspace` in VS Code) and stop.

Start with `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"` (the CLI command is in the
session context). Read `knowledge/profile.md`, the specs of the domains it touches, `tasks/<key>/finding.md` if it exists, the matching
playbook and the repository's own contribution rules. For a bug without a proven cause, do
`/optimus:ticket` first; a fix for a guess usually moves the problem.

1. **Agree on the result.** State what will be different in the data and what must stay the same,
   as things a query can check. Ask only about choices that change the numbers.
2. **Find the reach.** Search the repository for everything that reads or writes the objects:
   procedures, views, jobs, reports, dynamic SQL. For a changed column, check each `SELECT *`,
   `INSERT` without a column list and positional load.
3. **Plan it** in `tasks/<key>/plan.md`: the files, the order of deployment, existing rows (does
   history need a backfill?), what happens if the script runs twice, and how to go back.
4. **Open the task**: `<Optimus CLI> task open <key> --repo <name>`. The user is asked to confirm;
   that is their yes to edit files. Work on a branch as the repository's rules say. Do not touch
   uncommitted work that is already there.
5. **Write the change** in the style of the neighbouring code. Keep it to what was agreed. Set-based
   SQL, explicit column lists, safe to run again, and transactions and error handling the way the
   project does it.
6. **Prove it.** Save the checks as `tasks/<key>/checks.sql` and run them before and after, in a
   non-production environment on the same data:
   - the result agreed in step 1
   - what must not change: row counts, sums of the main measures and key uniqueness of the changed
     object and of what reads it
   - rows that differ, in both directions, each group explained
   - the script run twice

   Statements that change a database are confirmed by the user one by one. Never aim them at
   production; prepare the script for whoever releases it. If you cannot run something, give the
   checks to the user and call the change not verified.
7. **Review your own diff** as a stranger would: joins that multiply rows, NULLs in filters and
   `NOT IN`, lost rows from an inner join, time zones and period boundaries, implicit conversions,
   permissions. Compare with the agreement from step 1.
8. **Hand over.** Show what changed, the before and after numbers, what was not verified, the
   deployment order and the way back. Commit, push or open a pull request only when the user asks,
   with nothing from this workspace and no mention of it in the repository.

Finish with `<Optimus CLI> task close` when the user is done with edits. Then update the knowledge:
`implemented` claims about the changed files now describe old code, and a domain spec may need its new rule.
