"""Modello batimetrico del nord-est della Sardegna (Bocche di Bonifacio -> Mortorio).

Terra: Copernicus GLO-30 (sul mare vale esattamente 0 -> maschera costa a 30 m).
Fondali: EMODnet Bathymetry DTM (1/16 di primo, ~115 m), scaricato con:
  python scripts/download.py --fondali
Uscita: output/fondali_terrain.npz (+ sea_mm = quota in mm del livello del mare nel modello).
"""
import pathlib, sys
import numpy as np, tifffile
from pyproj import Transformer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from prep import heightfield_solid, load_dem

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, OUT = ROOT / "data", ROOT / "output"

CFG = dict(ll_bbox=(9.10, 41.00, 9.75, 41.42),  # W, S, E, N
           scale=250000, vexag_sea=8.0, vexag_land=3.0, cell_m=60.0, base_mm=2.0, coast_step_mm=0.3)

def load_emodnet():
    with tifffile.TiffFile(DATA / "bathy" / "emodnet_mean.tif") as t:
        pg = t.pages[0]; a = pg.asarray().astype(np.float32)
        m = pg.tags["ModelTransformationTag"].value
    dx, x0, dy, y0 = m[0], m[3], m[5], m[7]  # pixel-is-area, origine = angolo NW
    ny, nx = a.shape
    def sample(lon, lat):
        fx = (lon - x0) / dx - 0.5; fy = (lat - y0) / dy - 0.5
        i0 = np.clip(np.floor(fy).astype(int), 0, ny - 2); j0 = np.clip(np.floor(fx).astype(int), 0, nx - 2)
        ty = np.clip(fy - i0, 0, 1); tx = np.clip(fx - j0, 0, 1)
        return (a[i0, j0] * (1 - tx) * (1 - ty) + a[i0, j0 + 1] * tx * (1 - ty)
                + a[i0 + 1, j0] * (1 - tx) * ty + a[i0 + 1, j0 + 1] * tx * ty)
    return sample

def main():
    c = CFG
    to_utm = Transformer.from_crs(4326, 32632, always_xy=True); to_ll = Transformer.from_crs(32632, 4326, always_xy=True)
    w, s, e, n = c["ll_bbox"]
    # riquadro UTM inscritto nel riquadro geografico (niente angoli fuori dai dati)
    xa, ya = to_utm.transform([w, w, e, e], [s, n, s, n])
    x0, x1 = max(xa[0], xa[1]), min(xa[2], xa[3]); y0, y1 = max(ya[0], ya[2]), min(ya[1], ya[3])
    cell, k = c["cell_m"], 1000.0 / c["scale"]
    nx = int((x1 - x0) / cell) + 1; ny = int((y1 - y0) / cell) + 1
    X, Y = np.meshgrid(x0 + np.arange(nx) * cell, y1 - np.arange(ny) * cell)
    lon, lat = to_ll.transform(X, Y)

    cop, cop_bilinear = load_dem()
    # maschera terra: pixel Copernicus più vicino diverso da 0
    pi = np.clip(((42.0 - lat) * cop.shape[0]).astype(int), 0, cop.shape[0] - 1)
    pj = np.clip(((lon - 9.0) * cop.shape[1]).astype(int), 0, cop.shape[1] - 1)
    land = cop[pi, pj] != 0
    h_land = np.maximum(cop_bilinear(lon, lat), 0.0)
    h_sea = np.minimum(load_emodnet()(lon, lat), -1.0)  # in mare mai sopra -1 m
    elev = np.where(land, h_land, h_sea)

    zmin = float(elev.min())
    # esagerazione diversa per fondali e terra: entrambi partono dal livello del mare (costa continua)
    sea_mm = c["base_mm"] - zmin * k * c["vexag_sea"]
    Z = np.where(elev < 0, sea_mm + elev * k * c["vexag_sea"],
                 sea_mm + elev * k * c["vexag_land"] + c["coast_step_mm"])
    V, F = heightfield_solid(Z.astype(np.float32), cell * k)
    np.savez_compressed(OUT / "fondali_terrain.npz", verts=V, faces=F, sea_mm=np.float32(sea_mm))
    print(f"griglia {nx}x{ny}, {len(F)} triangoli, {(nx-1)*cell*k:.1f} x {(ny-1)*cell*k:.1f} mm")
    print(f"profondità max {zmin:.0f} m, quota max {elev.max():.0f} m; altezza modello {Z.max():.1f} mm;"
          f" livello del mare a {sea_mm:.2f} mm (cambio filamento)")

if __name__ == "__main__":
    main()
