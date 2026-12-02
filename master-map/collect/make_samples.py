"""Writes the SAMPLE data files and a baseline sources.json so the app works before the first Action run.
Run from master-map/:  python3 -I collect/make_samples.py   (the first real run overwrites everything)."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as c  # noqa: E402

P = c.point
S = "Sample until the first automatic refresh."
sample = {
    1: [P(-6.2603, 53.3497, {"name": "General Post Office (sample)", "category": "post_office", "address": "O'Connell Street, Dublin", "eircode": "D01 F5P2", "county": "Dublin", "website": "https://www.anpost.com", "wheelchair": "yes", "sample": True}),
        P(-6.2678, 53.3586, {"name": "Mater Misericordiae University Hospital (sample)", "category": "hospital", "address": "Eccles Street, Dublin", "county": "Dublin", "sample": True}),
        P(-8.4698, 51.8993, {"name": "Cork Opera House (sample)", "category": "theatre_arts", "address": "Emmet Place, Cork", "county": "Cork", "sample": True}),
        P(-9.0560, 53.2744, {"name": "Galway Cathedral (sample)", "category": "worship", "address": "Gaol Road, Galway", "county": "Galway", "sample": True}),
        P(-7.1101, 52.2593, {"name": "Waterford City Centre (sample pharmacy marker)", "category": "pharmacy", "address": "Waterford", "county": "Waterford", "sample": True}),
        P(-5.9526, 54.5936, {"name": "Royal Victoria Hospital (sample)", "category": "hospital", "address": "Grosvenor Road, Belfast", "eircode": "BT12 6BA", "sample": True}),
        P(-5.9283, 54.6015, {"name": "Belfast Central Library (sample)", "category": "library", "address": "Royal Avenue, Belfast", "sample": True})],
    9: [P(-6.2640, 53.3526, {"name": "Parnell Square (sample)", "code": "2", "mode": "bus", "category": "bus", "sample": True}),
        P(-7.1043, 52.2605, {"name": "Waterford Bus Station (sample)", "mode": "bus", "category": "bus", "sample": True})],
    10: c.parse_irishrail_stations(open("collect/fixtures/irishrail_stations.xml").read()) + c.parse_irishrail_trains(open("collect/fixtures/irishrail_trains.xml").read()),
    13: [P(-7.1101, 52.2593, {"name": "Waterford (sample)", "category": "forecast", "temp_c": 3.1, "rain_mm": 0.4, "wind_mps": 2.4, "wind_desc": "Light breeze", "symbol": "LightRain", "sample": True}),
         P(-6.2603, 53.3498, {"name": "Dublin (sample)", "category": "forecast", "temp_c": 4.0, "rain_mm": 0.0, "wind_mps": 3.1, "wind_desc": "Light breeze", "symbol": "Cloud", "sample": True})],
}
entries = {}
for s in c.SOURCES:
    e = {**c.public_meta(s), "status": "unverified", "count": 0, "files": [], "note": "Waiting for the first automatic refresh.", "updated": None}
    n = s["number"]
    if n == 5:
        e.update(status="no-map-data", note="Needs a free CRO API key and addresses must be geocoded before they can be mapped.", updated=c.now_iso())
    if n in sample:
        fn = "%02d-%s.geojson" % (n, s["slug"])
        c.write_json_atomic(os.path.join(c.DATA, fn), c.fc(sample[n]))
        e.update(status="sample", count=len(sample[n]), files=[{"file": fn, "count": len(sample[n])}], note=S, updated=c.now_iso())
        if n == 1:
            cats = {}
            for f in sample[n]:
                cats[f["properties"]["category"]] = cats.get(f["properties"]["category"], 0) + 1
            labels = {k: l for k, l, _ in c.OSM_CATEGORIES}
            e["categories"] = [{"key": k, "label": labels[k], "count": v} for k, v in cats.items()]
    entries[n] = e
c.save_sources_json(entries)
print("wrote baseline")
