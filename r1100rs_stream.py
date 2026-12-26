import socket, struct
import subprocess
import json, os, time, math, threading, urllib.request
from datetime import datetime
from flask import Flask, Response, send_file, request

try:
    from gpiozero import Device, Button, LED
    from gpiozero.pins.lgpio import LGPIOFactory
    Device.pin_factory = LGPIOFactory()
    GPIO_BESCHIKBAAR = True
except Exception:
    GPIO_BESCHIKBAAR = False

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OPSLAG_BESTAND = os.path.join(BASE_DIR, "tellerstand.json"))

def laad_tellerstand():
    if os.path.exists(OPSLAG_BESTAND):
        try:
            with open(OPSLAG_BESTAND, "r") as f: return json.load(f)
        except Exception: pass
    return {"trip_km": 0.0, "odo_km": 68420.0}

opgeslagen = laad_tellerstand()
moto_data = {
    "snelheid": 0.0, "toeren": 0, "versnelling": "N", "olie_temp": 85,
    "buiten_temp": 14.5, "accu": 13.8, "benzine_pct": 75,
    "trip_km": opgeslagen["trip_km"], "odo_km": opgeslagen["odo_km"],
    "neutraal": True, "olie_alarm": False, "abs_alarm": False,
    "dimlicht": False, "grootlicht": False, "remlicht": False,
    "knipper_l": False, "knipper_r": False, "modus": "gpio"
}

pulsen, knoppen, outputs = {"rpm": 0, "spd": 0}, {}, {}
knipper_state = {"kant": None, "tot": 0.0, "vastgehouden": False, "ingedrukt_sinds": 0.0}
GEAR_TABEL = {(0,0,0):"N", (1,0,0):"1", (0,1,0):"2", (1,1,0):"3", (0,0,1):"4", (1,0,1):"5"}

def tel_rpm_puls(): pulsen["rpm"] += 1; moto_data["modus"] = "gpio"
def tel_spd_puls(): pulsen["spd"] += 1; moto_data["modus"] = "gpio"
def _toggle_dimlicht(): moto_data["dimlicht"] = not moto_data["dimlicht"]; moto_data["modus"] = "gpio"
def _toggle_grootlicht(): moto_data["grootlicht"] = not moto_data["grootlicht"]; moto_data["modus"] = "gpio"

def _knipper_indrukken(kant):
    nu = time.time()
    if knipper_state["kant"] == kant:
        knipper_state["kant"], knipper_state["tot"], knipper_state["vastgehouden"] = None, 0.0, False
    else:
        knipper_state["kant"], knipper_state["tot"], knipper_state["vastgehouden"] = kant, nu + 10.0, False
    knipper_state["ingedrukt_sinds"] = nu
    if moto_data["modus"] == "auto":
        moto_data["modus"] = "gpio"

def _knipper_loslaten(kant):
    pass

if GPIO_BESCHIKBAAR:
    try:
        knoppen["rpm"] = Button(17, pull_up=True, bounce_time=0.005)
        knoppen["spd"] = Button(27, pull_up=True, bounce_time=0.005)
        knoppen["rpm"].when_pressed, knoppen["spd"].when_pressed = tel_rpm_puls, tel_spd_puls
        knoppen["g0"] = Button(22, pull_up=True, bounce_time=0.02)
        knoppen["g1"] = Button(23, pull_up=True, bounce_time=0.02)
        knoppen["g2"] = Button(24, pull_up=True, bounce_time=0.02)
        knoppen["olie"] = Button(5, pull_up=True, bounce_time=0.02)
        knoppen["abs"] = Button(6, pull_up=True, bounce_time=0.02)
        knoppen["rem"] = Button(4, pull_up=True, bounce_time=0.01)
        knoppen["dim"] = Button(25, pull_up=True, bounce_time=0.05)
        knoppen["dim"].when_pressed = _toggle_dimlicht
        knoppen["licht"] = Button(13, pull_up=True, bounce_time=0.05)
        knoppen["licht"].when_pressed = _toggle_grootlicht
        knoppen["kl"] = Button(19, pull_up=True, bounce_time=0.03)
        knoppen["kr"] = Button(26, pull_up=True, bounce_time=0.03)
        knoppen["kl"].when_pressed = lambda: _knipper_indrukken("L")
        knoppen["kl"].when_released = lambda: _knipper_loslaten("L")
        knoppen["kr"].when_pressed = lambda: _knipper_indrukken("R")
        knoppen["kr"].when_released = lambda: _knipper_loslaten("R")
        outputs = {"kl": LED(12), "kr": LED(16), "licht": LED(20), "shift": LED(21), "rem": LED(14), "dim": LED(15)}
    except Exception: pass

