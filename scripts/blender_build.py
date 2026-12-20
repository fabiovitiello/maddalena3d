"""Esegui:  blender -b -P blender_build.py -- <nome_modello>
Costruisce la scena da output/<nome>_*.npz, esporta STL (mm), salva .blend e un'anteprima PNG."""
import sys, math, pathlib
import numpy as np
import bpy, bmesh
from mathutils import Vector

OUT = pathlib.Path(__file__).resolve().parent.parent / "output"
name = sys.argv[sys.argv.index("--") + 1]

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.unit_settings.system = "METRIC"; sc.unit_settings.scale_length = 0.001; sc.unit_settings.length_unit = "MILLIMETERS"

def mesh_obj(label, npz, color):
    d = np.load(npz); V, F = d["verts"], d["faces"]
    me = bpy.data.meshes.new(label)
    me.vertices.add(len(V)); me.vertices.foreach_set("co", V.ravel())
    me.loops.add(F.size); me.loops.foreach_set("vertex_index", F.ravel())
    me.polygons.add(len(F)); me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3))
    me.update(calc_edges=True); me.validate()
    ob = bpy.data.objects.new(label, me); sc.collection.objects.link(ob)
    mat = bpy.data.materials.new(label); mat.diffuse_color = color; me.materials.append(mat)
    return ob

objs = []
ter = mesh_obj(f"{name}_terreno", OUT / f"{name}_terrain.npz", (0.85, 0.80, 0.68, 1))
objs.append(ter)
bpath = OUT / f"{name}_buildings.npz"
if bpath.exists():
    objs.append(mesh_obj(f"{name}_edifici", bpath, (0.95, 0.95, 0.95, 1)))

for o in objs:
    print(f"{o.name}: {len(o.data.polygons)} triangoli")

# --- export STL: un file per oggetto + uno unito
def export(sel, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in sel: o.select_set(True)
    bpy.ops.wm.stl_export(filepath=str(path), export_selected_objects=True, global_scale=1.0, ascii_format=False)
    print("STL", path.name, path.stat().st_size // 1024, "KB")
export(objs, OUT / f"{name}.stl")
if len(objs) > 1:
    for o in objs: export([o], OUT / f"{o.name}.stl")

# --- anteprima: mare colorato a parte, luce radente
sea = bpy.data.materials.new("mare"); sea.diffuse_color = (0.35, 0.55, 0.75, 1)
ter.data.materials.append(sea)
me = ter.data
co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
vi = np.empty(len(me.polygons) * 3, np.int32); me.polygons.foreach_get("vertices", vi); vi = vi.reshape(-1, 3)
z = co[:, 2]; fz = z[vi]
npz = np.load(OUT / f"{name}_terrain.npz")
if "sea_mm" in npz:
    # modello batimetrico: tre toni di blu per profondità, terra sopra il livello del mare
    sea_mm = float(npz["sea_mm"]); zm = fz.mean(axis=1); depth = (sea_mm - zm) / max(sea_mm - z[z > 0.01].min(), 1e-6)
    for nm, col in (("mare_medio", (0.16, 0.36, 0.62, 1)), ("mare_profondo", (0.06, 0.15, 0.38, 1))):
        m = bpy.data.materials.new(nm); m.diffuse_color = col; ter.data.materials.append(m)
    sea.diffuse_color = (0.45, 0.70, 0.85, 1)
    idx = np.where(zm >= sea_mm, 0, np.where(depth < 0.12, 1, np.where(depth < 0.45, 2, 3)))
    idx[(fz < 1e-3).any(axis=1)] = 0  # pareti laterali e fondo: colore neutro
else:
    zsea = z[z > 0.01].min()
    idx = ((np.ptp(fz, axis=1) < 1e-4) & (np.abs(fz[:, 0] - zsea) < 1e-3)).astype(np.int32)
me.polygons.foreach_set("material_index", idx.astype(np.int32))

xs, ys = co[:, 0], co[:, 1]
cx, cy = float(xs.min() + xs.max()) / 2, float(ys.min() + ys.max()) / 2
span = float(max(np.ptp(xs), np.ptp(ys)))
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam)
cam.data.lens = 50; cam.data.clip_end = 10000
cam.location = (cx, cy - span * 1.25, span * 1.05)
cam.rotation_euler = ((Vector((cx, cy, 0)) - cam.location).to_track_quat("-Z", "Y").to_euler())
sc.camera = cam
sun = bpy.data.objects.new("sole", bpy.data.lights.new("sole", "SUN")); sc.collection.objects.link(sun)
sun.rotation_euler = (math.radians(55), 0, math.radians(-40))
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading; sh.light = "STUDIO"; sh.color_type = "MATERIAL"; sh.show_shadows = True; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1600, 1200
sc.render.filepath = str(OUT / f"{name}_anteprima.png")
bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"{name}.blend"))
print("fatto")
