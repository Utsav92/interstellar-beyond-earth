"""Original models: Odyssey-X1, Meridian station (exterior and interior), cockpit, crew member,
antenna module, sky dome and Earth cap.

  python Scripts/make_textures.py   # first: textures
  Blender --background --python Scripts/make_assets.py

All geometry is generated here (no third-party meshes). Models are authored in the simulation
frame (+X right, +Y up, -Z forward, metres) and exported as Y-up USDZ; glTF for Unreal.
Station parts follow the collision boxes in Core/src/ibe_core.cpp.
"""
import bpy, math, pathlib, random
from mathutils import Matrix, Vector

ROOT = pathlib.Path(__file__).resolve().parents[1]
USDZ = ROOT / "SharedAssets" / "USDZ"
GLB = ROOT / "SharedAssets" / "Spacecraft"
TEX = ROOT / "SharedAssets" / "Materials"
random.seed(7)
TILE = {}            # material name -> metres covered by one texture repeat


def B(v):  # simulation frame -> Blender Z-up (a proper rotation)
    return Vector((v[0], -v[2], v[1]))


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


# ------------------------------------------------------------------ materials
def material(name, color=(1, 1, 1), metal=0.0, rough=0.5, emit=None, strength=1.0,
             albedo=None, normal=None, roughmap=None, tile=4.0):
    TILE[name] = tile
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Metallic"].default_value = metal
    p.inputs["Roughness"].default_value = rough
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = strength

    def image(file, data=False):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(TEX / file), check_existing=True)
        if data:
            node.image.colorspace_settings.name = "Non-Color"
        return node

    if albedo:
        nt.links.new(image(albedo).outputs["Color"], p.inputs["Base Color"])
    if normal:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(image(normal, True).outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], p.inputs["Normal"])
    if roughmap:
        nt.links.new(image(roughmap, True).outputs["Color"], p.inputs["Roughness"])
    return m


def mats():
    hull = dict(normal="panel_normal.png", roughmap="panel_rough.jpg")
    return dict(
        white=material("white", metal=0.15, albedo="hull_albedo.jpg", tile=3.2, **hull),
        paint=material("paint", metal=0.2, albedo="hull_albedo.jpg", tile=3.2, **hull),
        silver=material("silver", metal=0.85, albedo="silver_albedo.jpg", tile=2.4, **hull),
        dark=material("dark", metal=0.55, albedo="dark_albedo.jpg", tile=1.6, **hull),
        gold=material("gold", metal=0.9, rough=0.36, albedo="foil_albedo.jpg", normal="foil_normal.png", tile=1.8),
        solar=material("solar", metal=0.55, rough=0.22, albedo="solar_albedo.jpg", tile=2.4),
        fabric=material("fabric", metal=0.0, rough=0.85, albedo="fabric_albedo.jpg", normal="fabric_normal.png", tile=1.1),
        console=material("console", metal=0.45, albedo="dark_albedo.jpg", tile=0.7, **hull),
        orange=material("orange", (0.85, 0.27, 0.03), 0.2, 0.45),
        blue=material("blue", (0.03, 0.09, 0.28), 0.1, 0.7),
        black=material("black", (0.012, 0.012, 0.015), 0.3, 0.55),
        rubber=material("rubber", (0.025, 0.027, 0.03), 0.0, 0.9),
        glass=material("glass", (0.015, 0.04, 0.08), 0.9, 0.05),
        window=material("window", (0.9, 0.7, 0.4), 0, 0.3, (1.0, 0.72, 0.38), 2.2),
        lamp=material("lamp", (0.9, 0.9, 0.85), 0, 0.5, (1.0, 0.93, 0.8), 3),
        green=material("green", (0.1, 0.8, 0.3), 0, 0.5, (0.1, 1.0, 0.35), 3),
        red=material("red", (0.8, 0.06, 0.04), 0, 0.5, (1.0, 0.05, 0.02), 3),
        cyan=material("cyan", (0.05, 0.5, 0.7), 0, 0.4, (0.1, 0.75, 1.0), 1.6),
    )


# ------------------------------------------------------------------ geometry
def mesh_object(name, verts, faces, uvs, mat, parent=None, smooth=False):
    """verts in the simulation frame; uvs per face corner in metres (scaled by the material tile)."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([B(v) for v in verts], [], faces)
    layer = me.uv_layers.new(name="UVMap")
    scale = 1.0 / TILE.get(mat.name, 1.0)
    i = 0
    for poly, fuv in zip(me.polygons, uvs):
        poly.use_smooth = smooth
        for uv in fuv:
            layer.data[i].uv = (uv[0] * scale, uv[1] * scale)
            i += 1
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if parent:
        o.parent = parent
    return o


def cube_uv(o, mat):
    """World-scale box projection."""
    me = o.data
    layer = me.uv_layers.active or me.uv_layers.new(name="UVMap")
    scale = 1.0 / TILE.get(mat.name, 1.0)
    for poly in me.polygons:
        n = poly.normal
        axis = max(range(3), key=lambda k: abs(n[k]))
        a, b = [(1, 2), (0, 2), (0, 1)][axis]
        for li in poly.loop_indices:
            co = o.matrix_world @ me.vertices[me.loops[li].vertex_index].co
            layer.data[li].uv = (co[a] * scale, co[b] * scale)


def box(name, c, size, mat, parent=None, bevel=0.03, rot=None):
    """c: centre, size: full extents (simulation frame). rot: (axis, radians) about the centre."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0))
    o = bpy.context.object
    o.name = name
    for v in o.data.vertices:
        v.co.x *= size[0]
        v.co.y *= size[2]
        v.co.z *= size[1]
    o.location = B(c)
    if rot:
        o.rotation_mode = "AXIS_ANGLE"
        axis = B(rot[0])
        o.rotation_axis_angle = (rot[1], axis.x, axis.y, axis.z)
    bpy.context.view_layer.update()
    o.data.materials.append(mat)
    cube_uv(o, mat)
    width = min(bevel, min(size) * 0.3)
    if width > 0.002:
        md = o.modifiers.new("bevel", "BEVEL")
        md.width, md.segments = width, 2
    if parent:
        o.parent = parent
    return o


def basis(axis):
    a = Vector(axis).normalized()
    ref = Vector((0, 1, 0)) if abs(a.y) < 0.9 else Vector((1, 0, 0))
    u = a.cross(ref).normalized()
    return a, u, a.cross(u).normalized()


