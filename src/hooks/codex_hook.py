#!/usr/bin/env python3
"""Codex PermissionRequest hook for Autopilot.

Registered in ~/.codex/hooks.json. Fires only when Codex needs approval,
before the guardian reviewer or the user is asked. Reuses policy.py, so
Claude Code and Codex share one green/yellow/red/black rule set and one
log (~/.local/state/agent-autopilot/log.jsonl).

Modes (first line of ~/.config/agent-autopilot/mode.txt):
  shadow        log the would-be decision, decide nothing (default)
  enforce-green green -> allow, black/red -> deny with reason,
                yellow -> decide nothing (normal guardian/user flow)

Note: Codex PermissionRequest has no "ask" decision, so red is denied
with a message instead of escalated. The agent surfaces the denial and
the human can run/approve the action manually if it was intended.

Emergency stop: agent-autopilot stop.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from policy import classify  # noqa: E402

from paths import LOG_FILE, STOP_FILE, read_mode  # noqa: E402


def log(entry):
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def classify_codex(tool, tool_input, cwd):
    if tool == "apply_patch":
        patch = tool_input.get("command", "") if isinstance(tool_input, dict) else ""
        paths = re.findall(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$",
                           patch, re.M)
        if not paths:
            return ("yellow", "apply_patch with no parseable file paths")
        results = [classify("Edit", {"file_path": p.strip()}, cwd) for p in paths]
        order = {"green": 0, "yellow": 1, "red": 2, "black": 3}
        return max(results, key=lambda r: order[r[0]])
    return classify(tool, tool_input, cwd)


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    if not isinstance(tool_input, dict):
        tool_input = {"command": str(tool_input)}
    cwd = payload.get("cwd") or os.getcwd()
    mode = read_mode()
    stopped = os.path.exists(STOP_FILE)

    try:
        level, reason = classify_codex(tool, tool_input, cwd)
    except Exception as exc:
        level, reason = "red", f"classifier error: {exc}"

    summary = tool_input.get("command") or tool_input.get("file_path") or ""
    log({
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "app": "codex",
        "mode": mode,
        "stopped": stopped,
        "tool": tool,
        "cwd": cwd,
        "summary": str(summary)[:500],
        "level": level,
        "reason": reason,
        "session": payload.get("session_id", ""),
    })

    if stopped or mode != "enforce-green":
        return
    if level == "green":
        decision = {"behavior": "allow"}
    elif level in ("red", "black"):
        decision = {
            "behavior": "deny",
            "message": f"Autopilot {level}: {reason}. "
                       "Needs human approval; do not retry automatically.",
        }
    else:
        return  # yellow: normal guardian/user flow
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": decision,
        }
    }))


if __name__ == "__main__":
    main()
