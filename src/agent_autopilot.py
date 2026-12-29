#!/usr/bin/env python3
"""agent-autopilot — approval autopilot for Claude Code / Codex.

Usage:
  agent-autopilot update             git pull the source repo + reinstall
  (first install only: python3 install.py from the clone)
  agent-autopilot uninstall          remove hooks + trust record
  agent-autopilot status             mode, hooks, paths
  agent-autopilot mode [watch|auto]
  agent-autopilot stop | resume      emergency stop / resume
  agent-autopilot log [-n N]         show recent decisions
  agent-autopilot allow list|add <prefix...>|remove <prefix...>
  agent-autopilot deny  list|add <prefix...>|remove <prefix...>
  agent-autopilot check <command...> classify a command (dry run)
  agent-autopilot hook claude|codex  (internal: called by the apps)

Paths (XDG, all under $HOME):
  command  ~/.local/bin/agent-autopilot
  program  ~/.local/share/agent-autopilot/
  config   ~/.config/agent-autopilot/
  log      ~/.local/state/agent-autopilot/log.jsonl
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    from paths import (ALLOW_FILE, BIN_DIR, BIN_PATH, CONFIG_DIR, DATA_DIR,
                       DENY_FILE, HOME, LOG_FILE, MODE_FILE,
                       STATE_DIR, STOP_FILE, ensure_dirs, read_mode)
except ImportError:  # running from repo before paths.py is beside us
    sys.path.insert(0, os.path.join(os.path.expanduser("~"),
                                    ".local", "share", "agent-autopilot"))
    from paths import (ALLOW_FILE, BIN_DIR, BIN_PATH, CONFIG_DIR, DATA_DIR,
                       DENY_FILE, HOME, LOG_FILE, MODE_FILE,
                       STATE_DIR, STOP_FILE, ensure_dirs, read_mode)

# repo-relative source -> installed filename (flat in DATA_DIR)
PROGRAM_FILES = {
    "src/policy.py": "policy.py",
    "src/paths.py": "paths.py",
    "src/agent_autopilot.py": "agent_autopilot.py",
    "src/hooks/claude_hook.py": "claude_hook.py",
    "src/hooks/codex_hook.py": "codex_hook.py",
    "tools/ui_dump.py": "ui_dump.py",
}
CLAUDE_SETTINGS = os.path.join(HOME, ".claude", "settings.json")
CODEX_HOOKS = os.path.join(HOME, ".codex", "hooks.json")
CODEX_CONFIG = os.path.join(HOME, ".codex", "config.toml")


def source_dir():
    """Where the program files come from: beside this file if present
    (repo checkout or installed share dir), else the share dir."""
    # repo checkout: this file is in src/, repo root is one level up
    root = os.path.dirname(HERE)
    if os.path.exists(os.path.join(root, "src", "policy.py")):
        return root
    if os.path.exists(os.path.join(HERE, "policy.py")):
        return HERE  # installed share dir (flat)
    return DATA_DIR


NOTES = []
MODE_MEANING = {"watch": "log only, change nothing",
                "auto": "auto-approve green, block red/black"}


def note(msg):
    NOTES.append(msg)


def row(label, value):
    """One output row: two-space indent, label padded to 10, value.
    See docs/OUTPUT.md for the full output spec."""
    print(f"  {label:<11}{value}")


def title(text):
    print("=" * 52)
    print(text.upper())
    print("=" * 52)


def section(name):
    print()
    print(name)
    print("-" * 52)


def error(msg):
    print(f"error: {msg}", file=sys.stderr)


def short(path):
    return "~" + path[len(HOME):] if path.startswith(HOME) else path


def backup(path):
    if os.path.exists(path):
        dest = path + ".autopilot-backup-" + time.strftime("%Y%m%d%H%M%S")
        shutil.copy2(path, dest)
        note(f"backup: {short(dest)}")
        return dest
    return None


def is_ours(command, kind):
    return f"hook {kind}" in command and "agent-autopilot" in command


def register_claude():
    settings = {}
    if os.path.exists(CLAUDE_SETTINGS):
        settings = json.load(open(CLAUDE_SETTINGS))
    groups = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    cmd = f'"{BIN_PATH}" hook claude'
    for group in groups:
        for h in group.get("hooks", []):
            if is_ours(h.get("command", ""), "claude"):
                if h["command"] != cmd:
                    backup(CLAUDE_SETTINGS)
                    h["command"] = cmd
                    h.setdefault("statusMessage", "Autopilot: checking tool call")
                    _save_json(CLAUDE_SETTINGS, settings)
                    note("claude hook: updated")
                else:
                    note("claude hook: already registered")
                return
    backup(CLAUDE_SETTINGS)
    groups.append({"matcher": "*", "hooks": [
        {"type": "command", "command": cmd, "timeout": 10,
         "statusMessage": "Autopilot: checking tool call"}]})
    _save_json(CLAUDE_SETTINGS, settings)
    note("claude hook: registered")


def register_codex():
    data = {}
    if os.path.exists(CODEX_HOOKS):
        try:
            data = json.load(open(CODEX_HOOKS))
        except Exception:
            note("codex hook: hooks.json invalid, left untouched")
            return
    groups = data.setdefault("hooks", {}).setdefault("PermissionRequest", [])
    cmd = f'"{BIN_PATH}" hook codex'
    found = False
    for group in groups:
        for h in group.get("hooks", []):
            if is_ours(h.get("command", ""), "codex"):
                found = True
                if h["command"] != cmd or not h.get("statusMessage"):
                    backup(CODEX_HOOKS)
                    h["command"] = cmd
                    h.setdefault("statusMessage",
                                 "Autopilot: checking approval request")
                    _save_json(CODEX_HOOKS, data)
                    note("codex hook: updated")
                else:
                    note("codex hook: already registered")
    if not found:
        backup(CODEX_HOOKS)
        groups.append({"matcher": "*", "hooks": [
            {"type": "command", "command": cmd, "timeout": 10,
             "statusMessage": "Autopilot: checking approval request"}]})
        _save_json(CODEX_HOOKS, data)
        note("codex hook: registered")
    trust_codex(data)


def _save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def codex_hook_hash(matcher, handler):
    normalized = {"type": "command", "command": handler["command"],
                  "timeout": handler.get("timeout", 600),
                  "async": bool(handler.get("async", False))}
    if handler.get("statusMessage") is not None:
        normalized["statusMessage"] = handler["statusMessage"]
    identity = {"event_name": "permission_request", "hooks": [normalized]}
    if isinstance(matcher, str):
        identity["matcher"] = matcher
    serialized = json.dumps(identity, sort_keys=True, separators=(",", ":"),
                            ensure_ascii=False)
    return "sha256:" + hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def find_codex_hook(data):
    groups = data.get("hooks", {}).get("PermissionRequest", [])
    for g, group in enumerate(groups):
        for i, h in enumerate(group.get("hooks", [])):
            if is_ours(h.get("command", ""), "codex"):
                return g, i, group.get("matcher"), h
    return None


def trust_codex(data):
    """Record trust in config.toml [hooks.state] (Orca-style): running
    install is the user's consent, no separate /hooks step needed."""
    found = find_codex_hook(data)
    if not found:
        return
    g, i, matcher, handler = found
    digest = codex_hook_hash(matcher, handler)
    key = f"{os.path.realpath(CODEX_HOOKS)}:permission_request:{g}:{i}"
    header = f'[hooks.state."{key}"]'
    text = open(CODEX_CONFIG).read() if os.path.exists(CODEX_CONFIG) else ""
    section_re = re.compile(r"^" + re.escape(header) + r"\n(?:[^\[\n].*\n?)*",
                            re.M)
    new_section = header + f'\ntrusted_hash = "{digest}"\n'
    if section_re.search(text):
        new_text = section_re.sub(new_section, text, count=1)
    else:
        new_text = text.rstrip("\n") + ("\n\n" if text.strip() else "") + new_section
    if new_text == text:
        note("codex trust: already trusted")
        return
    backup(CODEX_CONFIG)
    os.makedirs(os.path.dirname(CODEX_CONFIG), exist_ok=True)
    with open(CODEX_CONFIG, "w") as f:
        f.write(new_text)
    note("codex trust: recorded")


