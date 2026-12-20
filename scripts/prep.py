"""Prepara le mesh (in mm) per i modelli di stampa 3D dell'arcipelago di La Maddalena.

Uscita: output/<nome>_terrain.npz e output/<nome>_buildings.npz (verts float32 mm, faces int32),
lette poi da blender_build.py.
"""
import json, math, pathlib, sys
import numpy as np, tifffile, shapely
from shapely.geometry import LineString, Polygon, MultiPolygon, box
from shapely.ops import linemerge, polygonize, unary_union, transform
from pyproj import Transformer

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, OUT = ROOT / "data", ROOT / "output"
OUT.mkdir(exist_ok=True)

to_utm = Transformer.from_crs(4326, 32632, always_xy=True)
to_ll = Transformer.from_crs(32632, 4326, always_xy=True)

# ---------------------------------------------------------------- MODELLI
MODELS = {
    # arcipelago intero: 1:75.000, rilievo esagerato 2.5x, niente edifici (sarebbero < 0.15 mm)
    "arcipelago": dict(ll_bbox=(9.325, 41.178, 9.505, 41.318), scale=75000, vexag=2.5,
                       cell_m=14.0, base_mm=2.0, land_lift_mm=0.6, margin_m=300,
                       buildings=False, islands_only=True),
    # centro storico di La Maddalena: 1:6.500, tutto in scala reale
    "centro_maddalena": dict(ll_bbox=(9.3990, 41.2105, 9.4150, 41.2235), scale=6500, vexag=1.0,
                             cell_m=2.0, base_mm=2.5, land_lift_mm=0.4, margin_m=0,
                             buildings=True, islands_only=True),
    # isola di Caprera intera: 1:36.000, rilievo 1.5x; edifici come rilievi minimi (altezza 1.5x)
    "caprera": dict(ll_bbox=(9.438, 41.177, 9.502, 41.243), scale=36000, vexag=1.5,
                    cell_m=8.0, base_mm=2.0, land_lift_mm=0.6, margin_m=200,
                    buildings=True, bld_min_area_mm2=0.08, islands_only=True,
                    height_override=[(41.2158, 9.4618, 130, 4.5)]),
    # Compendio Garibaldino (Casa Bianca): 1:2.000, tutto in scala reale.
    # Riquadro tutto su terra: la base parte dalla quota minima del riquadro (ground_from_min)
    "compendio_garibaldino": dict(ll_bbox=(9.4592, 41.2138, 9.4644, 41.2178), scale=2000, vexag=1.0,
                                  cell_m=1.0, base_mm=3.0, land_lift_mm=0.0, margin_m=0, ground_from_min=True,
                                  buildings=True, islands_only=True,
                                  # edifici del Compendio: a un piano con tetto a terrazza
                                  height_override=[(41.2158, 9.4618, 130, 4.5)]),
}

# ---------------------------------------------------------------- DEM
def load_dem():
    a = tifffile.imread(DATA / "cop30_N41_E009.tif").astype(np.float32)
    ny, nx = a.shape  # tile 1°x1°, origine NW (9E, 42N), pixel-is-area
    def sample(lon, lat):
        fx = (lon - 9.0) * nx - 0.5
        fy = (42.0 - lat) * ny - 0.5
        x0 = np.clip(np.floor(fx).astype(int), 0, nx - 2); y0 = np.clip(np.floor(fy).astype(int), 0, ny - 2)
        tx = np.clip(fx - x0, 0, 1); ty = np.clip(fy - y0, 0, 1)
        v = (a[y0, x0] * (1 - tx) * (1 - ty) + a[y0, x0 + 1] * tx * (1 - ty)
             + a[y0 + 1, x0] * (1 - tx) * ty + a[y0 + 1, x0 + 1] * tx * ty)
        return v
    return a, sample

def min_filter(img, r):
    """erosione (minimo) su finestra (2r+1)^2: toglie edifici/alberi dal DSM."""
    out = img.copy()
    p = np.pad(img, r, mode="edge")
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out = np.minimum(out, p[r + dy: r + dy + img.shape[0], r + dx: r + dx + img.shape[1]])
    return out

def box_blur(img, r):
    p = np.pad(img, r, mode="edge"); acc = np.zeros_like(img)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            acc += p[r + dy: r + dy + img.shape[0], r + dx: r + dx + img.shape[1]]
    return acc / (2 * r + 1) ** 2

# ---------------------------------------------------------------- COSTE
def load_islands():
    els = json.load(open(DATA / "coast.json", encoding="utf-8"))["elements"]
    lines = [LineString([to_utm.transform(p["lon"], p["lat"]) for p in e["geometry"]]) for e in els]
    merged = linemerge(lines)
    parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    rings = [l for l in parts if l.is_ring]
    polys = [p for p in polygonize(rings) if p.area > 50]
    # polygonize crea anche i "buchi" (laghetti interni) come poligoni: unione con differenza simmetrica
    land = unary_union([Polygon(r.coords) for r in rings if Polygon(r.coords).area > 50])
    print(f"  coste: {len(els)} way, {len(rings)} anelli chiusi, scartati aperti (Sardegna): {len(parts) - len(rings)}")
    return land.buffer(0)

