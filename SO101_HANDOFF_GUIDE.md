# SO-101 Robot Arm Handoff Guide

A complete, self-contained guide to get the SO-101 (leader + follower) teleoperating on a fresh computer. Readable by both a human builder and a fresh Claude Code session.

---

## 0 — For Claude reading this doc

If you are a Claude Code agent assisting the user with this setup, here is the context:

- The user has **two physical SO-101 robot arms** (a leader and a follower), already mechanically assembled, with motor IDs already programmed into each motor's EEPROM (so motor 1 = shoulder_pan, motor 2 = shoulder_lift, etc., on both arms).
- They are on a **fresh computer** (most likely macOS; Linux notes included where they differ).
- Your job is to walk them from "nothing installed" to "teleop working, follower mirrors leader in real time."
- **Calibration JSON files do NOT transfer between machines** — each computer needs to calibrate the arms locally because calibration captures the arm's joint range and zero position relative to that specific assembly. So expect to run `lerobot-calibrate` on this fresh machine even if the arms were previously calibrated elsewhere.
- **USB port strings are unique per controller board** but persistent on a given Mac. Once discovered with `lerobot-find-port`, they don't change across reboots.
- Follow this doc top-to-bottom. Each section ends with a success criterion you can verify before moving on. Sections 7+ are troubleshooting — only consult those if a step fails.

---

## 1 — Hardware checklist

Before starting, confirm the user has all of this in front of them:

- [ ] **2× SO-101 arms** (1 leader [small], 1 follower [larger]) — mechanically assembled
- [ ] **2× controller boards** (Waveshare ST3215 Servo Bus Adapter, USB-C + barrel jack)
- [ ] **2× 12V power supplies** (5A minimum; 10A+ recommended for reliable operation)
- [ ] **2× USB-C cables** (data-capable, not charge-only)
- [ ] **12× motors total**, already daisy-chained on each arm:
  - Follower: 6 motors, all high-torque (typically labeled "30HM" or rated 30 kg·cm)
  - Leader: 6 motors, mix of torque ratings (or all "10HM" in the 6+6 kit variant)
- [ ] **A Mac or Linux laptop** with at least 2 USB-C ports (or a USB-C hub)
- [ ] **Internet connection** for downloading software

If any are missing, stop and address that before proceeding.

---

## 2 — Software installation

### 2.1 — Install `uv` (Python package manager)

We use `uv` rather than `pip` for cleaner reproducible installs.

**macOS / Linux:**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then close and reopen your terminal (or `source ~/.zshrc`) so the new `uv` binary is on your PATH.

**Verify:**
```bash
uv --version
```
Should print something like `uv 0.10.7` or later.

### 2.2 — Choose a working directory

Pick a place to put the project. Suggested:
```bash
mkdir -p ~/Documents/so101
cd ~/Documents/so101
```

All commands below assume you're in this directory unless noted otherwise.

### 2.3 — Clone LeRobot

```bash
git clone https://github.com/huggingface/lerobot.git
cd lerobot
```

### 2.4 — Create the Python environment and install LeRobot with the Feetech servo extra

```bash
uv venv --python 3.12
uv sync --locked --extra feetech
```

This installs Python 3.12, PyTorch, the LeRobot library, and the Feetech servo SDK that talks to the STS3215 motors. **Takes 5-15 minutes** depending on connection speed (downloads ~2 GB of dependencies).

### 2.5 — Clone the SO-101 reference repo (optional but useful)

Provides the STL files, URDF for kinematics, and assembly docs:
```bash
cd ..
git clone --depth 1 https://github.com/TheRobotStudio/SO-ARM100.git
cd lerobot
```

### 2.6 — Verify the install

```bash
uv run python -c "import lerobot, scservo_sdk; print('lerobot version:', getattr(lerobot, '__version__', 'unknown'))"
```
Expected: `lerobot version: 0.5.2` (or similar) and no import errors.

```bash
ls .venv/bin | grep ^lerobot
```
Expected output (these are the CLI entry points):
```
lerobot-calibrate
lerobot-find-port
lerobot-find-joint-limits
lerobot-record
lerobot-setup-motors
lerobot-teleoperate
lerobot-train
...
```

**Success criterion**: `uv run lerobot-find-port --help` runs without error.

---

## 3 — Wire up the hardware

Each arm is **electrically independent** — its own controller board, power supply, motor chain, and USB connection. They communicate only through the computer in software, not directly.

For **each arm** (follower and leader):

