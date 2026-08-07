# Run with: blender -b -P generate_flowfactory_modules.py -- --out .\assets\

import bpy
import bmesh
import math
import os
import sys

# ------------------------------------------------------------
# Usage:
#   blender -b -P generate_flowfactory_modules.py -- --out .\assets\
# ------------------------------------------------------------

def parse_args():
    out_dir = None
    argv = sys.argv
    if "--" in argv:
        args = argv[argv.index("--") + 1:]
        for i, a in enumerate(args):
            if a == "--out" and i + 1 < len(args):
                out_dir = args[i + 1]
                break
    if not out_dir:
        out_dir = "./flowfactory_out"
    return os.path.abspath(out_dir)

OUT_DIR = parse_args()
os.makedirs(OUT_DIR, exist_ok=True)

# Reset scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1.0  # 1 BU = 1 meter

# -------------------------
# Materials (Principled)
# -------------------------
def make_material(name, base_color=(0.8, 0.8, 0.8, 1.0), rough=0.6, metal=0.0):
    mat = bpy.data.materials.new(name=name)
    # In Blender 5.0, materials are node-based by default; avoid mat.use_nodes (deprecated).
    mat.use_nodes = True  # harmless in 5.0, but may warn; keep if you want nodes guaranteed
    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links

    # Clear default nodes
    for n in list(nodes):
        nodes.remove(n)

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.location = (0, 0)
    out.location = (250, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat

def hex_to_rgb(hex_str, alpha=1.0):
    hex_str = hex_str.lstrip('#')
    r = int(hex_str[0:2], 16) / 255.0
    g = int(hex_str[2:4], 16) / 255.0
    b = int(hex_str[4:6], 16) / 255.0
    return (r, g, b, alpha)

MAT_BODY   = make_material("MAT_Body",   (0.75, 0.78, 0.82, 1), rough=0.55, metal=0.0)
MAT_ACCENT = make_material("MAT_Accent", (0.22, 0.55, 0.95, 1), rough=0.35, metal=0.0)
MAT_CARGO  = make_material("MAT_Cargo",  hex_to_rgb("#20C997"), rough=0.1, metal=0.0)

def assign_mat(obj, mat):
    if obj.type != "MESH":
        return
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)

# -------------------------
# Geometry helpers
# -------------------------
def add_bevel(obj, width=0.02, segments=2):
    m = obj.modifiers.new(name="Bevel", type='BEVEL')
    m.width = width
    m.segments = segments
    m.limit_method = 'ANGLE'
    m.angle_limit = math.radians(40.0)

def add_weighted_normals(obj):
    m = obj.modifiers.new(name="WeightedNormal", type='WEIGHTED_NORMAL')
    m.keep_sharp = True

def apply_modifiers(obj):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    for m in list(obj.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)
    obj.select_set(False)

def set_smooth_and_sharp_by_angle(obj, angle_deg=60.0):
    """
    Blender 4.1+ removed Mesh.use_auto_smooth. Instead of relying on Smooth-by-Angle assets
    (which can be flaky in background mode), do it manually:
      - smooth shade all faces
      - mark edges "sharp" when dihedral angle > threshold
    """
    if obj.type != "MESH":
        return

    me = obj.data

    # Smooth shade faces (no operator/context needed)
    for p in me.polygons:
        p.use_smooth = True

    # Mark sharp edges by angle using bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    threshold = math.radians(angle_deg)

    # Default: smooth edges
    for e in bm.edges:
        e.smooth = True

    # Sharp if angle between adjacent face normals exceeds threshold
    for e in bm.edges:
        if len(e.link_faces) == 2:
            f1, f2 = e.link_faces
            ang = f1.normal.angle(f2.normal)
            if ang > threshold:
                e.smooth = False

    bm.to_mesh(me)
    bm.free()

# -------------------------
# Export
# -------------------------
def export_glb(filepath, objects):
    # Select only requested objects
    bpy.ops.object.select_all(action='DESELECT')
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]

    # If glTF exporter is unavailable, this will error with "operator not found"
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format='GLB',
        use_selection=True,
        export_apply=True
    )