def cmd_install():
    ensure_dirs()
    src = source_dir()
    for rel, name in PROGRAM_FILES.items():
        path = os.path.join(src, rel)
        if not os.path.exists(path):  # flat installed layout
            path = os.path.join(src, name)
        shutil.copy2(path, os.path.join(DATA_DIR, name))
    cli_src = os.path.join(DATA_DIR, "agent_autopilot.py")
    shutil.copy2(cli_src, BIN_PATH)
    os.chmod(BIN_PATH, os.stat(BIN_PATH).st_mode | stat.S_IXUSR |
             stat.S_IXGRP | stat.S_IXOTH)
    aliases = []
    for name in ("autopilot", "aap"):
        alias = os.path.join(BIN_DIR, name)
        if os.path.islink(alias) or not os.path.exists(alias):
            if os.path.islink(alias):
                os.remove(alias)
            os.symlink(BIN_PATH, alias)
            aliases.append(name)
        else:
            note(f"alias {name}: skipped (name already taken)")
    if os.path.isdir(os.path.join(src, ".git")):
        with open(os.path.join(CONFIG_DIR, "source.txt"), "w") as f:
            f.write(src + "\n")
    if not os.path.exists(MODE_FILE):
        with open(MODE_FILE, "w") as f:
            f.write("watch\n")
    for path, label in ((ALLOW_FILE, "auto-approve"), (DENY_FILE, "blocked")):
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(f"# Custom {label} command prefixes, one per line.\n"
                        "# Example: docker ps\n")
    register_claude()
    register_codex()

    def find(prefix):
        return next((n.split(": ", 1)[1] for n in NOTES
                     if n.startswith(prefix)), None)
    title("agent-autopilot installed")
    section("paths")
    row("command", short(BIN_PATH))
    if aliases:
        row("aliases", ", ".join(aliases))
    row("program", short(DATA_DIR) + "/")
    row("config", short(CONFIG_DIR) + "/")
    row("log", short(LOG_FILE))
    section("status")
    row("mode", read_mode())
    row("claude", "hook " + (find("claude hook:") or "unknown"))
    codex = find("codex hook:") or "unknown"
    trust = find("codex trust:")
    row("codex", "hook " + codex + (", trusted" if trust else ""))
    backups = [n for n in NOTES if n.startswith("backup:")]
    if backups:
        row("backups", f"{len(backups)} file(s) saved")
    if BIN_DIR not in os.environ.get("PATH", "").split(":"):
        row("note", f"{short(BIN_DIR)} is not on your PATH; "
                "add it so aap works in new shells")
    section("next")
    row("run", "aap status")


