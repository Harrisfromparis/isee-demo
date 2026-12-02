"""Parser tests. Run: python3 -I collect/test_parsers.py  (from master-map/)"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import collect as c  # noqa: E402


def fx(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return f.read()


def test_trains():
    t = c.parse_irishrail_trains(fx("irishrail_trains.xml"))
    assert len(t) == 1, t  # the 0,0 train is dropped
    p = t[0]["properties"]
    assert p["code"] == "E848" and p["direction"] == "Northbound" and "Bray to Malahide" in p["message"]
    assert t[0]["geometry"]["coordinates"] == [-6.10046, 53.2043]


def test_stations():
    s = c.parse_irishrail_stations(fx("irishrail_stations.xml"))
    assert [x["properties"]["name"] for x in s] == ["Belfast", "Lisburn"]
    assert s[0]["properties"]["code"] == "BFSTC" and s[0]["geometry"]["coordinates"][1] == 54.6123


def test_luas():
    st = c.parse_luas_stops(fx("luas_stops.xml"))
    assert len(st) == 2 and st[0]["abrev"] == "STS" and st[0]["line"] == "Luas Green Line"
    f = c.parse_luas_forecast(fx("luas_forecast.xml"))
    assert f["inbound"][0]["due"] == "DUE" and f["outbound"][0]["dest"] == "Brides Glen"
    assert c.fmt_due(f["inbound"]).startswith("due (Broombridge)")


def test_carparks():
    r = c.parse_carparks(fx("carparks.xml"))
    assert len(r) == 2 and r[0] == {"name": "Setanta", "spaces": 120, "capacity": 400}


def test_met():
    from datetime import datetime, timezone
    w = c.parse_met(fx("met_forecast.xml"), now=datetime(2026, 12, 2, 11, 0, tzinfo=timezone.utc))
    assert w["temp"] == 3.1 and w["wind"] == 2.4 and w["rain"] == 0.4 and w["symbol"] == "LightRain", w


def test_gtfs():
    s = c.parse_gtfs_stops(fx("gtfs_stops.txt"))
    assert len(s) == 2 and s[0]["properties"]["name"] == "Parnell Square, Dublin"
    assert s[0]["geometry"]["coordinates"] == [-6.264, 53.3526]


def test_overpass():
    f = c.parse_overpass(json.loads(fx("overpass.json")), "x")
    assert len(f) == 2  # unnamed pharmacy dropped
    assert f[0]["properties"]["eircode"] == "D01 F5P2" and f[0]["properties"]["wheelchair"] == "yes"
    assert f[1]["geometry"]["coordinates"] == [-8.4698, 51.8993] and f[1]["properties"]["county"] == "Cork"


def test_csv_failte():
    rows = c.parse_csv_text(fx("ckan_failte.csv"))
    f = c.rows_to_features(rows, "Attractions")
    assert len(f) == 1 and f[0]["properties"]["name"] == "Waterford Treasures"
    assert f[0]["properties"]["website"].startswith("https://")


def test_itm():
    lon, lat = c.itm_to_wgs(715830, 734697)  # Dublin in ITM
    assert abs(lon + 6.26) < 0.05 and abs(lat - 53.35) < 0.05, (lon, lat)


def test_province():
    assert c.province_for("WATERFORD") == "Munster" and c.province_for("Co. Mayo") == "Connacht"
    assert c.province_for("Dún Laoghaire-Rathdown") == "Leinster" and c.province_for("Antrim") == "Ulster"


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            n += 1
            print("ok", k)
    print("%d tests passed" % n)
