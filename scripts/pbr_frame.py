"""Camera-only inspection for custom or library shaders. No changes to any data-block.
A union BVH of the nominated faces gives the visible footprint without foreground objects.
Scene rays measure the front surface. Transparent geometry counts as intervening.
"""
from collections import Counter
import math, statistics, time
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
if __package__:
    from . import pbr_reflection as trace
else:
    import pbr_reflection as trace


def _targets(objects,material,scene,graph,cap,slot=None):
    if isinstance(objects,bpy.types.Object):objects=[objects]
    objects=list(objects)
    if not objects or any(not isinstance(o,bpy.types.Object) or o.type!='MESH' or scene.objects.get(o.name)!=o for o in objects):
        raise ValueError('Provide mesh objects in this scene')
    if len({o.name for o in objects})!=len(objects):raise ValueError('Do not repeat target objects')
    if slot is not None:
        if material is not None or len(objects)!=1 or type(slot)!=int or slot<0:
            raise ValueError('Choose a single slot on one mesh, or filter by material')
        if slot>=max(1,len(objects[0].material_slots)):
            raise ValueError('Unknown target slot')
    if isinstance(material,str):material=bpy.data.materials[material]
    if material is not None and not isinstance(material,bpy.types.Material):raise ValueError('Choose a material or its name')
    verts=[];polys=[];skipped=[];names=set()
    for ob in objects:
        if ob.hide_render or not ob.visible_camera or ob.name not in bpy.context.view_layer.objects:
            skipped.append(ob.name);continue
        ev=ob.evaluated_get(graph)
        mesh=ev.data
        slots={i for i,s in enumerate(ev.material_slots) if s.material and s.material.original==material} if material else None
        if slot is not None:slots={slot}
        if slots is not None and not slots:continue
        if ev.original!=ob or len(mesh.vertices)+len(verts)>cap:
            raise ValueError('Inspect a smaller selection or explicitly increase vertex_limit')
        k=len(verts);m=ev.matrix_world
        verts.extend(m @ v.co for v in mesh.vertices)
        # Match Blender's own tessellation on warped quads instead of choosing a second diagonal.
        mesh.calc_loop_triangles()
        polys.extend(tuple(k+i for i in f.vertices) for f in mesh.loop_triangles if slots is None or f.material_index in slots)
        names.add(ob.name)
    if not polys:raise ValueError('No target faces in the active view layer. Check visibility, slots and objects')
    return BVHTree.FromPolygons(verts,polys,all_triangles=True),names,skipped


