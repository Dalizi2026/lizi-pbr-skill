"""Portable, read-only first look. No shader, material choice, scene edits or network.
Use in Blender with scene() or call this file from Python for photo()/pitch().
The optional assistance path is imported only on an explicit request.
"""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path


def _tool(name):
    from importlib import import_module
    if __package__:
        return import_module('.'+name, __package__)
    if __name__=='__main__' and str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
    return import_module(name)


def _positive(x):
    if isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<=0:
        raise ValueError('Expected a finite positive number')
    return float(x)


def pitch(span_mm, periods, *, direction_mm_per_px=None, circumference=False):
    """Use a measured width and complete intervals, NOT a shader noise setting.
    For a known circumference use an integral count. No diameter is inferred.
    """
    width=_positive(span_mm)
    n=_positive(periods)
    if circumference and not n.is_integer():
        raise ValueError('Close the pattern with an integer number of periods')
    step=width/n
    result={'interval_mm':step,'cycles_per_mm':1/step}
    if direction_mm_per_px is not None:
        p=step/_positive(direction_mm_per_px)
        result.update(interval_px=p,under_nyquist=p<2.)
    return result


def _summary(hit):
    row={'hit_fraction':round(hit['visible_frame_fraction'],5)}
    if hit.get('checks'):
        row['limits']=hit['checks']
    if not hit.get('incomplete') and hit.get('mm_per_px'):
        row['mm_per_px']=float('%.5g'%hit['mm_per_px'])
        row['directional_mm_per_px']=[float('%.5g'%v) for v in hit['directional_mm_per_px']]
        row['two_px_mm']=[float('%.5g'%(2*v)) for v in hit['directional_mm_per_px']]
    return row


def scene(objects=None, *, limit=8, grid=42, components=True, camera=True):
    """Facts about base meshes plus a geometric view sample. No implicit writes.
    With no list inspect the current selection, otherwise visible local mesh candidates.
    Explicit objects take priority. Names and dimensions never imply a finish.
    """
    import bpy
    sc=bpy.context.scene
    if type(limit)!=int or not 1<=limit<=128 or type(grid)!=int or not 12<=grid<=220:
        raise ValueError('Use limit 1..128, grid 12..220')
    if objects is None:
        selection=[o for o in bpy.context.selected_objects if o.type=='MESH']
        members=selection or [o for o in sc.objects if o.type=='MESH' and not o.hide_render]
        scope='selected' if selection else 'scene'
    else:
        members=[objects] if isinstance(objects,(str,bpy.types.Object)) else list(objects)
        members=[sc.objects.get(o) if isinstance(o,str) else o for o in members]
        scope='specified'
    if any(o is None or o.type!='MESH' or sc.objects.get(o.name)!=o for o in members):
        raise ValueError('Supply actual scene meshes')
    if len({o.name for o in members})!=len(members):
        raise ValueError('Duplicate object')
    bpy.context.view_layer.update()
    scale=_positive(sc.unit_settings.scale_length)*1000
    out=dict(scope=scope,mesh_count=len(members),omitted=max(0,len(members)-limit),
             mm_per_scene_unit=scale,units_declared=sc.unit_settings.system!='NONE',
             camera=sc.camera.name if sc.camera else None,objects=[])
    for ob in members[:limit]:
        item=dict(name=ob.name,dimensions_mm=[round(v*scale,5) for v in ob.dimensions],
                  slots=[p.name for p in ob.material_slots][:16],slot_count=len(ob.material_slots),
                  mesh_users=ob.data.users,uv=ob.data.uv_layers.active.name if ob.data.uv_layers.active else None)
        if components:
            try:
                info,_=_tool('pbr_parts').probe(ob,max_faces=420000)
                parts=info['parts']
                item['parts']=len(parts)
                if len(parts)>1:
                    item['largest_base_parts']=[dict(id=p['part'],world_bounds_mm=p['size_mm'],slots=p['slots'])
                            for p in sorted(parts,key=lambda t:-t['area_mm2'])[:4]]
                if info['unbound']['count']:item['unbound']=info['unbound']
                if info['modifiers']:item['modifiers']=info['modifiers']
            except ValueError as exc:
                item['parts_unavailable']=str(exc)
        if camera and sc.camera:
            try:
                probe=_tool('pbr_frame').inspect
                hit=probe(ob,grid=grid,budget=2.,vertex_limit=500000)
                if grid<90 and hit['samples']==hit['planned'] and 0<hit['visible_hits']<12:
                    hit=probe(ob,grid=min(160,grid*3),budget=2.,vertex_limit=500000)
                item['view']=_summary(hit)
            except ValueError as exc:
                item['view_unavailable']=str(exc)
        out['objects'].append(item)
    out['limits']='Check real scale. Base islands are not finish boundaries. Camera values are geometric medians, not a local texture or lighting prescription. Unlisted objects have not been checked.'
    return out