def revolve(name, origin, axis, profile, mat, parent=None, seg=64, arc=(0.0, 2 * math.pi), inward=False):
    """profile: [(distance along axis, radius)]. Segments meeting at < 35 degrees are smoothed together."""
    a, u, v = basis(axis)
    o = Vector(origin)
    n = max(3, int(seg * (arc[1] - arc[0]) / (2 * math.pi)))
    verts, faces, uvs = [], [], []
    mean_r = sum(r for _, r in profile) / len(profile)
    runs, run = [], [profile[0]]
    for i in range(1, len(profile)):
        run.append(profile[i])
        if i + 1 < len(profile):
            d1 = Vector((profile[i][0] - profile[i - 1][0], profile[i][1] - profile[i - 1][1]))
            d2 = Vector((profile[i + 1][0] - profile[i][0], profile[i + 1][1] - profile[i][1]))
            if d1.length > 1e-6 and d2.length > 1e-6 and d1.angle(d2) > 0.6:
                runs.append(run)
                run = [profile[i]]
    runs.append(run)
    length = 0.0
    for run in runs:
        base = len(verts)
        lengths = [length]
        for i in range(1, len(run)):
            length += math.hypot(run[i][0] - run[i - 1][0], run[i][1] - run[i - 1][1])
            lengths.append(length)
        for t, r in run:
            for j in range(n + 1):
                ang = arc[0] + (arc[1] - arc[0]) * j / n
                verts.append(o + a * t + (u * math.cos(ang) + v * math.sin(ang)) * r)
        for i in range(len(run) - 1):
            for j in range(n):
                q = base + i * (n + 1) + j
                face = [q, q + 1, q + n + 2, q + n + 1]
                u0 = (arc[1] - arc[0]) * j / n * mean_r
                u1 = (arc[1] - arc[0]) * (j + 1) / n * mean_r
                fuv = [(u0, lengths[i]), (u1, lengths[i]), (u1, lengths[i + 1]), (u0, lengths[i + 1])]
                if inward:
                    face.reverse(); fuv.reverse()
                faces.append(face); uvs.append(fuv)
    return mesh_object(name, verts, faces, uvs, mat, parent, smooth=True)


def cyl(name, a, b, radius, mat, parent=None, radius2=None, verts=24, caps=True):
    a, b = Vector(a), Vector(b)
    d = b - a
    r2 = radius if radius2 is None else radius2
    profile = [(0, radius), (d.length, r2)]
    if caps:
        profile = [(0, 0.0001)] + profile + [(d.length, 0.0001)]
    return revolve(name, a, d, profile, mat, parent, seg=verts)


def torus(name, c, major, minor, mat, parent=None, axis=(0, 0, 1), seg=64):
    sides = 12 if minor > 0.04 else 8
    profile = [(minor * math.sin(t), major + minor * math.cos(t)) for t in
               (i / 12 * 2 * math.pi for i in range(13))] if sides == 12 else \
              [(minor * math.sin(t), major + minor * math.cos(t)) for t in (i / 11 * 2 * math.pi for i in range(12))]
    return revolve(name, c, axis, profile, mat, parent, seg=seg)


def dish(name, c, axis, radius, depth, mat, back, parent=None):
    pts = [(depth * (r / radius) ** 2, r) for r in (radius * i / 8 for i in range(1, 9))]
    pts = [(0, 0.001)] + pts
    revolve(name, c, axis, pts, mat, parent, seg=40, inward=True)
    revolve(name + "Back", c, axis, [(t - 0.03, r) for t, r in pts], back, parent, seg=40)
    a, u, v = basis(axis)
    tip = Vector(c) + a * (depth * 2.2)
    cyl(name + "Feed", tip, tip + a * 0.14, 0.07, back, parent, verts=10)
    for k in range(3):
        t = k * 2 * math.pi / 3
        cyl(f"{name}Leg{k}", Vector(c) + a * depth + (u * math.cos(t) + v * math.sin(t)) * radius * 0.95, tip, 0.012, back, parent, verts=6)


def label(name, text, c, size, mat, parent=None, normal=(1, 0, 0), up=(0, 1, 0)):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body = text
    curve.size = size
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.extrude = size * 0.02
    o = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(o)
    n, upv = B(normal).normalized(), B(up).normalized()
    right = upv.cross(n).normalized()
    m = Matrix((right, upv, n)).transposed().to_4x4()
    m.translation = B(c)
    o.matrix_world = m
    o.data.materials.append(mat)
    if parent:
        o.parent = parent
    return o


def group(name):
    e = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(e)
    return e


# ------------------------------------------------------------------ export
def consolidate():
    """Apply modifiers and join meshes that share a group and material (fewer draw calls)."""
    bpy.context.view_layer.update()
    buckets = {}
    for o in list(bpy.context.scene.objects):
        if o.type not in {"MESH", "FONT"}:
            continue
        parent = o.parent.name if o.parent else "Root"
        buckets.setdefault(f"{parent}_{o.data.materials[0].name}", []).append(o)
    for key, objs in buckets.items():
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.object.convert(target="MESH")
        if len(objs) > 1:
            bpy.ops.object.join()
        bpy.context.view_layer.objects.active.name = key


def export(name, unreal=True, folder=GLB):
    consolidate()
    bpy.ops.wm.usd_export(filepath=str(USDZ / f"{name}.usdz"), export_materials=True,
                          convert_orientation=True, export_global_forward_selection="NEGATIVE_Z",
                          export_global_up_selection="Y")
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    tris = sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons)
    print(f"ASSET {name}: {tris} triangles, {len(meshes)} meshes")
    if not unreal:
        return
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    if len(meshes) > 1:
        bpy.ops.object.join()
    bpy.context.view_layer.objects.active.name = f"SM_{name}"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.export_scene.gltf(filepath=str(folder / f"{name}_joined.glb"), export_format="GLB",
                              use_selection=True, export_yup=True)


