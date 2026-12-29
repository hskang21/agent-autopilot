#!/bin/sh
# agent-autopilot installer
#
#   curl -fsSL https://raw.githubusercontent.com/hskang21/agent-autopilot/main/install.sh | sh
#
# Clones (or updates) the repo under ~/.local/share/agent-autopilot/repo
# and runs its install.py. Safe to re-run; that is also how you update
# if `aap update` is unavailable. Everything stays under $HOME.
set -eu

REPO_URL="${AGENT_AUTOPILOT_REPO:-https://github.com/hskang21/agent-autopilot.git}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
REPO_DIR="$DATA_HOME/agent-autopilot/repo"

if ! command -v python3 >/dev/null 2>&1; then
    echo "error: python3 not found; install Python 3 first" >&2
    exit 1
fi
if ! command -v git >/dev/null 2>&1; then
    echo "error: git not found; install git first" >&2
    exit 1
fi

if [ -d "$REPO_DIR/.git" ]; then
    echo "updating $REPO_DIR ..."
    git -C "$REPO_DIR" pull --ff-only
else
    echo "cloning $REPO_URL ..."
    mkdir -p "$(dirname "$REPO_DIR")"
    git clone --depth 1 "$REPO_URL" "$REPO_DIR"
fi

python3 "$REPO_DIR/install.py"