def cmd_update():
    source_file = os.path.join(CONFIG_DIR, "source.txt")
    try:
        repo = open(source_file).read().strip()
    except OSError:
        repo = ""
    if not repo or not os.path.isdir(os.path.join(repo, ".git")):
        error("source repo unknown; run install once from your clone:")
        error("  cd <agent-autopilot clone> && python3 install.py")
        sys.exit(1)
    print(f"updating from {short(repo)} ...")
    result = subprocess.run(["git", "-C", repo, "pull", "--ff-only"])
    if result.returncode != 0:
        error("git pull failed; nothing was reinstalled")
        sys.exit(result.returncode)
    # Reinstall from the freshly pulled repo code via its bootstrap.
    result = subprocess.run([sys.executable,
                             os.path.join(repo, "install.py")])
    sys.exit(result.returncode)


def cmd_uninstall():
    if os.path.exists(CLAUDE_SETTINGS):
        settings = json.load(open(CLAUDE_SETTINGS))
        groups = settings.get("hooks", {}).get("PreToolUse", [])
        kept = [{**g, "hooks": [h for h in g.get("hooks", [])
                                if not is_ours(h.get("command", ""), "claude")]}
                for g in groups]
        kept = [g for g in kept if g["hooks"]]
        if "hooks" in settings:
            settings["hooks"]["PreToolUse"] = kept
        _save_json(CLAUDE_SETTINGS, settings)
        note("claude: hook removed")
    if os.path.exists(CODEX_HOOKS):
        try:
            data = json.load(open(CODEX_HOOKS))
            found = find_codex_hook(data)
            if found and os.path.exists(CODEX_CONFIG):
                g, i, _, _ = found
                key = f"{os.path.realpath(CODEX_HOOKS)}:permission_request:{g}:{i}"
                header = f'[hooks.state."{key}"]'
                text = open(CODEX_CONFIG).read()
                new = re.sub(r"^" + re.escape(header) + r"\n(?:[^\[\n].*\n?)*",
                             "", text, count=1, flags=re.M)
                if new != text:
                    with open(CODEX_CONFIG, "w") as f:
                        f.write(new)
                    note("codex: trust record removed")
            groups = data.get("hooks", {}).get("PermissionRequest", [])
            kept = [{**g, "hooks": [h for h in g.get("hooks", [])
                                    if not is_ours(h.get("command", ""), "codex")]}
                    for g in groups]
            kept = [g for g in kept if g["hooks"]]
            if "hooks" in data:
                data["hooks"]["PermissionRequest"] = kept
            _save_json(CODEX_HOOKS, data)
            note("codex: hook removed")
        except Exception as exc:
            note(f"codex hook: not modified ({exc})")
    for name in ("autopilot", "aap"):
        alias = os.path.join(BIN_DIR, name)
        if os.path.islink(alias) and os.readlink(alias) == BIN_PATH:
            os.remove(alias)
            note(f"alias: {name} removed")
    title("agent-autopilot uninstalled")
    section("removed")
    codex_parts = [n.split(": ", 1)[1] for n in NOTES
                   if n.startswith("codex: ")]
    shown_codex = False
    for n in NOTES:
        label, _, value = n.partition(": ")
        if label == "codex":
            if shown_codex:
                continue
            shown_codex = True
            value = ", ".join(codex_parts)
        row(label, value)
    if not NOTES:
        row("hooks", "none found")
    section("kept")
    row("config", short(CONFIG_DIR) + "/ (mode, allow, deny)")
    row("log", short(LOG_FILE))
    row("program", short(DATA_DIR) + "/")
    section("next")
    row("reinstall", "python3 install.py from your clone")


