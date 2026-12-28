from pathlib import Path
import bpy
from mathutils import Vector

BODY = "Genesis 8.1 Female Mesh"
RIG = "Genesis 8.1 Female"
WORK = "Tanya_PhotoStudio_Materialize_Working.blend"
FINAL = "Tanya_PhotoStudio_Materialization_Test.blend"

def inspect(action):
    scene = bpy.context.scene
    assert bpy.app.background and scene.name == "Tanya Editing"
    assert Path(bpy.data.filepath).name == (WORK if action=="materialize" else FINAL)
    rig = scene.objects[RIG]
    body = scene.objects[BODY]
    geo = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    return dict(action=action, mode=bpy.context.mode, reset=bpy.ops.tanya_ik.reset_pose.poll(),
                chest=[b.name for b in rig.pose.bones if 'chest' in b.name.lower()][:12],
                points=len(geo.pointcloud.points) if geo.pointcloud else 0,
                mesh=len(geo.mesh.vertices) if geo.mesh else 0,
                materials=[m.name for m in geo.pointcloud.materials] if geo.pointcloud else [],
                visible=[o.name for o in scene.objects if o.type=='MESH' and not o.hide_render],
                plan="Neutral IK reset, removable reveal modifier, core, sparks, camera and keyframes" if action=="materialize" else "Render fixed preview camera to new PNG sequence")

def drive(socket,ctrl,expr="p",path="default_value",index=-1):
    f=socket.driver_add(path,index)
    var=f.driver.variables.new()
    var.name="p"
    var.type='SINGLE_PROP'
    var.targets[0].id=ctrl
    var.targets[0].data_path='["Materialize"]'
    f.driver.expression=expr

