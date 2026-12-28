"""Fixed Genesis chest-to-surface study. Only isolated materialization copies."""

from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from .materialize import BODY, RIG

WORK = "Tanya_PhotoStudio_Nucleus_Working.blend"
FINAL = "Tanya_PhotoStudio_Nucleus.blend"
OLD = "Materialize • disable to restore"
CTRL = "01 • Materialize"
CORE = "Chest • origin"


def frame_range(subset):
    import os

    batch = int(os.environ.get("FORGE_NUCLEUS_BATCH", "0"))
    end = 121 if subset else 211
    if not 0 <= batch <= end // 45:
        raise ValueError("Invalid preview batch")
    return 1 + 45 * batch, min(end, 43 + 45 * batch)


def inspect(action):
    s = bpy.context.scene
    building = action == "nucleus_build"
    if not (
        bpy.app.background
        and Path(bpy.data.filepath).name == (WORK if building else FINAL)
        and s.camera.name == "Arrival • portrait"
        and s.objects[CORE].parent_bone == "chestUpper"
        and s.objects[CORE].parent == s.objects[RIG]
        and s.objects[CTRL]
    ):
        raise ValueError("Expected neutral materialization copy")
    body = s.objects[BODY]
    if building and body.modifiers[-1].name != OLD:
        raise ValueError("Expected the original arrival modifier")
    g = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    return dict(
        frame=s.frame_current,
        render_range=None if building else frame_range(action == "nucleus_subset"),
        pose=s.get("tanya_ik_reset_status"),
        points=len(g.pointcloud.points) if g.pointcloud else 0,
        chest=list(s.objects[CORE].matrix_world.translation),
        joints={
            b.name: list(b.head)
            for b in s.objects[RIG].pose.bones
            if b.name
            in ["lShldrBend", "lForearmBend", "lHand", "rHand", "rShldrBend", "rForearmBend"]
        },
        change="Replace test reveal and rays with curved whole-dot assembly, pulsed core and looping arm feed"
        if building
        else (
            "Close-up of stable point subset"
            if action == "nucleus_subset"
            else "Fixed portrait camera, full density"
        ),
    )


PROGRESS = "Assembly Progress"
BRIGHT = "Core Brightness"
FLOW = "Arm Flow"


def drive(owner, prop, ctrl, expression, index=-1):
    f = owner.driver_add(prop, index)
    for short, long in [("p", PROGRESS), ("b", BRIGHT), ("f", FLOW)]:
        var = f.driver.variables.new()
        var.type = "SINGLE_PROP"
        var.name = short
        var.targets[0].id = ctrl
        var.targets[0].data_path = '["' + long + '"]'
    f.driver.expression = expression


