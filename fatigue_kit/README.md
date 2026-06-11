# SO-101 Gripper Fatigue Test

Cycles the gripper to squeeze a specimen until it breaks, recording video with the
cycle number on every frame.

## Run it
1. Plug in the SO-101 **follower** arm (USB + 12V power).
2. Aim the MacBook's **FaceTime camera** at the gripper.
3. Open Terminal, drag this `fatigue_kit` folder onto the Terminal window to cd into it
   (or `cd` to it), then:
   ```
   bash run.sh
   ```
   - **First run only:** it installs everything (a few minutes, needs internet).
   - A **live video window** opens so you can watch. The test runs until you stop it.
4. To stop: press **q** in the video window (or **Ctrl+C** in Terminal). The gripper
   opens and the video is saved.

## Results
- Videos: `fatigue_runs/` (30-min chunks, `CYCLE N` shown on screen). Scrub to where the
  part breaks and read the cycle number.
- `fatigue_runs/fatigue_log.csv`: per-cycle data. Cycle count resumes if you restart.

## Current squeeze settings (already tuned)
In `fatigue_test.py`, top of file:
- `OPEN_POS = 2096` — most-open point (never opens past this; no pulling).
- `CLOSE_POS = 1940` — squeeze depth (lower = more closed = harder squeeze).
- `TORQUE_LIMIT = 700` — force cap.

To squeeze harder, **lower** `CLOSE_POS` a little (e.g. 1920). To squeeze less, raise it.
Keep the squeeze brief settings as-is — they keep the motor from overheating/tripping.
