#!/usr/bin/env python3
"""Install Autopilot (shadow mode) on this Mac. No admin, no packages.

What it does:
  1. Copies policy.py / claude_hook.py / ui_dump.py to ~/autopilot/
  2. Writes ~/autopilot/mode.txt = shadow
  3. Backs up ~/.claude/settings.json, then registers the PreToolUse hook
     (existing settings and hooks are preserved; re-running is a no-op)
  4. Prints the current Codex approval settings it finds (changes nothing
     on the Codex side yet)

Uninstall: python3 install.py --uninstall
  (restores the settings backup if present, removes the hook otherwise;
   ~/autopilot/ and its log are left for you to delete)
"""
import json
import os
import shutil
import sys
import time

HOME = os.path.expanduser("~")
DEST = os.path.join(HOME, "autopilot")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
HOOK_CMD = f'python3 "{os.path.join(DEST, "claude_hook.py")}"'
FILES = ["policy.py", "claude_hook.py", "codex_hook.py", "ui_dump.py"]


def load_settings():
    if os.path.exists(SETTINGS):
        with open(SETTINGS) as f:
            return json.load(f)
    return {}


def save_settings(data):
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    with open(SETTINGS, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def hook_registered(settings):
    for group in settings.get("hooks", {}).get("PreToolUse", []):
        for h in group.get("hooks", []):
            if "claude_hook.py" in h.get("command", ""):
                return True
    return False


def install():
    here = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(DEST, exist_ok=True)
    for name in FILES:
        shutil.copy2(os.path.join(here, name), os.path.join(DEST, name))
    print(f"copied {', '.join(FILES)} -> {DEST}")

    mode_path = os.path.join(DEST, "mode.txt")
    if not os.path.exists(mode_path):
        with open(mode_path, "w") as f:
            f.write("shadow\n")
        print("mode: shadow (observe only)")
    else:
        print(f"mode: keeping existing {open(mode_path).read().strip()}")

    settings = load_settings()
    if hook_registered(settings):
        print("Claude Code hook: already registered, settings untouched")
    else:
        if os.path.exists(SETTINGS):
            backup = SETTINGS + ".autopilot-backup-" + time.strftime("%Y%m%d%H%M%S")
            shutil.copy2(SETTINGS, backup)
            print(f"backed up settings -> {backup}")
        groups = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
        groups.append({
            "matcher": "*",
            "hooks": [{"type": "command", "command": HOOK_CMD, "timeout": 10,
                       "statusMessage": "Autopilot: checking tool call"}],
        })
        save_settings(settings)
        print("Claude Code hook: registered (PreToolUse, all tools)")

    # --- Codex PermissionRequest hook (~/.codex/hooks.json) ---
    hooks_path = os.path.join(HOME, ".codex", "hooks.json")
    codex_cmd = f'python3 "{os.path.join(DEST, "codex_hook.py")}"'
    hooks_data = {}
    if os.path.exists(hooks_path):
        try:
            hooks_data = json.load(open(hooks_path))
        except Exception:
            print("Codex hooks.json exists but is not valid JSON; leaving it untouched")
            hooks_data = None
    if hooks_data is not None:
        groups = hooks_data.setdefault("hooks", {}).setdefault("PermissionRequest", [])
        already = any("codex_hook.py" in h.get("command", "")
                      for g in groups for h in g.get("hooks", []))
        if already:
            upgraded = False
            for g in groups:
                for h in g.get("hooks", []):
                    if "codex_hook.py" in h.get("command", "") and not h.get("statusMessage"):
                        h["statusMessage"] = "Autopilot: checking approval request"
                        upgraded = True
            if upgraded:
                backup = hooks_path + ".autopilot-backup-" + time.strftime("%Y%m%d%H%M%S")
                shutil.copy2(hooks_path, backup)
                with open(hooks_path, "w") as f:
                    json.dump(hooks_data, f, indent=2, ensure_ascii=False)
                    f.write("\n")
                print("Codex hook: added statusMessage (display name); re-trust via /hooks")
            else:
                print("Codex hook: already registered, hooks.json untouched")
        else:
            if os.path.exists(hooks_path):
                backup = hooks_path + ".autopilot-backup-" + time.strftime("%Y%m%d%H%M%S")
                shutil.copy2(hooks_path, backup)
                print(f"backed up hooks.json -> {backup}")
            groups.append({
                "matcher": "*",
                "hooks": [{"type": "command", "command": codex_cmd, "timeout": 10,
                           "statusMessage": "Autopilot: checking approval request"}],
            })
            os.makedirs(os.path.dirname(hooks_path), exist_ok=True)
            with open(hooks_path, "w") as f:
                json.dump(hooks_data, f, indent=2, ensure_ascii=False)
                f.write("\n")
            print("Codex hook: registered (PermissionRequest, all tools)")
            print("  NOTE: run /hooks in Codex once to review and trust it,")
            print("  otherwise Codex skips it.")

    codex_cfg = os.path.join(HOME, ".codex", "config.toml")
    print("\nCodex current approval settings (unchanged):")
    found = False
    if os.path.exists(codex_cfg):
        for line in open(codex_cfg):
            stripped = line.strip()
            if any(k in stripped for k in
                   ("approval_policy", "approvals_reviewer", "sandbox_mode",
                    "guardian")):
                print("  " + stripped)
                found = True
    if not found:
        print("  (none found; Codex defaults apply)")
    rules_dir = os.path.join(HOME, ".codex", "rules")
    if os.path.isdir(rules_dir):
        print("  existing rules files:", os.listdir(rules_dir) or "(empty)")
    else:
        print("  no ~/.codex/rules/ directory yet")

    print("\nDone. Shadow mode: decisions are logged to ~/autopilot/log.jsonl,")
    print("nothing is auto-approved. Emergency stop: touch ~/autopilot/STOP")


def uninstall():
    settings = load_settings()
    groups = settings.get("hooks", {}).get("PreToolUse", [])
    kept = []
    for group in groups:
        hooks = [h for h in group.get("hooks", [])
                 if "claude_hook.py" not in h.get("command", "")]
        if hooks:
            kept.append({**group, "hooks": hooks})
    if "hooks" in settings:
        settings["hooks"]["PreToolUse"] = kept
    save_settings(settings)
    print("Claude Code hook removed.")
    hooks_path = os.path.join(HOME, ".codex", "hooks.json")
    if os.path.exists(hooks_path):
        try:
            hooks_data = json.load(open(hooks_path))
            groups = hooks_data.get("hooks", {}).get("PermissionRequest", [])
            kept = []
            for group in groups:
                hooks = [h for h in group.get("hooks", [])
                         if "codex_hook.py" not in h.get("command", "")]
                if hooks:
                    kept.append({**group, "hooks": hooks})
            if "hooks" in hooks_data:
                hooks_data["hooks"]["PermissionRequest"] = kept
            with open(hooks_path, "w") as f:
                json.dump(hooks_data, f, indent=2, ensure_ascii=False)
                f.write("\n")
            print("Codex hook removed.")
        except Exception as exc:
            print(f"Codex hooks.json not modified ({exc}); remove codex_hook.py manually.")
    print("~/autopilot/ left in place (delete manually).")


if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        uninstall()
    else:
        install()
