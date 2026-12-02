# places.ie Master Map of Ireland

One web map of the whole island (all 32 counties) with 14 numbered Irish open-data sources. Static site (Leaflet 1.9.4 + Leaflet.markercluster 1.5.3 from cdnjs, OpenStreetMap tiles). All paths are relative, so the folder works at `https://harrisfromparis.github.io/isee-demo/master-map/`.

## Sources

| # | Source | Group | Refresh | Licence / attribution |
|---|--------|-------|---------|-----------------------|
| 1 | OpenStreetMap Ireland (Overpass API) | Directory | daily | © OpenStreetMap contributors, ODbL |
| 2 | OpenDataNI (CKAN) | Directory | daily | OGL v3.0 (check each dataset) |
| 3 | data.gov.ie schools (Dept of Education) | Directory | daily | CC BY 4.0 (check dataset) |
| 4 | Fáilte Ireland (data.gov.ie) | Directory | daily | CC BY 4.0 (check dataset) |
| 5 | CRO Open Services | Directory | never | Needs API key, no coordinates, shown as a note only |
| 6 | Tailte Éireann county and province boundaries (+ NI counties from OSM) | Directory | daily | CC BY 4.0; NI part ODbL |
| 7 | townlands.ie civil parishes (zoom 10+) | Directory | daily | ODbL, townlands.ie |
| 8 | GeoHive local electoral areas | Directory | daily | CC BY 4.0 |
| 9 | Transport for Ireland GTFS stops | Navigation | daily | TFI open data |
| 10 | Irish Rail live trains and stations | Navigation | 15 min | CC BY 4.0 |
| 11 | Luas stops and next trams | Navigation | 15 min | TII open data |
| 12 | Dublin car park spaces | Navigation | 15 min | Dublin City Council, CC BY 4.0 |
| 13 | Met Éireann forecast, 32 county towns | Navigation | hourly | CC BY 4.0 |
| 14 | Dublin city noise monitors (Sonitus) | Navigation | 15 min | may be retired |

Licences are the publishers' general terms as best known; the exact licence is on each dataset page. The app footer lists them from `data/sources.json`.

## How refresh works

The data sites cannot be reached from every environment, so collection runs on GitHub Actions.

* `.github/workflows/master-map-data.yml` (copy to the repo root `.github/workflows/`) runs `*/15 * * * *` (live group, plus Met Éireann when the minute is under 15) and `17 3 * * *` (static group). It can also be started by hand with a group (and optionally `only`) input.
* The python step does `cd master-map` then `python3 collect/collect.py --group live|static` (or `--only 09,10`).
* Each source is isolated: a failure never stops the others and keeps the previous good `data/NN-slug.geojson`. The failure is recorded as a plain-English note in `data/sources.json`.
* Changed files in `master-map/data/` are committed by a bot (`git pull --rebase` before push). Runs are serialised with a concurrency group.
* `sources.json` statuses: `ok`, `failed`, `no-map-data`, `unverified` (not yet run), `sample` (placeholder data, overwritten by the first run).
* The page re-fetches live layers every 5 minutes while they are switched on.
* Layer 1 is written as one file, or one file per category if it would exceed about 8 MB; `sources.json` lists the files.

## Run the collector locally

```
cd master-map
pip install -r collect/requirements.txt
python3 collect/collect.py --only 10        # one source
python3 collect/collect.py --group live     # or static, all
python3 -I collect/test_parsers.py          # parser tests (fixtures in collect/fixtures/)
python3 -m http.server 8000                 # then open http://localhost:8000/
```

`python3 -I collect/make_samples.py` rewrites the sample files and a baseline `sources.json`.

## Notes and known limits

* Endpoint formats for the CKAN portals (2, 3, 4), the Tailte Éireann ArcGIS layers (6, 8), Luas (11), the Dublin car park feed (12) and Sonitus (14) were not confirmed from the build workspace. The parsers are defensive, and the first Action run will show what needs adjusting in the status notes.
* Car park coordinates are a small hard-coded, approximate lookup; unplaced car parks are counted in the note.
* Province filtering uses `addr:county` when present, otherwise an approximate province bounding box.
* Sample files (`status: "sample"`) are labelled in the app and are replaced by the first refresh.