# ------------------------------------------------------------------ Odyssey-X1
def odyssey():
    clear(); M = mats()
    hull = group("Hull"); eng = group("MainEngine"); rcs = group("RCS"); tanks = group("FuelTanks")
    solar = group("SolarPanels"); dock = group("DockingMechanism"); bay = group("CargoBay")
    z = (0, 0, 1)
    # lofted pressure hull; ship centre at the origin, docking face at z = -4
    revolve("Nose", (0, 0, 0), z, [(-3.55, 0.62), (-3.5, 0.85), (-3.2, 1.12), (-2.8, 1.38), (-2.3, 1.62), (-2.05, 1.7)], M["paint"], hull, 96)
    revolve("CrewModule", (0, 0, 0), z, [(-2.05, 1.7), (-0.7, 1.7), (-0.64, 1.66), (-0.5, 1.66), (-0.44, 1.7), (0.55, 1.7), (0.75, 1.5)], M["paint"], hull, 96)
    revolve("ServiceModule", (0, 0, 0), z, [(0.75, 1.46), (1.0, 1.5), (2.75, 1.5), (3.0, 1.2), (3.05, 0.7), (3.05, 0.001)], M["silver"], hull, 96)
    for zz, r in ((-2.05, 1.71), (-0.57, 1.69), (0.62, 1.66), (1.0, 1.52), (2.75, 1.52)):
        torus(f"Band{zz}", (0, 0, zz), r, 0.045, M["dark"], hull, seg=96)
    revolve("Foil", (0, 0, 0), z, [(1.15, 1.54), (2.6, 1.54)], M["gold"], hull, 96)
    # heat-resistant belly tiles (arc angle 0 is -X for a +Z axis, 90 degrees is -Y)
    revolve("Belly", (0, 0, 0), z, [(-2.0, 1.715), (0.5, 1.715)], M["dark"], hull, 96, arc=(math.radians(30), math.radians(150)))
    # cockpit windows with frames
    for i, ang in enumerate((-0.55, 0, 0.55)):
        d = (math.sin(ang), math.cos(ang), 0)
        c = (d[0] * 1.48, d[1] * 1.48, -2.6)
        for s, mat, th in ((1.0, M["dark"], 0.06), (0.8, M["glass"], 0.085)):
            box(f"Window{i}{th}", c, (0.56 * s, th, 0.66 * s), mat, hull, 0.04, rot=((0, 0, 1), -ang))
    for side in (-1, 1):
        for k in range(3):
            cyl(f"Port{side}{k}", (side * 1.66, 0.25, -1.5 + k * 0.55), (side * 1.735, 0.25, -1.5 + k * 0.55), 0.13, M["window"], hull)
            torus(f"PortRim{side}{k}", (side * 1.72, 0.25, -1.5 + k * 0.55), 0.15, 0.028, M["silver"], hull, axis=(1, 0, 0), seg=24)
        label(f"Name{side}", "ODYSSEY-X1", (side * 1.742, -0.28, -1.18), 0.25, M["black"], hull, normal=(side, 0, 0))
        box(f"Flash{side}", (side * 1.7, -0.55, -0.9), (0.03, 0.09, 2.0), M["orange"], hull, 0.008)
    # airlock
    box("Airlock", (1.66, -0.1, 0.15), (0.12, 1.15, 0.62), M["dark"], hull, 0.15)
    box("AirlockDoor", (1.73, -0.1, 0.15), (0.05, 0.95, 0.45), M["silver"], hull, 0.18)
    box("AirlockLight", (1.76, 0.58, 0.15), (0.03, 0.07, 0.25), M["green"], hull, 0.005)
    # docking mechanism
    revolve("DockCollar", (0, 0, 0), z, [(-3.72, 0.55), (-3.72, 0.72), (-3.5, 0.72)], M["silver"], dock, 48)
    torus("DockRing", (0, 0, -3.84), 0.74, 0.1, M["silver"], dock)
    torus("DockSeal", (0, 0, -3.92), 0.6, 0.045, M["rubber"], dock)
    cyl("DockTunnel", (0, 0, -3.88), (0, 0, -3.45), 0.5, M["black"], dock)
    for a in range(3):
        t = a * 2 * math.pi / 3 + math.pi / 2
        box(f"Petal{a}", (0.72 * math.cos(t), 0.72 * math.sin(t), -3.98), (0.22, 0.12, 0.2), M["orange"], dock, rot=((0, 0, 1), t + math.pi / 2))
    # engine: ribbed bell, throat, feed lines
    revolve("Bell", (0, 0, 0), z, [(3.15, 0.36), (3.35, 0.55), (3.6, 0.74), (3.9, 0.92), (4.2, 1.05)], M["dark"], eng, 64)
    revolve("BellInner", (0, 0, 0), z, [(3.15, 0.34), (3.35, 0.53), (3.6, 0.72), (3.9, 0.90), (4.2, 1.035)], M["black"], eng, 64, inward=True)
    for zz, r in ((3.35, 0.56), (3.6, 0.75), (3.9, 0.93), (4.19, 1.055)):
        torus(f"BellRib{zz}", (0, 0, zz), r, 0.025, M["silver"], eng, seg=48)
    cyl("Throat", (0, 0, 2.95), (0, 0, 3.18), 0.5, M["gold"], eng)
    for k in range(6):
        t = k * math.pi / 3
        cyl(f"Line{k}", (0.9 * math.cos(t), 0.9 * math.sin(t), 2.9), (0.38 * math.cos(t), 0.38 * math.sin(t), 3.35), 0.035, M["silver"], eng, verts=8)
    for sx in (-1, 1):
        for sy in (-1, 1):
            c = (sx * 1.18, sy * 1.18)
            revolve(f"Tank{sx}{sy}", (c[0], c[1], 0), z, [(0.85, 0.001), (0.92, 0.25), (1.08, 0.37), (2.45, 0.37), (2.62, 0.25), (2.7, 0.001)], M["gold"], tanks, 32)
            for zz in (1.2, 2.3):
                torus(f"Strap{sx}{sy}{zz}", (c[0], c[1], zz), 0.385, 0.022, M["silver"], tanks, seg=32)
    # RCS quads
    for zz in (-1.9, 2.55):
        for a in range(4):
            t = a * math.pi / 2 + math.pi / 4
            out = Vector((math.cos(t), math.sin(t), 0))
            p = out * 1.74 + Vector((0, 0, zz))
            box(f"Quad{zz}{a}", p, (0.26, 0.26, 0.36), M["silver"], rcs, 0.05, rot=((0, 0, 1), t))
            tang = Vector((-math.sin(t), math.cos(t), 0))
            for k, d in enumerate((out, tang, -tang, Vector((0, 0, 1 if zz > 0 else -1)))):
                cyl(f"Jet{zz}{a}{k}", p + d * 0.12, p + d * 0.27, 0.035, M["dark"], rcs, radius2=0.085, verts=12)
    # solar wings and radiators
    for s in (-1, 1):
        cyl(f"Boom{s}", (s * 1.5, 0, 1.8), (s * 2.4, 0, 1.8), 0.06, M["silver"], solar)
        cyl(f"Joint{s}", (s * 2.25, 0, 1.8), (s * 2.45, 0, 1.8), 0.13, M["dark"], solar)
        for k in range(4):
            x = s * (3.02 + k * 1.1)
            box(f"Cell{s}{k}", (x, 0, 1.8), (1.0, 0.035, 1.75), M["solar"], solar, 0.004)
            for dz in (-0.9, 0.9):
                cyl(f"Edge{s}{k}{dz}", (x - 0.52, 0, 1.8 + dz), (x + 0.52, 0, 1.8 + dz), 0.022, M["silver"], solar, verts=8)
            cyl(f"Hinge{s}{k}", (x + s * 0.55, 0, 0.92), (x + s * 0.55, 0, 2.68), 0.018, M["silver"], solar, verts=8)
        box(f"Radiator{s}", (s * 1.62, 1.0, 1.75), (0.04, 0.75, 1.5), M["white"], hull, 0.008, rot=((0, 0, 1), s * 0.55))
    # antennae, sensors, cargo doors, surface hardware
    cyl("Mast", (0, 1.68, 0.2), (0, 2.45, 0.2), 0.035, M["silver"], hull)
    dish("HighGain", (0, 2.45, 0.2), (0, 1, 0.45), 0.52, 0.13, M["white"], M["silver"], hull)
    cyl("Whip", (0.5, 1.5, 2.3), (0.9, 2.6, 2.9), 0.01, M["silver"], hull, verts=6)
    for k in (-1, 1):
        box(f"CargoDoor{k}", (k * 0.42, -1.7, -0.1), (0.78, 0.07, 1.9), M["silver"], bay, 0.02)
        for zz in (-0.8, 0.1, 0.8):
            box(f"Latch{k}{zz}", (k * 0.06, -1.75, zz), (0.1, 0.05, 0.12), M["orange"], bay)
    for i in range(70):
        t = random.uniform(0, 2 * math.pi)
        zz = random.uniform(1.05, 2.7) if i % 2 else random.uniform(-1.95, 0.5)
        r = 1.52 if zz > 0.8 else 1.71
        if abs(math.cos(t)) > 0.9:
            continue
        box(f"Greeble{i}", (math.cos(t) * r, math.sin(t) * r, zz), (random.uniform(0.04, 0.2), random.uniform(0.03, 0.07), random.uniform(0.05, 0.25)),
            M[random.choice(("silver", "dark", "white"))], hull, 0.012, rot=((0, 0, 1), t - math.pi / 2))
    for zz in (-1.7, -0.9, -0.1):
        cyl(f"Rail{zz}", (0.55, 1.68, zz), (0.55, 1.68, zz + 0.6), 0.025, M["gold"], hull, verts=8)
    box("NavRed", (-1.73, 0, -1.95), (0.07, 0.07, 0.07), M["red"], hull)
    box("NavGreen", (1.73, 0.5, -1.95), (0.07, 0.07, 0.07), M["green"], hull)
    export("OdysseyX1")


