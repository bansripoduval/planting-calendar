"""
Planting Calendar App - Flask Server
======================================
Serves the planting calendar HTML and proxies NOAA API calls.
"""

from flask import Flask, send_file, jsonify, request
import json
import time
import urllib.request
import urllib.error
import urllib.parse
import os
import base64

app = Flask(__name__)

NOAA_TOKEN = os.environ.get("NOAA_TOKEN", "")
NOAA_BASE = "https://www.ncei.noaa.gov/cdo-web/api/v2"

# Twilio credentials — set these as environment variables on Render (never commit secrets to code)
TWILIO_SID = os.environ.get("TWILIO_SID", "")
TWILIO_TOKEN = os.environ.get("TWILIO_TOKEN", "")
TWILIO_FROM = os.environ.get("TWILIO_FROM", "")

# Cache NOAA results in memory
noaa_cache = {}

# Rate limiter: NOAA allows 5 req/sec
_last_request_time = 0


def noaa_get(endpoint, params=None):
    """Make a rate-limited GET request to the NOAA CDO API."""
    global _last_request_time
    elapsed = time.time() - _last_request_time
    if elapsed < 0.25:
        time.sleep(0.25 - elapsed)

    url = f"{NOAA_BASE}/{endpoint}"
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)

    req = urllib.request.Request(url, headers={"token": NOAA_TOKEN})
    _last_request_time = time.time()

    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


# ── NOAA Frost Lookup Strategies ──────────────────────────────────

def lookup_via_stations(zipcode, frost_types):
    stations_data = noaa_get("stations", {
        "locationid": f"ZIP:{zipcode}",
        "datasetid": "NORMAL_ANN",
        "limit": 10,
    })
    stations = stations_data.get("results", [])
    if not stations:
        return None

    for station in stations:
        station_id = station.get("id", "")
        station_name = station.get("name", "")
        try:
            result = query_frost_data(
                location_param={"stationid": station_id},
                frost_types=frost_types,
            )
            if result:
                result["zipcode"] = zipcode
                result["station"] = f"{station_name} ({station_id})"
                result["method"] = "station-lookup"
                return result
        except Exception:
            continue
    return None


def lookup_via_nearby_zips(zipcode, frost_types):
    base_num = int(zipcode)
    offsets = [0, 1, -1, 2, -2, 5, -5, 10, -10, 25, -25, 50, -50, 100, -100]

    for offset in offsets:
        try_zip = str(base_num + offset).zfill(5)
        if not (0 <= int(try_zip) <= 99999):
            continue
        try:
            result = query_frost_data(
                location_param={"locationid": f"ZIP:{try_zip}"},
                frost_types=frost_types,
            )
            if result:
                result["zipcode"] = zipcode
                if try_zip != zipcode:
                    result["matchedZip"] = try_zip
                result["method"] = "nearby-zip"
                return result
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(1)
            continue
        except Exception:
            continue
    return None


def lookup_via_state(zipcode, frost_types):
    state_fips = zip_to_state_fips(zipcode)
    if not state_fips:
        return None

    stations_data = noaa_get("stations", {
        "locationid": f"FIPS:{state_fips}",
        "datasetid": "NORMAL_ANN",
        "limit": 5,
        "sortfield": "name",
    })
    stations = stations_data.get("results", [])
    if not stations:
        return None

    for station in stations:
        station_id = station.get("id", "")
        station_name = station.get("name", "")
        try:
            result = query_frost_data(
                location_param={"stationid": station_id},
                frost_types=frost_types,
            )
            if result:
                result["zipcode"] = zipcode
                result["station"] = f"{station_name} ({station_id})"
                result["method"] = "state-fallback"
                result["note"] = "Data from nearest state station (may be approximate)"
                return result
        except Exception:
            continue
    return None


def query_frost_data(location_param, frost_types):
    params = {
        "datasetid": "NORMAL_ANN",
        "datatypeid": frost_types,
        "startdate": "2010-01-01",
        "enddate": "2010-12-31",
        "limit": 25,
    }
    params.update(location_param)

    data = noaa_get("data", params)
    if not data.get("results"):
        return None

    values = {}
    station = ""
    for r in data["results"]:
        if r.get("station"):
            station = r["station"]
        try:
            values[r["datatype"]] = int(r["value"])
        except (ValueError, KeyError):
            continue

    last_frost = values.get("ANN-TMIN-PRBLST-T32FP30") or values.get("ANN-TMIN-PRBLST-T32FP50")
    first_frost = values.get("ANN-TMIN-PRBFST-T32FP30") or values.get("ANN-TMIN-PRBFST-T32FP50")

    if not last_frost and not first_frost:
        return None

    prob = "30%" if "ANN-TMIN-PRBLST-T32FP30" in values else "50%"

    return {
        "found": True,
        "station": station,
        "probability": prob,
        "lastFrostDOY": last_frost,
        "firstFrostDOY": first_frost,
        "source": "NOAA 1991-2020 Climate Normals",
        "raw": values,
    }


def lookup_zone(zipcode):
    zone_cache_key = f"zone:{zipcode}"
    if zone_cache_key in noaa_cache:
        return noaa_cache[zone_cache_key]
    try:
        url = f"https://phzmapi.org/{zipcode}.json"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        zone = data.get("zone")
        if zone:
            noaa_cache[zone_cache_key] = zone
            return zone
    except Exception:
        pass
    return None


