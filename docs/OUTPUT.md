# Output spec

Two families:

## install / uninstall (the sectioned spec)

`python3 install.py`, the reinstall inside `aap update`, and
`aap uninstall` print a sectioned report:

```
====================================================
AGENT-AUTOPILOT INSTALLED
====================================================

paths
----------------------------------------------------
  command    ~/.local/bin/agent-autopilot
  aliases    autopilot, aap
  program    ~/.local/share/agent-autopilot/
  config     ~/.config/agent-autopilot/
  log        ~/.local/state/agent-autopilot/log.jsonl

status
----------------------------------------------------
  mode       enforce-green
  claude     hook registered
  codex      hook registered, trusted

next
----------------------------------------------------
  run        aap status
```

Rules:

- Title: `=` banner (52 chars), uppercase title, `=` banner.
- Sections: lowercase name, 52-dash divider, then rows.
- Rows: 2-space indent, label padded to 11 chars, value starts
  column 14. Paths shortened to `~/...`.
- Install always shows `paths` then `status`, ends with `next`.
  Optional rows (aliases, backups, note) only when they occur.
- Status words lowercase; problems shouted (`NOT registered`,
  `NOT trusted`).
- No colour, emoji or spinners.

## everything else (standard CLI conventions)

All other commands follow ordinary CLI layout, like git/gh:

- `aap help` — `Usage:` / `Commands:` / `Examples:` / `Paths:`.
- `aap status` — plain `key: value` lines.
- One-line results are plain sentences (`mode: enforce-green`,
  `added: git commit (effective immediately)`, `red: git push`).
- `aap log` prints raw JSONL, pipe-friendly.
- Errors go to stderr as `error: <message>` with a non-zero exit;
  unknown commands point at `aap help`.
