---
name: domains
description: Build the domain knowledge base of an Optimus workspace - choose the main business domains of the project (such as patient, visit or payment) from its models, documents and data, and write one OpenSpec specification for each. Use right after /optimus:init, before work on tickets, and again when a new repository, area or document arrives.
argument-hint: "[domain or area, empty for all]"
---

# Build the domain knowledge base

Focus: $ARGUMENTS

If the session context has no "Optimus CLI" line, Claude was not started in a client's workspace and the
protections are off. Say so, explain how to open it (`<client>.code-workspace` in VS Code) and stop.

The result lets anyone who gets a ticket look up what the things in it are: what a visit is here, when it counts,
what it is confused with. You choose the domains and write the specs. Do not ask the user what to
learn, which domains to take or whether to go on, and do not teach along the way.

Start with `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"` (again if it says "Runtime refreshed").
Read `knowledge/profile.md` and `knowledge/domains.md`. If a connection has not been tried yet, run one
harmless query and read one ticket, and record the result in the profile. With no repository, document or
database, there is nothing to build from: say so, point to `/optimus:init` and stop.

## 1. Choose the domains

Survey everything before going deep: the list of models, procedures, tables and reports, the documents,
the README, scheduled jobs, the schema of the database. Look at names, keys and joins.

A domain is a thing or an event that the business talks about and counts, with its own identity or life
cycle, and usually with several objects around it: patient, visit, procedure, payment. These are not
domains: a layer (silver), a source system, a single report, a technical table (load log, calendar). Two names
for one thing are one domain. When two things are often mixed up, such as visit and charge, they are two.
Take the main ones, usually 4 to 12; a small project may have 2.

If the repository already holds specs or a glossary written by the team, start from those domains. Do not
rewrite a good one. List it in the map with its reference, compare it with the code, and write your own
spec only for what is missing.

Write the map to `knowledge/domains.md` and show it to the user in a few lines, then continue at once:

| Domain | What one is | Main objects | Related to | Spec |
| --- | --- | --- | --- | --- |
| visit | one visit of a patient to a clinic | silver.encounter | patient, charge | openspec/specs/visit/spec.md |

In the Spec column write the file, `repo:NAME/path/spec.md@commit` for one of the team's, or `to do`.

## 2. Write a spec for each

Start with the domain that most others refer to. For each one read its documents and follow its code from
source to report. With a database, measure what the meaning rests on: is the key unique, which status
values occur, from when the data exists. Subagents may read several domains at once and report to you;
only you write files. Finish one domain before the next, set it in the map, and tell the user in one line, so that
an interrupted run continues with what is still `to do`.

Record the evidence as claims, in the format of the session rules, and then write
`openspec/specs/<domain>/spec.md` in the OpenSpec format:

```
# Visit

## Purpose

What one of these is, its other names, which questions this spec answers, and what it is often confused with.

## Requirements

### Requirement: One row is one visit

The visit data SHALL hold every visit once, also when it was billed in several charges.

Evidence: C-004, C-011

#### Scenario: A visit with three charges

- **WHEN** a visit has three charges
- **THEN** it is counted once

## Where it lives

| Object | One row is | Key | Use it for |
| --- | --- | --- | --- |

## Known gaps

- C-007 and C-012 disagree: the document counts by service date, the code by posting date (Q-003).
```

- Requirements say what the data means, in the words of the business: identity, what counts and what is
  excluded, statuses and life cycle, dates and time zones, amounts and units, links to other domains, exceptions.
  Table names and SQL belong under "Where it lives".
- Write what would change an answer to a ticket. Skip what every reader knows and what the code shows in a
  minute. Five good requirements beat twenty thin ones.
- A requirement states what should be true. If the code does something else, keep the requirement and put the
  difference under "Known gaps". If only the code says it, the claim is `implemented`; say in Known gaps that
  nobody confirmed it as the intended rule.
- Do not fill a spec with what is typical in the industry. What you could not find out is a question in
  `knowledge/questions.md`.
- Headings and the words SHALL, WHEN, THEN stay in English. Write the rest in the language of the
  client's documents and code, which is what tickets use.

After each domain run `<Optimus CLI> check` and fix the errors. It also runs OpenSpec's own validation
when the `openspec` program is installed.

## 3. Finish

Compare the specs with each other: the same word with two meanings, a link that only one side mentions.

Reply in under fifteen lines: the domains with half a sentence each, the two or three findings most likely to
matter in tickets, how many questions are open, and the next step: `/optimus:ticket`. Offer to go through the
questions; do not ask them now.
