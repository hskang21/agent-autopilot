# CLI output spec

Every command follows the same shape so output is scannable and
script-friendly:

```
====================================================
AGENT-AUTOPILOT <RESULT>          <- title: uppercase, = banner
====================================================

paths                             <- section name, lowercase
----------------------------------------------------
  <label>    <value>              <- rows: 2-space indent,
  <label>    <value>                 label padded to 11 chars

status
----------------------------------------------------
  <label>    <value>
```

Rules:

- Title first, then sections separated by a 52-dash divider.
- Install/status always show the paths section.
- Labels are lowercase, max 11 chars, left-aligned; values start at
  column 14 always.
- Paths under $HOME are shortened to `~/...`.
- Status words are lowercase (`registered`, `trusted`, `stopped`);
  problems are shouted (`NOT registered`, `NOT trusted`).
- One-line results (mode/stop/allow add/check) are a single row,
  no title.
- Errors go to stderr as `error: <message>`, exit code non-zero.
- `aap log` is the exception: raw JSONL, machine-readable.
- No color, no emoji, no progress spinners: output must paste
  cleanly into chat/issues and diff cleanly between runs.
