#!/usr/bin/env python3
"""places.ie Master Map of Ireland - data collector.

Runs on GitHub Actions (the build workspace cannot reach the data sites).
Usage (from the master-map/ folder):
    python3 collect/collect.py --group live
    python3 collect/collect.py --group static
    python3 collect/collect.py --only 09,10
Each source is isolated: a failure keeps the previous good file.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
TZ = ZoneInfo("Europe/Dublin")
UA = "places.ie-master-map/1.0 (+https://github.com/Harrisfromparis/isee-demo)"
ISLAND_BBOX = (-11.0, 51.0, -5.0, 56.0)  # lon_min, lat_min, lon_max, lat_max (sanity filter)
MAX_FILE_BYTES = 8 * 1024 * 1024

OSM_LIC = "© OpenStreetMap contributors, ODbL 1.0"
CCBY = "Creative Commons Attribution 4.0 (CC BY 4.0) - check the dataset page for the exact licence"
OGL = "Open Government Licence v3.0 (OGL) - check the dataset page for the exact licence"

SESSION = requests.Session()
SESSION.headers["User-Agent"] = UA


def now_iso():
    return datetime.now(TZ).replace(microsecond=0).isoformat()


def http_get(url, params=None, timeout=60, retries=2, stream=False):
    last = None
    for i in range(retries + 1):
        try:
            r = SESSION.get(url, params=params, timeout=timeout, stream=stream)
            r.raise_for_status()
            return r
        except Exception as e:  # noqa
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


# --------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------
def lname(tag):
    return tag.rsplit("}", 1)[-1]


def fnum(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def in_island(lon, lat):
    return (ISLAND_BBOX[0] <= lon <= ISLAND_BBOX[2]) and (ISLAND_BBOX[1] <= lat <= ISLAND_BBOX[3])


def point(lon, lat, props):
    return {"type": "Feature",
            "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
            "properties": {k: v for k, v in props.items() if v not in (None, "")}}


def fc(features):
    return {"type": "FeatureCollection", "features": features}


def write_json_atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)
    return os.path.getsize(path)


def itm_to_wgs(x, y):
    """Convert Irish Transverse Mercator (2157) or Irish Grid (29902) to lon/lat."""
    from pyproj import Transformer
    epsg = 2157 if (y > 500000 or x > 400000) else 29902
    t = Transformer.from_crs(epsg, 4326, always_xy=True)
    return t.transform(x, y)


# --------------------------------------------------------------------------
# CSV / CKAN helpers (sources 2, 3, 4)
# --------------------------------------------------------------------------
def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


NAME_KEYS = ["name", "title", "schoolname", "officialname", "organisationname", "practicename", "facilityname",
             "attractionname", "establishmentname", "businessname", "sitename", "library", "librarianname", "school",
             "premisesname", "description"]
LAT_KEYS = ["latitude", "lat", "ycoord", "wgs84latitude", "geolat", "ycoordinate"]
LON_KEYS = ["longitude", "long", "lng", "lon", "xcoord", "wgs84longitude", "geolong", "xcoordinate"]
E_KEYS = ["easting", "eastings", "itmeast", "itmeasting", "x", "xitm", "xirishgrid"]
N_KEYS = ["northing", "northings", "itmnorth", "itmnorthing", "y", "yitm", "yirishgrid"]


def pick(keys_map, candidates):
    for c in candidates:
        if c in keys_map:
            return keys_map[c]
    return None


def decode_bytes(b):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


def rows_to_features(rows, category, extra=None):
    """rows: list of dicts (any CSV). Returns features; empty list when no coordinates found."""
    out = []
    if not rows:
        return out
    cols = {norm(k): k for k in rows[0].keys() if k}
    lat_c, lon_c = pick(cols, LAT_KEYS), pick(cols, LON_KEYS)
    e_c, n_c = pick(cols, E_KEYS), pick(cols, N_KEYS)
    name_c = pick(cols, NAME_KEYS)
    addr_cols = [orig for n, orig in cols.items() if "address" in n or n in ("town", "city", "county", "region", "addressregion")]
    ec_cols = [orig for n, orig in cols.items() if "eircode" in n or "postcode" in n]
    web_c = next((orig for n, orig in cols.items() if n in ("website", "url", "web", "websiteurl")), None)
    tel_c = next((orig for n, orig in cols.items() if "phone" in n or n.startswith("tel")), None)
    if not name_c:
        name_c = next((orig for n, orig in cols.items() if n not in LAT_KEYS + LON_KEYS + E_KEYS + N_KEYS), None)
    for r in rows:
        lon = lat = None
        if lat_c and lon_c:
            lat, lon = fnum(r.get(lat_c)), fnum(r.get(lon_c))
        if (lat is None or lon is None) and e_c and n_c:
            x, y = fnum(r.get(e_c)), fnum(r.get(n_c))
            if x is not None and y is not None and abs(x) > 1000:
                try:
                    lon, lat = itm_to_wgs(x, y)
                except Exception:  # noqa
                    lon = lat = None
        if lat is None or lon is None or not in_island(lon, lat):
            continue
        addr = ", ".join(str(r.get(c)).strip() for c in addr_cols if r.get(c) and str(r.get(c)).strip())
        props = {"name": (r.get(name_c) or "").strip() if name_c else "", "category": category,
                 "address": addr, "eircode": next((str(r[c]).strip() for c in ec_cols if r.get(c)), None),
                 "website": r.get(web_c) if web_c else None, "phone": r.get(tel_c) if tel_c else None}
        if extra:
            props.update(extra)
        if props["name"]:
            out.append(point(lon, lat, props))
    return out


def parse_csv_text(text):
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text), dialect=dialect))


def geojson_points(obj, category):
    out = []
    for f in (obj.get("features") or []):
        g = f.get("geometry") or {}
        if g.get("type") != "Point":
            continue
        x, y = g["coordinates"][:2]
        if abs(x) > 1000:
            try:
                x, y = itm_to_wgs(x, y)
            except Exception:  # noqa
                continue
        if not in_island(x, y):
            continue
        p = f.get("properties") or {}
        low = {norm(k): v for k, v in p.items()}
        name = next((str(low[k]) for k in NAME_KEYS if low.get(k)), "")
        if name:
            out.append(point(x, y, {"name": name, "category": category,
                                    "address": ", ".join(str(v) for k, v in low.items() if "address" in k and v),
                                    "website": low.get("website") or low.get("url"),
                                    "phone": low.get("phone") or low.get("telephone")}))
    return out


def ckan_features(base, queries, fq=None, max_pkgs=3, max_res=2, max_features=20000, log=None):
    """Search CKAN, download CSV/GeoJSON resources that carry coordinates."""
    feats, seen_urls, notes = [], set(), []
    for q in queries:
        try:
            params = {"q": q, "rows": max_pkgs}
            if fq:
                params["fq"] = fq
            res = http_get(base + "package_search", params=params, timeout=45).json()
            pkgs = res.get("result", {}).get("results", [])
        except Exception as e:  # noqa
            notes.append("search '%s' failed: %s" % (q, type(e).__name__))
            continue
        for pkg in pkgs:
            title = pkg.get("title") or pkg.get("name")
            used = 0
            for rs in pkg.get("resources", []):
                fmt = (rs.get("format") or "").upper()
                url = rs.get("url") or ""
                if fmt not in ("CSV", "GEOJSON", "JSON") or not url or url in seen_urls or used >= max_res:
                    continue
                seen_urls.add(url)
                try:
                    r = http_get(url, timeout=90)
                    if fmt == "CSV" or url.lower().endswith(".csv"):
                        got = rows_to_features(parse_csv_text(decode_bytes(r.content)), title)
                    else:
                        got = geojson_points(r.json(), title)
                except Exception as e:  # noqa
                    notes.append("%s: %s" % (title, type(e).__name__))
                    continue
                if got:
                    used += 1
                    feats.extend(got)
                    if log:
                        log("  %s -> %d points" % (title, len(got)))
                if len(feats) >= max_features:
                    return feats, notes
            time.sleep(0.5)
    return feats, notes


# --------------------------------------------------------------------------
# Source 1: OpenStreetMap via Overpass
# --------------------------------------------------------------------------
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
OSM_CATEGORIES = [
    ("gp", "GP / doctors", ['["amenity"="doctors"]', '["healthcare"="doctor"]']),
    ("pharmacy", "Pharmacies", ['["amenity"="pharmacy"]']),
    ("hospital", "Hospitals", ['["amenity"="hospital"]']),
    ("dentist", "Dentists", ['["amenity"="dentist"]']),
    ("bank", "Banks", ['["amenity"="bank"]']),
    ("post_office", "Post offices", ['["amenity"="post_office"]']),
    ("library", "Libraries", ['["amenity"="library"]']),
    ("worship", "Places of worship", ['["amenity"="place_of_worship"]']),
    ("police", "Police (Garda / PSNI)", ['["amenity"="police"]']),
    ("fire", "Fire stations", ['["amenity"="fire_station"]']),
    ("school", "Schools", ['["amenity"="school"]']),
    ("theatre_arts", "Theatres and arts centres", ['["amenity"="theatre"]', '["amenity"="arts_centre"]']),
    ("cafe", "Cafes", ['["amenity"="cafe"]']),
    ("restaurant", "Restaurants", ['["amenity"="restaurant"]']),
    ("social", "Social facilities", ['["amenity"="social_facility"]']),
]
AREAS = '(area["ISO3166-1"="IE"][admin_level=2];area["ISO3166-2"="GB-NIR"];)->.isl;'


def overpass_query(selectors):
    body = "".join("nwr%s(area.isl);" % s for s in selectors)
    return '[out:json][timeout:240];%s(%s);out center tags;' % (AREAS, body)


def parse_overpass(data, category):
    out = []
    for el in data.get("elements", []):
        t = el.get("tags") or {}
        name = (t.get("name") or t.get("name:en") or "").strip()
        if not name:
            continue
        if "lat" in el:
            lat, lon = el["lat"], el["lon"]
        elif el.get("center"):
            lat, lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue
        parts = [t.get("addr:housename"), " ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street")) if x),
                 t.get("addr:suburb"), t.get("addr:city") or t.get("addr:town") or t.get("addr:place"), t.get("addr:county")]
        out.append(point(lon, lat, {
            "name": name, "category": category,
            "address": ", ".join(p for p in parts if p),
            "county": t.get("addr:county"),
            "eircode": t.get("addr:postcode") or t.get("postal_code") or t.get("eircode"),
            "website": t.get("website") or t.get("contact:website"),
            "phone": t.get("phone") or t.get("contact:phone"),
            "wheelchair": t.get("wheelchair"),
            "osm": "%s/%s" % (el.get("type"), el.get("id")),
        }))
    return out


def overpass_run(query):
    last = None
    for ep in OVERPASS:
        try:
            r = SESSION.post(ep, data={"data": query}, timeout=300)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa
            last = e
            time.sleep(10)
    raise last


DIRECTORY = os.path.join(os.path.dirname(ROOT), "seat-finder", "data")
DIR_LABELS = {
    "health": "Health and therapy", "education": "Schools and education", "worship": "Places of worship",
    "libraries": "Libraries", "arts": "Theatres, cinemas and arts", "cafes": "Cafes",
    "food": "Restaurants, pubs and takeaways", "public": "Public services", "stay": "Hotels and places to stay",
    "leisure": "Sport and leisure", "shops": "Shops", "offices": "Offices and business services",
    "trades": "Trades and industry",
}


def collect_01(ctx):
    """Reuse the places directory the repo already builds weekly from the
    Geofabrik OpenStreetMap extract (seat-finder/data/<county>/<category>.json).
    No Overpass calls: the whole-island queries were far too slow."""
    if not os.path.isdir(DIRECTORY):
        raise RuntimeError("The places directory (seat-finder/data) was not found in the repo.")
    per_cat = {}
    for county in sorted(os.listdir(DIRECTORY)):
        cdir = os.path.join(DIRECTORY, county)
        if not os.path.isdir(cdir):
            continue
        for fn in sorted(os.listdir(cdir)):
            if not fn.endswith(".json"):
                continue
            key = fn[:-5]
            with open(os.path.join(cdir, fn), encoding="utf-8") as fh:
                d = json.load(fh)
            cname = d.get("county") or county.replace("-", " ").title()
            for pl in d.get("places", []):
                lat, lon = fnum(pl.get("lat")), fnum(pl.get("lon"))
                if lat is None or lon is None or not pl.get("n"):
                    continue
                per_cat.setdefault(key, []).append(point(lon, lat, {
                    "name": pl.get("n"), "category": key, "type": pl.get("t") or None,
                    "address": pl.get("a") or None, "eircode": pl.get("e") or None,
                    "county": cname, "website": pl.get("w") or None, "phone": pl.get("p") or None,
                }))
    if not per_cat:
        raise RuntimeError("The places directory is empty.")
    files = {"%s-%s.geojson" % (ctx.fname, k): (v, k) for k, v in per_cat.items()}
    cats = [{"key": k, "label": DIR_LABELS.get(k, k.title()), "count": len(v)} for k, v in sorted(per_cat.items())]
    total = sum(len(v) for v in per_cat.values())
    return {"files": files, "categories": cats, "count": total,
            "note": "Republic of Ireland's 26 counties, from the places.ie directory built weekly from OpenStreetMap. "
                    "Northern Ireland places come from layer 2."}


# --------------------------------------------------------------------------
# Source 2: OpenDataNI  /  3: data.gov.ie schools  /  4: Failte Ireland
# --------------------------------------------------------------------------
ODNI_BASE = "https://admin.opendatani.gov.uk/api/3/action/"
GOVIE_BASE = "https://data.gov.ie/api/3/action/"


def collect_02(ctx):
    feats, notes = ckan_features(ODNI_BASE, ["GP practices", "libraries", "leisure centres", "schools"], max_pkgs=3, log=ctx.log)
    if not feats:
        raise RuntimeError("No datasets with coordinates were found. " + "; ".join(notes[:2]))
    return {"features": feats}


def collect_03(ctx):
    feats, notes = ckan_features(GOVIE_BASE, ["primary schools", "post-primary schools"], fq="organization:department-of-education",
                                 max_pkgs=4, log=ctx.log)
    if not feats:
        return {"no_map": "The school lists only give addresses and Eircodes, not coordinates, so they cannot be mapped yet."}
    return {"features": feats}


def collect_04(ctx):
    feats, notes = ckan_features(GOVIE_BASE, ["attractions", "activities", "accommodation"], fq="organization:failte-ireland",
                                 max_pkgs=4, log=ctx.log)
    if not feats:
        raise RuntimeError("No Failte Ireland CSV with latitude/longitude could be read. " + "; ".join(notes[:2]))
    return {"features": feats}


def collect_05(ctx):
    return {"no_map": "Needs a free CRO API key and addresses must be geocoded before they can be mapped."}


# --------------------------------------------------------------------------
# Source 6: boundaries (ArcGIS hub + OSM for Northern Ireland counties)
# --------------------------------------------------------------------------
ARC = "https://services-eu1.arcgis.com/FH5XCsx8rYXqnjF5/arcgis/rest/services/"
COUNTY_SVC = ARC + "Counties___OSi_National_Statutory_Boundaries___Generalised_20m/FeatureServer/0/query"
PROVINCE_OF = {}
for _p, _cs in {
    "Leinster": "Carlow Dublin Kildare Kilkenny Laois Longford Louth Meath Offaly Westmeath Wexford Wicklow Fingal Dun Laoghaire South Dublin Dublin City".split(" "),
    "Munster": "Clare Cork Kerry Limerick Tipperary Waterford".split(" "),
    "Connacht": "Galway Leitrim Mayo Roscommon Sligo".split(" "),
    "Ulster": "Cavan Donegal Monaghan Antrim Armagh Down Fermanagh Londonderry Derry Tyrone".split(" "),
}.items():
    for _c in _cs:
        PROVINCE_OF[_c.lower()] = _p


def province_for(name):
    n = re.sub(r"^(county|co\.?|city of|city and county of)\s+", "", name.strip().lower())
    n = n.replace("ú", "u").replace("á", "a")
    if n in PROVINCE_OF:
        return PROVINCE_OF[n]
    for k, v in PROVINCE_OF.items():
        if k in n:
            return v
    return None


def arcgis_geojson(url, where="1=1", page=1000, max_pages=20):
    feats, offset = [], 0
    for _ in range(max_pages):
        r = http_get(url, params={"where": where, "outFields": "*", "outSR": 4326, "f": "geojson",
                                  "resultOffset": offset, "resultRecordCount": page}, timeout=120).json()
        got = r.get("features") or []
        feats.extend(got)
        if len(got) < page and not r.get("exceededTransferLimit"):
            break
        offset += len(got)
    return feats


def best_name(props, prefer=("english", "eng_name", "county", "name_en", "name", "logainm")):
    low = {k.lower(): v for k, v in props.items() if isinstance(v, str) and v.strip()}
    for p in prefer:
        for k, v in low.items():
            if p in k:
                return v.strip()
    return next(iter(low.values()), "")


def simplify_feature(f, tol, kind=None, extra=None):
    from shapely.geometry import shape, mapping
    g = shape(f["geometry"]).simplify(tol, preserve_topology=True)
    if g.is_empty:
        return None
    geom = mapping(g)

    def rnd(c):
        return [rnd(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], 4), round(c[1], 4)]
    geom = {"type": geom["type"], "coordinates": rnd(geom["coordinates"])}
    props = dict(f.get("properties") or {})
    return {"type": "Feature", "geometry": geom, "properties": props}


def ni_counties(ctx):
    names = ["Antrim", "Armagh", "Down", "Fermanagh", "Londonderry", "Tyrone"]
    q = ('[out:json][timeout:240];rel["boundary"~"administrative|historic"]["name"~"^County (%s)$"](54.0,-8.3,55.4,-5.3);out geom;' %
         "|".join(names))
    data = overpass_run(q)
    from shapely.geometry import LineString, mapping
    from shapely.ops import linemerge, polygonize, unary_union
    out = {}
    for el in data.get("elements", []):
        nm = (el.get("tags") or {}).get("name", "").replace("County ", "")
        lines = []
        for m in el.get("members", []):
            if m.get("role") in ("outer", "") and m.get("geometry"):
                lines.append(LineString([(p["lon"], p["lat"]) for p in m["geometry"]]))
        polys = list(polygonize(linemerge(lines))) if lines else []
        if polys and nm in names:
            out[nm] = out.get(nm, []) + polys
    feats = []
    for nm, polys in out.items():
        g = unary_union(polys).simplify(0.003, preserve_topology=True)
        feats.append({"type": "Feature", "geometry": mapping(g), "properties": {"name": nm}})
    return feats


def collect_06(ctx):
    from shapely.geometry import shape, mapping
    from shapely.ops import unary_union
    raw = arcgis_geojson(COUNTY_SVC)
    feats, polys_by_prov = [], {}
    for f in raw:
        nm = best_name(f.get("properties") or {})
        sf = simplify_feature(f, 0.002)
        if not sf or not nm:
            continue
        prov = province_for(nm) or ""
        sf["properties"] = {"kind": "county", "name": nm.title() if nm.isupper() else nm, "province": prov}
        feats.append(sf)
        if prov:
            polys_by_prov.setdefault(prov, []).append(shape(sf["geometry"]))
    note = ""
    try:
        for f in ni_counties(ctx):
            sf = simplify_feature(f, 0.002)
            sf["properties"] = {"kind": "county", "name": f["properties"]["name"], "province": "Ulster", "jurisdiction": "NI"}
            feats.append(sf)
            polys_by_prov.setdefault("Ulster", []).append(shape(sf["geometry"]))
    except Exception as e:  # noqa
        note = " Northern Ireland counties could not be added this run (%s)." % type(e).__name__
    for prov, polys in polys_by_prov.items():
        try:
            g = unary_union([p.buffer(0.0005) for p in polys]).simplify(0.003, preserve_topology=True)
            feats.append({"type": "Feature", "geometry": mapping(g), "properties": {"kind": "province", "name": prov}})
        except Exception:  # noqa
            pass
    if not any(f["properties"]["kind"] == "county" for f in feats):
        raise RuntimeError("County boundaries returned no features.")
    return {"features": feats, "note": "Counties (Republic: Tailte Eireann; Northern Ireland: OpenStreetMap) and provinces dissolved from them." + note}


# --------------------------------------------------------------------------
# Source 7: townlands.ie civil parishes (fallback baronies)
# --------------------------------------------------------------------------
TL = "https://www.townlands.ie/static/downloads/%s.geojson.zip"


def collect_07(ctx):
    last = None
    for layer in ("civil_parishes", "baronies"):
        try:
            r = http_get(TL % layer, timeout=300)
            z = zipfile.ZipFile(io.BytesIO(r.content))
            member = next(n for n in z.namelist() if n.lower().endswith((".geojson", ".json")))
            obj = json.loads(z.read(member).decode("utf-8"))
            for tol in (0.0015, 0.003, 0.006):
                feats = []
                for f in obj.get("features", []):
                    p = f.get("properties") or {}
                    sf = simplify_feature(f, tol)
                    if not sf:
                        continue
                    sf["properties"] = {"name": p.get("name_en") or p.get("NAME_EN") or p.get("name") or p.get("NAME") or "",
                                        "kind": layer.replace("_", " ")[:-1] if layer.endswith("s") else layer,
                                        "county": p.get("county") or p.get("COUNTY") or p.get("co_name")}
                    feats.append(sf)
                if len(json.dumps(fc(feats), separators=(",", ":"))) < 30 * 1024 * 1024:
                    break
            return {"features": feats, "note": "%s layer; simplified. Draws at zoom 10 and closer." % layer.replace("_", " ").capitalize()}
        except Exception as e:  # noqa
            last = e
    raise last


# --------------------------------------------------------------------------
# Source 8: GeoHive local electoral areas
# --------------------------------------------------------------------------
LEA_SVC = ARC + "Local_Electoral_Areas___OSi_National_Statutory_Boundaries___Generalised_20m/FeatureServer/0/query"


def collect_08(ctx):
    feats = []
    for f in arcgis_geojson(LEA_SVC):
        sf = simplify_feature(f, 0.002)
        if sf:
            sf["properties"] = {"name": best_name(f.get("properties") or {}), "kind": "local electoral area"}
            feats.append(sf)
    if not feats:
        raise RuntimeError("GeoHive returned no local electoral areas.")
    return {"features": feats}


# --------------------------------------------------------------------------
# Source 9: TFI GTFS stops
# --------------------------------------------------------------------------
GTFS_URL = "https://www.transportforireland.ie/transitData/Data/GTFS_All.zip"


def guess_mode(name):
    n = name.lower()
    if "luas" in n or "tram" in n:
        return "tram"
    if "rail" in n or "dart" in n or (" station" in n and "bus" not in n):
        return "rail"
    return "bus"


def parse_gtfs_stops(text):
    out = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        lat, lon = fnum(r.get("stop_lat")), fnum(r.get("stop_lon"))
        if lat is None or lon is None or not in_island(lon, lat):
            continue
        name = (r.get("stop_name") or "").strip()
        out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                    "properties": {"name": name, "code": r.get("stop_code") or r.get("stop_id"), "mode": guess_mode(name)}})
    return out


def collect_09(ctx):
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "gtfs.zip")
        with http_get(GTFS_URL, timeout=600, stream=True) as r:
            with open(path, "wb") as fh:
                for chunk in r.iter_content(1 << 20):
                    fh.write(chunk)
        with zipfile.ZipFile(path) as z:
            member = next(n for n in z.namelist() if n.lower().endswith("stops.txt"))
            feats = parse_gtfs_stops(z.read(member).decode("utf-8", "replace"))
    if not feats:
        raise RuntimeError("stops.txt contained no usable stops.")
    for f in feats:
        f["properties"]["category"] = f["properties"]["mode"]
    return {"features": feats}


# --------------------------------------------------------------------------
# Source 10: Irish Rail live
# --------------------------------------------------------------------------
IR = "http://api.irishrail.ie/realtime/realtime.asmx/"


def xml_records(text, record_tag):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    for el in root.iter():
        if lname(el.tag) == record_tag:
            yield {lname(c.tag): (c.text or "").strip() for c in el}


def parse_irishrail_trains(text):
    out = []
    for r in xml_records(text, "objTrainPositions"):
        lat, lon = fnum(r.get("TrainLatitude")), fnum(r.get("TrainLongitude"))
        if not lat or not lon:
            continue
        out.append(point(lon, lat, {"name": "Train " + r.get("TrainCode", ""), "kind": "train", "category": "train",
                                    "code": r.get("TrainCode"), "status": "running" if r.get("TrainStatus") == "R" else "not yet running",
                                    "message": r.get("PublicMessage"), "direction": r.get("Direction"), "date": r.get("TrainDate")}))
    return out


def parse_irishrail_stations(text):
    out = []
    for r in xml_records(text, "objStation"):
        lat, lon = fnum(r.get("StationLatitude")), fnum(r.get("StationLongitude"))
        if not lat or not lon:
            continue
        out.append(point(lon, lat, {"name": r.get("StationDesc"), "kind": "station", "category": "station",
                                    "code": r.get("StationCode"), "alias": r.get("StationAlias")}))
    return out


def collect_10(ctx):
    trains = parse_irishrail_trains(http_get(IR + "getCurrentTrainsXML", timeout=30).text)
    stations = parse_irishrail_stations(http_get(IR + "getAllStationsXML", timeout=30).text)
    feats = stations + trains
    if not feats:
        raise RuntimeError("Irish Rail returned no stations or trains.")
    return {"features": feats, "note": "%d stations, %d trains with a position." % (len(stations), len(trains))}


# --------------------------------------------------------------------------
# Source 11: Luas
# --------------------------------------------------------------------------
LUAS = "https://luasforecasts.rpa.ie/xml/get.ashx"


def parse_luas_stops(text):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    out = []

    def walk(el, line):
        for c in el:
            t = lname(c.tag)
            if t == "line":
                walk(c, c.get("name") or line)
            elif t == "stop":
                lat, lon = fnum(c.get("lat")), fnum(c.get("long") or c.get("lon"))
                if lat and lon:
                    out.append({"name": (c.text or "").strip(), "abrev": c.get("abrev"), "lat": lat, "lon": lon, "line": line})
            else:
                walk(c, line)
    walk(root, "")
    return out


def parse_luas_forecast(text):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    res = {"message": "", "inbound": [], "outbound": []}
    for el in root.iter():
        t = lname(el.tag)
        if t == "message":
            res["message"] = (el.text or "").strip()
        elif t == "direction":
            key = "inbound" if (el.get("name") or "").lower().startswith("in") else "outbound"
            for tr in el:
                if lname(tr.tag) == "tram":
                    res[key].append({"due": tr.get("dueMins"), "dest": tr.get("destination")})
    return res


def fmt_due(lst):
    return ", ".join("%s (%s)" % ("due" if str(x["due"]).upper() == "DUE" else str(x["due"]) + " min", x["dest"]) for x in lst[:3])


def collect_11(ctx):
    stops = parse_luas_stops(http_get(LUAS, params={"action": "stops", "encrypt": "false"}, timeout=30).text)
    if not stops:
        raise RuntimeError("Luas stop list was empty or in an unexpected format.")
    deadline = time.time() + 100

    def one(s):
        if time.time() > deadline:
            return s, None
        try:
            return s, parse_luas_forecast(http_get(LUAS, params={"action": "forecast", "stop": s["abrev"], "encrypt": "false"},
                                                   timeout=15, retries=0).text)
        except Exception:  # noqa
            return s, None
    feats = []
    with ThreadPoolExecutor(8) as ex:
        for s, fcst in ex.map(one, stops):
            p = {"name": s["name"], "kind": "luas stop", "category": "tram", "code": s["abrev"], "line": s["line"]}
            if fcst:
                p.update({"message": fcst["message"], "inbound": fmt_due(fcst["inbound"]), "outbound": fmt_due(fcst["outbound"]),
                          "next_inbound_mins": fcst["inbound"][0]["due"] if fcst["inbound"] else None,
                          "next_outbound_mins": fcst["outbound"][0]["due"] if fcst["outbound"] else None})
            feats.append(point(s["lon"], s["lat"], p))
    return {"features": feats}


# --------------------------------------------------------------------------
# Source 12: Dublin car parks
# --------------------------------------------------------------------------
CARPARK_URL = "https://opendata.dublincity.ie/TrafficOpenData/CP_TR/CPDATA.xml"
# Approximate positions (degrees) for car parks placed confidently by name. Others stay unplaced.
CARPARK_COORDS = {
    "setanta": (53.3409, -6.2551),
    "drury street": (53.3426, -6.2639),
    "arnotts": (53.3477, -6.2625),
    "christchurch": (53.3431, -6.2715),
    "brown thomas": (53.3419, -6.2600),
    "jervis": (53.3487, -6.2650),
    "ilac": (53.3487, -6.2686),
    "parnell": (53.3524, -6.2630),
    "trinity street": (53.3434, -6.2625),
    "fleet street": (53.3454, -6.2595),
}


def parse_carparks(text):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    out = []
    for el in root.iter():
        d = {norm(k): v for k, v in el.attrib.items()}
        for c in el:
            if len(c) == 0 and c.text:
                d.setdefault(norm(lname(c.tag)), c.text.strip())
        name = next((d[k] for k in ("name", "carpark", "carparkname", "description", "shortdescription") if d.get(k)), None)
        spaces = next((d[k] for k in ("spaces", "freespaces", "spacesavailable", "available", "spacesfree", "free") if k in d), None)
        if name and spaces is not None and fnum(spaces) is not None:
            cap = next((d[k] for k in ("capacity", "total", "totalspaces") if k in d), None)
            out.append({"name": name, "spaces": int(fnum(spaces)), "capacity": int(fnum(cap)) if fnum(cap) is not None else None})
    return out


def collect_12(ctx):
    recs = parse_carparks(http_get(CARPARK_URL, timeout=30).text)
    if not recs:
        raise RuntimeError("Car park feed was empty or in an unexpected format.")
    feats, unplaced = [], 0
    for r in recs:
        key = next((k for k in CARPARK_COORDS if k in r["name"].lower()), None)
        if not key:
            unplaced += 1
            continue
        lat, lon = CARPARK_COORDS[key]
        feats.append(point(lon, lat, {"name": r["name"], "category": "car park", "spaces": r["spaces"], "capacity": r["capacity"],
                                      "position": "approximate"}))
    if not feats:
        raise RuntimeError("None of the %d car parks could be placed by name." % len(recs))
    return {"features": feats, "note": "%d car parks placed (approximate positions); %d not placed because the feed has no coordinates." % (len(feats), unplaced)}


# --------------------------------------------------------------------------
# Source 13: Met Eireann
# --------------------------------------------------------------------------
MET = "http://openaccess.pf.api.met.ie/metno-wdb2ts/locationforecast"
COUNTY_TOWNS = [
    ("Carlow", 52.8365, -6.9341), ("Cavan", 53.9908, -7.3606), ("Ennis", 52.8463, -8.9807), ("Cork", 51.8985, -8.4756),
    ("Lifford", 54.8310, -7.4830), ("Dublin", 53.3498, -6.2603), ("Galway", 53.2707, -9.0568), ("Tralee", 52.2704, -9.7026),
    ("Naas", 53.2159, -6.6669), ("Kilkenny", 52.6541, -7.2448), ("Portlaoise", 53.0344, -7.2997), ("Carrick-on-Shannon", 53.9453, -8.0897),
    ("Limerick", 52.6638, -8.6267), ("Longford", 53.7276, -7.7993), ("Dundalk", 54.0000, -6.4167), ("Castlebar", 53.8000, -9.5167),
    ("Trim", 53.5553, -6.7914), ("Monaghan", 54.2492, -6.9683), ("Tullamore", 53.2739, -7.4889), ("Roscommon", 53.6333, -8.1833),
    ("Sligo", 54.2697, -8.4694), ("Nenagh", 52.8614, -8.1967), ("Waterford", 52.2593, -7.1101), ("Mullingar", 53.5259, -7.3381),
    ("Wexford", 52.3369, -6.4633), ("Wicklow", 52.9808, -6.0446),
    ("Belfast", 54.5973, -5.9301), ("Armagh", 54.3503, -6.6528), ("Downpatrick", 54.3277, -5.7164),
    ("Enniskillen", 54.3438, -7.6399), ("Derry", 54.9966, -7.3086), ("Omagh", 54.5978, -7.3069),
]


def parse_met(text, now=None):
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    now = now or datetime.now(ZoneInfo("UTC"))
    best = {}
    for tm in root.iter():
        if lname(tm.tag) != "time":
            continue
        try:
            frm = datetime.fromisoformat(tm.get("from").replace("Z", "+00:00"))
            to = datetime.fromisoformat(tm.get("to").replace("Z", "+00:00"))
        except Exception:  # noqa
            continue
        if to < now:
            continue
        for e in tm.iter():
            t = lname(e.tag)
            if t == "temperature" and "temp" not in best:
                best["temp"], best["time"] = fnum(e.get("value")), tm.get("from")
            elif t == "windSpeed" and "wind" not in best:
                best["wind"] = fnum(e.get("mps"))
                best["wind_name"] = e.get("name")
            elif t == "precipitation" and "rain" not in best and to > frm:
                best["rain"] = fnum(e.get("value"))
            elif t == "symbol" and "symbol" not in best and to > frm:
                best["symbol"] = e.get("id")
    return best


def collect_13(ctx):
    feats, fails = [], 0
    for name, lat, lon in COUNTY_TOWNS:
        try:
            # the API wants a literal "lat=..;long=.." query string, so build the URL by hand
            w = parse_met(http_get("%s?lat=%s;long=%s" % (MET, lat, lon), timeout=30, retries=1).text)
            if not w:
                raise ValueError("empty")
            feats.append(point(lon, lat, {"name": name, "category": "forecast", "temp_c": w.get("temp"), "rain_mm": w.get("rain"),
                                          "wind_mps": w.get("wind"), "wind_desc": w.get("wind_name"), "symbol": w.get("symbol"),
                                          "forecast_from": w.get("time")}))
        except Exception:  # noqa
            fails += 1
        time.sleep(0.4)
    if not feats:
        raise RuntimeError("Met Eireann returned no forecasts.")
    return {"features": feats, "note": "%d county towns%s." % (len(feats), ", %d failed this run" % fails if fails else "")}


# --------------------------------------------------------------------------
# Source 14: Dublin noise monitors (Sonitus) - may be dead
# --------------------------------------------------------------------------
NOISE_URLS = [
    "http://dublincitynoise.sonitussystems.com/applications/api/dublinnoisedata.php?returnType=json",
    "http://dublincitynoise.sonitussystems.com/applications/api/dublinnoisedata.php",
]


def parse_noise_json(obj):
    items = obj if isinstance(obj, list) else (obj.get("data") or obj.get("locations") or [])
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        low = {norm(k): v for k, v in it.items()}
        lat = fnum(low.get("latitude") or low.get("lat"))
        lon = fnum(low.get("longitude") or low.get("lng") or low.get("lon") or low.get("long"))
        if lat and lon and in_island(lon, lat):
            out.append(point(lon, lat, {"name": str(low.get("name") or low.get("location") or low.get("locationname") or "Noise monitor"),
                                        "category": "noise monitor", "laeq": low.get("laeq") or low.get("leq"),
                                        "time": low.get("time") or low.get("datetime")}))
    return out


def collect_14(ctx):
    last = None
    for u in NOISE_URLS:
        try:
            feats = parse_noise_json(http_get(u, timeout=20, retries=0).json())
            if feats:
                return {"features": feats}
        except Exception as e:  # noqa
            last = e
    raise RuntimeError("The Sonitus noise feed did not answer with monitor locations (it may have been retired).")


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------
def S(n, name, slug, group, kind, desc, url, lic, fn, run, min_zoom=None, live=False, cluster=True):
    return {"number": n, "name": name, "slug": slug, "group": group, "kind": kind, "description": desc, "url": url,
            "licence": lic, "fn": fn, "run": run, "minZoom": min_zoom, "live": live, "cluster": cluster}


SOURCES = [
    S(1, "OpenStreetMap Ireland", "openstreetmap-ireland", "Directory", "points", "70,000 named places in all 26 counties: health, schools, public services, shops and more.",
      "https://download.geofabrik.de/europe/ireland-and-northern-ireland.html", OSM_LIC, collect_01, "static"),
    S(2, "OpenDataNI", "opendatani", "Directory", "points", "Northern Ireland GP practices, libraries, leisure centres and schools.",
      "https://www.opendatani.gov.uk/", "Open Government Licence v3.0 (OGL) - check each dataset", collect_02, "static"),
    S(3, "data.gov.ie schools", "schools-data-gov-ie", "Directory", "points", "Primary and post-primary schools from the Department of Education.",
      "https://data.gov.ie/", CCBY, collect_03, "static"),
    S(4, "Failte Ireland", "failte-ireland", "Directory", "points", "Visitor attractions, activities and accommodation.",
      "https://data.gov.ie/organization/failte-ireland", CCBY, collect_04, "static"),
    S(5, "CRO Open Services", "cro", "Directory", "points", "Company register (Companies Registration Office).",
      "https://services.cro.ie/", "CRO open services terms - see source", collect_05, "static"),
    S(6, "Tailte Eireann boundaries", "tailte-eireann-boundaries", "Directory", "boundary", "County and province outlines for all 32 counties.",
      "https://data-osi.opendata.arcgis.com/", "CC BY 4.0, Tailte Eireann (formerly OSi); NI counties (c) OpenStreetMap contributors, ODbL", collect_06, "static"),
    S(7, "townlands.ie", "townlands", "Directory", "boundary", "Civil parish outlines (zoom in to see them).",
      "https://www.townlands.ie/page/download/", "Data from townlands.ie, (c) OpenStreetMap contributors, ODbL", collect_07, "static", min_zoom=10),
    S(8, "GeoHive", "geohive", "Directory", "boundary", "Local electoral areas from Tailte Eireann GeoHive.",
      "https://data-osi.opendata.arcgis.com/", "CC BY 4.0, Tailte Eireann (GeoHive)", collect_08, "static"),
    S(9, "Transport for Ireland stops", "tfi-gtfs-stops", "Navigation", "points", "Bus, rail and tram stops from the national GTFS timetable.",
      GTFS_URL, "TFI open data, CC BY 4.0 - see transportforireland.ie", collect_09, "static"),
    S(10, "Irish Rail live trains", "irish-rail-live", "Navigation", "points", "Train positions and stations, updated every few minutes.",
      "http://api.irishrail.ie/realtime/realtime.asmx", "Iarnrod Eireann open data, CC BY 4.0", collect_10, "live", live=True, cluster=False),
    S(11, "Luas live", "luas-live", "Navigation", "points", "Luas stops with next trams due.",
      "https://luasforecasts.rpa.ie/", "TII / Luas open data - see source terms", collect_11, "live", live=True, cluster=False),
    S(12, "Dublin car parks", "dublin-car-parks", "Navigation", "points", "Free spaces in Dublin city multi-storey car parks.",
      CARPARK_URL, "Dublin City Council open data, CC BY 4.0", collect_12, "live", live=True, cluster=False),
    S(13, "Met Eireann forecast", "met-eireann", "Navigation", "points", "Forecast for each county town (updated hourly).",
      "http://openaccess.pf.api.met.ie/", "Met Eireann, CC BY 4.0", collect_13, "hourly", live=True, cluster=False),
    S(14, "Dublin city noise", "dublin-noise", "Navigation", "points", "Noise monitors across Dublin city.",
      "http://dublincitynoise.sonitussystems.com/", "Dublin City Council / Sonitus open data - see source", collect_14, "live", live=True, cluster=False),
]
BY_NUM = {s["number"]: s for s in SOURCES}


def public_meta(s):
    return {k: v for k, v in s.items() if k not in ("fn", "run")}


def load_sources_json():
    p = os.path.join(DATA, "sources.json")
    try:
        with open(p, encoding="utf-8") as f:
            return {e["number"]: e for e in json.load(f).get("sources", [])}
    except Exception:  # noqa
        return {}


def save_sources_json(entries):
    out = {"generated": now_iso(), "sources": [entries[n] for n in sorted(entries)]}
    write_json_atomic(os.path.join(DATA, "sources.json"), out)


class Ctx:
    def __init__(self, src):
        self.src = src
        self.fname = "%02d-%s" % (src["number"], src["slug"])

    def log(self, msg):
        print(msg, flush=True)


def run_source(src, prev):
    ctx = Ctx(src)
    entry = dict(public_meta(src))
    for k in ("status", "count", "updated", "files", "categories", "note"):
        if k in prev:
            entry[k] = prev[k]
    entry.setdefault("status", "unverified")
    entry.setdefault("count", 0)
    entry.setdefault("files", [])
    try:
        res = src["fn"](ctx)
        if "no_map" in res:
            entry.update(status="no-map-data", note=res["no_map"], count=0, files=[], updated=now_iso())
            return entry
        if "features" in res:
            fn = ctx.fname + ".geojson"
            write_json_atomic(os.path.join(DATA, fn), fc(res["features"]))
            files = [{"file": fn, "count": len(res["features"])}]
            count = len(res["features"])
        else:
            files, count = [], res["count"]
            for fn, (feats, cat) in res["files"].items():
                write_json_atomic(os.path.join(DATA, fn), fc(feats))
                files.append({"file": fn, "count": len(feats), **({"category": cat} if cat else {})})
            for old in entry.get("files", []):  # tidy files from a previous layout
                if old["file"] not in [f["file"] for f in files]:
                    try:
                        os.remove(os.path.join(DATA, old["file"]))
                    except OSError:
                        pass
            if res.get("categories"):
                entry["categories"] = res["categories"]
        entry.update(status="ok", count=count, files=files, updated=now_iso(), note=res.get("note", ""))
    except Exception as e:  # noqa - isolation: never stop the others
        was_sample = entry.get("status") == "sample"
        entry["status"] = "failed"
        entry["note"] = "%s %s" % (friendly_error(e), "Showing the sample data." if was_sample and entry.get("files")
                                   else "Showing the last good data." if entry.get("files") else "No data yet.")
        print("  FAILED: %s" % e, flush=True)
    return entry


def friendly_error(e):
    """Short plain-English reason (no stack traces or URLs)."""
    if isinstance(e, requests.exceptions.Timeout):
        return "The source took too long to answer."
    if isinstance(e, requests.exceptions.ConnectionError):
        return "The source could not be reached."
    if isinstance(e, requests.exceptions.HTTPError):
        code = getattr(getattr(e, "response", None), "status_code", "")
        return "The source returned an error (%s)." % code
    if isinstance(e, RuntimeError):
        return str(e).strip().splitlines()[0][:200]
    if isinstance(e, (ET.ParseError, ValueError, KeyError, StopIteration, zipfile.BadZipFile)):
        return "The source answered in a format we could not read."
    return "Unexpected problem (%s)." % type(e).__name__


def select(args):
    if args.only:
        nums = [int(x) for x in args.only.split(",") if x.strip()]
        return [BY_NUM[n] for n in nums if n in BY_NUM]
    g = args.group
    minute = datetime.now(TZ).minute
    out = []
    for s in SOURCES:
        r = s["run"]
        if g == "all":
            out.append(s)
        elif g == "static" and r in ("static", "hourly"):
            out.append(s)
        elif g == "live" and (r == "live" or (r == "hourly" and minute < 15)):
            out.append(s)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma separated source numbers, e.g. 09,10")
    ap.add_argument("--group", choices=["live", "static", "all"], default="all")
    args = ap.parse_args(argv)
    os.makedirs(DATA, exist_ok=True)
    entries = load_sources_json()
    for s in SOURCES:  # make sure every source has an entry
        entries.setdefault(s["number"], {**public_meta(s), "status": "unverified", "count": 0, "files": [], "note": "Awaiting first refresh."})
        entries[s["number"]].update({k: v for k, v in public_meta(s).items()})
    chosen = select(args)
    print("Running sources: %s" % [s["number"] for s in chosen], flush=True)
    for s in chosen:
        print("[%02d] %s" % (s["number"], s["name"]), flush=True)
        entries[s["number"]] = run_source(s, entries[s["number"]])
        save_sources_json(entries)
    save_sources_json(entries)
    return 0


if __name__ == "__main__":
    sys.exit(main())
