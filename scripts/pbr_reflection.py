"""Read a camera-space hotspot and trace first-surface reflection. Blender / Cycles.
Not a ray tracer for glass transmission, occlusion through glass or shader perturbations.
All points passed to probe are normalized full-frame image coordinates, top left is (0,0).
No changes until place() is explicitly called in an approved working copy.
"""
from __future__ import annotations
import math
import bpy
from mathutils import Vector
try:
    from .pbr_lightcard import reflection_strip
except ImportError:
    from pbr_lightcard import reflection_strip

def _primary(camera,scene,u,v):
    if camera.type!='CAMERA' or camera.data.type not in ('ORTHO','PERSP'):
        raise ValueError('Use an orthographic or perspective camera')
    if not 0<=u<=1 or not 0<=v<=1:raise ValueError('Use normalized frame coordinates, top left first')
    fr=camera.data.view_frame(scene=scene)
    xs=[p.x for p in fr];ys=[p.y for p in fr]
    x=min(xs)+(max(xs)-min(xs))*u
    y=max(ys)-(max(ys)-min(ys))*v
    M=camera.matrix_world
    rot=M.to_quaternion()
    if camera.data.type=='PERSP':
        origin=M.translation.copy()
        d=rot@Vector((x,y,fr[0].z)).normalized()
    else:
        origin=M.translation+rot@Vector((x,y,0))
        d=rot@Vector((0,0,-1))
    return origin,d

def _cast(o,d,limit,graph,scene,eps,flag):
    pos=o.copy()
    for _ in range(64):
        remaining=limit-(pos-o).length
        if remaining<=0:return
        ok,p,n,index,ob,world=scene.ray_cast(graph,pos,d,distance=remaining)
        if not ok:return
        if not ob.hide_render and getattr(ob,flag,True):
            return p,n,index,ob,world
        pos=p+eps*d
    raise RuntimeError('Many invisible objects in ray. Isolate the proof')

def _smooth(obj,p,idx,world,graph,eps):
    """Use evaluated local ray hit for a loop normal, not an original polygon ID on a modifier."""
    ob=obj.evaluated_get(graph)
    if ob.type!='MESH':return None
    me=ob.data
    if idx<0 or idx>=len(me.polygons):return None
    face=me.polygons[idx]
    if not face.use_smooth:return None
    pos=world.inverted()@p
    # Reject a face that does not contain the hit in evaluated mesh coordinates.
    for tri in me.loop_triangles:
        if tri.polygon_index!=idx:continue
        a,b,c=[me.vertices[j].co.copy() for j in tri.vertices]
        u=b-a;v=c-a;w=pos-a
        uu=u.dot(u);uv=u.dot(v);vv=v.dot(v)
        det=uu*vv-uv*uv
        if det<1e-26:continue
        s=(vv*w.dot(u)-uv*w.dot(v))/det
        r=(uu*w.dot(v)-uv*w.dot(u))/det
        weights=(1-s-r,s,r)
        if min(weights)<-.001 or (world@(a+s*u+r*v)-p).length>eps*16.:continue
        n=Vector((0,0,0))
        for j,h in zip(tri.loops,weights):n+=h*me.corner_normals[j].vector
        return (world.to_3x3().inverted().transposed()@n).normalized()
    return None

