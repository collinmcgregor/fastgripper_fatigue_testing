#!/usr/bin/env bash
# Seamless installer + runner for the SO-101 gripper fatigue test.
#
#   First run : installs uv + lerobot (pinned, known-good) + opencv into ./lerobot/.venv
#   Every run after: detects the install and launches immediately (no re-setup).
#
# Usage:
#   ./run.sh                          # run the fatigue test (records FaceTime video)
#   ./run.sh jog read                 # find OPEN position (move gripper by hand)
#   ./run.sh jog go 2700 --torque 400 # drive to a CLOSE candidate and read load
#   ./run.sh install                  # just set everything up, don't run
#
# Requirements: macOS with internet (first run only), the SO-101 FOLLOWER arm
# plugged in and powered. No manual lerobot setup needed.
set -euo pipefail

LEROBOT_COMMIT="d1b1c5c8cff5e1f637495e1667a1d6c7c5258f3b"   # pinned == lerobot 0.5.2
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LEROBOT="$DIR/lerobot"
VENV_PY="$LEROBOT/.venv/bin/python"

log(){ printf '\033[1;36m[run]\033[0m %s\n' "$*"; }

# 0) git (needed once to fetch lerobot). On a fresh Mac this triggers the
#    Xcode Command Line Tools installer popup -- click "Install", then re-run.
if ! command -v git >/dev/null 2>&1; then
  log "git not found -- triggering the macOS Command Line Tools installer."
  log "Click 'Install' in the popup, wait for it to finish, then run ./run.sh again."
  xcode-select --install 2>/dev/null || true
  exit 1
fi

# 1) uv (Python package manager)
if ! command -v uv >/dev/null 2>&1; then
  log "installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

# 2) lerobot source (skip git-lfs entirely; we don't need the media files)
if [ ! -d "$LEROBOT/.git" ]; then
  log "cloning lerobot (pinned ${LEROBOT_COMMIT:0:8})..."
  GIT_LFS_SKIP_SMUDGE=1 git -c filter.lfs.smudge=cat -c filter.lfs.clean=cat \
      -c filter.lfs.process= -c filter.lfs.required=false \
      clone https://github.com/huggingface/lerobot.git "$LEROBOT"
  git -C "$LEROBOT" -c advice.detachedHead=false checkout "$LEROBOT_COMMIT"
fi

# 3) python env + deps (idempotent; only runs if the import check fails)
if ! { [ -x "$VENV_PY" ] && "$VENV_PY" -c "import lerobot.motors.feetech, cv2" >/dev/null 2>&1; }; then
  log "installing python env + lerobot + opencv (first-time, a few minutes)..."
  ( cd "$LEROBOT"
    [ -d .venv ] || uv venv --python 3.12
    uv sync --locked --extra feetech
    "$VENV_PY" -c "import cv2" >/dev/null 2>&1 || uv pip install opencv-python )
  log "setup complete."
fi

# 4) dispatch
cmd="${1:-test}"; shift || true
case "$cmd" in
  install) log "ready. run ./run.sh to start the test." ;;
  jog)     exec "$VENV_PY" "$DIR/gripper_setup.py" "$@" ;;
  test)    exec "$VENV_PY" "$DIR/fatigue_test.py" "$@" ;;
  *)       exec "$VENV_PY" "$DIR/fatigue_test.py" "$cmd" "$@" ;;
esac
