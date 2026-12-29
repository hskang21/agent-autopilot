# Autopilot (script edition, shadow mode v1)

Auto-approve safe agent actions, escalate dangerous ones — without
installing any software. Runs on the Python 3 already on the Mac.

## Install (shadow mode)

```sh
cd autopilot-pack
python3 test_policy.py     # sanity check the rules
python3 install.py         # copies to ~/autopilot/, registers Claude hook
```

Shadow mode changes nothing: every Claude Code tool call is classified
green/yellow/red/black and logged to `~/autopilot/log.jsonl`, but Claude
Code's normal permission flow still decides. Run it for a few days, then
review the log against what you actually approved.

## Files

- `policy.py` — the green/yellow/red/black classifier (shared core)
- `claude_hook.py` — Claude Code PreToolUse hook entry point
- `install.py` — installer / `--uninstall`
- `ui_dump.py` — read-only: dump what Accessibility sees in Claude/ChatGPT
  (run while an approval card is visible; clicks nothing)
- `codex-autopilot.rules` — Codex execpolicy rules, NOT auto-installed;
  review, copy to `~/.codex/rules/autopilot.rules`, restart Codex
- `test_policy.py` — classifier tests

## Modes (`~/autopilot/mode.txt`)

- `shadow` — log only (default)
- `enforce-green` — auto-allow green, force prompt on red, deny black,
  yellow follows Claude Code's normal flow

## Emergency stop

```sh
touch ~/autopilot/STOP   # hook becomes a no-op
rm ~/autopilot/STOP      # resume
```

## Uninstall

```sh
python3 install.py --uninstall
rm -rf ~/autopilot       # optional; keeps the log if you skip this
```

Settings backup from install time: `~/.claude/settings.json.autopilot-backup-*`
