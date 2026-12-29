#!/usr/bin/env python3
"""Bootstrap installer: installs the agent-autopilot CLI to
~/.local/bin/agent-autopilot (XDG layout under $HOME, no admin),
registers Claude Code + Codex hooks, migrates legacy ~/autopilot/.

Equivalent to: python3 agent_autopilot.py install
Uninstall:     agent-autopilot uninstall
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "src"))
import agent_autopilot

if __name__ == "__main__":
    if "--uninstall" in sys.argv:
        agent_autopilot.cmd_uninstall()
    else:
        agent_autopilot.cmd_install()
