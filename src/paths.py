"""Standard XDG paths for agent-autopilot (all under $HOME, no admin).

  command   ~/.local/bin/agent-autopilot
  program   ~/.local/share/agent-autopilot/
  config    ~/.config/agent-autopilot/   (mode.txt, allow.txt, deny.txt, STOP)
  state/log ~/.local/state/agent-autopilot/log.jsonl
Respects XDG_CONFIG_HOME / XDG_DATA_HOME / XDG_STATE_HOME if set.
Legacy ~/autopilot/ is migrated by the installer, never read directly.
"""
import os

HOME = os.path.expanduser("~")
BIN_DIR = os.path.join(HOME, ".local", "bin")
BIN_PATH = os.path.join(BIN_DIR, "agent-autopilot")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or
                        os.path.join(HOME, ".local", "share"), "agent-autopilot")
CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or
                          os.path.join(HOME, ".config"), "agent-autopilot")
STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or
                         os.path.join(HOME, ".local", "state"), "agent-autopilot")
LEGACY_DIR = os.path.join(HOME, "autopilot")

MODE_FILE = os.path.join(CONFIG_DIR, "mode.txt")
ALLOW_FILE = os.path.join(CONFIG_DIR, "allow.txt")
DENY_FILE = os.path.join(CONFIG_DIR, "deny.txt")
STOP_FILE = os.path.join(CONFIG_DIR, "STOP")
LOG_FILE = os.path.join(STATE_DIR, "log.jsonl")


def ensure_dirs():
    for d in (BIN_DIR, DATA_DIR, CONFIG_DIR, STATE_DIR):
        os.makedirs(d, exist_ok=True)


def read_mode():
    try:
        with open(MODE_FILE) as f:
            return f.read().strip().splitlines()[0].strip() or "shadow"
    except Exception:
        return "shadow"