def assembly(body, ctrl, core, base):
    tree = bpy.data.node_groups.new("Genesis • ballistic assembly", "GeometryNodeTree")
    for direction in ("INPUT", "OUTPUT"):
        tree.interface.new_socket(
            name="Geometry", in_out=direction, socket_type="NodeSocketGeometry"
        )
    link = tree.links.new
    rows = {}

    def node(kind, col, label="", **props):
        n = tree.nodes.new(kind)
        n.location = (col * 235, -rows.get(col, 0) * 355)
        rows[col] = rows.get(col, 0) + 1
        n.label = label
        for key, value in props.items():
            setattr(n, key, value)
        return n

    def put(pin, value):
        if isinstance(value, bpy.types.NodeSocket):
            link(value, pin)
        else:
            pin.default_value = value

    def math(op, a, b, col, label=""):
        n = node("ShaderNodeMath", col, label, operation=op)
        put(n.inputs[0], a)
        if b is not None:
            put(n.inputs[1], b)
        return n.outputs[0]

    def vec(op, a, b, col):
        n = node("ShaderNodeVectorMath", col, operation=op)
        put(n.inputs[0], a)
        put(n.inputs["Scale"] if op == "SCALE" else n.inputs[1], b)
        return n.outputs["Value" if op == "DISTANCE" else "Vector"]

    def named(name, kind, col):
        n = node("GeometryNodeInputNamedAttribute", col, name, data_type=kind)
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    def store(geo, name, field, col):
        n = node("GeometryNodeStoreNamedAttribute", col, name, data_type="FLOAT", domain="POINT")
        n.inputs["Name"].default_value = name
        link(field, n.inputs["Value"])
        link(geo, n.inputs["Geometry"])
        return n.outputs[0]

    src = node("NodeGroupInput", 0).outputs[0]
    sep = node("GeometryNodeSeparateComponents", 1)
    link(src, sep.inputs[0])
    points = next(x for x in sep.outputs if "Point" in x.name)
    pos = node("GeometryNodeInputPosition", 0).outputs[0]
    origin = node("GeometryNodeObjectInfo", 0, transform_space="RELATIVE")
    origin.inputs["Object"].default_value = core
    center = origin.outputs["Location"]
    progress = node("ShaderNodeValue", 0, "Assembly %").outputs[0]
    drive(progress, "default_value", ctrl, "p")
    dist = vec("DISTANCE", pos, center, 1)
    idx = node("GeometryNodeInputIndex", 0).outputs[0]

    def rand(seed):
        r = node("FunctionNodeRandomValue", 1, "Stable dot seed", data_type="FLOAT")
        r.inputs["Seed"].default_value = seed
        link(idx, r.inputs["ID"])
        next(x for x in r.inputs if x.name == "Max" and x.enabled).default_value = 1.0
        return next(x for x in r.outputs if x.enabled)

    # Independent launch and transit times. Broad overlap even for distant targets.
    bias = math("MINIMUM", math("MULTIPLY", dist, 9, 2), 10, 3)
    departure = math("ADD", bias, math("MULTIPLY", rand(913), 55, 3), 4)
    duration = math("ADD", 16, math("MULTIPLY", rand(219), 18, 3), 4)
    t = math("DIVIDE", math("SUBTRACT", progress, departure, 14), duration, 15, "Local time")
    # Save before filtering so surviving IDs never get rerolled.
    geo = store(points, "flight_time", t, 16)
    geo = store(geo, "orbit_lane", rand(31), 17)
    geo = store(geo, "study_id", idx, 17)
    phase = named("flight_time", "FLOAT", 17)
    delete = node("GeometryNodeDeleteGeometry", 19, "Only unborn dots", domain="POINT")
    link(geo, delete.inputs[0])
    link(math("LESS_THAN", phase, 0, 18), delete.inputs["Selection"])
    u = math("MINIMUM", phase, 1, 19)
    ease = math(
        "MULTIPLY",
        math("MULTIPLY", u, u, 20),
        math("SUBTRACT", 3, math("MULTIPLY", u, 2, 20), 21),
        22,
    )
    arc = math("MULTIPLY", math("MULTIPLY", u, math("SUBTRACT", 1, u, 20), 21), 4, 22)
    lane = named("orbit_lane", "FLOAT", 18)
    lane_angle = math("MULTIPLY", lane, 6.283185, 21)
    angle = math("ADD", lane_angle, math("MULTIPLY", u, 2.35, 21), 22)
    bend = node("ShaderNodeCombineXYZ", 24, "Independent launch vectors")
    for axis, op in [(0, "COSINE"), (1, "SINE")]:
        link(math(op, angle, None, 23), bend.inputs[axis])
    link(
        math("MULTIPLY", math("SINE", math("MULTIPLY", angle, 2, 22), None, 23), 0.55, 23),
        bend.inputs[2],
    )
    height = math("MINIMUM", math("ADD", 0.065, math("MULTIPLY", dist, 0.32, 22), 23), 0.36, 24)
    radius = math("MULTIPLY", arc, height, 25)
    delta = vec("SUBTRACT", pos, center, 21)
    lateral = vec("MULTIPLY", delta, (0.12, 0.22, 0), 22)
    bundled = vec("SUBTRACT", delta, vec("SCALE", lateral, arc, 23), 24)
    linear = vec("ADD", center, vec("SCALE", bundled, ease, 25), 26)
    travel = vec("ADD", linear, vec("SCALE", bend.outputs[0], radius, 26), 27)
    move = node("GeometryNodeSetPosition", 28, "Whole-dot flight; settled points bypass motion")
    link(delete.outputs[0], move.inputs[0])
    link(math("LESS_THAN", phase, 1.0, 27), move.inputs["Selection"])
    link(travel, move.inputs["Position"])
    gain = math(
        "MULTIPLY",
        arc,
        math("ADD", 0.04, math("MULTIPLY", math("GREATER_THAN", lane, 0.9995, 24), 48.0, 25), 26),
        27,
    )
    moved = store(move.outputs[0], "stream_light", gain, 29)
    mat = base.copy()
    mat.name = "Flight • original blue with moving highlights"
    sh = mat.node_tree
    e = sh.nodes["Baked Color"]
    attr = sh.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "stream_light"
    attr.location = (-700, -840)
    add = sh.nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    add.location = (-380, -840)
    add.inputs[1].default_value = e.inputs["Strength"].default_value
    sh.links.new(attr.outputs["Fac"], add.inputs[0])
    sh.links.new(add.outputs[0], e.inputs["Strength"])
    assign = node("GeometryNodeSetMaterial", 30)
    assign.inputs["Material"].default_value = mat
    link(moved, assign.inputs[0])
    # Keep the already existing dark solid behind the travelling points.
    mesh = node("GeometryNodeDeleteGeometry", 29, "Interior", domain="POINT")
    link(sep.outputs["Mesh"], mesh.inputs[0])
    link(math("LESS_THAN", progress, 99.999, 28), mesh.inputs["Selection"])
    join = node("GeometryNodeJoinGeometry", 31)
    link(assign.outputs[0], join.inputs[0])
    link(mesh.outputs[0], join.inputs[0])
    switch = node("GeometryNodeSwitch", 32, "Identical source at completion", input_type="GEOMETRY")
    link(math("GREATER_THAN", progress, 99.999, 31), switch.inputs["Switch"])
    link(join.outputs[0], switch.inputs["False"])
    link(src, switch.inputs["True"])
    link(switch.outputs[0], node("NodeGroupOutput", 33).inputs[0])
    mod = body.modifiers[OLD]
    mod.node_group = tree
    mod.name = "Inside Out • dot transport"


