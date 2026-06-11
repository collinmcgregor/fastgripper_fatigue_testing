import time, sys
from lerobot.motors.feetech import FeetechMotorsBus
ports = {"FOLLOWER":"/dev/tty.usbmodem5C4C1247521","LEADER":"/dev/tty.usbmodem5C4C1283031"}
buses={}
for name,p in ports.items():
    try:
        b=FeetechMotorsBus(p,{}); b._connect(handshake=False); b.set_baudrate(1_000_000); buses[name]=b
    except Exception as e:
        print(f"{name}: open FAIL {e}",flush=True)
print("LIVE SCAN @1Mbps — flex one cable/joint at a time and watch IDs change. (~90s)",flush=True)
t0=time.time()
while time.time()-t0 < 90:
    line=[]
    for name,b in buses.items():
        try:
            ids=b.broadcast_ping()
            got=sorted(ids) if ids else []
        except Exception:
            got=["ERR"]
        line.append(f"{name}:{got}")
    print(f"[{time.time()-t0:5.1f}s] "+" | ".join(line),flush=True)
    time.sleep(1.0)
for b in buses.values():
    try: b.port_handler.closePort()
    except: pass
print("=== live scan ended ===",flush=True)