def zip_to_state_fips(zipcode):
    prefix = int(zipcode[:3])
    ranges = [
        (5, 5, "06"), (10, 27, "25"), (28, 29, "44"), (30, 38, "33"),
        (39, 49, "23"), (50, 59, "50"), (60, 69, "09"), (70, 89, "34"),
        (100, 149, "36"), (150, 196, "42"), (197, 199, "10"), (200, 205, "11"),
        (206, 219, "24"), (220, 246, "51"), (247, 268, "54"), (270, 289, "37"),
        (290, 299, "45"), (300, 319, "13"), (320, 349, "12"), (350, 369, "01"),
        (370, 385, "47"), (386, 397, "28"), (400, 427, "21"), (430, 459, "39"),
        (460, 479, "18"), (480, 499, "26"), (500, 528, "19"), (530, 549, "55"),
        (550, 567, "27"), (570, 577, "46"), (580, 588, "38"), (590, 599, "30"),
        (600, 629, "17"), (630, 658, "29"), (660, 679, "20"), (680, 693, "31"),
        (700, 714, "22"), (716, 729, "05"), (730, 749, "40"), (750, 799, "48"),
        (800, 816, "08"), (820, 831, "56"), (832, 838, "16"), (840, 847, "49"),
        (850, 865, "04"), (870, 884, "35"), (889, 898, "32"), (900, 961, "06"),
        (967, 968, "15"), (970, 979, "41"), (980, 994, "53"), (995, 999, "02"),
    ]
    for lo, hi, fips in ranges:
        if lo <= prefix <= hi:
            return fips
    return None


# ── Flask Routes ──────────────────────────────────────────────────

@app.route("/")
def index():
    return send_file("planting-reminder-app.html")


@app.route("/frost-dates/<zipcode>")
def frost_dates(zipcode):
    if not zipcode.isdigit() or len(zipcode) != 5:
        return jsonify({"error": "Invalid zipcode"}), 400

    cache_key = f"frost:{zipcode}"
    if cache_key in noaa_cache:
        return jsonify(noaa_cache[cache_key])

    frost_types = [
        "ANN-TMIN-PRBLST-T32FP30",
        "ANN-TMIN-PRBLST-T32FP50",
        "ANN-TMIN-PRBFST-T32FP30",
        "ANN-TMIN-PRBFST-T32FP50",
    ]

    zone = lookup_zone(zipcode)
    result = None

    # Strategy 1: stations for this zip
    try:
        result = lookup_via_stations(zipcode, frost_types)
    except Exception:
        pass

    # Strategy 2: nearby zips
    if not result:
        try:
            result = lookup_via_nearby_zips(zipcode, frost_types)
        except Exception:
            pass

    # Strategy 3: state fallback
    if not result:
        try:
            result = lookup_via_state(zipcode, frost_types)
        except Exception:
            pass

    if not result:
        result = {
            "zipcode": zipcode,
            "found": False,
            "error": "No NOAA frost data found. Using zone-based estimates.",
        }

    if zone:
        result["zone"] = zone

    noaa_cache[cache_key] = result
    return jsonify(result)


def send_whatsapp(to_number, body):
    """Send a WhatsApp message via Twilio API."""
    url = f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_SID}/Messages.json"
    data = urllib.parse.urlencode({
        "From": f"whatsapp:{TWILIO_FROM}",
        "To": f"whatsapp:{to_number}",
        "Body": body,
    }).encode()

    auth = base64.b64encode(f"{TWILIO_SID}:{TWILIO_TOKEN}".encode()).decode()
    req = urllib.request.Request(url, data=data, headers={
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/x-www-form-urlencoded",
    })

    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


@app.route("/send-test", methods=["POST"])
def send_test():
    """Send a test WhatsApp message to verify the number works."""
    body = request.get_json()
    phone = body.get("phone", "").strip()

    if not phone or not phone.startswith("+"):
        return jsonify({"error": "Phone number must start with + and country code"}), 400

    try:
        send_whatsapp(phone,
            "\U0001F331 Planting Calendar Test\n\n"
            "Hello! Your WhatsApp reminders are set up successfully.\n"
            "You'll receive planting reminders 3 days before each sowing/planting date.\n\n"
            "\U0001F33B Happy gardening!"
        )
        return jsonify({"success": True, "message": "Test message sent!"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/schedule-reminders", methods=["POST"])
def schedule_reminders():
    """Send WhatsApp reminders for all scheduled planting dates."""
    body = request.get_json()
    phone = body.get("phone", "").strip()
    reminders = body.get("reminders", [])

    if not phone or not phone.startswith("+"):
        return jsonify({"error": "Phone number must start with + and country code"}), 400

    if not reminders:
        return jsonify({"error": "No reminders to send"}), 400

    sent = 0
    errors = 0
    for r in reminders:
        try:
            send_whatsapp(phone, r.get("message", ""))
            sent += 1
            time.sleep(0.5)  # rate limit
        except Exception:
            errors += 1

    return jsonify({
        "success": True,
        "sent": sent,
        "errors": errors,
        "message": f"Sent {sent} reminder(s)!" + (f" ({errors} failed)" if errors else ""),
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8787, debug=True)
