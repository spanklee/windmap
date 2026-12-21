#!/usr/bin/env python3
"""Fetch latest wind observations of the Bulgarian coast stations (NIMH data shown on vtmis.bg)
and write stations.json next to index.html.  Runs in GitHub Actions."""
import json, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

URL = "https://www.vtmis.bg/graph/nimh_with_direction.php"
# id -> (name, lat, lon).  Coordinates are APPROXIMATE (None = unknown, station is listed but not shown on the map).
STATIONS = {
    25: ("Shabla", 43.54, 28.60), 12: ("Kaliakra", 43.37, 28.47), 3: ("Balchik", 43.41, 28.17),
    24: ("Ter. Balchik", None, None), 1: ("RK Varna", 43.19, 27.93), 8: ("CC Varna", None, None),
    18: ("PCHMV", None, None), 5: ("Odessos", None, None), 14: ("Post 2", None, None),
    26: ("PBM Odesos", None, None), 21: ("Lesport", None, None), 16: ("MTG Dolphin", None, None),
    15: ("Post 3", None, None), 10: ("Ferryport", None, None), 19: ("Varna West", None, None),
    11: ("Gorica", None, None), 9: ("Emine", 42.72, 27.88), 22: ("Nesebar", 42.66, 27.73),
    28: ("Pomorie", 42.55, 27.64), 7: ("CC Burgas", None, None), 23: ("Burgas West", None, None),
    6: ("Rosenec", 42.34, 27.64), 13: ("p. Kitka", None, None), 20: ("Rezovo", 41.99, 28.03),
}
MS_TO_KN = 1.943844

def series(block, name):
    m = re.search(r"name:\s*'%s',\s*data:\s*\[(.*?)\]\s*,?\s*(?:color|lineWidth|\})" % re.escape(name), block, re.S)
    if not m: return []
    return [(int(t) // 1000, float(v)) for t, v in re.findall(r"\[(\d+),\s*(-?[\d.]+)\]", m.group(1))]

def between(s, a, b):
    i = s.find(a)
    j = s.find(b, i + 1) if i >= 0 else -1
    return s[i:j] if i >= 0 and j > i else ""

def parse(html):
    wind = between(html, "renderTo: 'windspeed'", "renderTo: 'airpressure'")
    s2, s10, smax = series(wind, "2min"), series(wind, "10min"), series(wind, "10min max")
    temp = series(between(html, "renderTo: 'airtemperature'", "renderTo: 'windspeed'"), "10min")
    pres = series(between(html, "renderTo: 'airpressure'", "renderTo: 'visibility'"), "10min")
    rots = re.findall(r"-webkit-transform:\s*rotate\((-?[\d.]+)deg\)", html)
    out = {}
    if s2 or s10:
        last = s2[-1] if s2 else s10[-1]
        out["t"] = last[0]
        out["wind2_kn"] = round(last[1] * MS_TO_KN, 1)
    if s10: out["wind10_kn"] = round(s10[-1][1] * MS_TO_KN, 1)
    if smax: out["gust10_kn"] = round(smax[-1][1] * MS_TO_KN, 1)
    if rots:
        # arrow image points to the right (east) and is rotated clockwise by r  =>  wind blows TOWARD 90+r, comes FROM 270+r
        out["dir"] = round((float(rots[-1]) + 270) % 360)
    # 12 h history for the chart: [t, mean_kn, gust_kn] every 10 min
    if s10:
        def gmax(t, v):
            c = [x for tt, x in smax if t - 600 < tt <= t + 60]
            return max(c + [v])
        out["hist"] = [[t, round(v * MS_TO_KN, 1), round(gmax(t, v) * MS_TO_KN, 1)] for t, v in s10]
    if temp: out["temp_c"] = round(temp[-1][1], 1)
    if pres: out["pressure_hpa"] = round(pres[-1][1], 1)
    return out

def fetch(sid):
    data = urllib.parse.urlencode({"station": sid}).encode()
    req = urllib.request.Request(URL, data=data, headers={"User-Agent": "windmap-personal-app/1.0 (+https://github.com/spanklee/windmap)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

if __name__ == "__main__":
    if len(sys.argv) > 1:                       # test mode: parse a saved page
        print(json.dumps(parse(open(sys.argv[1], encoding="utf-8", errors="replace").read()), indent=1)); sys.exit()
    try:
        old = {x["id"]: x for x in json.load(open("stations.json")).get("stations", [])}
    except Exception:
        old = {}
    result = {"updated": int(time.time()), "source": "NIMH via vtmis.bg", "stations": []}
    fresh = 0
    for sid, (name, lat, lon) in STATIONS.items():
        obs = None
        try:
            obs = parse(fetch(sid))
            w = obs.get("wind10_kn")
            if w is None or not (0 <= w < 120) or not obs.get("t"):
                obs = None                      # empty or changed page: do not trust it
        except Exception:
            obs = None
        if obs:
            fresh += 1
        elif sid in old and "wind10_kn" in old[sid]:
            obs = {k: v for k, v in old[sid].items() if k not in ("id", "name", "lat", "lon")}   # keep last good data (its own timestamp shows how old it is)
        else:
            obs = {"error": "no data"}
        result["stations"].append({"id": sid, "name": name, "lat": lat, "lon": lon, **obs})
        time.sleep(1.5)
    if fresh == 0:
        print("no station returned valid data - keeping the previous stations.json"); sys.exit(0)
    with open("stations.json", "w") as f:
        json.dump(result, f, separators=(",", ":"))
    print("ok", fresh, "stations with fresh data")