1. **Verify the daisy chain is wired** from motor 6 (gripper) → motor 5 → 4 → 3 → 2 → 1 (shoulder_pan) → controller board. Each cable is a 3-pin servo cable. Both ports on every motor are electrically equivalent; the chain just needs to form an unbroken path.
2. **Plug the barrel jack** from the 12V power supply into the controller board.
3. **Verify Waveshare board jumpers** — there are two tiny jumpers near the USB-C port. **Both must be set to channel B (USB mode)**, not channel A (TTL). This is the #1 cause of "script can't see motors" errors.
4. **Plug the power supply into the wall** — motors should power up. The controller board's own LED should light up.
5. **Plug the USB-C from controller board to your computer.**

Repeat for the second arm. Now both arms are plugged into your computer simultaneously.

### Sanity check: motors are powered

Try gently rotating the gripper-end motor's output shaft on each arm:
- **Powered correctly**: shaft resists with firm holding torque (motor is actively holding position)
- **Not powered**: shaft spins freely with almost no resistance → check the barrel jack and wall outlet

---

## 4 — Find the USB ports for each arm

Each controller board has a unique serial number, so each appears at a different `/dev/tty.usbmodemXXXXX` path on your computer.

```bash
cd ~/Documents/so101/lerobot
uv run lerobot-find-port
```

The script will:
1. List all currently visible USB serial devices
2. Prompt you to unplug ONE of them
3. After you unplug + press Enter, identify which path disappeared (= the one you unplugged)
4. Tell you to replug

**Run this twice — once per arm:**
- First run: unplug the **follower** when prompted → note its port string
- Second run: unplug the **leader** when prompted → note its port string

**Linux note:** Ports look like `/dev/ttyACM0` and `/dev/ttyACM1` instead of `/dev/tty.usbmodem*`. If you get permission errors, run:
```bash
sudo chmod 666 /dev/ttyACM0 /dev/ttyACM1
```

### Save the ports as environment variables

This saves you typing the long paths in every command:

```bash
echo "export SO101_FOLLOWER_PORT=<paste-follower-port-here>" >> ~/.zshrc
echo "export SO101_LEADER_PORT=<paste-leader-port-here>" >> ~/.zshrc
source ~/.zshrc
```

Replace `<paste-follower-port-here>` with the actual string (e.g., `/dev/tty.usbmodem5C4C1247521`).

**Verify:**
```bash
echo $SO101_FOLLOWER_PORT
echo $SO101_LEADER_PORT
```

Both should print non-empty paths.

**Success criterion**: env vars are set and contain valid `/dev/tty.usbmodem*` (Mac) or `/dev/ttyACM*` (Linux) paths.

---

## 5 — Calibrate both arms

Calibration records each joint's full range of motion and its zero position. It's **per-machine** — even if the arms were calibrated elsewhere, you must redo it here because the JSON files live in `~/.cache/huggingface/lerobot/calibration/` on your local disk.

### 5.1 — Calibrate the follower (~5 minutes)

Position the follower arm in a roughly neutral pose — joints near the middle of their travel, gripper half-open.

```bash
uv run lerobot-calibrate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower
```

(You can name the ID anything — `my_follower` is just convention. Use a consistent name across calibrate/teleop/record commands.)

Follow the on-screen prompts:
1. **"Move to the middle of its range"** — center each joint roughly. Press Enter.
2. **"Move each joint through its full range"** — slowly rotate every joint from one end-stop to the other, several times. Cover all 6 joints. Press Enter when done.

Saves calibration JSON to `~/.cache/huggingface/lerobot/calibration/robots/so101_follower/my_follower.json`.

### 5.2 — Calibrate the leader (~5 minutes)

Same flow, but for the leader — note the **different command flags** (`--teleop.*` instead of `--robot.*`):

```bash
uv run lerobot-calibrate --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader
```

Follow the same on-screen prompts.

**Success criterion**: both commands complete without errors and the JSON files exist:
```bash
ls ~/.cache/huggingface/lerobot/calibration/robots/so101_follower/
ls ~/.cache/huggingface/lerobot/calibration/teleoperators/so101_leader/
```

---

## 6 — Run teleoperation

The moment of truth. Both arms connected, both calibrated, run:

```bash
uv run lerobot-teleoperate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader
```

