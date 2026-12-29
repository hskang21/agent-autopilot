# Autopilot (script edition, shadow mode v1)

Auto-approve safe agent actions, escalate dangerous ones — without
installing any software. Runs on the Python 3 already on the Mac.

## Install (shadow mode)

```sh
cd autopilot-pack
python3 test_policy.py     # sanity check the rules
python3 install.py         # copies to ~/autopilot/, registers Claude + Codex hooks
```

Shadow mode changes nothing: every Claude Code tool call and every Codex
approval request is classified green/yellow/red/black and logged to
`~/autopilot/log.jsonl`, but the normal permission flow still decides.
Run it for a few days, then review the log against what you actually
approved.

Codex only runs hooks the user has trusted. Running `install.py` counts as
that consent: the installer computes the hook's hash the way Codex does and
records it in `~/.codex/config.toml` under `[hooks.state]` (the same
approach Orca uses), printing exactly what it trusted. No separate
`/hooks` step is needed. If a future Codex changes the hash scheme and the
hook shows as untrusted, trust it once via `/hooks` as a fallback. Revoke
anytime in `/hooks`, or run `python3 install.py --uninstall`.

See [COMMANDS.md](COMMANDS.md) for the full allow / ask / blocked
command list and how to add your own commands via
`~/autopilot/allow.txt` / `deny.txt`.

## Files

- `policy.py` — the green/yellow/red/black classifier (shared core)
- `claude_hook.py` — Claude Code PreToolUse hook entry point
- `codex_hook.py` — Codex PermissionRequest hook entry point (same policy)
- `install.py` — installer / `--uninstall`
- `ui_dump.py` — read-only: dump what Accessibility sees in Claude/ChatGPT
  (run while an approval card is visible; clicks nothing)
- `codex-autopilot.rules` — Codex execpolicy rules, NOT auto-installed;
  review, copy to `~/.codex/rules/autopilot.rules`, restart Codex
- `test_policy.py` — classifier tests

## Modes (`~/autopilot/mode.txt`)

- `shadow` — log only (default)
- `enforce-green` — auto-allow green, deny black; yellow follows the
  normal flow. Red: Claude Code is forced to prompt; Codex has no "ask"
  decision, so red is denied with a reason for the human to act on.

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
