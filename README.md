# 🏍️ BMW R1100RS Digitaal Dashboard & Regelunit

Een volledig digitaal dashboard en slimme relais-/sensorcontroller voor de **BMW R1100RS**, gebouwd rond één uniforme codebasis op GitHub. Het systeem werkt zowel op een **Raspberry Pi** (gekoppeld aan de motor) als **100% autonoom op Android** (met GPS-snelheid, offline cache en 2-weg onderhoudssynchronisatie).

---

## ✨ Belangrijkste functies

* **R1100RS España Cockpit (`index.html`):**
  * Centrale toerenteller (`0–9000 RPM` met rood gebied vanaf 8000 toeren).
  * Digitale snelheidsmeter (via Android- of browser-GPS) met dagteller (`Trip`) en instelbare totaalstand (`ODO`).
  * Zijvleugels met 10-delige brandstofboog, olietemperatuur, accuspanning, versnellingsindicator (`N`, `1–5`), klok en actuele buitentemperatuur (Open-Meteo met lokale cache).
  * Controlelampjes voor oliedruk, grootlicht, ABS en knipperlichten.
* **Slimme Raspberry Pi Regelunit (`r1100rs_stream.py`):**
  * Leest fysieke motorsignalen uit via GPIO (toerentalpulsen, 3-bits versnellingsbakschakelaar, oliedruk, ABS, remlicht en stuurknoppen).
  * **Slimme knipperlicht-logica:** Kort indrukken = 10 seconden automatisch knipperen; langer dan 0,5s vasthouden = continu aan tot opnieuw drukken.
  * **Shift-light / Alarm-uitgang:** Activeert automatisch boven de 7500 RPM of bij een olie-alarm.
  * Ingebouwde **Testmodus (`⚙ TEST`)** om toeren, versnellingen en lampjes te simuleren zonder draaiende motor.
* **Naadloos netwerk- en offline-beheer:**
  * Schakelt automatisch tussen **PiHotspot** (`10.42.0.1`), thuisnetwerk **Rouw** (`192.168.1.87` / `bmw.local`) en **Autonome Android-modus** zonder Pi.
  * Bewaart de laatst opgehaalde buitentemperatuur in `localStorage` zodat deze behouden blijft tijdens het schakelen naar de hotspot.
* **Onderhoud & Diagnose (`🔧 ONDERHOUD`):**
  * Overzicht van live sensorwaarden en systeemstatussen.
  * Onderhoudsintervallen met voortgangsbalken (motorolie, klepspeling/synchroon, cardan-/bakolie, banden/remmen).
  * Digitaal onderhoudslogboek met automatische **2-weg synchronisatie** tussen Android (`localStorage`) en de Raspberry Pi (`onderhoud.json`).

---

## 🏗️ Architectuur (1 bron voor Pi & Android)

| Onderdeel | Werking |
| :--- | :--- |
| **GitHub (`main`)** | Centrale bron voor `index.html`, `r1100rs_stream.py`, `sw.js` en `manifest.json`. |
| **Raspberry Pi (`bmw.local`)** | Draait Flask (`poort 5000`), leest/stuurt GPIO, host het dashboard lokaal en slaat onderhoud op in `onderhoud.json`. |
| **Android App (APK / PWA)** | Laadt via GitHub Pages (met lokale `assets/index.html` fallback), levert native GPS-data, ontwaakt automatisch op motor-Wi-Fi (`MotorWatchService`) en zoekt automatisch naar `10.42.0.1` en `192.168.1.87`. |

---

## 🔌 GPIO Pinout (Raspberry Pi — BCM-nummering)

### Ingangen (Sensoren & Schakelaars)

| Functie | GPIO (BCM) | Opmerking |
| :--- | :---: | :--- |
| **Toerental (RPM puls)** | `GPIO 17` | Pulstelling van ontsteking/bobine |
| **Versnelling Bit 0 / 1 / 2** | `GPIO 22, 23, 24` | 3-bits schakelaar versnellingsbak (`N`, `1–5`) |
| **Oliedrukschakelaar** | `GPIO 5` | Olie-alarm |
| **ABS-waarschuwing** | `GPIO 6` | ABS-status |
| **Remlichtschakelaar** | `GPIO 4` | Voor-/achterrem |
| **Dimlicht knop** | `GPIO 25` | Toggle dimlicht |
| **Grootlicht knop** | `GPIO 13` | Toggle grootlicht |
| **Knipperlicht Links / Rechts** | `GPIO 19, 26` | Kort = 10s, lang (>0,5s) = continu |

### Uitgangen (Relais & LED's)

| Functie | GPIO (BCM) | Opmerking |
| :--- | :---: | :--- |
| **Knipperlicht Links / Rechts** | `GPIO 12, 16` | Knipperrelais |
| **Dimlicht / Grootlicht** | `GPIO 15, 20` | Verlichtingsrelais |
| **Remlicht** | `GPIO 14` | Remlichtrelais |
| **Shift-light / Alarm LED** | `GPIO 21` | Actief bij `>= 7500 RPM` of olie-alarm |

---

## 🚀 Beheer & Updates

### 1. Raspberry Pi bijwerken vanaf GitHub
```bash
cd ~/bmw-dash
git pull
sudo systemctl restart bmw-dash.service
```
*(Zorg dat `onderhoud.json` in `.gitignore` staat, zodat je lokale onderhoudshistorie op de Pi behouden blijft bij updates.)*

### 2. Lokaal testen & uitlezen
* **Via hotspot (op de motor):** `http://10.42.0.1:5000`
* **Via thuisnetwerk (`Rouw`):** `http://192.168.1.87:5000` of `http://bmw.local:5000`
* **Onderhoudsdata bekijken op Pi:** `cat ~/bmw-dash/onderhoud.json` of via `/onderhoud_sync`
* **Verborgen bedieningsbalk:** Tik één keer midden op het dashboardscherm om de topbar met `🔧 ONDERHOUD`, `📶 WI-FI`, `⚙ TEST` en volledig scherm te openen.

### 3. Android APK bijwerken (alleen bij grote offline wijzigingen)
1. Kopieer de nieuwste `index.html` uit GitHub naar `app/src/main/assets/index.html` in Android Studio.
2. Zorg dat `mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW` (in `MainActivity.kt`) en `android:usesCleartextTraffic="true"` (in `AndroidManifest.xml`) aan staan.
3. Installeer draadloos via **Run ▶** (Wireless Debugging).
