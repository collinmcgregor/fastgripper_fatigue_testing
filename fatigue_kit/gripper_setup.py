"""Interactively dial in OPEN / CLOSE gripper positions for fatigue testing.

Run this FIRST, with the flexure/specimen installed in the gripper, to find the
two raw-step positions you'll plug into fatigue_test.py:

  * OPEN  - jaws relaxed, specimen unloaded
  * CLOSE - jaws compressing the specimen by the deflection you want to test
            (must NOT bottom the jaws out / drive into a hard stop)

Two modes:

  # 1) FREE READ - torque off; move the gripper by hand and watch the position.
  uv run python diagnostics/gripper_setup.py read

  # 2) GO - drive to a position with a capped torque, hold, and report the
  #    load/current/temp it takes to hold there. Iterate until the squeeze
  #    looks right, then note that number as CLOSE.
  uv run python diagnostics/gripper_setup.py go 1700
  uv run python diagnostics/gripper_setup.py go 1700 --torque 350

The load/current it reports at a candidate CLOSE position tells you whether the
torque cap is high enough to reach it. Keep current well under stall.
"""
import glob, os, sys, time
from lerobot.motors.feetech import FeetechMotorsBus

PORT = None     # None = auto-detect; or set "/dev/tty.usbmodemXXXX" / pass --port
MID = 6         # gripper


def find_port(motor_id):
    """Find the USB port whose bus has `motor_id` (individual ping, no broadcast)."""
    if "--port" in sys.argv:
        return sys.argv[sys.argv.index("--port") + 1]
    if PORT:
        return PORT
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
        raise SystemExit("No arm with the gripper motor found. Plug it in or pass --port.")
    if len(hits) > 1 and not env:
        raise SystemExit(f"Multiple arms respond ({hits}). Set SO101_FOLLOWER_PORT or --port.")
    return hits[0]


PORT = find_port(MID)
print(f"Using arm port: {PORT}")

# register map (STS3215)
TORQUE_ENABLE, ACCEL, GOAL_POS, GOAL_VEL, TORQUE_LIMIT = 40, 41, 42, 46, 48
PRES_POS, PRES_LOAD, PRES_VOLT, PRES_TEMP, STATUS, PRES_CUR = 56, 60, 62, 63, 65, 69

b = FeetechMotorsBus(PORT, {}); b._connect(handshake=False); b.set_baudrate(1_000_000)
ph, po = b.packet_handler, b.port_handler

def r1(a):
    v, c, e = ph.read1ByteTxRx(po, MID, a); return v if c == 0 else None
def r2(a):
    v, c, e = ph.read2ByteTxRx(po, MID, a); return v if c == 0 else None
def w1(a, v): ph.write1ByteTxRx(po, MID, a, v)
def w2(a, v): ph.write2ByteTxRx(po, MID, a, v)

def snapshot(tag=""):
    pos = r2(PRES_POS)
    load = r2(PRES_LOAD); load = (load & 0x3FF) if load is not None else None
    cur = r2(PRES_CUR)
    temp = r1(PRES_TEMP)
    status = r1(STATUS)
    print(f"  {tag:5s} pos={pos}  load={load}  current={cur}  temp={temp}C  status={status}")
    return pos

mode = sys.argv[1] if len(sys.argv) > 1 else "read"

try:
    if mode == "read":
        w1(TORQUE_ENABLE, 0)  # torque OFF - move by hand
        print("FREE READ mode (torque off). Move the gripper by hand. Ctrl+C to stop.")
        while True:
            snapshot("now")
            time.sleep(0.5)

    elif mode == "go":
        target = int(sys.argv[2])
        torque = 350
        if "--torque" in sys.argv:
            torque = int(sys.argv[sys.argv.index("--torque") + 1])
        target = max(0, min(4095, target))
        print(f"GO mode: target={target}  torque_limit={torque}/1000")
        snapshot("start")
        w2(TORQUE_LIMIT, torque)   # cap force so we cannot overload
        w1(ACCEL, 20)
        w2(GOAL_VEL, 300)
        w1(TORQUE_ENABLE, 1)
        w2(GOAL_POS, target)
        for _ in range(7):         # ~3.5 s, watch it settle/hold
            time.sleep(0.5)
            snapshot("hold")
        print("Holding. Ctrl+C to release. (If it never reaches target, raise --torque.)")
        while True:
            time.sleep(1.0); snapshot("hold")
    else:
        print(__doc__)
finally:
    w1(TORQUE_ENABLE, 0)
    po.closePort()
    print("torque released, port closed.")
