---
name: ticket
description: Investigate a data ticket, bug, discrepancy, failed load or question to an evidence-backed finding, using project knowledge, code and data. Use for a ticket key such as ABC-123, a pasted ticket, "why does this number differ", root cause analysis or data validation. Add --onboarding to be taught along the way.
argument-hint: "[ticket key, pasted text or question] [--onboarding]"
---

# Investigate a ticket

Request: $ARGUMENTS

`--onboarding` turns on the teaching style from the session rules for this run only. Without it, assume the
user knows the project: give results, not lessons.

If the session context has no "Optimus CLI" line, Claude was not started in a client's workspace and the
protections are off. Say so, explain how to open it (`<client>.code-workspace` in VS Code) and stop.

Start with `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"` (the CLI command is in the
session context). Read the ticket with the connected tool, including its comments, or use the
pasted text. If neither is possible, ask for the text. A ticket reports a symptom; its explanation
of the cause is one more hypothesis.

1. **Pin down the question.** What was seen, what was expected, where, for which period, compared
   with what. If two readings would lead to different answers, ask, or follow both.
2. **Business meaning first.** Look up the domains of the ticket in `knowledge/domains.md` and read their specs, the
   matching records in `knowledge/` and any playbook. If a domain the ticket depends on has no spec, build that
   one first as `/optimus:domains` describes, say so in one line, and continue. What
   does one row mean in each table involved? Which rule says what should happen? Many
   "wrong numbers" are two correct counts of different things.
3. **Read the code** that produces the number, up to its sources and down to what else uses it.
   Note grain, joins, filters, time zones and load order at each step. Check whether the deployed
   object matches the repository when you can.
4. **Test explanations.** Write down at least two that could be true and, for each, the check whose
   result would differ. Then run the checks, cheapest first: aggregates, a named environment, a
   limited period. A failed query, zero rows and a source you cannot reach are three different
   results.
5. **Try to break your own answer.** Does it explain the whole difference, to the row? If 40 of 55
   rows are explained, say that 15 are not. Would the numbers look the same if you were wrong?
6. **Find the reach.** What else reads the same wrong data, and since when?

If access is missing, go as far as the evidence allows, and hand over the exact queries for
someone who can run them, with how to read each possible result. Do not present a result that was
not measured.

Save `tasks/<key>/finding.md` in this shape and run `<Optimus CLI> check --finding <file>`:

```
# KEY Title

- coverage: complete | partial | blocked
- environment: ...
- not checked: ...

## Findings

| id | statement | state | evidence |
| --- | --- | --- | --- |
| F-1 | ... | confirmed | E-1, E-3 |

`state` is confirmed, contradicted or unresolved.

## Evidence

### E-1 What was checked
- where: file and commit, or environment and time
- how: the query or the lines read
- result: the numbers

## Cause, impact and recommendation
```

Reply with the answer first: the cause or how far we got, the numbers that show it, the impact,
what remains unverified, and the recommended fix. If the fix is a code change, offer
`/optimus:change`. If a reply to the ticket would help, draft it; posting needs the user's yes.

Then update the knowledge through the rules in the session context: new facts, a rule that turned
out differently, the spec of the domain when its meaning changed, an answered question. Put a trap that would cost the next person time in
`knowledge/learnings.md`. If the same kind of job is likely to come back, offer to write a playbook.
