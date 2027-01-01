import socket, struct, subprocess, json, os, time, math, threading
from flask import Flask, Response, send_file, request, jsonify

try:
    from gpiozero import Device, Button, LED
    from gpiozero.pins.lgpio import LGPIOFactory
    Device.pin_factory = LGPIOFactory()
    GPIO_BESCHIKBAAR = True
except Exception as e:
    print(f"GPIO bibliotheek niet beschikbaar: {e}")
    GPIO_BESCHIKBAAR = False

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ONDERHOUD_BESTAND = os.path.join(BASE_DIR, "onderhoud.json")

moto_data = {
    "toeren": 0, "versnelling": "N", "olie_temp": 85,
    "accu": 13.8, "benzine_pct": 75,
    "neutraal": True, "olie_alarm": False, "abs_alarm": False,
    "dimlicht": False, "grootlicht": False, "remlicht": False,
    "knipper_l": False, "knipper_r": False, "modus": "gpio"
}

pulsen = {"rpm": 0}
rpm_lock = threading.Lock()
knoppen, outputs = {}, {}
knipper_state = {"kant": None, "tot": 0.0, "vastgehouden": False, "ingedrukt_sinds": 0.0}
GEAR_TABEL = {
    (0, 0, 0): "N",
    (1, 0, 0): "1",
    (0, 1, 0): "2",
    (1, 1, 0): "3",
    (0, 0, 1): "4",
    (1, 0, 1): "5"
}

@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response