# ---------------------------------------------------------------- EDIFICI
def bld_height(tags, area):
    if "height" in tags:
        try: return float(str(tags["height"]).split()[0])
        except ValueError: pass
    if "building:levels" in tags:
        try: return float(tags["building:levels"]) * 3.1 + 0.6
        except ValueError: pass
    t = tags.get("building", "yes")
    fixed = {"church": 13.0, "chapel": 7.0, "cathedral": 18.0, "ruins": 2.5, "roof": 3.0, "bungalow": 3.5,
             "garage": 3.0, "garages": 3.0, "shed": 2.5, "hut": 2.5, "kiosk": 3.0, "industrial": 7.0,
             "warehouse": 7.0, "hangar": 8.0, "school": 9.0, "hospital": 12.0, "public": 10.0,
             "military": 7.0, "tower": 15.0, "lighthouse": 15.0, "bunker": 2.0}
    if t in fixed: return fixed[t]
    # stima dalla superficie in pianta (tipico per il tessuto edilizio della Gallura)
    if area < 40: return 3.3
    if area < 110: return 6.5
    if area < 300: return 9.6
    return 12.7

def load_buildings(clip):
    els = json.load(open(DATA / "buildings.json", encoding="utf-8"))["elements"]
    out = []
    for e in els:
        tags = e.get("tags", {})
        if e["type"] == "way":
            pts = [to_utm.transform(p["lon"], p["lat"]) for p in e["geometry"]]
            if len(pts) < 4: continue
            g = Polygon(pts)
        else:
            outer, inner = [], []
            for m in e.get("members", []):
                if m.get("type") != "way" or "geometry" not in m: continue
                ls = LineString([to_utm.transform(p["lon"], p["lat"]) for p in m["geometry"]])
                (inner if m.get("role") == "inner" else outer).append(ls)
            if not outer: continue
            g = unary_union(list(polygonize(linemerge(outer))))
            if inner: g = g.difference(unary_union(list(polygonize(linemerge(inner)))))
        g = g.buffer(0)
        if g.is_empty or not g.intersects(clip): continue
        g = g.intersection(clip)
        for p in (g.geoms if hasattr(g, "geoms") else [g]):
            if isinstance(p, Polygon) and p.area > 4:
                out.append((p, bld_height(tags, g.area)))
    return out

# ---------------------------------------------------------------- MESH
def heightfield_solid(Z, cell_mm):
    """Solido chiuso da una griglia di quote Z[ny,nx] (mm). Fondo a z=0. Riga 0 = nord."""
    ny, nx = Z.shape
    xs = np.arange(nx) * cell_mm; ys = (ny - 1 - np.arange(ny)) * cell_mm
    X, Y = np.meshgrid(xs, ys)
    top = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    idx = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    # normali verso l'alto (y decresce con la riga -> ordine a,c,b)
    faces = [np.column_stack([a, c, b]), np.column_stack([b, c, d])]
    # perimetro in senso antiorario visto dall'alto
    ring = np.concatenate([idx[-1, :], idx[::-1, -1][1:], idx[0, ::-1][1:], idx[:, 0][1:-1]])
    n = len(top)
    bottom = top[ring].copy(); bottom[:, 2] = 0
    verts = np.vstack([top, bottom])
    k = len(ring); bi = n + np.arange(k)
    t0, t1 = ring, np.roll(ring, -1); b0, b1 = bi, np.roll(bi, -1)
    faces += [np.column_stack([t0, b0, b1]), np.column_stack([t0, b1, t1])]
    # fondo: ventaglio dal centro
    cen = len(verts); verts = np.vstack([verts, [[xs[-1] / 2, ys[0] / 2, 0]]])
    faces.append(np.column_stack([np.full(k, cen), b1, b0]))
    return verts.astype(np.float32), np.vstack(faces).astype(np.int32)

def extrude(poly, z0, z1):
    """Prisma chiuso da un poligono (anche con buchi)."""
    tris = shapely.constrained_delaunay_triangles(poly)
    V, F = [], []
    def vid(p, z):
        V.append((p[0], p[1], z)); return len(V) - 1
    for t in tris.geoms:
        c = list(t.exterior.coords)[:3]
        # orientamento CCW per il tetto
        if (c[1][0] - c[0][0]) * (c[2][1] - c[0][1]) - (c[2][0] - c[0][0]) * (c[1][1] - c[0][1]) < 0:
            c = [c[0], c[2], c[1]]
        F.append([vid(p, z1) for p in c]); F.append([vid(p, z0) for p in c[::-1]])
    for ring, hole in [(poly.exterior, False)] + [(r, True) for r in poly.interiors]:
        pts = list(ring.coords)[:-1]
        ccw = ring.is_ccw != hole  # pareti con normali verso l'esterno
        if not ccw: pts = pts[::-1]
        for i in range(len(pts)):
            p, q = pts[i], pts[(i + 1) % len(pts)]
            a, b, c, d = vid(p, z0), vid(q, z0), vid(q, z1), vid(p, z1)
            F += [[a, b, c], [a, c, d]]
    return np.array(V, np.float32), np.array(F, np.int32)

