# agent-autopilot

Auto-approve safe Claude Code / Codex actions, block dangerous ones —
script-only, no software to install, runs on the Python 3 already on
the Mac. Everything lives under `$HOME` (XDG layout, no admin needed).

Every approval request is classified:

| Level | Meaning |
|---|---|
| green | auto-approved |
| yellow | left to the guardian / you |
| red | blocked, denied with a reason |
| black | blocked, no exceptions (force push, `curl \| sh`, ...) |

Full list: [docs/COMMANDS.md](docs/COMMANDS.md).

## Install

One command:

```sh
curl -fsSL https://raw.githubusercontent.com/hskang21/agent-autopilot/main/install.sh | sh
aap status
```

This clones the repo to `~/.local/share/agent-autopilot/repo` and
runs its `install.py`. Re-running it updates in place (or use
`aap update` afterwards). Prefer to look before you run?
Download `install.sh`, read it, then `sh install.sh` — same thing.

Manual alternative:

```sh
git clone https://github.com/hskang21/agent-autopilot.git
cd agent-autopilot
python3 tests/test_policy.py   # sanity check the rules (42 cases)
python3 install.py             # install CLI + register hooks
aap status
```

The installer registers a Claude Code `PreToolUse` hook and a Codex
`PermissionRequest` hook (backing up your settings first), and records
Codex hook trust in `~/.codex/config.toml` `[hooks.state]` — running
the installer is the consent, no separate `/hooks` step. If a future
Codex changes the trust hash scheme and the hook shows as untrusted,
trust it once via `/hooks` as a fallback.

## Commands

Three names, same program: `agent-autopilot` (formal, used by the
hooks), `autopilot`, and `aap` (shortest). Examples use `aap`.

```sh
aap status                     # mode, hooks, paths
aap mode                       # show current mode
aap mode auto                  # act: auto-approve green, block red/black
aap mode watch                 # log only, change nothing (default)
aap stop                       # emergency stop; hooks do nothing
aap resume                     # resume after stop
aap allow list                 # custom auto-approved prefixes
aap allow add git commit       # yellow -> green, effective immediately
aap allow remove git commit    # undo a custom allow
aap deny list                  # custom blocked prefixes
aap deny add gh pr merge       # custom blocked prefix
aap deny remove gh pr merge    # undo a custom deny
aap check git push             # dry-run classification, executes nothing
aap log -n 20                  # recent decisions (JSONL)
aap update                     # git pull the clone + reinstall
aap uninstall                  # remove hooks, trust record, aliases
aap help                       # full usage (also: aap -h / --help)
```

There is no `install` subcommand: installing is the one-time
`python3 install.py` bootstrap above; after that, `aap update`
keeps you current.

## Modes

- `watch` (default) — log only, change nothing. Run it a few days
  and compare the log against what you actually approved.
- `auto` — green auto-approved, yellow left to the normal
  flow, red/black denied. (Codex has no "ask" decision, so red is
  denied with a reason for the human to act on; Claude Code is
  forced to prompt on red.)

Switch with `aap mode <mode>`; no restart needed.

## Trying a command: `aap check`

`check` is a dry run: it shows how Autopilot would classify a
command, without executing anything.

```sh
$ aap check git status
green (auto-approved): git status (read-only)

$ aap check npm install
yellow (goes to guardian / you): npm install/update

$ aap check git push
red (blocked): git push
```

The level is what would happen in `auto` mode; the text after it is
the reason. Your custom allow/deny lists count, so `check` is the
way to verify a new rule took effect:

```sh
$ aap allow add git commit
added: git commit (effective immediately)
$ aap check git commit -m fix
green (auto-approved): custom allow: git commit
```

Quote compound commands so your shell does not split them first;
they are judged by their most dangerous part:

```sh
$ aap check "ls && rm -rf /tmp/x"
red (blocked): rm with recursive/force flags
```

Classification uses your current directory as the workspace, so
`cd` into the project first when checking file commands.

## Custom allow / deny

`aap allow add <prefix...>` writes to
`~/.config/agent-autopilot/allow.txt` (one command prefix per line,
`#` comments). It takes effect immediately and can promote yellow or
red categories to green — but never overrides black rules, `sudo` /
remote / credential tools, sensitive paths (`.env`, `.ssh`, ...), or
dangerous variants (`curl` allowed still blocks `curl -d @file`).
Keep prefixes specific: `gh pr list`, not bare `gh`.
`aap deny add ...` works the same way in reverse. See
[docs/COMMANDS.md](docs/COMMANDS.md) and `examples/`.

## Installed paths (XDG, all under $HOME)

```
command   ~/.local/bin/agent-autopilot   (+ autopilot, aap symlinks)
program   ~/.local/share/agent-autopilot/
config    ~/.config/agent-autopilot/     mode.txt, allow.txt, deny.txt,
                                         STOP, source.txt
log       ~/.local/state/agent-autopilot/log.jsonl
```

`XDG_CONFIG_HOME` / `XDG_DATA_HOME` / `XDG_STATE_HOME` are respected
if set. Settings backups from install time sit beside the originals
as `*.autopilot-backup-<timestamp>`.

## Repo layout

```
install.sh                  one-command installer (curl | sh)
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
  OUTPUT.md                 install/uninstall output spec
examples/
  allow.txt.example         custom auto-approve prefixes
  deny.txt.example          custom blocked prefixes
  codex-autopilot.rules     Codex execpolicy backstop, NOT auto-installed
```

The installed program layout is flat under
`~/.local/share/agent-autopilot/`; the folders above are for reading
the repo. Install/uninstall output follows [docs/OUTPUT.md](docs/OUTPUT.md);
other commands use standard CLI layout.

## Uninstall

```sh
aap uninstall
# optional, also remove config/program/log and the command itself:
# rm -rf ~/.config/agent-autopilot ~/.local/share/agent-autopilot \
#   ~/.local/state/agent-autopilot ~/.local/bin/agent-autopilot
```