def lights(s, ctrl, core):
    from mathutils import Matrix

    coll = bpy.data.collections.new("Circulation • idle")
    s.collection.children.link(coll)
    # The physical source is bone-parented. A low-energy optical glint on its
    # camera ray keeps it visible through the opaque chest in this portrait.
    seed = s.objects["Heartlight"]
    aura = s.objects["Core • soft corona"]
    halo = s.objects["Blue inner light"]
    for obj in (seed, aura):
        obj.animation_data_clear()
    halo.data.animation_data_clear()
    for o in list(s.objects):
        if o.name.startswith(("Ray ", "Spark ")) and o.parent == core:
            o.hide_render = True
            o.hide_viewport = True
    for ob in (seed, aura, halo):
        ob.hide_render = ob.hide_viewport = True
    # Exact Three.js nucleus pass. The packed sheet runs at the scene frame rate.
    import hashlib

    path = Path("G:/pip-tmp/NucleusAtlas0.png")
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "f07363af524acdaf8466920319f1f34f97f92f50aed7c11d0ec66fceb5ed7f39"
    ):
        raise ValueError("Unverified nucleus atlas")
    image = bpy.data.images.load(str(path))
    image.pack()
    mat = bpy.data.materials.new("TanyaOS • nucleus only")
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    new = tree.nodes.new
    link = tree.links.new
    tex = new("ShaderNodeTexImage")
    tex.image = image
    uv = new("ShaderNodeTexCoord")
    mapping = new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1 / 15, 1 / 15, 1)
    drive(mapping.inputs["Location"], "default_value", ctrl, "((frame-1)%15)/15", 0)
    drive(mapping.inputs["Location"], "default_value", ctrl, "(14-floor((frame-1)/15))/15", 1)
    link(uv.outputs["UV"], mapping.inputs[0])
    link(mapping.outputs[0], tex.inputs[0])
    glow = new("ShaderNodeEmission")
    link(tex.outputs[0], glow.inputs[0])
    drive(glow.inputs[1], "default_value", ctrl, "b*(4.2-3.53*min(1,p/94))")
    add = new("ShaderNodeAddShader")
    link(glow.outputs[0], add.inputs[0])
    link(new("ShaderNodeBsdfTransparent").outputs[0], add.inputs[1])
    link(add.outputs[0], new("ShaderNodeOutputMaterial").inputs[0])
    for j, n in enumerate(tree.nodes):
        n.location = ((j - 3) * 300, 0)
    plane = bpy.data.meshes.new("Nucleus projection")
    plane.from_pydata(
        [(-0.11, -0.11, 0), (0.11, -0.11, 0), (0.11, 0.11, 0), (-0.11, 0.11, 0)], [], [(0, 1, 2, 3)]
    )
    layer = plane.uv_layers.new()
    for i, v in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        layer.data[i].uv = v
    plane.materials.append(mat)
    pin = bpy.data.objects.new("Nucleus • chest transmission", plane)
    coll.objects.link(pin)
    pin.parent = core
    pin.matrix_parent_inverse = core.matrix_world.inverted() @ Matrix.Translation(
        core.matrix_world.translation
    )
    pin.rotation_euler = s.camera.matrix_world.to_euler()
    view = s.camera.matrix_world.to_quaternion() @ Vector((0, 0, 1))
    for k in range(3):
        drive(pin, "location", ctrl, f"{view[k] * 0.23}*min(1,p/12)", k)
    pin.visible_shadow = False
    tracer = seed.active_material.copy()
    tracer.name = "Circulation • cold sparks"
    em = next(n for n in tracer.node_tree.nodes if n.type == "EMISSION")
    em.inputs[1].driver_remove("default_value")
    em.inputs[1].default_value = 5.5
    em.inputs[0].default_value = (0.21, 0.74, 1.0, 1.0)
    dot = seed.data.copy()
    dot.materials[0] = tracer
    for side in (-1, 1):
        for i, phase in enumerate((0.0, 0.112, 0.215, 0.366, 0.48, 0.616, 0.728, 0.861)):
            o = bpy.data.objects.new(("L" if side > 0 else "R") + f" • pulse {i + 1:02d}", dot)
            coll.objects.link(o)
            o.parent = core
            o.matrix_parent_inverse = pin.matrix_parent_inverse.copy()
            # A curved shoulder arc, then a surface-skimming line to the wrist.
            t = f"((frame/67+{(phase + 0.031 * side) % 1:.6f})%1)"
            x = f"({side}*(.264*(1-(1-{t})**1.53))+.022*(1-{t})+.003*sin(12*{t}))"
            y = f"(-.217+.13*(1-(1-{t})**3)+.098*{t}**10)"
            z = f"(.092*sin(4.4*{t})-.39*{t}**1.75)"
            for k, v in enumerate((x, y, z)):
                drive(o, "location", ctrl, v, k)
                drive(
                    o,
                    "scale",
                    ctrl,
                    f"{0.0022 if i % 4 else 0.0033}*f*min(1,max(0,(p-92)/8))*min(1,12*{t},5*(1-{t}))",
                    k,
                )


