"""Reverse-geocode 25 Jaipur grid cells via Nominatim and save a gazetteer JSON."""

import json, time, urllib.request, urllib.error, os

COORDS = [
    (6446, 26.9184, 75.8230), (3412, 26.8917, 75.7412), (5659, 26.9104, 75.8018),
    (4558, 26.9620, 75.7719), (5128, 26.9890, 75.7872), (5649, 26.8833, 75.8016),
    (5560, 26.9456, 75.7990), (6780, 26.9129, 75.8320), (5987, 26.8887, 75.8107),
    (5785, 26.9483, 75.8051), (7234, 26.9291, 75.8442), (6223, 26.9211, 75.8170),
    (7126, 26.9399, 75.8413), (3765, 26.9377, 75.7506), (7112, 26.9020, 75.8410),
    (4445, 26.9593, 75.7689), (4876, 26.9132, 75.7806), (4898, 26.9728, 75.7811),
    (6670, 26.9183, 75.8290), (5775, 26.9212, 75.8049), (6334, 26.9184, 75.8200),
    (3424, 26.9243, 75.7414), (4890, 26.9511, 75.7809), (4767, 26.9213, 75.7777),
    (6002, 26.9293, 75.8110),
]

PRIORITY = ["suburb", "neighbourhood", "city_district", "quarter", "residential", "hamlet"]
OUT_PATH = r"C:\Users\hp\Desktop\ope\hotspot_detective\data\jaipur_gazetteer.json"
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)

results = {}

for i, (cell_id, lat, lon) in enumerate(COORDS):
    url = (
        f"https://nominatim.openstreetmap.org/reverse"
        f"?lat={lat}&lon={lon}&format=jsonv2&addressdetails=1"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "HotspotDetective/1.0"})

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        print(f"[{i+1}/25] cell {cell_id}  ERROR: {e}")
        results[str(cell_id)] = {"name": "UNKNOWN", "lat": lat, "lon": lon, "full_address": "error"}
        time.sleep(1.2)
        continue

    addr = data.get("address", {})
    name = "UNKNOWN"
    for key in PRIORITY:
        if key in addr:
            name = addr[key]
            break

    full_address = data.get("display_name", "")
    results[str(cell_id)] = {"name": name, "lat": lat, "lon": lon, "full_address": full_address}
    print(f"[{i+1}/25] cell {cell_id:>5}  ->  {name:<30}  ({full_address[:80]})")

    if i < len(COORDS) - 1:
        time.sleep(1.2)

with open(OUT_PATH, "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print(f"\nSaved {len(results)} entries to {OUT_PATH}")