def reveal(body,ctrl,core,base):
    tree=bpy.data.node_groups.new("Tanya • Radial Arrival","GeometryNodeTree")
    for direction in ("INPUT","OUTPUT"):
        tree.interface.new_socket(name="Geometry",in_out=direction,socket_type="NodeSocketGeometry")
    link=tree.links.new
    def node(kind,x,y,**props):
        n=tree.nodes.new(kind)
        n.location=(x,y)
        for k,v in props.items(): setattr(n,k,v)
        return n
    def put(pin,val):
        if isinstance(val,bpy.types.NodeSocket): link(val,pin)
        else: pin.default_value=val
    def math(op,a,b,x,y):
        n=node("ShaderNodeMath",x,y,operation=op)
        put(n.inputs[0],a)
        put(n.inputs[1],b)
        return n.outputs[0]
    inp=node("NodeGroupInput",-1500,600)
    out=node("NodeGroupOutput",2100,600)
    p=node("ShaderNodeValue",-1500,0)
    p.label="Materialize %"
    drive(p.outputs[0],ctrl)
    center=node("GeometryNodeObjectInfo",-1500,-300,transform_space="RELATIVE")
    center.inputs["Object"].default_value=core
    pos=node("GeometryNodeInputPosition",-1500,-700)
    dist=node("ShaderNodeVectorMath",-1230,-300,operation="DISTANCE")
    link(pos.outputs[0],dist.inputs[0])
    link(center.outputs["Location"],dist.inputs[1])
    d=dist.outputs["Value"]
    reg=node("GeometryNodeInputNamedAttribute",-1480,-960,data_type="INT")
    reg.inputs["Name"].default_value="tpc_body_region"
    # Each anatomical region advances radially from the chest.
    t=math("MULTIPLY",d,52,-960,-250)
    for i,(region,speed,delay) in enumerate(((-1,69,20),(0,69,20),(2,60,14),(3,66,19),(4,65,39),(5,53,14),(6,50,22))):
        x=-1100+205*i
        test=node("FunctionNodeCompare",x,-1100,data_type="INT",operation="EQUAL")
        link(reg.outputs["Attribute"],test.inputs["A"])
        test.inputs["B"].default_value=region
        a=math("MULTIPLY",d,speed-52,x,-880)
        b=math("ADD",a,delay,x,-680)
        v=math("MULTIPLY",b,test.outputs[0],x,-490)
        t=math("ADD",t,v,x,-80)
    t=math("MINIMUM",math("ADD",t,6,410,-100),95,610,-100)
    age=math("SUBTRACT",p.outputs[0],t,820,-100)
    keep=math("LESS_THAN",age,0,1010,-140)
    sep=node("GeometryNodeSeparateComponents",-900,600)
    link(inp.outputs[0],sep.inputs[0])
    delete=node("GeometryNodeDeleteGeometry",1020,400,domain="POINT")
    link(next(s for s in sep.outputs if "Point" in s.name),delete.inputs["Geometry"])
    link(keep,delete.inputs["Selection"])
    glow=math("MAXIMUM",math("SUBTRACT",1,math("MULTIPLY",age,.2,1050,-450),1250,-450),0,1450,-450)
    store=node("GeometryNodeStoreNamedAttribute",1240,400,data_type="FLOAT",domain="POINT")
    store.inputs["Name"].default_value="arrival_glow"
    link(delete.outputs[0],store.inputs["Geometry"])
    link(glow,store.inputs["Value"])
    mat=base.copy()
    mat.name="Arrival • blue crest"
    sh=mat.node_tree
    e=sh.nodes["Baked Color"]
    attr=sh.nodes.new("ShaderNodeAttribute")
    attr.attribute_name="arrival_glow"
    attr.location=(-700,-800)
    energy=sh.nodes.new("ShaderNodeMath")
    energy.operation="MULTIPLY_ADD"
    energy.location=(-420,-800)
    energy.inputs[1].default_value=8
    energy.inputs[2].default_value=e.inputs["Strength"].default_value
    sh.links.new(attr.outputs["Fac"],energy.inputs[0])
    sh.links.new(energy.outputs[0],e.inputs["Strength"])
    assign=node("GeometryNodeSetMaterial",1470,400)
    assign.inputs["Material"].default_value=mat
    link(store.outputs[0],assign.inputs[0])
    # The backing follows behind the point front, never obscuring a forming extremity.
    solid=node("GeometryNodeDeleteGeometry",1210,820,domain="POINT")
    link(sep.outputs["Mesh"],solid.inputs[0])
    xyz=node("ShaderNodeSeparateXYZ",-790,1210)
    link(pos.outputs[0],xyz.inputs[0])
    lateral=node("ShaderNodeMath",-590,1290,operation="ABSOLUTE")
    link(xyz.outputs["X"],lateral.inputs[0])
    outer=math("GREATER_THAN",lateral.outputs[0],.205,-390,1290)
    low=math("LESS_THAN",xyz.outputs["Z"],1.03,-390,1090)
    hands=math("MULTIPLY",outer,low,-180,1200)
    delay=math("ADD",38,math("MULTIPLY",hands,17,30,1180),240,1160)
    threshold=math("MINIMUM",math("ADD",math("MULTIPLY",d,58,380,930),delay,600,930),96,800,930)
    link(math("GREATER_THAN",threshold,p.outputs[0],1000,930),solid.inputs["Selection"])
    join=node("GeometryNodeJoinGeometry",1690,630)
    link(solid.outputs[0],join.inputs[0])
    link(assign.outputs[0],join.inputs[0])
    switch=node("GeometryNodeSwitch",1880,630,input_type="GEOMETRY")
    link(math("GREATER_THAN",p.outputs[0],99.99,1640,1000),switch.inputs["Switch"])
    link(join.outputs[0],switch.inputs["False"])
    link(inp.outputs[0],switch.inputs["True"])
    link(switch.outputs[0],out.inputs[0])
    body.modifiers.new("Materialize • disable to restore","NODES").node_group=tree