def sample(body):
    import hashlib

    geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    cloud = geo.pointcloud
    if not cloud or not len(cloud.points):
        return (0, 0, 0, "empty")
    n = len(cloud.points)
    xyz = np.empty(n * 3, dtype="f")
    cloud.points.foreach_get("co", xyz)
    radii = np.empty(n, dtype="f")
    cloud.points.foreach_get("radius", radii)
    if not np.isfinite(xyz).all():
        raise ValueError("Non-finite position")
    digest = hashlib.sha256(xyz.tobytes() + radii.tobytes()).hexdigest()
    flight = cloud.attributes.get("flight_time")
    moving = 0
    if flight:
        values = np.empty(n, dtype="f")
        flight.data.foreach_get("value", values)
        moving = int(np.count_nonzero((values >= 0) & (values < 1)))
    return (n, moving, float(radii.max()), digest)


def build():
    s = bpy.context.scene
    body = s.objects[BODY]
    ctrl = s.objects[CTRL]
    core = s.objects[CORE]
    if (
        s.frame_current != 91
        or ctrl["Materialize"] != 100
        or "Neutral" not in s.get("tanya_ik_reset_status", "")
    ):
        raise ValueError("Expected saved neutral frame")
    original = sample(body)
    geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    base = bpy.data.materials[geo.pointcloud.materials[0].name]
    del geo
    ctrl.animation_data_clear()
    for key, initial, maximum, helptext in [
        (PROGRESS, 0.0, 100.0, "Whole-dot travel from chest to original anchors"),
        (BRIGHT, 1.0, 4.0, "Energy of the chest star, halo and transmitted glint"),
        (FLOW, 1.0, 2.0, "Strength of the ongoing shoulder and arm flow; zero stops it"),
    ]:
        ctrl[key] = initial
        ctrl.id_properties_ui(key).update(min=0.0, max=maximum, description=helptext)
    s.frame_start = 1
    s.frame_end = 211
    s.render.fps = 30
    for frame, v in [
        (1, 0.0),
        (8, 0.0),
        (35, 24.0),
        (66, 53.0),
        (97, 82.0),
        (119, 100.0),
        (211, 100.0),
    ]:
        ctrl[PROGRESS] = v
        ctrl.keyframe_insert(data_path='["Assembly Progress"]', frame=frame)
    lights(s, ctrl, core)
    assembly(body, ctrl, core, base)
    del ctrl["Materialize"]
    for ob in list(s.objects):
        if ob.parent == core and ob.name.startswith(("Spark ", "Ray ")):
            ob.animation_data_clear()
    s.cycles.seed = 117
    s.cycles.use_animated_seed = False
    s.render.resolution_x = 640
    s.render.resolution_y = 960
    s.render.fps_base = 1
    stats = {}
    for frame in (1, 42, 78, 119, 166, 211):
        s.frame_set(frame)
        result = sample(body)
        stats[str(frame)] = [round(ctrl[PROGRESS], 3), *result[:3], result[-1] == original[-1]]
        if frame >= 119 and result != original:
            raise ValueError("Settled mismatch " + str(stats[str(frame)]))
    if stats["1"][1] or not stats["42"][2] or not stats["78"][2]:
        raise ValueError(str(stats)[:175])
    for o in (s.objects["Nucleus • chest transmission"], s.objects["L • pulse 01"]):
        if any(not f.driver.is_valid for f in o.animation_data.drivers):
            raise ValueError("Invalid driver " + o.name)
    return dict(state="built", samples=stats)