def cmd_status():
    claude = codex = trusted = False
    try:
        s = json.load(open(CLAUDE_SETTINGS))
        claude = any(is_ours(h.get("command", ""), "claude")
                     for g in s.get("hooks", {}).get("PreToolUse", [])
                     for h in g.get("hooks", []))
    except Exception:
        pass
    try:
        data = json.load(open(CODEX_HOOKS))
        found = find_codex_hook(data)
        codex = bool(found)
        if found:
            g, i, matcher, handler = found
            key = f"{os.path.realpath(CODEX_HOOKS)}:permission_request:{g}:{i}"
            text = open(CODEX_CONFIG).read()
            trusted = codex_hook_hash(matcher, handler) in text and key in text
    except Exception:
        pass
    print(f"mode: {read_mode()} ({MODE_MEANING.get(read_mode(), '?')})"
          + (" (stopped)" if os.path.exists(STOP_FILE) else ""))
    print(f"claude: {'hook registered' if claude else 'hook NOT registered'}")
    print("codex: " + (("hook registered, "
                        + ("trusted" if trusted else "NOT trusted"))
                       if codex else "hook NOT registered"))
    for label, path in (("allow", ALLOW_FILE), ("deny", DENY_FILE)):
        entries = _list_entries(path)
        print(f"{label}: {len(entries)} custom prefix(es)")
        for entry in entries:
            print(f"  {entry}")
    print()
    print(f"command: {short(BIN_PATH)}"
          + ("" if os.path.exists(BIN_PATH) else " (not installed)"))
    print(f"program: {short(DATA_DIR)}/")
    print(f"config: {short(CONFIG_DIR)}/")
    print(f"log: {short(LOG_FILE)}")

def _list_entries(path):
    try:
        return [ln.strip() for ln in open(path)
                if ln.strip() and not ln.strip().startswith("#")]
    except OSError:
        return []


def cmd_list_file(label, path, args):
    if not args or args[0] == "list":
        entries = _list_entries(path)
        print("\n".join(entries) if entries else f"{label} list is empty")
    elif args[0] == "add" and len(args) > 1:
        prefix = " ".join(args[1:])
        if prefix in _list_entries(path):
            print(f"already present: {prefix}")
            return
        ensure_dirs()
        with open(path, "a") as f:
            f.write(prefix + "\n")
        print(f"added: {prefix} (effective immediately)")
    elif args[0] == "remove" and len(args) > 1:
        prefix = " ".join(args[1:])
        lines = open(path).readlines() if os.path.exists(path) else []
        kept = [ln for ln in lines if ln.strip() != prefix]
        if len(kept) == len(lines):
            error(f"not found in {label} list: {prefix}")
            sys.exit(1)
        with open(path, "w") as f:
            f.writelines(kept)
        print(f"removed: {prefix}")
    else:
        error("usage: aap allow|deny list|add <prefix...>|remove <prefix...>")
        sys.exit(2)


