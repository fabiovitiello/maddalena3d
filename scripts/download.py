"""Scarica DEM Copernicus GLO-30 e dati OSM (coste, edifici) per l'arcipelago di La Maddalena."""
import json, pathlib, time, requests

DATA = pathlib.Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)
UA = {"User-Agent": "maddalena3d-print-model/1.0"}

# bbox arcipelago (S, W, N, E)
BBOX = (41.17, 9.28, 41.34, 9.50)

dem = DATA / "cop30_N41_E009.tif"
if not dem.exists():
    url = ("https://copernicus-dem-30m.s3.amazonaws.com/"
           "Copernicus_DSM_COG_10_N41_00_E009_00_DEM/Copernicus_DSM_COG_10_N41_00_E009_00_DEM.tif")
    r = requests.get(url, headers=UA, timeout=300); r.raise_for_status()
    dem.write_bytes(r.content); print("DEM", len(r.content) // 1024, "KB")

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]

def overpass(q, out):
    if out.exists():
        return
    for ep in OVERPASS:
        try:
            r = requests.post(ep, data={"data": q}, headers=UA, timeout=600)
            r.raise_for_status()
            out.write_text(r.text, encoding="utf-8")
            print(out.name, len(r.text) // 1024, "KB"); return
        except Exception as e:
            print("fallito", ep, e); time.sleep(5)
    raise SystemExit("Overpass non raggiungibile")

s, w, n, e = BBOX
overpass(f"[out:json][timeout:300];way[natural=coastline]({s},{w},{n},{e});out geom;", DATA / "coast.json")
overpass(f"[out:json][timeout:300];(way[building]({s},{w},{n},{e});relation[building]({s},{w},{n},{e}););out geom tags;",
         DATA / "buildings.json")