def render(subset):
    import tempfile

    s = bpy.context.scene
    root = Path(tempfile.mkdtemp(prefix="Nucleus-", dir=Path(bpy.data.filepath).parent))
    pref = bpy.context.preferences.addons["cycles"].preferences
    pref.compute_device_type = "OPTIX"
    pref.refresh_devices()
    for dev in pref.devices:
        dev.use = dev.type == "OPTIX"
    s.cycles.device = "GPU" if any(d.use for d in pref.devices) else "CPU"
    s.cycles.samples = 8
    s.render.use_persistent_data = True
    s.render.filepath = str(root / "###.png")
    s.frame_step = 3
    s.frame_start = 1

    if subset:
        s.camera.location.z += 0.546
        s.camera.data.ortho_scale = 0.64
        s.render.resolution_x = 880
        s.render.resolution_y = 720
        s.frame_end = 121
        tree = s.objects[BODY].modifiers[-1].node_group
        out = next(n for n in tree.nodes if n.type == "GROUP_OUTPUT")
        src = next(n for n in tree.nodes if n.bl_idname == "GeometryNodeSetMaterial")
        attr = tree.nodes.new("GeometryNodeInputNamedAttribute")
        attr.data_type = "FLOAT"
        attr.inputs["Name"].default_value = "study_id"
        mod = tree.nodes.new("ShaderNodeMath")
        mod.operation = "MODULO"
        mod.inputs[1].default_value = 3671
        delete = tree.nodes.new("GeometryNodeDeleteGeometry")
        delete.domain = "POINT"
        link = tree.links.new
        link(attr.outputs["Attribute"], mod.inputs[0])
        link(mod.outputs[0], delete.inputs["Selection"])
        link(src.outputs[0], delete.inputs[0])
        link(delete.outputs[0], out.inputs[0])
        s.cycles.samples = 12
    else:
        s.render.resolution_percentage = 75

    s.frame_start, s.frame_end = frame_range(subset)
    if bpy.ops.render.render(animation=True) != {"FINISHED"}:
        raise RuntimeError("Render failed")
    return dict(path=str(root), count=len(list(root.glob("*.png"))))


def apply(action):
    inspect(action)
    return build() if action == "nucleus_build" else render(action == "nucleus_subset")