# ------------------------------------------------------------------ Meridian exterior
def station():
    clear(); M = mats()
    hub = group("Hub"); truss = group("Truss"); arrays = group("SolarArrays"); cup = group("Cupola")
    ant = group("Antenna"); port = group("DockingPort"); air = group("Airlock"); rad = group("Radiators")
    z = (0, 0, 1)
    # node, laboratory, node, habitat
    revolve("Node1", (0, 0, 0), z, [(-3.2, 1.9), (-2.95, 2.3), (-2.7, 2.45), (-0.95, 2.45), (-0.6, 2.2), (-0.42, 1.1)], M["white"], hub, 96)
    revolve("Lab", (0, 0, 0), z, [(-10.2, 1.9), (-9.9, 2.4), (-3.5, 2.4), (-3.2, 1.9)], M["white"], hub, 96)
    revolve("Node2", (0, 0, 0), z, [(-12.4, 2.0), (-12.15, 2.45), (-10.45, 2.45), (-10.2, 1.9)], M["silver"], hub, 96)
    revolve("Hab", (0, 0, 0), z, [(-16.0, 0.001), (-15.9, 1.4), (-15.4, 2.2), (-15.0, 2.35), (-12.7, 2.35), (-12.4, 2.0)], M["white"], hub, 96)
    for zz, r in ((-0.97, 2.46), (-2.7, 2.46), (-3.55, 2.42), (-5.1, 2.42), (-6.7, 2.42), (-8.3, 2.42), (-9.85, 2.42),
                  (-10.45, 2.47), (-12.15, 2.47), (-12.75, 2.37), (-15.0, 2.37)):
        torus(f"Rib{zz}", (0, 0, zz), r, 0.045, M["silver"], hub, seg=96)
    # insulation blankets as curved shells
    for z0, z1, a0, a1 in ((-5.0, -3.65, 20, 70), (-8.2, -6.8, 105, 165), (-9.75, -8.4, -75, -20), (-6.6, -5.2, 200, 250),
                           (-12.1, -10.5, 55, 125), (-14.9, -12.8, 190, 235), (-2.6, -1.05, 215, 260)):
        revolve(f"Blanket{z0}{a0}", (0, 0, 0), z, [(z0, 2.47), (z1, 2.47)], M["gold"], hub, 96, arc=(math.radians(a0), math.radians(a1)))
    for side in (-1, 1):
        label(f"Name{side}", "MERIDIAN", (side * 2.475, -0.2, -8.5), 0.5, M["black"], hub, normal=(side, 0, 0))
        box(f"Stripe{side}", (side * 2.4, -0.68, -8.5), (0.03, 0.08, 2.6), M["blue"], hub, 0.008)
    # lit viewports
    for zz in (-4.3, -7.4, -9.0, -13.4, -14.4):
        cyl(f"Port{zz}", (-2.28, 0.55, zz), (-2.43, 0.55, zz), 0.27, M["window"], hub)
        torus(f"Rim{zz}", (-2.42, 0.55, zz), 0.31, 0.055, M["silver"], hub, axis=(1, 0, 0), seg=32)
    # docking port
    revolve("PortCollar", (0, 0, 0), z, [(-0.5, 1.15), (-0.3, 1.1), (-0.12, 0.92), (-0.12, 0.6)], M["silver"], port, 64)
    torus("PortRing", (0, 0, -0.09), 0.76, 0.085, M["dark"], port)
    torus("PortSeal", (0, 0, -0.07), 0.6, 0.035, M["rubber"], port)
    cyl("PortThroat", (0, 0, -0.5), (0, 0, -0.14), 0.58, M["black"], port)
    for a in range(12):
        t = a * math.pi / 6
        box(f"Hazard{a}", (0.99 * math.cos(t), 0.99 * math.sin(t), -0.2), (0.14, 0.24, 0.07), M["orange" if a % 2 else "black"], port, rot=((0, 0, 1), t))
    for a in range(4):
        t = a * math.pi / 2 + math.pi / 4
        cyl(f"Lamp{a}", (1.3 * math.cos(t), 1.3 * math.sin(t), -0.65), (1.3 * math.cos(t), 1.3 * math.sin(t), -0.5), 0.08, M["green"], port)
        cyl(f"LampArm{a}", (1.3 * math.cos(t), 1.3 * math.sin(t), -0.65), (1.9 * math.cos(t), 1.9 * math.sin(t), -0.8), 0.03, M["silver"], port, verts=8)
    box("TargetPlate", (0, 1.7, -0.2), (0.7, 0.7, 0.08), M["black"], port)
    box("TargetH", (0, 1.7, -0.15), (0.55, 0.07, 0.02), M["white"], port, 0)
    box("TargetV", (0, 1.7, -0.15), (0.07, 0.55, 0.02), M["white"], port, 0)
    box("TargetPip", (0, 1.7, -0.12), (0.12, 0.12, 0.03), M["red"], port, 0)
    cyl("TargetArm", (0, 1.35, -0.4), (0, 1.7, -0.24), 0.04, M["silver"], port, verts=8)
    # truss lattice with cable runs and equipment boxes
    for y in (-0.42, 0.42):
        for zz in (-13.58, -14.42):
            cyl(f"Rail{y}{zz}", (-22, y, zz), (22, y, zz), 0.065, M["silver"], truss, verts=10)
    for i in range(30):
        x = -22 + i * 1.466
        for y in (-0.42, 0.42):
            cyl(f"Flat{i}{y}", (x, y, -13.58), (x + 0.73, y, -14.42), 0.03, M["silver"], truss, verts=6)
            cyl(f"Flat2{i}{y}", (x + 0.73, y, -14.42), (x + 1.466, y, -13.58), 0.03, M["silver"], truss, verts=6)
        for zz in (-13.58, -14.42):
            cyl(f"Up{i}{zz}", (x, -0.42, zz), (x, 0.42, zz), 0.03, M["silver"], truss, verts=6)
            cyl(f"Diag{i}{zz}", (x, -0.42, zz), (x + 1.466, 0.42, zz), 0.025, M["silver"], truss, verts=6)
        if i % 3 == 1 and abs(x) > 3 and abs(x - 9) > 1.5:
            box(f"Unit{i}", (x, 0, -14.0), (0.8, 0.55, 0.6), M[random.choice(("white", "gold", "dark"))], truss, 0.06)
    for k, y in enumerate((0.48, 0.52)):
        cyl(f"Cable{k}", (-21, y, -13.8 - k * 0.3), (21, y, -13.8 - k * 0.3), 0.02, M["rubber"], truss, verts=6)
    # solar arrays: two wings per side with spines, battens and rotary joints
    for s in (-1, 1):
        cyl(f"Rotary{s}", (s * 10.6, 0, -14), (s * 11.5, 0, -14), 0.62, M["silver"], arrays, verts=32)
        torus(f"RotaryRim{s}", (s * 11.05, 0, -14), 0.65, 0.07, M["gold"], arrays, axis=(1, 0, 0), seg=32)
        cyl(f"Spine{s}", (s * 16, -10, -14), (s * 16, 10, -14), 0.13, M["silver"], arrays, verts=12)
        for col in (-1, 1):
            x = s * 16 + col * 2.52
            for y0 in (-5.25, 5.25):
                box(f"Wing{s}{col}{y0}", (x, y0, -14), (4.65, 9.4, 0.045), M["solar"], arrays, 0.004)
                for e in (-2.36, 2.36):
                    cyl(f"Side{s}{col}{y0}{e}", (x + e, y0 - 4.75, -14), (x + e, y0 + 4.75, -14), 0.035, M["silver"], arrays, verts=8)
                for k in range(8):
                    y = y0 - 4.7 + k * 1.343
                    cyl(f"Batten{s}{col}{y0}{k}", (x - 2.36, y, -13.95), (x + 2.36, y, -13.95), 0.022, M["gold"], arrays, verts=6)
    box("ArrayJunction", (9, 0.75, -14), (0.7, 0.5, 0.7), M["orange"], arrays, 0.08)
    for k in range(3):
        cyl(f"JunctionCable{k}", (9, 0.5, -14 + (k - 1) * 0.18), (11, 0.2, -14 + (k - 1) * 0.2), 0.025, M["rubber"], arrays, verts=6)
    # radiators aft
    for s in (-1, 1):
        for k in range(4):
            box(f"Rad{s}{k}", (s * (3.7 + k * 1.55), 0, -17.5), (1.45, 0.07, 3.0), M["white"], rad, 0.012)
            for e in (-0.5, 0, 0.5):
                cyl(f"Pipe{s}{k}{e}", (s * (3.7 + k * 1.55) + e, 0.05, -19), (s * (3.7 + k * 1.55) + e, 0.05, -16), 0.016, M["silver"], rad, verts=6)
        cyl(f"RadArm{s}", (s * 1.2, 0, -15.5), (s * 3.2, 0, -17.5), 0.09, M["silver"], rad)
    # cupola
    revolve("CupolaBase", (0, -2.2, -5), (0, -1, 0), [(0, 1.15), (0.85, 1.15), (1.0, 1.0)], M["silver"], cup, 6)
    revolve("CupolaGlass", (0, -3.2, -5), (0, -1, 0), [(0, 1.0), (0.55, 0.62), (0.6, 0.001)], M["glass"], cup, 6)
    torus("CupolaRing", (0, -3.2, -5), 1.02, 0.07, M["silver"], cup, axis=(0, 1, 0), seg=32)
    # antennae and instruments
    cyl("Mast", (0, 2.35, -12.5), (0, 4.8, -12.5), 0.11, M["silver"], ant)
    dish("Main", (0, 4.8, -12.5), (0, 0.6, 0.8), 1.15, 0.32, M["white"], M["silver"], ant)
    dish("Aux", (-2.7, -1.2, -11.2), (-1, -0.5, 0.3), 0.6, 0.16, M["white"], M["silver"], ant)
    cyl("AuxArm", (-2.2, -1.0, -11.2), (-2.7, -1.2, -11.2), 0.05, M["silver"], ant)
    for k, (a, b) in enumerate((((1.2, 2.0, -15), (2.4, 4.4, -16.2)), ((-1.5, 1.8, -2), (-3.0, 3.6, -1.2)), ((0.6, -2.2, -11), (1.2, -4.6, -11.5)))):
        cyl(f"Whip{k}", a, b, 0.022, M["silver"], ant, verts=6)
    box("AntennaSocket", (0, 2.62, -11), (0.7, 0.35, 0.7), M["orange"], ant, 0.08)
    # airlock
    box("AirlockFrame", (2.42, 0, -6), (0.22, 1.7, 1.45), M["dark"], air, 0.25)
    box("AirlockHatch", (2.55, 0, -6), (0.1, 1.28, 1.05), M["silver"], air, 0.3)
    torus("AirlockWheel", (2.64, 0, -6), 0.2, 0.028, M["gold"], air, axis=(1, 0, 0), seg=24)
    box("AirlockBeacon", (2.55, 1.05, -6), (0.08, 0.12, 0.4), M["green"], air)
    # EVA handrails and external hardware
    for i in range(14):
        zz = -1.3 - i * 0.98
        for deg in (78, -12, 168):
            c, s_ = math.cos(math.radians(deg)) * 2.52, math.sin(math.radians(deg)) * 2.52
            if deg < 0 and -7 < zz < -5:
                continue
            cyl(f"Hand{i}{deg}", (c, s_, zz), (c, s_, zz - 0.62), 0.028, M["gold"], hub, verts=8)
            for e in (0, -0.62):
                cyl(f"Post{i}{deg}{e}", (c * 0.955, s_ * 0.955, zz + e), (c, s_, zz + e), 0.02, M["gold"], hub, verts=6)
    for i in range(260):
        t = random.uniform(0, 2 * math.pi)
        zz = random.uniform(-14.9, -1.0)
        if (abs(math.cos(t)) > 0.93 and -8 < zz < -4) or (math.sin(t) < -0.8 and -6.4 < zz < -3.6):
            continue
        r = 2.44 if zz > -3.2 or -12.2 < zz < -10.4 else 2.37 if zz < -12.2 else 2.40
        box(f"Greeble{i}", (math.cos(t) * r, math.sin(t) * r, zz),
            (random.uniform(0.06, 0.34), random.uniform(0.03, 0.11), random.uniform(0.07, 0.4)),
            M[random.choice(("white", "silver", "silver", "dark", "gold"))], hub, 0.015, rot=((0, 0, 1), t - math.pi / 2))
    for i, (a0, zz) in enumerate(((60, -4), (120, -9), (240, -3), (300, -13))):
        t = math.radians(a0)
        revolve(f"Tank{i}", (math.cos(t) * 2.7, math.sin(t) * 2.7, zz), (0, 0, -1), [(0, 0.001), (0.08, 0.2), (0.2, 0.28), (0.9, 0.28), (1.02, 0.2), (1.1, 0.001)], M["gold"], hub, 24)
    export("MeridianStation")


