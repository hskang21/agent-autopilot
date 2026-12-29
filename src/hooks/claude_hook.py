#!/usr/bin/env python3
"""Claude Code PreToolUse hook for Autopilot.

Modes (first line of ~/.config/agent-autopilot/mode.txt):
  shadow        log the would-be decision, change nothing (default)
  enforce-green auto-allow green, force prompt on red, deny black,
                leave yellow to Claude Code's normal permission flow

Emergency stop: agent-autopilot stop (creates STOP in the config dir).
"""
import datetime
import json
import os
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


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return  # fail open to normal flow; never break the agent on our bug

    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {}) or {}
    cwd = payload.get("cwd") or os.getcwd()
    mode = read_mode()
    stopped = os.path.exists(STOP_FILE)

    try:
        level, reason = classify(tool, tool_input, cwd)
    except Exception as exc:  # classifier bug must not approve anything
        level, reason = "red", f"classifier error: {exc}"

    summary = tool_input.get("command") or tool_input.get("file_path") or ""
    log({
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "app": "claude-code",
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
        return  # shadow: observe only

    decision = {"green": "allow", "red": "ask", "black": "deny"}.get(level)
    if decision:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": f"Autopilot {level}: {reason}",
            }
        }))


if __name__ == "__main__":
    main()
