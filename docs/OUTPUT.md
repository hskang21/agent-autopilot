# CLI output spec

Every command follows the same shape so output is scannable and
script-friendly:

```
agent-autopilot <result>          <- title, lowercase, one line

  <label>   <value>               <- rows: 2-space indent,
  <label>   <value>                  label padded to 10 chars
  <note>                            notes share the row indent

  next      <suggested command>   <- optional, after a blank line
```

Rules:

- Title first, blank line, then rows. No other free-form lines.
- Labels are lowercase, max 10 chars, left-aligned; values start at
  column 13 always.
- Paths under $HOME are shortened to `~/...`.
- Status words are lowercase (`registered`, `trusted`, `stopped`);
  problems are shouted (`NOT registered`, `NOT trusted`).
- One-line results (mode/stop/allow add/check) are a single row,
  no title.
- Errors go to stderr as `error: <message>`, exit code non-zero.
- `aap log` is the exception: raw JSONL, machine-readable.
- No color, no emoji, no progress spinners: output must paste
  cleanly into chat/issues and diff cleanly between runs.