# ------------------------------------------------------------------ Meridian interior
def interior():
    """Module interior around the play volume x +/-1.8, y +/-1.3, z -14.5..-0.6."""
    clear(); M = mats()
    shell = group("Shell"); racks = group("Racks"); kit = group("Kit"); ends = group("Ends"); lights = group("Lights")
    z0, z1 = -15.4, 0.2
    # octagonal quilted shell, faces pointing inwards
    corners = [(2.2, -0.9), (2.2, 0.9), (1.45, 1.75), (-1.45, 1.75), (-2.2, 0.9), (-2.2, -0.9), (-1.45, -1.75), (1.45, -1.75)]
    for i in range(8):
        a, b = corners[i], corners[(i + 1) % 8]
        w = math.hypot(b[0] - a[0], b[1] - a[1])
        verts = [(a[0], a[1], z0), (a[0], a[1], z1), (b[0], b[1], z1), (b[0], b[1], z0)]
        L = z1 - z0
        mat = M["silver"] if i == 6 else M["fabric"]
        mesh_object(f"Wall{i}", verts, [[0, 1, 2, 3]], [[(0, 0), (L, 0), (L, w), (0, w)]], mat, shell)
        cyl(f"Seam{i}", (a[0] * 0.99, a[1] * 0.99, z0), (a[0] * 0.99, a[1] * 0.99, z1), 0.035, M["silver"], shell, verts=10)
    for k in range(9):
        zz = -0.5 - k * 1.85
        for i in range(8):
            a, b = corners[i], corners[(i + 1) % 8]
            cyl(f"Rib{k}{i}", (a[0] * 0.975, a[1] * 0.975, zz), (b[0] * 0.975, b[1] * 0.975, zz), 0.055, M["silver"], shell, verts=10)
    for k in range(52):
        box(f"Slat{k}", (0, -1.7, 0.0 - k * 0.29), (2.7, 0.035, 0.07), M["dark"], shell, 0.008)
    for k in range(7):
        zz = -1.45 - k * 1.85
        for x in (-0.75, 0.75):
            box(f"LightHousing{k}{x}", (x, 1.7, zz), (0.34, 0.07, 1.15), M["silver"], lights, 0.02)
            box(f"Light{k}{x}", (x, 1.66, zz), (0.24, 0.02, 1.02), M["lamp"], lights, 0.006)
    # equipment racks on both sides
    for k in range(7):
        zz = -1.45 - k * 1.85
        for s in (-1, 1):
            if s > 0 and -7.4 < zz < -4.6:
                continue                      # airlock
            box(f"Rack{k}{s}", (s * 2.06, 0, zz), (0.24, 1.7, 1.55), M["white"] if (k + s) % 3 else M["console"], racks, 0.05)
            face = s * 1.93
            kind = (k * 2 + (s > 0)) % 4
            if kind == 0:                     # screens
                for j, y in enumerate((0.42, -0.1)):
                    box(f"Bezel{k}{s}{j}", (face, y, zz), (0.05, 0.42, 0.74), M["black"], racks, 0.02)
                    box(f"Screen{k}{s}{j}", (face - s * 0.03, y, zz), (0.01, 0.34, 0.66), M["blue"], racks, 0)
                    for line in range(5):
                        box(f"Trace{k}{s}{j}{line}", (face - s * 0.037, y + 0.12 - line * 0.06, zz - 0.1 + 0.05 * (line % 3)),
                            (0.004, 0.012, random.uniform(0.15, 0.4)), M["cyan"], racks, 0)
            elif kind == 1:                   # drawer wall
                for j in range(5):
                    for i in range(2):
                        box(f"Drawer{k}{s}{j}{i}", (face, -0.6 + j * 0.3, zz - 0.36 + i * 0.72), (0.05, 0.25, 0.66), M["silver"], racks, 0.025)
                        box(f"Pull{k}{s}{j}{i}", (face - s * 0.045, -0.54 + j * 0.3, zz - 0.36 + i * 0.72), (0.03, 0.03, 0.18), M["black"], racks, 0.008)
            elif kind == 2:                   # stowage bags
                for j in range(3):
                    for i in range(2):
                        box(f"Bag{k}{s}{j}{i}", (s * 1.9, -0.52 + j * 0.52, zz - 0.36 + i * 0.7), (0.17, 0.44, 0.62), M["fabric"], racks, 0.05)
                        box(f"Strap{k}{s}{j}{i}", (s * 1.8, -0.52 + j * 0.52, zz - 0.36 + i * 0.7), (0.012, 0.46, 0.05), M["blue"], racks, 0)
            else:                             # experiment bay with glovebox
                box(f"Bay{k}{s}", (s * 1.92, 0.05, zz), (0.1, 0.9, 1.2), M["black"], racks, 0.04)
                box(f"Chamber{k}{s}", (s * 1.82, 0.05, zz), (0.18, 0.55, 0.85), M["glass"], racks, 0.06)
                for i in (-0.2, 0.2):
                    torus(f"Glove{k}{s}{i}", (s * 1.72, -0.05, zz + i), 0.11, 0.025, M["orange"], racks, axis=(1, 0, 0), seg=24)
            for j in range(6):
                box(f"Led{k}{s}{j}", (face - s * 0.01, 0.76, zz - 0.5 + j * 0.2), (0.012, 0.025, 0.045), M[random.choice(("green", "green", "cyan", "lamp", "red"))], racks, 0)
    for k in range(8):
        zz = -0.7 - k * 1.85
        for x, y in ((-1.78, -0.98), (1.78, 0.98), (-1.78, 0.98)):
            cyl(f"Hand{k}{x}{y}", (x, y, zz), (x, y, zz - 1.2), 0.03, M["gold"], kit, verts=10)
    for j, (x, y, r, m) in enumerate(((1.35, 1.58, 0.07, "white"), (1.12, 1.66, 0.03, "rubber"), (1.55, 1.42, 0.025, "blue"),
                                      (-1.4, -1.55, 0.09, "silver"), (-1.15, -1.64, 0.03, "rubber"))):
        for k in range(12):
            za, zb = 0.0 - k * 1.28, -(k + 1) * 1.28
            ya, yb = (y, y - 0.05) if k % 2 == 0 else (y - 0.05, y)
            cyl(f"Cable{j}{k}", (x, ya, za), (x, yb, zb), r, M[m], kit, verts=8)
    box("Laptop", (-1.55, -0.2, -9.6), (0.03, 0.26, 0.38), M["dark"], kit, 0.01)
    box("LaptopScreen", (-1.53, -0.2, -9.6), (0.008, 0.22, 0.33), M["cyan"], kit, 0)
    cyl("LaptopArm", (-1.58, -0.3, -9.6), (-1.95, -0.7, -9.5), 0.018, M["silver"], kit, verts=8)
    # end bulkheads and hatches
    for zz, d in ((0.2, -1), (-15.4, 1)):
        pts = corners if d > 0 else corners[::-1]
        mesh_object(f"Bulkhead{d}", [(x, y, zz) for x, y in pts], [list(range(8))], [pts], M["silver"], ends)
        torus(f"HatchRing{d}", (0, 0, zz + d * 0.06), 0.86, 0.09, M["white"], ends)
        torus(f"HatchSeal{d}", (0, 0, zz + d * 0.08), 0.7, 0.035, M["rubber"], ends)
    cyl("Hatch", (0, 0, 0.18), (0, 0, 0.12), 0.68, M["white"], ends, verts=40)
    torus("HatchWheel", (0, 0, 0.06), 0.24, 0.028, M["gold"], ends)
    for a in range(4):
        t = a * math.pi / 2
        cyl(f"Spoke{a}", (0, 0, 0.07), (0.24 * math.cos(t), 0.24 * math.sin(t), 0.07), 0.016, M["gold"], ends, verts=8)
    label("HatchSign", "DOCKING HATCH", (0, 1.15, 0.14), 0.15, M["green"], ends, normal=(0, 0, -1))
    torus("LockRing", (2.12, 0, -6), 0.8, 0.09, M["orange"], ends, axis=(1, 0, 0))
    cyl("LockDoor", (2.2, 0, -6), (2.12, 0, -6), 0.72, M["silver"], ends, verts=40)
    torus("LockWheel", (2.06, 0, -6), 0.22, 0.028, M["gold"], ends, axis=(1, 0, 0))
    label("LockSign", "AIRLOCK", (2.1, 1.05, -6), 0.17, M["green"], ends, normal=(-1, 0, 0))
    # data core
    box("Core", (0, -0.55, -14.95), (0.95, 1.35, 0.6), M["console"], kit, 0.1)
    box("CoreScreen", (0, -0.12, -14.63), (0.7, 0.42, 0.02), M["black"], kit, 0.01)
    for line in range(7):
        box(f"CoreTrace{line}", (-0.05 + 0.04 * (line % 3), 0.03 - line * 0.052, -14.615), (random.uniform(0.2, 0.55), 0.012, 0.004), M["cyan"], kit, 0)
    for k in range(5):
        box(f"CoreLed{k}", (-0.3 + k * 0.15, -0.5, -14.64), (0.06, 0.025, 0.012), M["green"], kit, 0)
    torus("CoreRing", (0, -0.12, -14.68), 0.62, 0.025, M["cyan"], kit)
    label("CoreSign", "DATA CORE", (0, 0.72, -15.3), 0.17, M["cyan"], ends, normal=(0, 0, 1))
    export("StationInterior", unreal=False)


