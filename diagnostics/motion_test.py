"""Gentle single-motor motion test for the SO-101.

Proves an arm physically moves and the servo bus is solid under real motion
commands (not just pings). Reads present position, oscillates the chosen motor
a small amount around it at low speed, and reads position back to confirm
movement. Defaults to the FOLLOWER gripper (motor 6) -- the safest joint.

Usage:
    uv run python diagnostics/motion_test.py [PORT] [MOTOR_ID] [AMPLITUDE] [CYCLES]
"""
import sys, time
from lerobot.motors.feetech import FeetechMotorsBus

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/tty.usbmodem5C4C1247521"  # follower
MID = int(sys.argv[2]) if len(sys.argv) > 2 else 6      # gripper
AMP = int(sys.argv[3]) if len(sys.argv) > 3 else 200    # steps (~17.6 deg)
CYCLES = int(sys.argv[4]) if len(sys.argv) > 4 else 3

# register map (STS3215, from lerobot feetech tables)
TORQUE_ENABLE, ACCEL, GOAL_POS, GOAL_VEL, PRES_POS = 40, 41, 42, 46, 56

b = FeetechMotorsBus(PORT, {}); b._connect(handshake=False); b.set_baudrate(1_000_000)
ph, po = b.packet_handler, b.port_handler

def r2(a):
    v, c, e = ph.read2ByteTxRx(po, MID, a); return v if c == 0 else None

start = r2(PRES_POS)
print(f"port={PORT} motor={MID}  start position={start}")
if start is None:
    print("ERROR: motor did not respond; aborting."); sys.exit(1)

ph.write1ByteTxRx(po, MID, ACCEL, 20)     # gentle acceleration
ph.write2ByteTxRx(po, MID, GOAL_VEL, 300) # gentle speed
ph.write1ByteTxRx(po, MID, TORQUE_ENABLE, 1)

lo = max(50, start - AMP)
hi = min(4045, start + AMP)
targets = []
for _ in range(CYCLES):
    targets += [lo, hi]
targets += [start]  # return home

ok = 0
for tgt in targets:
    ph.write2ByteTxRx(po, MID, GOAL_POS, tgt)
    time.sleep(1.2)
    pos = r2(PRES_POS)
    moved = pos is not None and abs(pos - tgt) < 60
    ok += moved
    print(f"  commanded {tgt:4d} -> present {pos}  {'OK' if moved else '..'}")

time.sleep(0.3)
ph.write1ByteTxRx(po, MID, TORQUE_ENABLE, 0)  # release torque
po.closePort()
print(f"done; {ok}/{len(targets)} targets reached. torque released.")