def knipper_loop():
    while True:
        nu = time.time()
        if knipper_state["kant"]:
            if knoppen and moto_data["modus"] == "gpio":
                sl = "kl" if knipper_state["kant"] == "L" else "kr"
                if sl in knoppen and knoppen[sl].is_pressed and (nu - knipper_state["ingedrukt_sinds"] >= 0.5):
                    knipper_state["vastgehouden"] = True
            if not knipper_state["vastgehouden"] and nu >= knipper_state["tot"]:
                knipper_state["kant"], knipper_state["tot"], knipper_state["vastgehouden"] = None, 0.0, False
        if moto_data["modus"] != "auto":
            moto_data["knipper_l"] = (knipper_state["kant"] == "L")
            moto_data["knipper_r"] = (knipper_state["kant"] == "R")
        if outputs:
            blink = (int(nu * 1.43) % 2 == 0)
            outputs["kl"].value = 1 if (moto_data["knipper_l"] and blink) else 0
            outputs["kr"].value = 1 if (moto_data["knipper_r"] and blink) else 0
            outputs["licht"].value = 1 if moto_data["grootlicht"] else 0
            outputs["dim"].value = 1 if moto_data["dimlicht"] else 0
            outputs["rem"].value = 1 if moto_data["remlicht"] else 0
            outputs["shift"].value = 1 if (moto_data["toeren"] >= 7500 or moto_data["olie_alarm"]) else 0
        time.sleep(0.1)

def gpio_loop():
    laatste = time.time()
    while True:
        nu = time.time(); dt = nu - laatste
        if dt >= 0.25 and moto_data["modus"] == "gpio" and knoppen:
            rpm_c, spd_c = pulsen["rpm"], pulsen["spd"]
            pulsen["rpm"], pulsen["spd"] = 0, 0
            moto_data["toeren"] = int((rpm_c / dt) * 600.0)
            moto_data["snelheid"] = round((spd_c / dt) * 15.0, 1) if spd_c > 0 else 0.0
            gear = GEAR_TABEL.get((1 if knoppen["g0"].is_pressed else 0, 1 if knoppen["g1"].is_pressed else 0, 1 if knoppen["g2"].is_pressed else 0), "-")
            moto_data["versnelling"], moto_data["neutraal"] = gear, (gear == "N")
            moto_data["olie_alarm"], moto_data["abs_alarm"], moto_data["remlicht"] = knoppen["olie"].is_pressed, knoppen["abs"].is_pressed, knoppen["rem"].is_pressed
            if spd_c > 0:
                afstand = (moto_data["snelheid"] / 3600.0) * dt
                moto_data["trip_km"] += afstand; moto_data["odo_km"] += afstand
            laatste = nu
        time.sleep(0.1)

def weer_loop():
    d = chr(46)
    url = "https://api" + d + "open-meteo" + d + "com/v1/forecast?latitude=51.4167&longitude=4.1833&current_weather=true"
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "BMW-R1100RS-Dash/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                moto_data["buiten_temp"] = float(json.loads(resp.read().decode())["current_weather"]["temperature"])
            time.sleep(600)
        except Exception:
            time.sleep(15)

def opslag_loop():
    vorige_odo = moto_data["odo_km"]
    while True:
        time.sleep(5)
        if abs(moto_data["odo_km"] - vorige_odo) >= 0.05:
            try:
                with open(OPSLAG_BESTAND + ".tmp", "w") as f:
                    json.dump({"trip_km": round(moto_data["trip_km"], 2), "odo_km": round(moto_data["odo_km"], 2)}, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(OPSLAG_BESTAND + ".tmp", OPSLAG_BESTAND)
                vorige_odo = moto_data["odo_km"]
            except Exception: pass

def simulatie_loop():
    t, dt, versn = 0.0, 0.05, ["N", "1", "2", "3", "4", "5"]
    while True:
        if moto_data["modus"] == "auto":
            c = t % 20.0
            if c < 2.0:
                moto_data["versnelling"], moto_data["neutraal"], moto_data["snelheid"], moto_data["toeren"] = "N", True, 0.0, 1150 + math.sin(t * 5) * 80
            else:
                moto_data["versnelling"], moto_data["neutraal"] = versn[min(5, int((c - 2.0) / 3.2) + 1)], False
                moto_data["snelheid"], moto_data["toeren"] = min(165.0, (c - 2.0) * 9.5), 2800 + ((c - 2.0) % 3.2) * 1650
            moto_data["knipper_l"], moto_data["abs_alarm"] = (int(t) % 6 == 0), (c < 1.5)
            afstand = (moto_data["snelheid"] / 3600.0) * dt
            moto_data["trip_km"] += afstand; moto_data["odo_km"] += afstand
        t += dt; time.sleep(dt)

@app.route("/manifest.json"))
def manifest(): return send_file(os.path.join(BASE_DIR, "manifest.json"))