def cmd_help():
    print("""agent-autopilot - auto-approve safe Claude Code / Codex actions,
block dangerous ones. Also available as: autopilot, aap

Usage:
  aap <command> [arguments]

Commands:
  status                              Show mode, hooks and paths
  mode [watch|auto]                   Show or set the mode
  stop                                Emergency stop (hooks do nothing)
  resume                              Resume after stop
  allow list|add|remove <prefix...>   Custom auto-approved commands
  deny list|add|remove <prefix...>    Custom blocked commands
  check <command...>                  Classify a command (dry run)
  log [-n N]                          Show recent decisions
  update                              Git pull the clone and reinstall
  uninstall                           Remove hooks and trust record
  help                                Show this help

Examples:
  aap status
  aap mode auto
  aap allow add git commit
  aap check git push

Paths:
  command   ~/.local/bin/agent-autopilot
  program   ~/.local/share/agent-autopilot/
  config    ~/.config/agent-autopilot/
  log       ~/.local/state/agent-autopilot/log.jsonl

See docs/COMMANDS.md in the clone for the allow/ask/blocked list.""")

def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        cmd_help()
        return
    cmd, args = argv[0], argv[1:]
    if cmd == "update":
        cmd_update()
    elif cmd == "uninstall":
        cmd_uninstall()
    elif cmd == "status":
        cmd_status()
    elif cmd == "mode":
        if not args:
            print(f"mode: {read_mode()} ({MODE_MEANING.get(read_mode(), '?')})"
                  + (" (stopped)" if os.path.exists(STOP_FILE) else ""))
        elif args[0] in ("watch", "auto", "shadow", "enforce-green"):
            mode = {"shadow": "watch",
                    "enforce-green": "auto"}.get(args[0], args[0])
            ensure_dirs()
            with open(MODE_FILE, "w") as f:
                f.write(mode + "\n")
            print(f"mode: {mode} ({MODE_MEANING[mode]})")
        else:
            error("mode must be watch (log only) or auto (act on decisions)")
            sys.exit(2)
    elif cmd == "stop":
        ensure_dirs()
        open(STOP_FILE, "w").close()
        print("stopped: hooks now do nothing (resume with: aap resume)")
    elif cmd == "resume":
        if os.path.exists(STOP_FILE):
            os.remove(STOP_FILE)
        print(f"resumed: mode {read_mode()}")
    elif cmd == "log":
        n = 20
        if args[:1] == ["-n"]:
            if len(args) < 2 or not args[1].isdigit():
                error("usage: aap log [-n N]")
                sys.exit(2)
            n = int(args[1])
        try:
            lines = open(LOG_FILE).readlines()
        except OSError:
            lines = []
        print("".join(lines[-n:]), end="") if lines else print("no log yet")
    elif cmd == "allow":
        cmd_list_file("allow", ALLOW_FILE, args)
    elif cmd == "deny":
        cmd_list_file("deny", DENY_FILE, args)
    elif cmd == "check":
        if not args:
            error("usage: aap check <command...>")
            sys.exit(2)
        sys.path.insert(0, DATA_DIR)
        from policy import classify_bash
        level, reason = classify_bash(" ".join(args), os.getcwd())
        meaning = {"green": "auto-approved",
                   "yellow": "goes to guardian / you",
                   "red": "blocked",
                   "black": "blocked, no exceptions"}[level]
        print(f"{level} ({meaning}): {reason}")
    elif cmd == "hook" and args[:1] in (["claude"], ["codex"]):
        sys.path.insert(0, DATA_DIR)
        if args[0] == "claude":
            import claude_hook
            claude_hook.main()
        else:
            import codex_hook
            codex_hook.main()
    else:
        error(f"unknown command: {cmd}")
        print("Run 'aap help' for usage.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