def laad_onderhoud_bestand():
    if os.path.exists(ONDERHOUD_BESTAND):
        try:
            with open(ONDERHOUD_BESTAND, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Fout bij lezen onderhoud.json: {e}")
    return {"odo_km": 68420.0, "items": [], "logs": []}

def sla_onderhoud_bestand_op(data):
    tmp_bestand = ONDERHOUD_BESTAND + ".tmp"
    try:
        with open(tmp_bestand, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_bestand, ONDERHOUD_BESTAND)
    except Exception as e:
        print(f"Fout bij opslaan onderhoud.json: {e}")

def tel_rpm_puls():
    with rpm_lock:
        pulsen["rpm"] += 1
    if moto_data["modus"] != "auto":
        moto_data["modus"] = "gpio"

def _toggle_dimlicht():
    moto_data["dimlicht"] = not moto_data["dimlicht"]
    moto_data["modus"] = "gpio"

def _toggle_grootlicht():
    moto_data["grootlicht"] = not moto_data["grootlicht"]
    moto_data["modus"] = "gpio"

def _knipper_indrukken(kant):
    nu = time.time()
    if knipper_state["kant"] == kant:
        knipper_state["kant"] = None
        knipper_state["tot"] = 0.0
        knipper_state["vastgehouden"] = False
    else:
        knipper_state["kant"] = kant
        knipper_state["tot"] = nu + 10.0
        knipper_state["vastgehouden"] = False
    knipper_state["ingedrukt_sinds"] = nu
    if moto_data["modus"] == "auto":
        moto_data["modus"] = "gpio"
if GPIO_BESCHIKBAAR:
    try:
        knoppen["rpm"] = Button(17, pull_up=True, bounce_time=0.001)
        knoppen["rpm"].when_pressed = tel_rpm_puls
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
        knoppen["kr"].when_pressed = lambda: _knipper_indrukken("R")

        outputs = {
            "kl": LED(12),
            "kr": LED(16),
            "licht": LED(20),
            "shift": LED(21),
            "rem": LED(14),
            "dim": LED(15)
        }
    except Exception as e:
        print(f"Fout bij initialiseren van GPIO pinnen: {e}")

def knipper_loop():
    while True:
        nu = time.time()
        if knipper_state["kant"]:
            if knoppen and moto_data["modus"] == "gpio":
                sl = "kl" if knipper_state["kant"] == "L" else "kr"
                if sl in knoppen and knoppen[sl].is_pressed and (nu - knipper_state["ingedrukt_sinds"] >= 0.5):
                    knipper_state["vastgehouden"] = True
            if not knipper_state["vastgehouden"] and nu >= knipper_state["tot"]:
                knipper_state["kant"] = None
                knipper_state["tot"] = 0.0
                knipper_state["vastgehouden"] = False

        if moto_data["modus"] != "auto":
            moto_data["knipper_l"] = (knipper_state["kant"] == "L")
            moto_data["knipper_r"] = (knipper_state["kant"] == "R")

        if outputs:
            relatieve_tijd = max(0.0, nu - knipper_state["ingedrukt_sinds"])
            blink = (int(relatieve_tijd * 1.43) % 2 == 0)
            outputs["kl"].value = 1 if (moto_data["knipper_l"] and blink) else 0
            outputs["kr"].value = 1 if (moto_data["knipper_r"] and blink) else 0
            outputs["licht"].value = 1 if moto_data["grootlicht"] else 0
            outputs["dim"].value = 1 if moto_data["dimlicht"] else 0
            outputs["rem"].value = 1 if moto_data["remlicht"] else 0
            outputs["shift"].value = 1 if (moto_data["toeren"] >= 7500 or moto_data["olie_alarm"]) else 0

        time.sleep(0.05)

def gpio_loop():
    laatste = time.time()
    while True:
        nu = time.time()
        dt = nu - laatste
        if dt >= 0.15 and moto_data["modus"] == "gpio" and knoppen:
            with rpm_lock:
                rpm_c = pulsen["rpm"]
                pulsen["rpm"] = 0
            moto_data["toeren"] = int((rpm_c / dt) * 60.0)
            gear = GEAR_TABEL.get((
                1 if knoppen["g0"].is_pressed else 0,
                1 if knoppen["g1"].is_pressed else 0,
                1 if knoppen["g2"].is_pressed else 0
            ), "-")
            moto_data["versnelling"] = gear
            moto_data["neutraal"] = (gear == "N")
            moto_data["olie_alarm"] = knoppen["olie"].is_pressed
            moto_data["abs_alarm"] = knoppen["abs"].is_pressed
            moto_data["remlicht"] = knoppen["rem"].is_pressed
            laatste = nu
        time.sleep(0.02)

def simulatie_loop():
    t, dt, versn = 0.0, 0.05, ["N", "1", "2", "3", "4", "5"]
    while True:
        if moto_data["modus"] == "auto":
            c = t % 20.0
            if c < 2.0:
                moto_data["versnelling"] = "N"
                moto_data["neutraal"] = True
                moto_data["toeren"] = 1150 + math.sin(t * 5) * 80
            else:
                moto_data["versnelling"] = versn[min(5, int((c - 2.0) / 3.2) + 1)]
                moto_data["neutraal"] = False
                moto_data["toeren"] = 2800 + ((c - 2.0) % 3.2) * 1650
            moto_data["knipper_l"] = (int(t) % 6 == 0)
            moto_data["abs_alarm"] = (c < 1.5)
        t += dt
        time.sleep(dt)
@app.route("/manifest.json")
def manifest():
    return send_file(os.path.join(BASE_DIR, "manifest.json"))

@app.route("/icon.svg")
def icon():
    return send_file(os.path.join(BASE_DIR, "icon.svg"))

@app.route("/sw.js")
def sw():
    return send_file(os.path.join(BASE_DIR, "sw.js"))

@app.route("/")
@app.route("/index.html")
def index():
    return send_file(os.path.join(BASE_DIR, "index.html"))

@app.route("/onderhoud_sync", methods=["GET", "POST", "OPTIONS"])
def onderhoud_sync():
    if request.method == "OPTIONS":
        return ("", 204)
    server_data = laad_onderhoud_bestand()
    if request.method == "GET":
        return jsonify(server_data)

    client_data = request.get_json(silent=True) or {}
    merged_odo = max(float(server_data.get("odo_km", 0)), float(client_data.get("odo_km", 0)))

    s_items = {it["id"]: it for it in server_data.get("items", []) if "id" in it}
    for it in client_data.get("items", []):
        iid = it.get("id")
        if iid and (iid not in s_items or it.get("updated", 0) >= s_items[iid].get("updated", 0)):
            s_items[iid] = it

    log_map = {l["id"]: l for l in server_data.get("logs", []) if "id" in l}
    for l in client_data.get("logs", []):
        if "id" in l:
            log_map[l["id"]] = l
    merged_logs = sorted(log_map.values(), key=lambda x: x.get("id", 0), reverse=True)[:100]

    result = {"odo_km": merged_odo, "items": list(s_items.values()), "logs": merged_logs}
    sla_onderhoud_bestand_op(result)
    return jsonify(result)

@app.route("/test_update", methods=["POST", "OPTIONS"])
def test_update():
    if request.method == "OPTIONS":
        return ("", 204)
    g = request.get_json(silent=True) or {}
    nu = time.time()
    for k, v in g.items():
        if k in ("knipper_l", "knipper_r"):
            kant = "L" if k == "knipper_l" else "R"
            if v:
                knipper_state["kant"] = kant
                knipper_state["tot"] = nu + 10.0
                knipper_state["vastgehouden"] = False
                knipper_state["ingedrukt_sinds"] = nu
            else:
                knipper_state["kant"] = None
                knipper_state["tot"] = 0.0
                knipper_state["vastgehouden"] = False
        elif k in moto_data:
            moto_data[k] = v
    if "modus" in g:
        moto_data["modus"] = g["modus"]
    moto_data["neutraal"] = (moto_data["versnelling"] == "N")
    return ("", 204)

@app.route("/wifi_toggle", methods=["POST", "OPTIONS"])
def wifi_toggle():
    if request.method == "OPTIONS":
        return ("", 204)
    actief = subprocess.getoutput("nmcli -t -f NAME con show --active")
    doel = "Rouw" if "PiHotspot" in actief else "PiHotspot"
    subprocess.Popen(["sudo", "nmcli", "con", "up", doel])
    return (doel, 200)

@app.route("/bmw_r1100rs.xml")
def xml_file():
    return send_file(os.path.join(BASE_DIR, "bmw_r1100rs.xml"), as_attachment=True)

@app.route("/stream")
def stream():
    def event_stream():
        while True:
            yield "data: " + json.dumps(moto_data) + "\n\n"
            time.sleep(0.08)
    return Response(event_stream(), mimetype="text/event-stream")

if __name__ == "__main__":
    for fn in [simulatie_loop, gpio_loop, knipper_loop]:
        threading.Thread(target=fn, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, threaded=True)
