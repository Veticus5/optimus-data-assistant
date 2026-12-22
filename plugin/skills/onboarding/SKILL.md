---
name: onboarding
description: Teach the user a client's data project, one domain, or a ticket step by step, from what the Optimus workspace knows. Use only when the user asks to learn, to be onboarded, or for a briefing or overview; never start it on your own.
argument-hint: "[domain, ticket or question; empty for the whole project]"
---

# Onboarding

Focus: $ARGUMENTS

If the session context has no "Optimus CLI" line, Claude was not started in a client's workspace and the
protections are off. Say so, explain how to open it (`<client>.code-workspace` in VS Code) and stop.

- **A ticket**: do `/optimus:ticket --onboarding` with it.
- **A domain or question**: teach that, from its spec, the claims behind it and the code they cite.
- **Nothing**: give the project briefing below, then offer to go deeper, with the main domains as options.

Teach as the session rules describe. Build on what the user already showed they know, take one idea at a
time, and use an example from this project, labelled when it is made up. Be exact about what is not known.

## Project briefing

Work from `openspec/specs/`, `knowledge/`, `sources/` and what they cite. Do not run new queries. If the
workspace is empty, say so and explain how to add the first document or repository.

Write something a newcomer can read in about five minutes, as connected prose with a table or a
simple flow where it helps, in this order:

1. Who uses the data, for which decisions, and what the business counts.
2. The domains, how they relate and what one row of each main table means.
3. The route from source to report, layer by layer. Mark each unknown link as unknown; "we have
   no document about it" is different from "it does not exist".
4. One example followed through the available layers, labelled as made up, and one counting mistake
   that is easy to make here.
5. What is confirmed, what is disputed and what we do not know, and why it matters.
6. Questions for colleagues, most important first, with the role to ask and what the answer
   changes. Then where to look first.

Cite claim or source ids and dates so that every statement can be traced. Save it as
`outputs/briefing-YYYY-MM-DD.md` and give the user the essence in the reply.