**(Run this all on one line. Do not use `\` line continuations unless you're certain there's no trailing whitespace after each `\` — trailing whitespace breaks the multi-line invocation in subtle ways.)**

### What you should see / feel

1. Both arms come to a holding pose (motors energized).
2. Terminal prints something like `Teleop loop time: 16.67ms (60 Hz)` repeatedly.
3. **Move the leader arm by hand** — the follower mirrors the motion within ~50ms.
4. **Squeeze the leader's gripper trigger** — the follower's jaw closes correspondingly.
5. All 6 joints (shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll, gripper) should respond.

### To stop

Press **`Ctrl+C`**. Both arms release torque and the command exits cleanly.

### Lower FPS for reliability

If teleop crashes intermittently (especially under aggressive motion), drop the polling rate:

```bash
uv run lerobot-teleoperate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader --fps=30
```

At `--fps=30` or `--fps=10`, the bus has more headroom and most intermittent failures disappear. See troubleshooting section 7.5 below.

**Success criterion**: stable teleop for several minutes of smooth motion, all 6 joints mirroring correctly.

---

## 7 — Troubleshooting (lessons we learned the hard way)

### 7.1 — `command not found: lerobot-calibrate` (and similar)

The LeRobot CLI lives inside the project's `.venv/bin/`, not your global PATH.

**Fix:** Prefix every command with `uv run`:
```bash
uv run lerobot-calibrate ...
```

Alternative: activate the venv with `source .venv/bin/activate` (then commands work without the prefix until you `deactivate`).

### 7.2 — "Unrecognized arguments:  " (with trailing spaces)

When using `\` line continuations, **any whitespace after the `\`** breaks the line continuation. The shell ends the command at that point and passes the rest as garbage arguments.

**Fix:** Run the command on a single line, OR strictly verify nothing follows the `\` (not even a single space).

### 7.3 — "No status packet!" / motors not responding (during connection)

The bus is silent — one or more motors aren't responding.

**Diagnose, in order:**
1. **Power supply not plugged in.** The barrel jack must be in BOTH the controller board AND a powered wall outlet. USB alone provides logic power but not motor power.
2. **Waveshare board jumpers on wrong channel.** Both jumpers must be on **channel B**, not A.
3. **A 3-pin cable not fully seated.** Pop each one out and reseat firmly. They take a deliberate click.
4. **Trunk cable (motor 1 → board) is loose.** This single cable feeds the entire chain — if it loses contact, all 6 motors disappear at once.

### 7.4 — "Incorrect status packet!" (corrupted data mid-run)

Different from "No status packet" — data IS coming back, but garbled.

**Most likely cause:** Power supply brownout under load. When multiple motors accelerate or you try to "fight" the arm physically, current spikes can exceed a 5A PSU's capacity, dropping voltage below the motor's operating threshold.

**Fixes (in order of effort):**
1. **Use the arm gently.** The follower isn't designed to physically resist human force.
2. **Lower the FPS** to `--fps=30` or `--fps=10` to reduce bus traffic and average current.
3. **Upgrade to a 12V 10A or 12A power supply** (~$15-20 on Amazon). Search "12V 10A power supply 5.5x2.1mm barrel". This eliminates the issue permanently.

### 7.5 — Teleop runs at 10 Hz fine but crashes at 60 Hz

Classic symptom of PSU undersizing. The bus + motors can handle 6 motors at 10 Hz polling, but the inrush + sustained current at 60 Hz exceeds the 5A PSU's headroom.

**Solution:** Get the bigger PSU OR stay at `--fps=30` (which is plenty fast for smooth teleop and most ML applications).

### 7.6 — A joint moves the wrong direction during teleop

The motor's drive direction is inverted in the calibration data.

**Workarounds:**
- Open the affected arm's calibration JSON in `~/.cache/huggingface/lerobot/calibration/...` and flip the sign of that joint's `drive_mode` value.
- Or recalibrate, paying attention to the direction of each sweep.

### 7.7 — A joint won't move during sweep (calibration step)

The motor horn was installed at a wrong rotational position, so the mechanical end-stop hits before the motor's software range.

**Fix:** Stop calibration. Disassemble that joint. Lift the motor horn, rotate by one spline tooth (~14° at a time), reseat, retighten. Try again.

### 7.8 — Motor horn won't seat fully (during assembly)

The horn's spline grooves aren't aligned with the motor shaft's teeth.

**Technique:** Press straight down and **slowly rotate the horn** ~5-15° in each direction until you feel it suddenly drop. It should sit flat against the shoulder of the motor shaft with no gap. Never force it — forcing strips POM (plastic) horns permanently.

For aluminum horns: warm them in hot tap water for 2 minutes before installing (thermal expansion makes them slide on, then they shrink onto the spline as they cool).

### 7.9 — "Failed to write 'Torque_Enable' on id_=X" (during script exit)

Cleanup error after the primary failure. The script tries to politely turn off motor torque before exiting, but the bus is already dead from whatever caused the primary error. Cosmetic — fix the primary error and this disappears.

### 7.10 — `find-joint-limits` requires more than I thought

`lerobot-find-joint-limits` is **not** a passive bus health check. It connects both arms, requires a URDF path, and records joint+gripper bounds for 30+ seconds. Use it to characterize the workspace, NOT to test connectivity.

For a quick "is the bus alive" check, use `lerobot-calibrate ...` and Ctrl+C as soon as it shows the first prompt (the calibration JSON only writes after full completion).

---

## 8 — Reference: motor ID convention

These are universal across SO-101 builds — same on follower and leader:

| Motor ID | Joint name | What it does |
|---|---|---|
| 1 | `shoulder_pan` | Rotates the entire arm at the base |
| 2 | `shoulder_lift` | Raises/lowers the upper arm |
| 3 | `elbow_flex` | Bends the forearm |
| 4 | `wrist_flex` | Bends the wrist up/down |
| 5 | `wrist_roll` | Rolls the gripper rotationally |
| 6 | `gripper` | Opens/closes the gripper |

Motor IDs are stored in each motor's EEPROM and persist forever. If a motor doesn't respond at its expected ID, you can re-run `lerobot-setup-motors` to reprogram it (advanced — only if you've replaced a motor).

---

## 9 — Reference: command cheat sheet

Once env vars are set, these are the daily-use commands:

```bash
# Always start in the lerobot directory
cd ~/Documents/so101/lerobot

# Connectivity check (Ctrl+C at first prompt)
uv run lerobot-calibrate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower

# Calibrate follower
uv run lerobot-calibrate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower

# Calibrate leader
uv run lerobot-calibrate --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader

# Teleop (60 Hz, reduce with --fps=30 if needed)
uv run lerobot-teleoperate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader

# Teleop with live visualization (Rerun window)
uv run lerobot-teleoperate --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader --display_data=true
```

---

## 10 — What's next (after teleop works)

You now have a working teleoperated robot. Common next steps:

### Record a dataset
Capture episodes of you teleoperating through a task, for training:
```bash
uv run lerobot-record \
  --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower \
  --teleop.type=so101_leader --teleop.port=$SO101_LEADER_PORT --teleop.id=my_leader \
  --robot.cameras="{ front: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" \
  --dataset.repo_id=YOUR_HF_USERNAME/my_task \
  --dataset.single_task="pick up a block" \
  --dataset.num_episodes=20
```
(Requires a webcam and a Hugging Face account.)

### Train a policy
After collecting a dataset, train an ACT or Diffusion policy that maps observations → actions:
```bash
uv run lerobot-train \
  --dataset.repo_id=YOUR_HF_USERNAME/my_task \
  --policy.type=act \
  --policy.device=mps \
  --output_dir=outputs/train/act_my_task
```
On Apple Silicon, use `--policy.device=mps`. On Linux+CUDA, use `--policy.device=cuda`.

### Run the trained policy autonomously
```bash
uv run lerobot-record \
  --robot.type=so101_follower --robot.port=$SO101_FOLLOWER_PORT --robot.id=my_follower \
  --robot.cameras="{ front: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" \
  --dataset.repo_id=YOUR_HF_USERNAME/eval_my_task \
  --dataset.single_task="pick up a block" \
  --dataset.num_episodes=5 \
  --policy.path=YOUR_HF_USERNAME/act_my_task
```

The follower now acts on its own, no leader required.

---

## 11 — Glossary

- **STS3215** — The Feetech smart servo used in the SO-101. 25-tooth spline, 12V or 7.4V variants, smart serial bus with built-in encoder.
- **Daisy chain** — One serial bus shared by all 6 motors on an arm. Cables connect motor to motor in sequence; the last cable connects to the controller board.
- **Spline** — The toothed mechanical interface between the motor shaft and the horn. 25 teeth means 25 possible install rotations.
- **Motor horn** — The disc that attaches to the motor's output shaft and provides screw holes for attaching printed arm parts.
- **Calibration JSON** — Local file storing each joint's range and zero position for a specific arm assembly. Per-machine, not transferable.
- **PSU brownout** — When a power supply can't deliver enough current and voltage sags below the operating threshold. Causes motors to temporarily reset/disconnect.
- **Leader / Follower** — Leader is the small arm you move by hand to puppet the system. Follower is the large arm that mirrors the leader's motion. Both are physically similar but use different motor gear ratios.

---

## 12 — When in doubt

- **Read the official Hugging Face SO-101 docs** at https://huggingface.co/docs/lerobot/so101 — has photos of every assembly step.
- **Ask in the LeRobot Discord** at https://discord.com/invite/s3KuuzsPFb — active community, many SO-101 builders.
- **GitHub issues for the LeRobot repo** at https://github.com/huggingface/lerobot/issues — searchable history of common issues.
- **GitHub issues for the hardware repo** at https://github.com/TheRobotStudio/SO-ARM100/issues — assembly + STL issues.

---

*Document version: 1.0 — built from a hands-on assembly + teleop session.*