# ------------------------------------------------------------------ Odyssey cockpit (origin = pilot's eye)
def cockpit():
    clear(); M = mats()
    frame = group("Frame"); dash = group("Dash"); sides = group("Sides"); roof = group("Roof"); seat = group("Seat")
    box("Shelf", (0, -0.485, -0.9), (1.86, 0.05, 0.44), M["console"], dash, 0.02, rot=((1, 0, 0), 0.2))
    box("Lip", (0, -0.4, -1.12), (1.9, 0.045, 0.07), M["rubber"], dash, 0.02)
    box("Skirt", (0, -0.86, -1.1), (1.9, 0.78, 0.08), M["console"], dash, 0.03)
    box("ButtonRail", (0, -0.4, -0.85), (1.04, 0.012, 0.12), M["dark"], dash, 0.005, rot=((1, 0, 0), 0.55))
    for x in (-0.64, 0.64):
        box(f"Pod{x}", (x, -0.455, -0.9), (0.2, 0.1, 0.24), M["console"], dash, 0.035, rot=((1, 0, 0), 0.45))
        for k in range(3):
            c = Vector((x - 0.055 + k * 0.055, -0.4, -0.885))
            n = Vector((0, 0.9, 0.45)).normalized()
            cyl(f"Face{x}{k}", c - n * 0.004, c + n * 0.001, 0.019, M["black"], dash, verts=24)
            torus(f"Dial{x}{k}", c, 0.019, 0.003, M["silver"], dash, axis=n, seg=24)
            box(f"Needle{x}{k}", c + n * 0.003 + Vector((0.006 * (k - 1), 0, 0)), (0.003, 0.002, 0.02), M["cyan"], dash, 0)

    def strut(name, a, b, t, mat=M["dark"], screws=True):
        a, b = Vector(a), Vector(b)
        d = b - a
        up = Vector((0, 1, 0))
        axis = up.cross(d.normalized())
        box(name, (a + b) / 2, (t, d.length, t), mat, frame, t * 0.3,
            rot=(axis.normalized(), up.angle(d)) if axis.length > 1e-5 else None)
        if screws:
            for k in range(1, int(d.length / 0.16)):
                p = a + d * (k * 0.16 / d.length)
                cyl(f"{name}Screw{k}", p + Vector((0, 0, t * 0.48)), p + Vector((0, 0, t * 0.53)), 0.0038, M["silver"], frame, verts=8)

    for s in (-1, 1):
        strut(f"APost{s}", (s * 0.96, -0.42, -1.12), (s * 0.76, 0.6, -0.92), 0.075)
        strut(f"APostTrim{s}", (s * 0.915, -0.4, -1.09), (s * 0.715, 0.58, -0.89), 0.014, M["silver"], False)
        strut(f"Upper{s}", (s * 0.76, 0.6, -0.92), (s * 0.78, 0.76, 0.6), 0.075)
        strut(f"Lower{s}", (s * 0.96, -0.42, -1.12), (s * 1.14, -0.46, 0.5), 0.075)
        strut(f"Mid{s}", (s * 0.97, -0.44, -0.4), (s * 0.77, 0.68, -0.15), 0.045)
    strut("Header", (-0.76, 0.6, -0.92), (0.76, 0.6, -0.92), 0.08)
    for s in (-1, 1):
        box(f"Wall{s}", (s * 1.18, -0.92, -0.2), (0.07, 0.86, 1.75), M["console"], sides, 0.03)
        box(f"Desk{s}", (s * 0.86, -0.7, -0.28), (0.34, 0.07, 0.95), M["console"], sides, 0.03)
        box(f"DeskEdge{s}", (s * 0.69, -0.69, -0.28), (0.025, 0.04, 0.95), M["silver"], sides, 0.01)
        for k in range(4):
            box(f"Vent{s}{k}", (s * 1.135, -0.82 - k * 0.07, 0.25), (0.012, 0.025, 0.42), M["black"], sides, 0.004)
        for i in range(4):
            for j in range(6):
                if random.random() < 0.55:
                    box(f"Led{s}{i}{j}", (s * (0.76 + i * 0.065), -0.662, -0.66 + j * 0.13), (0.026, 0.008, 0.016),
                        M[random.choice(("green", "green", "cyan", "window", "red"))], sides, 0.002)
                else:
                    box(f"Cap{s}{i}{j}", (s * (0.76 + i * 0.065), -0.658, -0.66 + j * 0.13), (0.036, 0.016, 0.036), M["rubber"], sides, 0.006)
        box(f"GrabBar{s}", (s * 1.1, -0.3, -0.35), (0.025, 0.03, 0.5), M["gold"], sides, 0.012)
        for e in (-0.6, -0.1):
            box(f"GrabFoot{s}{e}", (s * 1.12, -0.36, e), (0.025, 0.12, 0.025), M["silver"], sides, 0.006)
    box("Ceiling", (0, 0.82, 0.0), (1.66, 0.06, 1.5), M["console"], roof, 0.025)
    box("Overhead", (0, 0.77, -0.45), (0.9, 0.05, 0.55), M["dark"], roof, 0.02)
    for x in (-0.55, 0.55):
        box(f"Duct{x}", (x, 0.76, 0.0), (0.12, 0.07, 1.45), M["fabric"], roof, 0.02)
        box(f"Strip{x}", (x * 0.82, 0.745, -0.3), (0.025, 0.012, 0.7), M["window"], roof, 0.004)
    for i in range(7):
        for j in range(3):
            box(f"Breaker{i}{j}", (-0.36 + i * 0.12, 0.74, -0.62 + j * 0.16), (0.07, 0.02, 0.08), M["console"], roof, 0.006)
            box(f"BreakerLed{i}{j}", (-0.36 + i * 0.12, 0.728, -0.65 + j * 0.16), (0.018, 0.006, 0.01), M["green" if (i + j) % 4 else "window"], roof, 0)
    box("Floor", (0, -1.32, -0.1), (2.4, 0.05, 2.1), M["dark"], seat, 0.015)
    box("Back", (0, -0.25, 0.98), (2.4, 2.15, 0.07), M["console"], seat, 0.02)
    for x in (-0.75, 0.75):
        box(f"Locker{x}", (x, -0.05, 0.9), (0.6, 0.85, 0.1), M["white"], seat, 0.03)
        box(f"Handle{x}", (x * 0.72, -0.05, 0.83), (0.03, 0.22, 0.04), M["black"], seat, 0.01)
    box("SeatBack", (0, -0.62, 0.34), (0.5, 0.72, 0.1), M["fabric"], seat, 0.03)
    box("HeadRest", (0, -0.16, 0.32), (0.26, 0.18, 0.1), M["blue"], seat, 0.03)
    for s in (-1, 1):
        box(f"Arm{s}", (s * 0.37, -0.74, -0.02), (0.09, 0.07, 0.48), M["rubber"], seat, 0.02)
        box(f"Harness{s}", (s * 0.14, -0.58, 0.27), (0.07, 0.6, 0.03), M["blue"], seat, 0.008)
    stick = group("Stick")
    cyl("StickShaft", (0.37, -0.7, -0.27), (0.37, -0.59, -0.29), 0.018, M["silver"], stick, verts=12)
    revolve("StickGrip", (0.37, -0.6, -0.288), (0, 1, -0.15), [(0, 0.016), (0.02, 0.028), (0.1, 0.024), (0.125, 0.001)], M["rubber"], stick, 20)
    box("StickButton", (0.37, -0.47, -0.31), (0.016, 0.012, 0.016), M["red"], stick, 0.003)
    box("StickBase", (0.37, -0.712, -0.27), (0.1, 0.025, 0.1), M["dark"], seat, 0.006)
    throttle = group("Throttle")
    cyl("ThrottleArm", (-0.37, -0.71, -0.27), (-0.37, -0.585, -0.27), 0.014, M["silver"], throttle, verts=12)
    box("ThrottleKnob", (-0.37, -0.57, -0.27), (0.09, 0.045, 0.05), M["orange"], throttle, 0.012)
    box("ThrottleSlot", (-0.37, -0.713, -0.27), (0.07, 0.02, 0.22), M["black"], seat, 0.005)
    export("Cockpit", unreal=False)


