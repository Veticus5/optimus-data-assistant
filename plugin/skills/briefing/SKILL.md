---
name: briefing
description: Explain a whole data project to a newcomer from what the Optimus workspace knows - the business, the concepts, how data flows, what is unknown and what to ask. Use for project onboarding, an overview, or preparing questions for a meeting.
argument-hint: "[area or audience]"
---

# Project briefing

Focus: $ARGUMENTS

If the session context has no "Optimus CLI" line, Claude was not started in a client's workspace and the
protections are off. Say so, explain how to open it (`<client>.code-workspace` in VS Code) and stop.

Work only from `knowledge/`, `sources/` and what they cite. Do not run new queries. If the
workspace is empty, say so and explain how to add the first document.

Write something a newcomer can read in about five minutes, as connected prose with a table or a
simple flow where it helps, in this order:

1. Who uses the data, for which decisions, and what the business counts.
2. The key concepts, how they relate and what one row of each main table means.
3. The route from source to report, layer by layer. Mark each unknown link as unknown; "we have
   no document about it" is different from "it does not exist".
4. One example followed through the available layers, labelled as made up, and one counting mistake
   that is easy to make here.
5. What is confirmed, what is disputed and what we do not know, and why it matters.
6. Questions for colleagues, most important first, with the role to ask and what the answer
   changes. Then where to look first.

Cite claim or source ids and dates so that every statement can be traced. Save it as
`outputs/briefing-YYYY-MM-DD.md` and give the user the essence in the reply.
