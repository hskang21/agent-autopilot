#!/usr/bin/env python3
"""Claude Code PreToolUse hook for Autopilot.

Modes (first line of mode.txt next to this file):
  shadow        log the would-be decision, change nothing (default)
  enforce-green auto-allow green, force prompt on red, deny black,
                leave yellow to Claude Code's normal permission flow

Emergency stop: create a file named STOP next to this script; the hook
then does nothing at all. Delete it to resume.
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from policy import classify  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def read_mode():
    try:
        with open(os.path.join(HERE, "mode.txt")) as f:
            return f.read().strip().splitlines()[0].strip() or "shadow"
    except Exception:
        return "shadow"


def log(entry):
    try:
        with open(os.path.join(HERE, "log.jsonl"), "a") as f:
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
    stopped = os.path.exists(os.path.join(HERE, "STOP"))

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