# ------------------------------------------------------------------ crew member (origin = chest)
def crew():
    clear(); M = mats()
    g = group("Crew")
    suit = material("suit", (0.05, 0.11, 0.26), 0.0, 0.75)
    skin = material("skin", (0.23, 0.12, 0.07), 0.0, 0.6)
    hair = material("hair", (0.012, 0.008, 0.006), 0.0, 0.7)

    def limb(name, a, b, r0, r1, mat):
        d = (Vector(b) - Vector(a)).length
        cap = min(0.07, d * 0.35)
        revolve(name, a, Vector(b) - Vector(a), [(0, 0.001), (cap * 0.3, r0 * 0.8), (cap, r0), (d - cap, r1), (d - cap * 0.3, r1 * 0.8), (d, 0.001)], mat, g, 24)

    revolve("Torso", (0, -0.34, 0), (0, 1, 0), [(0, 0.001), (0.03, 0.13), (0.16, 0.145), (0.38, 0.19), (0.54, 0.19), (0.64, 0.1), (0.66, 0.001)], suit, g, 40)
    torus("Belt", (0, -0.24, 0), 0.145, 0.022, M["black"], g, axis=(0, 1, 0), seg=32)
    limb("Neck", (0, 0.28, 0), (0, 0.42, 0), 0.055, 0.055, skin)
    revolve("Head", (0, 0.36, 0), (0, 1, 0), [(0, 0.001), (0.02, 0.06), (0.08, 0.1), (0.15, 0.112), (0.22, 0.095), (0.26, 0.001)], skin, g, 40)
    revolve("Hair", (0, 0.50, -0.022), (0, 1, 0), [(0.0, 0.118), (0.05, 0.115), (0.1, 0.085), (0.135, 0.001)], hair, g, 40)
    limb("Bun", (0, 0.55, -0.1), (0, 0.55, -0.2), 0.055, 0.05, hair)
    for s in (-1, 1):
        limb(f"Eye{s}", (s * 0.038, 0.49, 0.095), (s * 0.038, 0.49, 0.118), 0.012, 0.012, hair)
        limb(f"Upper{s}", (s * 0.19, 0.2, 0), (s * 0.33, -0.06, 0.02), 0.068, 0.055, suit)
        limb(f"Fore{s}", (s * 0.32, -0.04, 0.02), (s * 0.3, -0.24, 0.16), 0.055, 0.04, suit)
        limb(f"Hand{s}", (s * 0.3, -0.235, 0.155), (s * 0.285, -0.29, 0.23), 0.035, 0.028, skin)
        limb(f"Thigh{s}", (s * 0.09, -0.3, 0), (s * 0.13, -0.68, 0.05), 0.09, 0.068, suit)
        limb(f"Shin{s}", (s * 0.13, -0.64, 0.05), (s * 0.12, -1.0, -0.04), 0.065, 0.048, suit)
        limb(f"Boot{s}", (s * 0.12, -0.98, -0.05), (s * 0.12, -1.05, 0.09), 0.056, 0.05, M["rubber"])
        torus(f"Cuff{s}", (s * 0.3, -0.225, 0.145), 0.043, 0.011, M["silver"], g, axis=(s * -0.1, -0.5, 0.7), seg=20)
    box("Patch", (-0.085, 0.1, 0.188), (0.07, 0.05, 0.008), M["orange"], g, 0.002)
    box("Badge", (0.09, 0.11, 0.186), (0.09, 0.022, 0.006), M["white"], g, 0)
    box("Zip", (0, 0.0, 0.178), (0.012, 0.4, 0.012), M["silver"], g, 0.003)
    box("Radio", (0.11, -0.2, 0.15), (0.06, 0.1, 0.035), M["black"], g, 0.008)
    export("Crew", unreal=False)