def merge_v(V, F):
    """Unisce vertici coincidenti (rende ogni prisma un solido manifold)."""
    key = np.round(V, 4)
    u, inv = np.unique(key, axis=0, return_inverse=True)
    return u.astype(np.float32), inv.reshape(-1)[F].astype(np.int32)

# ---------------------------------------------------------------- BUILD
def build(name, cfg, dem_sample, land):
    print(f"\n== {name}")
    w, s, e, n = cfg["ll_bbox"]
    x0, y0 = to_utm.transform(w, s); x1, y1 = to_utm.transform(e, n)
    x0, y0, x1, y1 = x0 - cfg["margin_m"], y0 - cfg["margin_m"], x1 + cfg["margin_m"], y1 + cfg["margin_m"]
    clip = box(x0, y0, x1, y1)
    cell = cfg["cell_m"]; k = 1000.0 / cfg["scale"]  # m -> mm
    nx = int((x1 - x0) / cell) + 1; ny = int((y1 - y0) / cell) + 1
    xs = x0 + np.arange(nx) * cell; ys = y1 - np.arange(ny) * cell
    X, Y = np.meshgrid(xs, ys)
    lon, lat = to_ll.transform(X, Y)
    elev = np.maximum(dem_sample(lon, lat), 0.0)
    landc = land.intersection(clip.buffer(cell * 2))  # non ritagliare sul bordo esatto: i punti sul bordo risulterebbero "mare"
    shapely.prepare(landc)
    mask = shapely.contains_xy(landc, X, Y)
    if cfg["buildings"]:
        # DSM -> terreno nudo: minimo locale (~40 m) poi media, per non contare due volte gli edifici
        r = max(1, int(20 / cell))
        elev = box_blur(min_filter(elev, r), r)
    if cfg.get("ground_from_min"):
        assert mask.all(), "ground_from_min vale solo per riquadri tutti su terra"
        print(f"  quota minima del riquadro {elev.min():.1f} m: la base parte da lì")
        elev = elev - elev.min()
    land_z = cfg["base_mm"] + cfg["land_lift_mm"] + elev * k * cfg["vexag"]
    Z = np.where(mask, land_z, cfg["base_mm"]).astype(np.float32)
    V, F = heightfield_solid(Z, cell * k)
    np.savez_compressed(OUT / f"{name}_terrain.npz", verts=V, faces=F)
    print(f"  griglia {nx}x{ny}, {len(F)} triangoli, dimensioni {(nx-1)*cell*k:.1f} x {(ny-1)*cell*k:.1f} mm,"
          f" quota max terreno {Z.max():.2f} mm (rilievo reale max {elev[mask].max():.0f} m)")

    if cfg["buildings"]:
        blds = load_buildings(clip)
        def zat(px, py):
            j = np.clip(np.round((np.asarray(px) - x0) / cell).astype(int), 0, nx - 1)
            i = np.clip(np.round((y1 - np.asarray(py)) / cell).astype(int), 0, ny - 1)
            return Z[i, j]
        overrides = [(*to_utm.transform(lo, la), r, hh) for la, lo, r, hh in cfg.get("height_override", [])]
        min_area = cfg.get("bld_min_area_mm2", 0.3)  # sotto questa superficie non è stampabile
        BV, BF, off, hs = [], [], 0, []
        for poly, h in blds:
            for ox, oy, r, hh in overrides:
                if math.hypot(poly.centroid.x - ox, poly.centroid.y - oy) < r: h = hh
            p = shapely.transform(poly, lambda c: (c - [x0, y0]) * k).simplify(0.05)
            if p.is_empty or not isinstance(p, Polygon) or p.area < min_area: continue
            cx, cy = np.array(poly.exterior.coords).T
            zg = zat(cx, cy)
            z0 = float(zg.min()) - 0.3
            z1 = float(zat([poly.centroid.x], [poly.centroid.y])[0]) + h * k * cfg["vexag"]
            z1 = max(z1, float(zg.max()) + 0.4)
            v, f = extrude(p, z0, z1)
            v, f = merge_v(v, f)
            BV.append(v); BF.append(f + off); off += len(v); hs.append(h)
        BV, BF = np.vstack(BV), np.vstack(BF)
        np.savez_compressed(OUT / f"{name}_buildings.npz", verts=BV, faces=BF)
        hs = np.array(hs)
        print(f"  edifici: {len(hs)} (altezza media {hs.mean():.1f} m, max {hs.max():.0f} m), {len(BF)} triangoli")

if __name__ == "__main__":
    which = sys.argv[1:] or list(MODELS)
    _, sample = load_dem()
    land = load_islands()
    for nm in which:
        build(nm, MODELS[nm], sample, land)
