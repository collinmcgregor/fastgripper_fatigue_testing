"""SO-101 gripper fatigue test with video recording.

Repeatedly squeezes the gripper (displacement-controlled, torque-capped so it
can't overload) and runs forever until you press Ctrl+C. A webcam records the
whole run to chunked video files with the CURRENT CYCLE NUMBER burned into every
frame -- so to find how many cycles the part survived, open the latest video
chunk, scrub to where it breaks, and read the counter off the frame.

Portable: auto-detects the arm's USB port and the working camera index, so it
runs on a different Mac without edits (have only the FOLLOWER arm plugged in, or
set SO101_FOLLOWER_PORT / the PORT constant).

  uv run python diagnostics/fatigue_test.py
  uv run python diagnostics/fatigue_test.py --port /dev/tty.usbmodemXXXX --camera 0

Stop with Ctrl+C: the gripper opens, torque releases, video finalizes.
"""
import argparse, csv, glob, os, signal, threading, time
from datetime import datetime
from lerobot.motors.feetech import FeetechMotorsBus

# ===================== CONFIG -- EDIT THESE ==============================
PORT         = None    # None = auto-detect; or e.g. "/dev/tty.usbmodemXXXX"
MOTOR_ID     = 6       # gripper

OPEN_POS     = 2096    # most-OPEN point (hand-set, part unstressed); never go above
CLOSE_POS    = 1940    # squeeze: jaws CLOSE = LOWER steps; reaches ~2033, load ~343
TORQUE_LIMIT = 700     # 0-1000 force cap; firm squeeze, no overload at this depth

ACCEL        = 20      # gentle accel (0-254)
GOAL_VEL     = 1000    # fast moves so the brief squeeze reaches depth in time
# COMPRESSION-ONLY cycle. Jaws close by DECREASING position, so CLOSE_POS < OPEN_POS.
# It starts at the open point (2096, part unstressed) and squeezes DOWN to CLOSE_POS,
# never going above 2096 (no pulling/tension on the part). The servo's overload
# protection trips after ~2s of sustained load, so the SQUEEZE must be brief; the
# open point has ~0 load so it resets that timer each cycle.
DWELL_CLOSED_S = 0.1   # hold at close -- keep total time-at-depth well under ~2s
DWELL_OPEN_S   = 0.6   # hold at open -- lets it return fully to ~2096
SETTLE_S       = 0.1   # settle before measuring at close
MOVE_TIMEOUT_S = 0.6   # endpoints unreachable (part resists); drive by time
REACH_TOL      = 10    # tiny; force full-timeout drive so each stroke actually moves

# thermal safety (auto-pause to cool, then resumes -- does NOT end the test)
TEMP_PAUSE_C  = 60
TEMP_RESUME_C = 48

# video recording
RECORD_VIDEO   = True
SHOW_PREVIEW   = True   # live on-screen window while recording (press q to stop)
CAMERA_INDEX   = None   # explicit index override (None = pick by name below)
CAMERA_NAME    = "FaceTime"  # substring to match a camera name (None = first non-phone)
CAMERA_EXCLUDE = ["iphone", "phone", "continuity", "ipad"]  # never open these
VIDEO_W, VIDEO_H = 1280, 720
VIDEO_FPS      = 10              # recording fps (low -> manageable file size)
SEGMENT_MIN    = 30             # minutes per video chunk (0 = one big file)
OUT_DIR        = os.path.join(os.path.dirname(__file__), "fatigue_runs")
# ========================================================================

# registers (STS3215)
TORQUE_ENABLE, A_ACCEL, GOAL_POS, A_GOALVEL, A_TORQLIM = 40, 41, 42, 46, 48
PRES_POS, PRES_LOAD, PRES_TEMP, STATUS, PRES_CUR = 56, 60, 63, 65, 69
MIN_LIM, MAX_LIM = 9, 11

ap = argparse.ArgumentParser()
ap.add_argument("--port", default=PORT)
ap.add_argument("--camera", type=int, default=CAMERA_INDEX)
ap.add_argument("--no-video", action="store_true")
args = ap.parse_args()

# ---- shared state for the recorder thread ----
state = {"cycle": 0, "temp": None, "status": None, "phase": "init",
         "t0": time.time(), "stop": False}
state_lock = threading.Lock()


def find_port(motor_id):
    """Find the USB port whose bus has `motor_id` (individual ping, no broadcast)."""
    if args.port:
        return args.port
    env = os.environ.get("SO101_FOLLOWER_PORT")
    cands = sorted(set(glob.glob("/dev/tty.usbmodem*") + glob.glob("/dev/tty.usbserial*")))
    if env:
        cands = [env] + [c for c in cands if c != env]
    hits = []
    for p in cands:
        try:
            b = FeetechMotorsBus(p, {}); b._connect(handshake=False); b.set_baudrate(1_000_000)
            ok = any(b.packet_handler.ping(b.port_handler, motor_id)[1] == 0 for _ in range(3))
            b.port_handler.closePort()
            if ok:
                hits.append(p)
        except Exception:
            pass
    if not hits:
        raise SystemExit("No arm with the gripper motor found. Plug it in or set --port.")
    if len(hits) > 1 and not env:
        raise SystemExit(f"Multiple arms respond ({hits}). Set SO101_FOLLOWER_PORT or --port.")
    return hits[0]