def _local_signals(patch):
    """Display contrast after removing one affine ramp. Not an inverse shader."""
    import numpy as np
    opaque=patch[:,:,3]>=250
    if min(opaque.shape)<12 or opaque.mean()<.98:
        return dict(usable=False,reason='Choose an opaque interior at least 12 px wide and high')
    # Sample at full resolution for the tails, use a bounded grid to fit the trend.
    h,w=opaque.shape
    luma=patch[:,:,:3].astype(np.float32)@np.array([.2126,.7152,.0722],np.float32)
    x=np.linspace(-1,1,w,dtype=np.float32)
    y=np.linspace(-1,1,h,dtype=np.float32)
    sy,sx=(max(1,math.ceil(v/160)) for v in (h,w))
    rr,cc=np.nonzero(opaque[::sy,::sx])
    rr*=sy
    cc*=sx
    a=np.column_stack((x[cc],y[rr],np.ones(len(rr))))
    v=luma[rr,cc]
    valid=np.ones(len(rr),dtype=bool)
    for _ in range(3):
        coeff,_,rank,_=np.linalg.lstsq(a[valid],v[valid],rcond=None)
        if rank!=3:return dict(usable=False,reason='No stable interior for a brightness trend')
        err=v-a@coeff
        dist=np.abs(err-np.median(err))
        valid=dist<=max(2.,3.*1.4826*float(np.median(dist)))
    e=(luma-(float(coeff[0])*x+float(coeff[1])*y[:,None]+float(coeff[2])))[opaque]
    e-=np.median(e)
    return dict(usable=True,pixels=int(e.size),
                p01_p99=[round(float(z),2) for z in np.percentile(e,[1,99])],
                above32=round(float((e>=32.).mean()),6),
                below32=round(float((e<=-32.).mean()),6))


def photo(path, *, regions=None):
    """Only measurements from supplied image coordinates. No material presets or guessed albedo."""
    ref=_tool('pbr_reference')
    im=ref.load_srgb(path)
    h,w=im.shape[:2]
    report=dict(size=[w,h],measurements={},limits='Display samples only. Verify lighting, object and boundary before use.')
    if regions is None:
        report['candidates']=ref.survey(im)[:5]
        return report
    if not isinstance(regions,dict) or not regions:raise ValueError('Name at least one sample box')
    report['limits']+=' local_signal measures residual display luma after a planar trend. +/-32 of 255 are reporting levels, not targets or damage masks. Check glare, clipping and shadows.'
    for name,box in regions.items():
        a,b,c,d=box
        if not 0<=a<c<=1 or not 0<=b<d<=1 or min(round(c*w)-round(a*w),round(d*h)-round(b*h))<8:
            raise ValueError('Supply an interior normalized box at least 8 px on each axis')
        rec=ref.measure(im,box)
        if rec.get('usable'):
            rec['local_signal']=_local_signals(im[round(b*h):round(d*h),round(a*w):round(c*w)])
        report['measurements'][name]=rec
    return report


def _main(argv):
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--photo',type=Path)
    mode.add_argument('--object',action='append')
    mode.add_argument('--pitch',type=float,nargs=2,metavar=('WIDTH_MM','INTERVALS'))
    p.add_argument('--limit',type=int,default=8)
    p.add_argument('--regions',type=Path,help='JSON object with named normalized boxes for --photo')
    p.add_argument('--out',type=Path)
    opt=p.parse_args(argv)
    if opt.regions and not opt.photo:p.error('--regions needs --photo')
    if opt.photo:result=photo(opt.photo,regions=json.loads(opt.regions.read_text('utf-8-sig')) if opt.regions else None)
    elif opt.pitch:result=pitch(*opt.pitch)
    else:result=scene(opt.object,limit=opt.limit)
    data=json.dumps(result,ensure_ascii=False,allow_nan=False)
    if opt.out:
        with opt.out.open('x',encoding='utf-8') as f:f.write(data+'\n')
    else:print(data)


if __name__=='__main__':
    _main(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
