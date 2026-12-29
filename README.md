# agent-autopilot

Auto-approve safe agent actions, escalate dangerous ones — without
installing any software. Runs on the Python 3 already on the Mac.

## Install

```sh
cd agent-autopilot
python3 tests/test_policy.py     # sanity check the rules
python3 install.py         # installs ~/.local/bin/agent-autopilot + hooks
```

Shadow mode changes nothing: every Claude Code tool call and every Codex
approval request is classified green/yellow/red/black and logged to
`~/.local/state/agent-autopilot/log.jsonl`, but the normal permission flow still decides.
Run it for a few days, then review the log against what you actually
approved.

Codex only runs hooks the user has trusted. Running `install.py` counts as
that consent: the installer computes the hook's hash the way Codex does and
records it in `~/.codex/config.toml` under `[hooks.state]` (the same
approach Orca uses), printing exactly what it trusted. No separate
`/hooks` step is needed. If a future Codex changes the hash scheme and the
hook shows as untrusted, trust it once via `/hooks` as a fallback. Revoke
anytime in `/hooks`, or run `agent-autopilot update                 # git pull + reinstall
agent-autopilot uninstall`.

See [docs/COMMANDS.md](docs/COMMANDS.md) for the full allow / ask / blocked
command list and how to add your own commands via
`~/.config/agent-autopilot/allow.txt` / `deny.txt`.

## CLI

`install.py` installs the `agent-autopilot` command to
`~/.local/bin/agent-autopilot` (XDG layout, all under $HOME):

- program: `~/.local/share/agent-autopilot/`
- config: `~/.config/agent-autopilot/` (mode.txt, allow.txt, deny.txt)
- log: `~/.local/state/agent-autopilot/log.jsonl`

Legacy `~/autopilot/` is migrated automatically on install.

```
agent-autopilot status
agent-autopilot mode enforce-green   # or shadow
agent-autopilot allow add git commit # yellow -> green
agent-autopilot deny add gh pr merge
agent-autopilot check git push       # dry-run classification
agent-autopilot log -n 20
agent-autopilot stop                 # emergency stop; resume to undo
agent-autopilot update                 # git pull + reinstall
agent-autopilot uninstall
```

## Layout

```
install.py                  bootstrap installer (first install only)
src/
  agent_autopilot.py        CLI: status/mode/allow/deny/check/log/update
  policy.py                 green/yellow/red/black classifier (shared core)
  paths.py                  XDG path definitions
  hooks/
    claude_hook.py          Claude Code PreToolUse entry point
    codex_hook.py           Codex PermissionRequest entry point
tools/
  ui_dump.py                read-only Accessibility dump (clicks nothing)
tests/
  test_policy.py            classifier tests (42 cases)
docs/
  COMMANDS.md               allow / ask / blocked command list
  OUTPUT.md                 CLI output spec
examples/
  allow.txt.example         custom auto-approve prefixes
  deny.txt.example          custom blocked prefixes
  codex-autopilot.rules     Codex execpolicy backstop, NOT auto-installed
```

Installed layout is flat under `~/.local/share/agent-autopilot/`;
the folders above are for reading the repo.

## Modes (`agent-autopilot mode`)

- `shadow` — log only (default)
- `enforce-green` — auto-allow green, deny black; yellow follows the
  normal flow. Red: Claude Code is forced to prompt; Codex has no "ask"
  decision, so red is denied with a reason for the human to act on.

## Emergency stop

```sh
agent-autopilot stop    # hooks become a no-op
agent-autopilot resume
```

## Uninstall

```sh
agent-autopilot update                 # git pull + reinstall
agent-autopilot uninstall
# optional: rm -rf ~/.config/agent-autopilot ~/.local/share/agent-autopilot \
#   ~/.local/state/agent-autopilot ~/.local/bin/agent-autopilot
```

Settings backup from install time: `~/.claude/settings.json.autopilot-backup-*`