# =========================== camera selection ===========================
def list_macos_cameras():
    """Ordered camera names from system_profiler (index == this order on macOS)."""
    import subprocess
    try:
        out = subprocess.run(["system_profiler", "SPCameraDataType"],
                             capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    names = []
    for line in out.splitlines():
        s = line.strip()
        if (s.endswith(":") and s != "Camera:"
                and not s.startswith("Model ID") and not s.startswith("Unique ID")):
            names.append(s[:-1])
    return names


def choose_camera_index():
    if args.camera is not None:
        return args.camera, f"index {args.camera} (CLI)"
    if CAMERA_INDEX is not None:
        return CAMERA_INDEX, f"index {CAMERA_INDEX} (config)"
    names = list_macos_cameras()
    pick = None
    for i, nm in enumerate(names):
        low = nm.lower()
        if CAMERA_NAME and CAMERA_NAME.lower() in low:
            return i, f"index {i} '{nm}' (name match)"
        if any(x in low for x in CAMERA_EXCLUDE):
            continue
        if pick is None:
            pick = (i, f"index {i} '{nm}' (first non-phone)")
    return pick if pick else (0, "index 0 (fallback)")


# =========================== recorder thread ============================
def recorder():
    import cv2
    idx, why = choose_camera_index()
    print(f"[video] using camera {why}; skipping phone/Continuity cameras.")
    cap = cv2.VideoCapture(idx)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, VIDEO_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, VIDEO_H)
    os.makedirs(OUT_DIR, exist_ok=True)
    run_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    print(f"[video] camera index {idx} -> {OUT_DIR}/fatigue_{run_stamp}_partNN.mp4")

    writer = None
    seg_idx = 0
    seg_start = time.time()
    period = 1.0 / VIDEO_FPS

    def open_seg():
        nonlocal writer, seg_idx, seg_start
        if writer is not None:
            writer.release()
        path = os.path.join(OUT_DIR, f"fatigue_{run_stamp}_part{seg_idx:03d}.mp4")
        writer = cv2.VideoWriter(path, fourcc, VIDEO_FPS, (VIDEO_W, VIDEO_H))
        seg_start = time.time()
        seg_idx += 1
        print(f"[video] writing {path}")

    open_seg()
    next_frame = time.time()
    while not state["stop"]:
        ok, frame = cap.read()
        if not ok or frame is None:
            time.sleep(0.05); continue
        frame = cv2.resize(frame, (VIDEO_W, VIDEO_H))
        with state_lock:
            cyc, temp, ph = state["cycle"], state["temp"], state["phase"]
            elapsed = time.time() - state["t0"]
        hh = int(elapsed // 3600); mm = int((elapsed % 3600) // 60); ss = int(elapsed % 60)
        wall = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # big cycle counter + info bar
        cv2.rectangle(frame, (0, 0), (VIDEO_W, 78), (0, 0, 0), -1)
        cv2.putText(frame, f"CYCLE {cyc}", (15, 55),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.7, (0, 255, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, f"{hh:02d}:{mm:02d}:{ss:02d}  {wall}  {ph}  temp={temp}C",
                    (430, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        writer.write(frame)
        # live on-screen preview (must run on the main thread on macOS)
        if SHOW_PREVIEW:
            try:
                cv2.imshow("SO-101 fatigue (press q to stop)", frame)
                if (cv2.waitKey(1) & 0xFF) == ord("q"):
                    state["stop"] = True
            except Exception:
                pass  # no display available -> keep recording to file
        # segment rollover
        if SEGMENT_MIN and (time.time() - seg_start) >= SEGMENT_MIN * 60:
            open_seg()
        # pace to target fps
        next_frame += period
        sleep = next_frame - time.time()
        if sleep > 0:
            time.sleep(sleep)
        else:
            next_frame = time.time()
    if writer is not None:
        writer.release()
    cap.release()
    if SHOW_PREVIEW:
        try: cv2.destroyAllWindows()
        except Exception: pass
    print("[video] recording finalized.")


# ============================= motor loop ===============================
def main():
    port = find_port(MOTOR_ID)
    print(f"Using arm port: {port}")
    b = FeetechMotorsBus(port, {}); b._connect(handshake=False); b.set_baudrate(1_000_000)
    ph, po = b.packet_handler, b.port_handler

    def _read(fn, a, n=3):
        for _ in range(n):
            v, c, e = fn(po, MOTOR_ID, a)
            if c == 0:
                return v
        return None
    r1 = lambda a: _read(ph.read1ByteTxRx, a)
    r2 = lambda a: _read(ph.read2ByteTxRx, a)
    w1 = lambda a, v: ph.write1ByteTxRx(po, MOTOR_ID, a, v)
    w2 = lambda a, v: ph.write2ByteTxRx(po, MOTOR_ID, a, v)
    load_mag = lambda: (r2(PRES_LOAD) & 0x3FF) if r2(PRES_LOAD) is not None else None

    def move_and_wait(target):
        target = max(0, min(4095, target))
        w2(GOAL_POS, target)
        t = time.time()
        while time.time() - t < MOVE_TIMEOUT_S:
            p = r2(PRES_POS)
            if p is not None and abs(p - target) <= REACH_TOL:
                return p
            time.sleep(0.03)
        return r2(PRES_POS)

    # sanity-check the configured stroke against the motor's real limits
    lo, hi = r2(MIN_LIM), r2(MAX_LIM)
    if lo is not None and hi is not None:
        for nm, v in (("OPEN_POS", OPEN_POS), ("CLOSE_POS", CLOSE_POS)):
            if not (lo <= v <= hi):
                print(f"  WARNING: {nm}={v} is outside motor limits [{lo},{hi}] -- will be clamped.")

    # CSV (resume cycle count if a prior log exists)
    os.makedirs(OUT_DIR, exist_ok=True)
    csv_path = os.path.join(OUT_DIR, "fatigue_log.csv")
    start_cycle = 0
    if os.path.exists(csv_path):
        with open(csv_path) as f:
            for row in csv.DictReader(f):
                try: start_cycle = int(row["cycle"])
                except (KeyError, ValueError): pass
    new = not os.path.exists(csv_path)
    fh = open(csv_path, "a", newline=""); wr = csv.writer(fh)
    if new:
        wr.writerow(["cycle", "iso_time", "elapsed_s", "closed_pos",
                     "closed_load", "closed_current", "open_pos",
                     "temp_c", "status", "note"])

    # one-time motor setup
    w2(A_TORQLIM, TORQUE_LIMIT); w1(A_ACCEL, ACCEL); w2(A_GOALVEL, GOAL_VEL)
    w1(TORQUE_ENABLE, 1)
    move_and_wait(OPEN_POS); time.sleep(0.4)
    print(f"Running until Ctrl+C. OPEN={OPEN_POS} CLOSE={CLOSE_POS} "
          f"torque_lim={TORQUE_LIMIT}. Resuming at cycle {start_cycle+1}.")

    cycle = start_cycle
    while not state["stop"]:
        cycle += 1
        with state_lock: state["cycle"] = cycle; state["phase"] = "squeeze"
        move_and_wait(CLOSE_POS)
        time.sleep(SETTLE_S)
        c_pos, c_load, c_cur, status = r2(PRES_POS), load_mag(), r2(PRES_CUR), r1(STATUS)
        time.sleep(DWELL_CLOSED_S)

        with state_lock: state["phase"] = "release"
        move_and_wait(OPEN_POS)
        time.sleep(DWELL_OPEN_S)
        o_pos, temp = r2(PRES_POS), r1(PRES_TEMP)
        with state_lock: state["temp"] = temp; state["status"] = status

        note = ""
        # clear a latched overload alarm if it self-recovered; flag if persistent
        if status is not None and (status & 0x20):
            note = "overload_flag"

        wr.writerow([cycle, datetime.now().isoformat(timespec="seconds"),
                     round(time.time() - state["t0"], 1), c_pos, c_load, c_cur,
                     o_pos, temp, status, note]); fh.flush()
        if cycle % 25 == 0 or note:
            print(f"  cycle {cycle}: closed_pos={c_pos} load={c_load} "
                  f"cur={c_cur} temp={temp}C {note}")

        # thermal auto-pause (keeps the run going, just cools first)
        if temp is not None and temp >= TEMP_PAUSE_C:
            print(f"  [thermal] {temp}C >= {TEMP_PAUSE_C}C -- cooling...")
            with state_lock: state["phase"] = "cooling"
            w1(TORQUE_ENABLE, 0)
            while not state["stop"]:
                t = r1(PRES_TEMP)
                if t is not None and t <= TEMP_RESUME_C: break
                time.sleep(10)
            w2(A_TORQLIM, TORQUE_LIMIT); w1(TORQUE_ENABLE, 1)

    # clean shutdown
    try:
        w2(GOAL_POS, OPEN_POS); time.sleep(0.4); w1(TORQUE_ENABLE, 0)
    finally:
        po.closePort()
    fh.close()
    print(f"Stopped at cycle {cycle}. Gripper opened, torque released.")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, lambda *_: state.__setitem__("stop", True))
    if RECORD_VIDEO and not args.no_video:
        # On macOS the live preview window MUST run on the main thread, so the
        # recorder owns the main thread and the motor loop runs in the background.
        def _run_motor():
            try: main()
            finally: state["stop"] = True   # stop preview if motor ends/errors
        motor = threading.Thread(target=_run_motor, daemon=True); motor.start()
        try:
            recorder()
        finally:
            state["stop"] = True
            motor.join(timeout=15)
    else:
        # no video -> motor loop owns the main thread (clean Ctrl+C handling)
        main()