@app.route("/icon.svg"))
def icon(): return send_file(os.path.join(BASE_DIR, "icon.svg"))

@app.route("/")

def index(): return send_file(os.path.join(BASE_DIR, "index.html"))

@app.route("/klassiek")
def klassiek(): return send_file(os.path.join(BASE_DIR, "klassiek.html"))

@app.route("/gps_afstand", methods=["POST"])
def gps_afstand():
    g = request.get_json(silent=True) or {}
    d = float(g.get("delta_km", 0.0))
    if 0 < d < 1.0: moto_data["trip_km"] += d; moto_data["odo_km"] += d
    if "snelheid" in g: moto_data["snelheid"] = float(g["snelheid"])
    return ("", 204)

@app.route("/reset_trip", methods=["POST"])
def reset_trip(): moto_data["trip_km"] = 0.0; return ("", 204)

@app.route("/test_update", methods=["POST"])
def test_update():
    g = request.get_json(silent=True) or {}
    nu = time.time()
    for k, v in g.items():
        if k in ("knipper_l", "knipper_r"):
            kant = "L" if k == "knipper_l" else "R"
            if v:
                knipper_state["kant"], knipper_state["tot"], knipper_state["vastgehouden"], knipper_state["ingedrukt_sinds"] = kant, nu + 10.0, False, nu
            else:
                knipper_state["kant"], knipper_state["tot"], knipper_state["vastgehouden"] = None, 0.0, False
        elif k in moto_data:
            moto_data[k] = v
    if "modus" in g:
        moto_data["modus"] = g["modus"]
    moto_data["neutraal"] = (moto_data["versnelling"] == "N")
    return ("", 204)

@app.route("/wifi_toggle", methods=["POST"])
def wifi_toggle():
    actief = subprocess.getoutput("nmcli -t -f NAME con show --active")
    doel = "Rouw" if "PiHotspot" in actief else "PiHotspot"
    subprocess.Popen(["nmcli", "con", "up", doel])
    return (doel, 200)

@app.route("/weer_update", methods=["POST"])
def weer_update():
    g = request.get_json(silent=True) or {}
    if "temp" in g:
        moto_data["buiten_temp"] = float(g["temp"])
    return ("", 204)

@app.route("/bmw_r1100rs.xml")
def xml_file(): return send_file(os.path.join(BASE_DIR, "bmw_r1100rs.xml"), as_attachment=True)

@app.route("/stream")
def stream():
    def event_stream():
        while True:
            p = dict(moto_data); p["tijd"] = datetime.now().strftime("%H:%M")
            yield "data: " + json.dumps(p) + "\n\n"
            time.sleep(0.1)
    return Response(event_stream(), mimetype="text/event-stream")


def realdash_loop():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", 35000))
    srv.listen(3)
    clients = []
    def accept_loop():
        while True:
            try:
                c, addr = srv.accept()
                c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                c.setblocking(False)
                clients.append(c)
            except Exception:
                time.sleep(0.5)
    threading.Thread(target=accept_loop, daemon=True).start()
    gear_map = {"N": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}
    while True:
        if clients:
            rpm = int(moto_data["toeren"])
            spd = int(moto_data["snelheid"] * 10)
            olie = int(moto_data["olie_temp"])
            accu = int(moto_data["accu"] * 10)
            tank = int(moto_data["benzine_pct"])
            gear = gear_map.get(moto_data["versnelling"], 0)
            flags = (
                (1 if moto_data["knipper_l"] else 0) |
                (2 if moto_data["knipper_r"] else 0) |
                (4 if moto_data["grootlicht"] else 0) |
                (8 if moto_data["dimlicht"] else 0) |
                (16 if moto_data["olie_alarm"] else 0) |
                (32 if moto_data["abs_alarm"] else 0) |
                (64 if moto_data["remlicht"] else 0)
            )
            b7 = (gear & 0x0F) | ((1 if moto_data["knipper_l"] else 0) << 4) | ((1 if moto_data["knipper_r"] else 0) << 5) | ((1 if moto_data["grootlicht"] else 0) << 6) | ((1 if moto_data["olie_alarm"] else 0) << 7)
            payload = struct.pack("<HHBBBB", rpm, spd, olie, accu, tank, b7)
            pkt = b"\x44\x33\x22\x11" + struct.pack("<I", 3200) + payload
            for c in list(clients):
                try:
                    c.send(pkt)
                except BlockingIOError:
                    pass
                except Exception:
                    if c in clients: clients.remove(c)
                    try: c.close()
                    except Exception: pass
        time.sleep(0.1)

if __name__ == "__main__":
    for fn in [simulatie_loop, gpio_loop, knipper_loop, opslag_loop, realdash_loop]:
        threading.Thread(target=fn, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, threaded=True)
