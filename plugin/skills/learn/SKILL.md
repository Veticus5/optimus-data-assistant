---
name: learn
description: Add knowledge to an Optimus workspace from a document, meeting note, colleague's answer, repository or database, and find what it confirms, changes or contradicts. Use when the user shares project material, says what they learned in a meeting, gets new access, or asks what is unknown or outdated.
argument-hint: "[file, folder, note, repository or area]"
---

# Learn from a source

Input: $ARGUMENTS

Start with `<Optimus CLI> status --plugin "${CLAUDE_PLUGIN_ROOT}"` (the CLI command is in the
session context). With no input, look for unregistered files in `sources/inbox/`.

1. **Register the source** so every claim can point to it:
   `<Optimus CLI> source add "<title>" --kind document --file "<path>"`. For a meeting or a
   colleague's answer, first save the note as `sources/inbox/YYYY-MM-DD-<topic>.md`, then register
   it with `--kind meeting` or `--kind person` and `--origin "<role>"`. The command recognises
   a file it has seen and lists the claims to compare when a file has a new version.
2. **Read all of it.** For Word and Excel use `<Optimus CLI> extract "<file>"`. Say so if a scan,
   picture or table could not be read.
3. **Compare before writing.** Read the existing records for the area. For each thing the source
   says that matters, decide: new, confirms, refines the scope, or contradicts. `<Optimus CLI> ids`
   gives the next free ids.
   - Confirms: add the source to the existing claim.
   - Narrows, such as an exception for one clinic: write a new claim with that scope and
     leave the general one in place.
   - Contradicts: keep both, mark both `disputed`, link them with `conflicts` and add a
     question. If the source clearly announces a change ("from March we count by posting date"),
     mark the old claim `superseded`, keep it and link the new one.
   - Answers an open question: close it and point to the claim.
4. **Look for what is missing.** Add a question when its answer would change a number or a
   decision. Note which role could answer.
5. Run `<Optimus CLI> check` and fix the errors. For each RECHECK line, look again at the source or
   code and update the claim.

**Repository.** Do not summarise every file. Follow one area from its load to its report. Record
what one row means, keys, filters, scheduled order and surprising logic as `implemented`, citing
file and commit (`git rev-parse HEAD`). Then compare with the `expected` claims: each difference is
a finding worth more than the description. Dynamic SQL and calls you could not follow are gaps.

**Database.** Check that objects exist and match the code, since deployed procedures can differ
from the repository. Measure what the claims depend on: is the key unique, how many rows, how
fresh, which status values really occur. Record these as `observed` with environment and date.

Finish with what is new, what changed or conflicts and why it matters, and the questions worth
asking next. Skip what merely confirmed.