def probe(u,v,*,expect=None,camera=None,smooth=True):
    scene=bpy.context.scene
    cam=camera or scene.camera
    if not cam:raise ValueError('No camera selected')
    bpy.context.view_layer.update()
    deps=bpy.context.evaluated_depsgraph_get()
    eye,d=_primary(cam,scene,u,v)
    unit=1000*scene.unit_settings.scale_length
    eps=max(.002/unit,eye.length*1e-7)
    tilt=max(.0001,-(cam.matrix_world.to_quaternion().inverted()@d).z)
    ray=eye+d*(cam.data.clip_start/tilt)
    hit=_cast(ray,d,(cam.data.clip_end-cam.data.clip_start)/tilt,deps,scene,eps,'visible_camera')
    if not hit:return dict(hit=False,frame_xy=[u,v])
    p,g,index,obj,M=hit
    if expect is not None and obj.name!=expect:
        raise ValueError('Hit '+obj.name+' instead of '+str(expect)+'. Recheck pixel and camera')
    n=_smooth(obj,p,index,M,deps,eps) if smooth else None
    kind='interpolated' if n is not None else 'face'
    if n is None:n=g.copy()
    if n.dot(d)>0:n=-n
    if g.dot(d)>0:g=-g
    r=d.reflect(n).normalized()
    if r.dot(g)<.0001:
        n=g.copy();kind='grazing fallback';r=d.reflect(g).normalized()
    next_hit=_cast(p+g*eps*2,r,1.e7/unit,deps,scene,eps,'visible_glossy')
    limit=(next_hit[0]-p).length*unit if next_hit is not None else None
    return dict(hit=True,object=obj.name,face=index,camera=cam.name,frame_xy=[u,v],
                world=list(p),normal=list(n),normal_kind=kind,reflected=list(r),unit_mm=unit,
                reflector=next_hit[3].name if next_hit else None,distance_mm=limit,
                caution='First geometric reflection only. A sky, source or refracted object can appear in render.')

def place(result,*,distance_mm,width_mm,height_mm,strength,name='Proof / reflection',**kw):
    """Explicit new card, used in a private studio or a copy. Probe again after movement."""
    if not result.get('hit'):raise ValueError('Aim at a visible surface')
    if min(width_mm,height_mm,distance_mm)<=0 or not math.isfinite(width_mm+height_mm+distance_mm):
        raise ValueError('Supply positive card dimensions')
    if result['distance_mm'] is not None and result['distance_mm']<=distance_mm:
        raise ValueError('The central ray is intercepted by '+str(result['reflector'])+' at %.2f mm'%result['distance_mm'])
    k=1000*bpy.context.scene.unit_settings.scale_length
    if abs(result['unit_mm']-k)>1e-6:raise ValueError('Scale changed. Repeat the probe')
    p=Vector(result['world'])
    centre=p+Vector(result['reflected'])*(distance_mm/k)
    return reflection_strip(name,centre,p,width_mm/k,height_mm/k,strength,**kw)

def diagnostic(result, *, mode, distance_mm=None, angle=None, roll=None, strength=None,
               density=None, name=None):
    """A removable, glossy-only flag, strip, or soft lens reflection for an isolated proof.
    Width and height are full angular spans at the nominated surface point (degrees).
    Always verify the footprint and the adjacent material in the render.
    """
    if not result.get('hit'):raise ValueError('Choose a visible point on the actual surface')
    modes={'shade':((124.,85.),90.,.017,.86),'strip':((75.,26.),-12.,3.2,.84),
           'lens':((88.,46.),24.,1.45,.78)}
    if mode not in modes:raise ValueError('Use shade, strip or lens')
    a,r,p,opacity=modes[mode]
    if angle is None:angle=a
    if roll is None:roll=r
    if strength is None:strength=p
    if density is None:density=opacity
    if len(angle)!=2 or not all(2<=float(v)<=125 for v in angle):
        raise ValueError('Supply two angular spans in 2..125 degrees')
    obj=bpy.data.objects[result['object']]
    span=max(obj.dimensions)*result['unit_mm']
    limit=result['distance_mm']
    if distance_mm is None:
        distance_mm=max(span*(1.66 if mode=='lens' else 1.06),1.)
        if limit is not None:distance_mm=min(distance_mm,limit*.49)
    if distance_mm<.12:raise ValueError('Surface almost blocked. Re-evaluate assembly and occlusion')
    w,h=[2*distance_mm*math.tan(math.radians(float(alpha)/2)) for alpha in angle]
    ob=place(result,distance_mm=distance_mm,width_mm=w,height_mm=h,
        strength=strength,name=name or 'Proof / selective '+mode,peak=.52,feather=.32,
        roll=roll,density=density,illuminate=False)
    ob['lizi_diagnostic']=mode
    ob['lizi_target']=result['object']
    ob['lizi_target_uv']=result['frame_xy']
    ob['lizi_span_mm']=[w,h,distance_mm]
    return ob