def inspect(objects,*,material=None,slot=None,feature_mm=None,grid=64,budget=10.,vertex_limit=750000):
    """Use actual output pixels. One group or one named surface at a time. No render.
    Equivalent mm/px is the geometric mean of the two projected spacings of a planar sample.
    Use directional range instead for a line pattern. This is a camera guide, not a UV or image test.
    """
    if type(grid)!=int or not 12<=grid<=220:raise ValueError('grid must be 12..220')
    if type(vertex_limit)!=int or vertex_limit<1:raise ValueError('Check vertex limit')
    if not 0<budget<=120:raise ValueError('budget in seconds must be positive and at most 120')
    if feature_mm is not None and (isinstance(feature_mm,bool) or not isinstance(feature_mm,(int,float))
                                  or not math.isfinite(feature_mm) or feature_mm<=0):
        raise ValueError('feature_mm = positive repeat or width in millimetres')
    sc=bpy.context.scene;r=sc.render;cam=sc.camera
    if not cam or cam.type!='CAMERA' or cam.data.type not in ('PERSP','ORTHO') or r.use_border or r.use_multiview:
        raise ValueError('Use a full perspective or orthographic frame without crop or stereo')
    bpy.context.view_layer.update()
    scale=1000.*sc.unit_settings.scale_length
    W=max(1,int(r.resolution_x*r.resolution_percentage/100));H=max(1,int(r.resolution_y*r.resolution_percentage/100))
    graph=bpy.context.evaluated_depsgraph_get()
    target,names,skip=_targets(objects,material,sc,graph,vertex_limit,slot)
    gx=max(4,round(grid*W/max(W,H)));gy=max(4,round(grid*H/max(W,H)))
    fr=cam.data.view_frame(scene=sc)
    sx=(max(p.x for p in fr)-min(p.x for p in fr))/W
    sy=(max(p.y for p in fr)-min(p.y for p in fr))/H
    if cam.data.type=='PERSP':
        sx/=abs(fr[0].z);sy/=abs(fr[0].z)
    M=cam.matrix_world.to_quaternion()
    right=M@Vector((1,0,0));up=M@Vector((0,1,0));front=M@Vector((0,0,-1))
    hits=[];exposed=0;blocked=Counter();unclear=0;done=0;start=time.monotonic()
    # Visit interleaved positions even on a partial run.
    from random import Random
    ids=list(range(gx*gy));Random(419).shuffle(ids)
    for idx in ids:
        if done and not done%48 and time.monotonic()-start>budget:break
        done+=1
        u=(idx%gx+.5)/gx;v=(idx//gx+.5)/gy
        a,d=trace._primary(cam,sc,u,v);z=max(1e-6,d.dot(front))
        b=a+d*(cam.data.clip_start/z);limit=(cam.data.clip_end-cam.data.clip_start)/z
        pt,n,_,dist=target.ray_cast(b,d,limit)
        if pt is None:continue
        exposed+=1
        eps=max(.003/scale,a.length*2.e-7,dist*2.e-7)
        other=trace._cast(b,d,limit,graph,sc,eps,'visible_camera')
        if not other:
            unclear+=1;continue
        gap=(pt-other[0]).dot(d)
        if gap>eps*4:
            blocked[other[3].name]+=1;continue
        if other[3].name not in names or gap< -eps*4:
            unclear+=1;continue
        k=n.dot(d)
        if abs(k)<1.e-5:unclear+=1;continue
        # Differential of an image-plane pixel intersected with the local face plane.
        length=scale*((pt-a).dot(front) if cam.data.type=='PERSP' else 1.)
        U=(right-d*(n.dot(right)/k))*sx*length
        V=(up-d*(n.dot(up)/k))*sy*length
        area=U.cross(V).length
        if area<=1e-15:unclear+=1;continue
        sq=U.length_squared+V.length_squared
        large=math.sqrt(.5*(sq+math.sqrt(max(0,sq*sq-4.*area*area))))
        hits.append((math.sqrt(area),area/large,large,u,v,other[3].name))
    tot=len(hits)
    incomplete=done<len(ids) or tot<12 or bool(skip) or (unclear>max(2,exposed*.05))
    med=lambda k:statistics.median(h[k] for h in hits) if hits else None
    width=med(0)
    findings=[]
    if skip:findings.append('部分目标对相机不可见或不在视图层，核对渲染开关。')
    if done<len(ids):findings.append('采样超时。缩小目标集或加大时间预算，先别据此改材质。')
    if not exposed:findings.append('采样没有遇到目标。检查出画、裁剪、太细的部件和视线方向。')
    elif tot<12:findings.append('有效采样不足。加密网格或选择能看见目标的机位。')
    if blocked and sum(blocked.values())/exposed>.10:
        findings.append('有前景几何遮挡。核对物体名字、玻璃透射和主体自身遮挡，勿自动删除物体。')
    if unclear:findings.append('部分交点无法核对，复查实例、重叠面或视图与渲染差别。')
    info=dict(frame_px=[W,H],samples=done,planned=len(ids),target_hits=exposed,visible_hits=tot,
              visible_frame_fraction=round(tot/done,5),blocked_fraction=round(sum(blocked.values())/exposed,5) if exposed else None,
              blockers=dict(blocked.most_common(6)),uncertain=unclear,ignored=skip,incomplete=incomplete,
              mm_per_px=width if not incomplete else None,checks=findings,
              limits='仅几何首交点，按物体实际单位估算。透明体、实例、曲线毛丝、凹凸、景深、渲染独有修改器和运动模糊请看原图。')
    if tot:
        h=min(hits,key=lambda x:abs(x[0]-width))
        info['probe']={'u':h[3],'v':h[4],'expect':h[5]}
    if not incomplete:
        lo=med(1);hi=med(2)
        info['directional_mm_per_px']=[lo,hi]
        if feature_mm is not None:
            px=[feature_mm/hi,feature_mm/lo]
            info.update(feature_mm=feature_mm,feature_px=px)
            if px[1]<1:findings.append('单元小于一个像素。远景看集合反射或绒感，要求识别单元时另取近景，不要为此放大物理尺寸。')
            elif px[0]<2:findings.append('部分方向不足两个像素，细纹可能混叠。检查方向、过滤和镜头距离。')
    return info


def inspect_light(probe,*,radius=.025):
    """Sample a central reflection and its neighbourhood, never insert lights or flags."""
    if not 0<radius<=.25:raise ValueError('radius should be in (0, .25]')
    u,v=probe['u'],probe['v']
    center=trace.probe(u,v,expect=probe.get('expect'))
    data=[center]
    for x,y in ((u-radius,v),(u+radius,v),(u,v-radius),(u,v+radius)):
        if 0<=x<=1 and 0<=y<=1:data.append(trace.probe(x,y))
    return dict(rays=data,limits='反射探针仅列几何交点。面光源、世界、透明、法线贴图和宽高光用实际图确认。')

def studio(objects,*,copy_confirmed=False,style='metal_darkroom',size=(1600,1200),front_az_deg=0.,
           feature_mm=None,**lighting):
    """Delegate studio creation cleanly to `pbr_calib_studio.activate_calib_studio()`."""
    if copy_confirmed is not True:raise ValueError('Only in an authorized, separate studio copy')
    if __package__:from . import pbr_calib_studio
    else:import pbr_calib_studio
    sc=bpy.context.scene
    obj=[objects] if isinstance(objects,bpy.types.Object) else list(objects)
    if not obj or any(ob.type!='MESH' or sc.objects.get(ob.name)!=ob for ob in obj):
        raise ValueError('Supply the subject meshes')
    if not isinstance(size,(tuple,list)) or len(size)!=2 or any(type(i)!=int or i<8 or i>65536 for i in size):
        raise ValueError('Use (width,height) between 8 and 65536 pixels')
    if feature_mm is not None and (type(feature_mm) not in (int,float) or not math.isfinite(feature_mm) or feature_mm<=0):
        raise ValueError('Invalid feature_mm')
    style_map={'soft':'standard','contrast':'metal_darkroom','backlit':'beverage_backlit',
               'automotive':'luxury_dark','raking':'textile_raking'}
    rig=style_map.get(style,style)
    sc.render.resolution_x,sc.render.resolution_y=int(size[0]),int(size[1])
    sc.render.resolution_percentage=100
    res=pbr_calib_studio.activate_calib_studio(
        studio_rig=rig,target_objects=obj,front_az_deg=float(front_az_deg),**lighting)
    bpy.context.view_layer.update()
    return dict(camera=res['active_camera'],objects=res['created_objects'],
                studio=res,inspection=inspect(obj,feature_mm=feature_mm))