def eva_items():
    clear(); M = mats(); g = group("AntennaModule")
    box("Body", (0, 0, 0), (0.55, 0.35, 0.4), M["gold"], g, 0.04)
    for y in (-0.19, 0.19):
        box(f"Plate{y}", (0, y, 0), (0.6, 0.04, 0.45), M["silver"], g, 0.012)
    box("Band", (0, 0, 0.202), (0.5, 0.07, 0.01), M["orange"], g, 0.003)
    cyl("Stub", (0, 0.2, 0), (0, 0.55, 0), 0.025, M["silver"], g)
    dish("Cap", (0, 0.55, 0), (0, 1, 0), 0.18, 0.05, M["white"], M["silver"], g)
    box("Lamp", (-0.16, 0.08, 0.208), (0.07, 0.04, 0.012), M["green"], g, 0.003)
    torus("Handle", (0.31, 0, 0), 0.1, 0.018, M["orange"], g, axis=(0, 0, 1), seg=24)
    export("AntennaModule")


# ------------------------------------------------------------------ sky dome and Earth cap
def shell_grid(name, centre, radius, theta_max, cols, rows, inward, mat):
    """Row = polar angle from +Y, column = azimuth (0 = -Z). Must match make_textures.py."""
    verts, faces, uvs = [], [], []
    for i in range(rows + 1):
        t = theta_max * i / rows
        for j in range(cols + 1):
            a = 2 * math.pi * j / cols
            n = (math.sin(t) * math.sin(a), math.cos(t), -math.sin(t) * math.cos(a))
            verts.append(tuple(centre[k] + radius * n[k] for k in range(3)))
    for i in range(rows):
        for j in range(cols):
            q = i * (cols + 1) + j
            face = [q, q + cols + 1, q + cols + 2, q + 1]
            fuv = [(j / cols, 1 - i / rows), (j / cols, 1 - (i + 1) / rows), ((j + 1) / cols, 1 - (i + 1) / rows), ((j + 1) / cols, 1 - i / rows)]
            if not inward:
                face.reverse(); fuv.reverse()
            faces.append(face); uvs.append(fuv)
    TILE[mat.name] = 1.0
    return mesh_object(name, verts, faces, uvs, mat, None, smooth=True)


def environment_meshes():
    for name, args in (("SkyDome", ((0, 0, 0), 1700.0, math.pi, 128, 64, True)),
                       ("EarthCap", ((0, -780, 0), 735.0, math.radians(20.6), 256, 96, False))):
        clear()
        shell_grid(name, *args, bpy.data.materials.new(name.lower()))
        export(name, folder=ROOT / "SharedAssets" / "Planets")


USDZ.mkdir(parents=True, exist_ok=True)
GLB.mkdir(parents=True, exist_ok=True)
odyssey(); station(); interior(); cockpit(); crew(); eva_items(); environment_meshes()
