# FastGripper Fatigue Testing

Tools and docs for fatigue-testing the SO-101 gripper and bringing up the arm on a
fresh machine.

## Contents

- **[`SO101_HANDOFF_GUIDE.md`](SO101_HANDOFF_GUIDE.md)** — complete, self-contained guide
  to get the SO-101 (leader + follower) installed, calibrated, and teleoperating on a
  fresh computer. Start here.
- **[`fatigue_kit/`](fatigue_kit/)** — the packaged fatigue test. Cycles the gripper on a
  specimen until it breaks, recording video with the cycle number on each frame. See
  [`fatigue_kit/README.md`](fatigue_kit/README.md) to run it. `fatigue_kit.zip` is a
  zipped copy of this folder for easy sharing.
- **[`diagnostics/`](diagnostics/)** — individual bring-up / diagnostic scripts:
  - `live_scan.py` — live motor bus scan / health check
  - `gripper_setup.py` — gripper setup helper
  - `motion_test.py` — basic motion sanity test
  - `fatigue_test.py` — standalone fatigue test script

## LeRobot

These tools run against [LeRobot](https://github.com/huggingface/lerobot). It is **not**
vendored here — clone it fresh and set up the environment as described in
`SO101_HANDOFF_GUIDE.md` §2.