# -------------------------
# Module builders
# Tile standard: 2m x 2m; base thickness: 0.2m
# -------------------------
def make_base_tile(name, size=2.0, thickness=0.2):
    mesh = bpy.data.meshes.new(name + "_MESH")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size
        v.co.y *= size
        v.co.z *= thickness
    bm.to_mesh(mesh)
    bm.free()

    assign_mat(obj, MAT_BODY)

    add_bevel(obj, width=0.02, segments=2)
    add_weighted_normals(obj)
    apply_modifiers(obj)

    set_smooth_and_sharp_by_angle(obj, angle_deg=60.0)
    return obj

def make_ramp_tile(name, rise=0.7, size=2.0, thickness=0.2):
    obj = make_base_tile(name, size=size, thickness=thickness)
    me = obj.data

    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()

    zmax = max(v.co.z for v in bm.verts)
    top = [v for v in bm.verts if abs(v.co.z - zmax) < 1e-7]

    # Raise top verts along +Y to form a ramp
    half = size / 2.0
    for v in top:
        t = (1.0 - v.co.y / half) * 0.5  # y: [-half..half] -> [1..0] (slopes down in +Y)
        v.co.z += rise * t

    bm.to_mesh(me)
    bm.free()

    # Recompute smoothing after edits
    set_smooth_and_sharp_by_angle(obj, angle_deg=60.0)
    return obj

def make_gate_module(name, tile_size=2.0, thickness=0.2, gate_w=0.9, gate_h=0.8, gate_t=0.08):
    """
    Exports as one module GLB with a parent Empty + 2 meshes:
      - Base tile
      - Gate panel whose origin is the hinge (x=0 in local space)
    """
    base = make_base_tile(name + "_Base", size=tile_size, thickness=thickness)

    # Parent empty (module root)
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)
    root.location = (0, 0, 0)

    # Gate mesh (build it so origin is hinge)
    mesh = bpy.data.meshes.new(name + "_Gate_MESH")
    gate = bpy.data.objects.new(name + "_Gate", mesh)
    bpy.context.collection.objects.link(gate)

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)

    # Scale to gate size
    for v in bm.verts:
        v.co.x *= gate_w
        v.co.y *= gate_t
        v.co.z *= gate_h

    # Move cube so hinge is at x=0 (left edge), and base sits on z=0
    for v in bm.verts:
        v.co.x += gate_w / 2.0
        v.co.z += gate_h / 2.0

    bm.to_mesh(mesh)
    bm.free()

    assign_mat(gate, MAT_ACCENT)

    # Place gate on the tile (near the "entrance" side)
    gate.location = (-(tile_size / 2.0) + 0.4, -0.6, thickness / 2.0)

    add_bevel(gate, width=0.01, segments=2)
    add_weighted_normals(gate)
    apply_modifiers(gate)
    set_smooth_and_sharp_by_angle(gate, angle_deg=60.0)

    # Parenting
    base.parent = root
    gate.parent = root

    return root, [root, base, gate]

def make_diverter_module(name, tile_size=2.0, thickness=0.2, flipper_l=1.2, flipper_w=0.1, flipper_h=0.4):
    """
    Exports as one module GLB with a parent Empty + 2 meshes:
      - Base tile (MAT_BODY)
      - Central flipper (MAT_ACCENT) whose origin is the pivot point (x=0 in local space)
    """
    base = make_base_tile(name + "_Base", size=tile_size, thickness=thickness)

    # Parent empty (module root)
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)
    root.location = (0, 0, 0)

    # Flipper mesh
    mesh = bpy.data.meshes.new(name + "_Flipper_MESH")
    flipper = bpy.data.objects.new(name + "_Flipper", mesh)
    bpy.context.collection.objects.link(flipper)

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)

    # Scale to flipper size
    for v in bm.verts:
        v.co.x *= flipper_l
        v.co.y *= flipper_w
        v.co.z *= flipper_h

    # Move so hinge is at x=0, and base sits on z=0 in local space
    for v in bm.verts:
        v.co.x += flipper_l / 2.0
        v.co.z += flipper_h / 2.0

    bm.to_mesh(mesh)
    bm.free()

    assign_mat(flipper, MAT_ACCENT)

    # Place flipper at the center of the tile, sitting on top of the base tile
    flipper.location = (0.0, 0.0, thickness / 2.0)

    add_bevel(flipper, width=0.01, segments=2)
    add_weighted_normals(flipper)
    apply_modifiers(flipper)
    set_smooth_and_sharp_by_angle(flipper, angle_deg=60.0)

    # Parenting
    base.parent = root
    flipper.parent = root

    return root, [root, base, flipper]