def build():
    import bmesh, math, random
    scene=bpy.context.scene
    rig=scene.objects[RIG]
    body=scene.objects[BODY]
    for ob in (rig,scene.objects["Genesis 8.1 Female - IK Controls"]):
        if ob.animation_data and ob.animation_data.action:
            ob.animation_data.action.use_fake_user=True
    if bpy.ops.tanya_ik.reset_pose()!={'FINISHED'}: raise RuntimeError("Neutral reset failed")
    if bpy.context.mode!='OBJECT': bpy.ops.object.mode_set(mode='OBJECT')
    scene.frame_start=1
    scene.frame_end=91
    scene.render.fps=30
    scene.frame_set(1)
    geo=body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    total=len(geo.pointcloud.points)
    base=bpy.data.materials[geo.pointcloud.materials[0].name]
    coll=bpy.data.collections.new("Tanya • Materialization FX")
    scene.collection.children.link(coll)
    def obj(name,data=None):
        o=bpy.data.objects.new(name,data)
        coll.objects.link(o)
        return o
    ctrl=obj("01 • Materialize")
    ctrl.empty_display_size=.05
    ctrl.location=(.63,0,1.45)
    ctrl["Materialize"]=0.
    ctrl.id_properties_ui("Materialize").update(min=0.,max=100.,soft_min=0.,soft_max=100.,subtype="PERCENTAGE",description="Chest to fingertips and toes")
    for frame,level in ((1,0.),(6,2.),(46,50.),(84,100.),(91,100.)):
        ctrl["Materialize"]=level
        ctrl.keyframe_insert(data_path='["Materialize"]',frame=frame)
    bone=rig.pose.bones["chestUpper"]
    center=rig.matrix_world@((bone.head+bone.tail)*.5)
    core=obj("Chest • origin")
    core.empty_display_size=.01
    core.parent=rig
    core.parent_type="BONE"
    core.parent_bone=bone.name
    bpy.context.view_layer.update()
    core.matrix_world.translation=center
    bpy.context.view_layer.update()
    reveal(body,ctrl,core,base)
    def lightmat(name,color,strength):
        m=bpy.data.materials.new(name)
        m.use_nodes=True
        m.diffuse_color=(*color,1.)
        sh=m.node_tree
        em=sh.nodes.new("ShaderNodeEmission")
        em.inputs[0].default_value=(*color,1.)
        em.inputs[1].default_value=strength
        sh.links.new(em.outputs[0],sh.nodes["Material Output"].inputs["Surface"])
        return m
    def orb(name,m):
        mesh=bpy.data.meshes.new(name)
        bm=bmesh.new()
        bmesh.ops.create_icosphere(bm,subdivisions=2,radius=1.)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(m)
        o=obj(name,mesh)
        o.parent=core
        return o
    seed=orb("Heartlight",lightmat("Ice • heart",(.18,.62,1.),24))
    for k in range(3): drive(seed,ctrl,"0.006+0.008*max(0,1-p/85)",'scale',k)
    aura_mat=lightmat("Chest • aura",(.012,.25,1.),3.)
    sh=aura_mat.node_tree
    facing=sh.nodes.new("ShaderNodeLayerWeight")
    power=sh.nodes.new("ShaderNodeMath")
    power.operation="POWER"
    power.inputs[1].default_value=14.
    inward=sh.nodes.new("ShaderNodeMath")
    inward.operation="SUBTRACT"
    inward.inputs[0].default_value=1.
    sh.links.new(facing.outputs["Facing"],inward.inputs[1])
    sh.links.new(inward.outputs[0],power.inputs[0])
    trans=sh.nodes.new("ShaderNodeBsdfTransparent")
    add=sh.nodes.new("ShaderNodeAddShader")
    emit=next(n for n in sh.nodes if n.type=='EMISSION')
    sh.links.new(power.outputs[0],emit.inputs[1])
    sh.links.new(trans.outputs[0],add.inputs[0])
    sh.links.new(emit.outputs[0],add.inputs[1])
    sh.links.new(add.outputs[0],sh.nodes["Material Output"].inputs[0])
    aura=orb("Core • soft corona",aura_mat)
    for poly in aura.data.polygons: poly.use_smooth=True
    for k in range(3): drive(aura,ctrl,"0.07+0.082*max(0,1-p/75)",'scale',k)
    halo=obj("Blue inner light",bpy.data.lights.new("Inner glow","POINT"))
    halo.parent=core
    halo.location=(0,-.15,0)
    halo.data.color=(.08,.52,1)
    halo.data.shadow_soft_size=.045
    drive(halo.data,ctrl,"0.65+3*max(0,1-p/90)",'energy')
    rng=random.Random(119)
    m=lightmat("Ice • trails",(.09,.56,1.),10)
    for i in range(14):
        a=math.tau*i/14+rng.uniform(-.15,.15)
        direction=Vector((math.cos(a),rng.uniform(-.95,-.35),math.sin(a))).normalized()
        radius=rng.uniform(.31,.64)
        start=rng.uniform(0,19)
        u=f"max(0,min(1,(p-{start:.3f})/{100-start:.3f}))"
        for j in range(2):
            o=orb(("Ray " if j else "Spark ")+str(i+1),m)
            o.rotation_euler=direction.to_track_quat('Z','Y').to_euler()
            for k in range(3):
                drive(o,ctrl,f"{direction[k]*radius:.6f}*{u}**0.68"+(f"-({direction[k]*.048:.5f})*sin(3.141593*{u})" if j else ""),"location",k)
                size=(.048 if k==2 else .0012) if j else .004
                drive(o,ctrl,f"{size}*max(0,sin(3.141593*{u}))*min(1,max(0,(100-p)/5))","scale",k)
    cam=obj("Arrival • portrait",bpy.data.cameras.new("Arrival portrait"))
    cam.data.type='ORTHO'
    cam.data.ortho_scale=2.04
    cam.location=(.55,-5,.875)
    cam.rotation_euler=(Vector((0,0,.875))-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.camera=cam
    key=obj("Arrival • softbox",bpy.data.lights.new("Cool key","AREA"))
    key.location=(-1.1,-1.5,2.4)
    key.rotation_euler=(Vector((0,0,1.4))-key.location).to_track_quat('-Z','Y').to_euler()
    key.data.energy=65
    key.data.size=1.35
    key.data.color=(.44,.69,1.)
    for o in scene.objects:
        if o!=body and o.type=='MESH' and coll not in o.users_collection:
            o.hide_render=True
    scene.world=bpy.data.worlds.new("Arrival • midnight")
    scene.world.color=(.001,.003,.009)
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value=(.001,.003,.009,1.)
    scene.render.engine="CYCLES"
    scene.cycles.samples=16
    scene.cycles.use_denoising=False
    scene.cycles.max_bounces=1
    scene.render.resolution_x=640
    scene.render.resolution_y=960
    scene.render.resolution_percentage=100
    scene.render.film_transparent=False
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode="RGB"
    scene.render.use_border=False
    scene.render.use_sequencer=False
    scene.render.use_compositing=True
    if hasattr(scene,"compositing_node_group"):
        tree=bpy.data.node_groups.new("Arrival • bloom","CompositorNodeTree")
        scene.compositing_node_group=tree
        tree.interface.new_socket(name="Image",in_out="OUTPUT",socket_type="NodeSocketColor")
        source=tree.nodes.new("CompositorNodeRLayers")
        glow=tree.nodes.new("CompositorNodeGlare")
        for socket in glow.inputs:
            if socket.type == 'MENU':
                try:
                    socket.default_value="Fog Glow"
                except TypeError:
                    pass
        output=tree.nodes.new("NodeGroupOutput")
        source.location.x=-300
        output.location.x=300
        tree.links.new(source.outputs["Image"],glow.inputs["Image"])
        tree.links.new(glow.outputs["Image"],output.inputs[0])
    bpy.ops.object.select_all(action="DESELECT")
    ctrl.select_set(True)
    bpy.context.view_layer.objects.active=ctrl
    stats=[]
    for frame in (1,46,91):
        scene.frame_set(frame)
        geo=body.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
        stats.append([frame,ctrl["Materialize"],len(geo.pointcloud.points) if geo.pointcloud else 0,
                      len(geo.mesh.vertices) if geo.mesh else 0,list(core.matrix_world.translation)])
    if stats[0][2] or stats[0][3] or not 0<stats[1][2]<total or stats[2][2]!=total:
        raise RuntimeError(str(stats))
    return dict(state="built",stats=stats,pose=scene.get('tanya_ik_reset_status'))

def apply(action):
    inspect(action)
    if action=="materialize":
        return build()
    return render_preview()

def render_preview():
    import tempfile
    scene=bpy.context.scene
    if scene.camera.name!="Arrival • portrait" or "01 • Materialize" not in scene.objects:
        raise ValueError("Expected preview scene")
    folder=Path(tempfile.mkdtemp(prefix="Arrival-",dir=Path(bpy.data.filepath).parent))
    prefs=bpy.context.preferences.addons["cycles"].preferences
    try:
        prefs.compute_device_type="OPTIX"
        prefs.refresh_devices()
        for device in prefs.devices:
            device.use=device.type=="OPTIX"
        if any(d.use for d in prefs.devices):
            scene.cycles.device="GPU"
    except Exception:
        scene.cycles.device="CPU"
    scene.cycles.samples=8
    scene.render.use_persistent_data=True
    scene.frame_start=1
    scene.frame_end=91
    scene.frame_step=3
    scene.render.filepath=str(folder/"###.png")
    if bpy.ops.render.render(animation=True)!={"FINISHED"}:
        raise RuntimeError("Preview did not finish")
    if len(list(folder.glob("*.png")))!=31:
        raise RuntimeError("Unexpected frame count")
    return dict(folder=str(folder),device=scene.cycles.device)
