# Autopilot command list

What happens to each command in `enforce-green` mode. In `shadow` mode
everything is only logged. Source of truth is `src/policy.py`; this file is
generated from it (regenerate after rule changes).

| Level | Meaning |
|---|---|
| 🟢 green | **Auto-approved** (allow) |
| 🟡 yellow | Not auto-approved: goes to guardian / you (ask) |
| 🔴 red | **Blocked**: denied with a reason |
| ⚫ black | **Blocked**: denied, no exceptions |

Compound commands (`a && b`, `a | b`) take the worst level of their parts.
Unparseable commands are red (fail closed). Command substitution
(`$(...)`, backticks) is at least yellow.

## 🟢 Auto-approved (green)

- **Read-only commands**: `awk`, `basename`, `cat`, `cut`, `date`, `df`, `diff`, `dirname`, `du`, `echo`, `env`, `file`, `grep`, `head`, `history`, `hostname`, `id`, `jq`, `ls`, `md5`, `printenv`, `printf`, `ps`, `pwd`, `readlink`, `realpath`, `rg`, `sed`, `shasum`, `sort`, `stat`, `sw_vers`, `tail`, `tree`, `type`, `uname`, `uniq`, `wc`, `which`, `whoami`, plus `find` without `-delete`/`-exec`
- **Git read-only**: `git blame`, `git branch`, `git describe`, `git diff`, `git log`, `git ls-files`, `git remote`, `git rev-parse`, `git show`, `git stash`, `git status`, `git tag` (except `git branch -d/-D`, `git stash drop/clear` → red)
- **Tests / builds**: `npm test`, `npm run`, `yarn test`, `yarn build`, `pnpm test`, `pnpm run`, `pytest`, `python -m pytest`, `python3 -m pytest`, `go test`, `go build`, `go vet`, `cargo test`, `cargo build`, `cargo check`, `swift test`, `swift build`, `xcodebuild`, `mvn test`, `mvn compile`, `gradle test`, `./gradlew test`, `./gradlew build`, `make test`, `make build`, `make check`, `tsc`, `eslint`, `prettier`, `ruff`, `mypy`, `node --test` (except `xcodebuild archive/exportArchive` → yellow)
- **Workspace file ops**: `mkdir`, `touch`, `cp`, `mv`, `ln` with all paths inside the workspace
- **Claude tools**: Read (non-sensitive), Write/Edit inside workspace, Glob/Grep/LS, WebSearch, MCP tools with get/list/search/read/view in the name
- **Your custom list**: prefixes in `~/.config/agent-autopilot/allow.txt` (see below)

Note: in Codex, the hook only fires when approval is requested, so green
commands the sandbox already allows never reach it. Green matters for
requests the sandbox escalates (e.g. writing `.git`, cache dirs).

## 🟡 Ask guardian / you (yellow)

- `git` write-ish: `git add`, `git checkout`, `git cherry-pick`, `git commit`, `git fetch`, `git merge`, `git mv`, `git pull`, `git rebase`, `git restore`, `git rm`, `git switch`, and any other/unknown git subcommand
- Package installs: `npm/yarn/pnpm/bun install|add|ci|update`, `pip install`, `brew install|upgrade|uninstall`
- Network fetch: `curl`/`wget` without data-sending flags; WebFetch
- Running scripts / inline code: `python3 x.py`, `node x.js`, `python3 -c ...`, `sh x.sh` (not inspected)
- `docker ...` (except destructive prune/volume removal → red), database clients without destructive SQL
- `rm` of single file(s) inside workspace; `sed -i`/`awk -i` in-place edits
- Redirect writes inside workspace (`> file`); file ops touching paths outside workspace; Write/Edit outside workspace
- `open`/`code`/`cursor`; bare `env`/`printenv` (may contain secrets)
- **Any unknown command** (default yellow)

## 🔴 Blocked (red)

- `sudo`; remote access `ssh`/`scp`/`sftp`/`telnet`/`nc`; credential tools `security`/`keytool`/`gpg`/`pass`/`op`/`vault`
- Git: `git clean`, `git filter-branch`, `git push`, `git reflog`, `git reset`; `git branch -d/-D`; `git stash drop/clear`
- `rm` with recursive/force flags, or `rm` outside workspace; `find -delete/-exec`
- Sensitive paths anywhere: `.env*`, `.ssh/`, `.aws/`, `.gnupg/`, Keychains, `*.pem`, `credentials`, `.npmrc`, etc. (read or write)
- Redirect writes outside workspace or to sensitive paths
- `curl`/`wget` sending data (`-X`, `-d`, `-F`, `-T`, ...)
- `npm/yarn/pnpm publish`; infrastructure `kubectl`/`helm`/`terraform`/`pulumi`/`ansible-playbook`
- Destructive SQL via `psql`/`mysql`/`mongosh`/`redis-cli`/`sqlite3` (drop/delete/truncate/alter)
- `docker system prune`, `docker volume rm/prune`; `kill -9`, `killall`, `pkill`; permissive/recursive `chmod`/`chown`
- MCP tools with delete/remove/send/publish/deploy/pay/transfer in the name
- **Your custom list**: prefixes in `~/.config/agent-autopilot/deny.txt`

## ⚫ Blocked, no exceptions (black)

- `git push --force` / `-f` / `--force-with-lease`
- Pipe downloaded script into shell: `curl ... | sh` (any pipe into sh/bash/zsh)
- `mkfs`, `shutdown`, `reboot`, `halt`, `poweroff`; `dd of=/dev/...`

## Adding your own allow / block commands

Edit `~/.config/agent-autopilot/allow.txt` (auto-approve) or `~/.config/agent-autopilot/deny.txt`
(block). One command prefix per line, `#` for comments:

```
docker ps
kubectl get
gh pr list
```

- A line matches when the command starts with exactly those tokens
  (`docker ps` matches `docker ps -a`, not `docker rm`).
- Takes effect **immediately** — no restart, no re-trust (the hook
  registration does not change).
- Custom allow overrides yellow/red categories, but **never** black
  rules, `sudo`/remote/credential tools, or sensitive paths. Adding
  `cat` still blocks `cat .env`.
- Keep prefixes specific: `gh pr list` is safe to allow; bare `gh`
  would also auto-approve `gh pr merge`.

To change the built-in rules instead, edit `src/policy.py` in the repo, add a
case to `tests/test_policy.py`, run `python3 tests/test_policy.py`, then
`git pull && python3 install.py` on the target Mac. Script content
changes do not require re-trusting the hook.