def make_bin_tile(name, tile_size=2.0, thickness=0.2, wall_h=0.5, wall_t=0.15):
    """
    Standard base tile but with raised walls on North (y+), East (x+), and West (x-) edges.
    South (y-) is open.
    """
    mesh = bpy.data.meshes.new(name + "_MESH")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()

    # 1. Base floor
    res_floor = bmesh.ops.create_cube(bm, size=1.0)
    for v in res_floor["verts"]:
        v.co.x *= tile_size
        v.co.y *= tile_size
        v.co.z *= thickness

    floor_top = thickness / 2.0

    # 2. North Wall (along X, at y = tile_size/2 - wall_t/2)
    res_n = bmesh.ops.create_cube(bm, size=1.0)
    for v in res_n["verts"]:
        v.co.x *= tile_size
        v.co.y *= wall_t
        v.co.z *= wall_h
        # Position
        v.co.y += (tile_size / 2.0) - (wall_t / 2.0)
        v.co.z += floor_top + (wall_h / 2.0)

    # 3. West Wall (along Y, at x = -tile_size/2 + wall_t/2)
    y_size_side = tile_size - wall_t
    res_w = bmesh.ops.create_cube(bm, size=1.0)
    for v in res_w["verts"]:
        v.co.x *= wall_t
        v.co.y *= y_size_side
        v.co.z *= wall_h
        # Position
        v.co.x += -(tile_size / 2.0) + (wall_t / 2.0)
        v.co.y += -wall_t / 2.0
        v.co.z += floor_top + (wall_h / 2.0)

    # 4. East Wall (along Y, at x = tile_size/2 - wall_t/2)
    res_e = bmesh.ops.create_cube(bm, size=1.0)
    for v in res_e["verts"]:
        v.co.x *= wall_t
        v.co.y *= y_size_side
        v.co.z *= wall_h
        # Position
        v.co.x += (tile_size / 2.0) - (wall_t / 2.0)
        v.co.y += -wall_t / 2.0
        v.co.z += floor_top + (wall_h / 2.0)

    bm.to_mesh(mesh)
    bm.free()

    assign_mat(obj, MAT_BODY)

    add_bevel(obj, width=0.02, segments=2)
    add_weighted_normals(obj)
    apply_modifiers(obj)

    set_smooth_and_sharp_by_angle(obj, angle_deg=60.0)
    return obj


def make_cargo_sphere(name, radius=0.4):
    """
    A simple, smooth sphere with radius 0.4
    Uses MAT_CARGO
    """
    mesh = bpy.data.meshes.new(name + "_MESH")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=radius)
    bm.to_mesh(mesh)
    bm.free()

    assign_mat(obj, MAT_CARGO)

    add_weighted_normals(obj)
    apply_modifiers(obj)

    # Spheres should be completely smooth, so set smooth shading by a large angle
    set_smooth_and_sharp_by_angle(obj, angle_deg=180.0)
    return obj


# -------------------------
# Build + Export pack
# -------------------------
exports = []

flat = make_base_tile("Tile_Flat_2m")
exports.append(("Tile_Flat_2m", [flat]))

ramp = make_ramp_tile("Tile_Ramp", rise=0.7)
exports.append(("Tile_Ramp", [ramp]))

gate_root, gate_objs = make_gate_module("Tile_Gate")
exports.append(("Tile_Gate", gate_objs))

diverter_root, diverter_objs = make_diverter_module("Tile_Diverter")
exports.append(("Tile_Diverter", diverter_objs))

bin_obj = make_bin_tile("Tile_Bin")
exports.append(("Tile_Bin", [bin_obj]))

cargo_obj = make_cargo_sphere("Cargo_Sphere")
exports.append(("Cargo_Sphere", [cargo_obj]))

for name, objs in exports:
    path = os.path.join(OUT_DIR, f"{name}.glb")
    export_glb(path, objs)

print(f"Exported {len(exports)} modules to: {OUT_DIR}")
