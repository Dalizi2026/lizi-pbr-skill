"""Measure and colour disconnected parts of an assigned Blender mesh.
Geometry never implies material identity. Verify boundaries visually before apply().
"""
from __future__ import annotations
from pathlib import Path
import argparse, hashlib, json, sys
import bpy, numpy as np

def _get(seq, field, count=1, dtype=np.int32):
    data=np.empty(len(seq)*count,dtype)
    if len(seq):seq.foreach_get(field,data)
    return data.reshape(-1,count) if count>1 else data

def invalid_faces(o):
    """Indices without a source material. An unassigned, empty slot zero is valid."""
    ix=_get(o.data.polygons,'material_index')
    return np.flatnonzero((ix<0)|(ix>=max(1,len(o.material_slots))))

def _guard(o,assigned=None):
    bad=invalid_faces(o)
    if len(bad) and assigned is not None:bad=bad[~assigned[bad]]
    if bad.size:
        raise ValueError(f'{o.name}: {bad.size} unbound faces, first IDs {bad[:8].tolist()}. '
                         'Inspect pbr_parts.invalid_faces(obj). Explicitly bind these base faces or their verified parts in a copy.')

def _digest(o):
    h=hashlib.sha256()
    me=o.data
    for data in (_get(me.vertices,'co',3,np.float32),_get(me.edges,'vertices',2),
                 _get(me.loops,'vertex_index'),_get(me.polygons,'loop_total'),_get(me.polygons,'material_index')):
        h.update(np.int64(data.size).tobytes());h.update(data.tobytes())
    h.update(json.dumps([s.name for s in o.material_slots],ensure_ascii=False).encode('utf8'))
    return h.hexdigest()

def _components(n,edges):
    # Hook the larger root to the smaller and contract paths at each step.
    root=np.arange(n,dtype=np.int32)
    a,b=edges.T
    while len(a):
        u,v=root[a],root[b]
        keep=u!=v
        if not np.any(keep):break
        lo=np.minimum(u[keep],v[keep]);hi=np.maximum(u[keep],v[keep])
        np.minimum.at(root,hi,lo)
        while True:
            v2=root[root]
            if np.array_equal(v2,root):break
            root=v2
        a,b=lo,hi
    return root

def probe(o, unit_m=None, *, max_faces=3000000):
    """Return (JSON-friendly report, one part index per base polygon). Units in mm."""
    if o is None or o.type!='MESH' or not len(o.data.polygons):
        raise ValueError('Provide a non-empty mesh object')
    if o.mode!='OBJECT':raise ValueError('Inspect a saved copy in object mode')
    me=o.data
    if len(me.polygons)>max_faces or len(me.loops)>max_faces*6 or len(me.vertices)>max_faces*4:
        raise ValueError('Select a smaller area, or raise the explicit analysis budget')
    unit=float(bpy.context.scene.unit_settings.scale_length if unit_m is None else unit_m)
    if not (np.isfinite(unit) and unit>0):raise ValueError('Need positive metres per scene unit')
    edges=_get(me.edges,'vertices',2)
    root=_components(len(me.vertices),edges)
    co=_get(me.vertices,'co',3,np.float32).astype(np.float64)
    mat=np.array(o.matrix_world,dtype=np.float64)
    xyz=(co@mat[:3,:3].T+mat[:3,3])*(unit*1000.)
    vi=_get(me.loops,'vertex_index')
    starts=_get(me.polygons,'loop_start')
    used,index=np.unique(root[vi[starts]],return_inverse=True)
    cnt=len(used);index=index.reshape(-1)
    # Any loose wire can join islands. Report the actual polygon envelope only.
    part=np.repeat(index,_get(me.polygons,'loop_total'))
    xyz0=np.full((cnt,3),np.inf);xyz1=-xyz0
    np.minimum.at(xyz0,part,xyz[vi]);np.maximum.at(xyz1,part,xyz[vi])
    me.calc_loop_triangles()
    t=_get(me.loop_triangles,'vertices',3)
    area=np.linalg.norm(np.cross(xyz[t[:,1]]-xyz[t[:,0]],xyz[t[:,2]]-xyz[t[:,0]]),axis=1)*.5
    areas=np.bincount(index[_get(me.loop_triangles,'polygon_index')],weights=area,minlength=cnt)
    faces=np.bincount(index,minlength=cnt)
    slots=[[] for _ in range(cnt)]
    for i,j in np.unique(np.column_stack((index,_get(me.polygons,'material_index'))),axis=0):slots[i].append(int(j))
    eids=_get(me.loops,'edge_index')
    edge_uses=np.bincount(eids,minlength=len(edges))
    boundary=np.bincount(part[edge_uses[eids]==1],minlength=cnt)
    odd=np.bincount(part[edge_uses[eids]>2],minlength=cnt)
    def r(v):return [round(float(x),4) for x in v]
    result=dict(object=o.name,scale_m=unit,index_fingerprint=hashlib.sha256(np.asarray(index,dtype="<i8").tobytes()).hexdigest(),base_fingerprint=_digest(o),slots=[sl.name for sl in o.material_slots],
                modifiers=[m.type for m in o.modifiers if m.show_render],mesh_users=me.users,parts=[])
    bad=invalid_faces(o)
    result['unbound']={'count':len(bad),'examples':bad[:24].tolist()}
    for i in range(cnt):
        result['parts'].append(dict(part=i,faces=int(faces[i]),area_mm2=round(areas[i],4),
            center_mm=r((xyz0[i]+xyz1[i])*.5),size_mm=r(xyz1[i]-xyz0[i]),slots=slots[i],
            open_edges=int(boundary[i]),overused_edge_loops=int(odd[i])))
    result['caution']='Base polygons, indexed by connected vertices. Confirm joint lines, UV splits, coincident shells, normals and evaluated modifiers visually. Not a fluid-tightness test.'
    return result,index

def apply(o,report,index,assignments,*,isolate_shared=False,allow_mixed=False):
    """Append slots in a working copy. assignments maps part ID to Blender material."""
    if not assignments:raise ValueError('No part assignment')
    if o.type!='MESH' or o.mode!='OBJECT' or o.library or o.data.library or o.override_library:raise ValueError('Need a local editable mesh in object mode')
    if o.data.users>1 and not isolate_shared:raise ValueError('Shared mesh, choose an explicit copy')
    if o.name!=report['object'] or _digest(o)!=report['base_fingerprint']:raise ValueError('Mesh or slots changed after inspection. Probe again.')
    index=np.asarray(index)
    if (index.dtype.kind not in 'iu' or index.shape!=(len(o.data.polygons),) or
            hashlib.sha256(np.asarray(index,dtype='<i8').tobytes()).hexdigest()!=report.get('index_fingerprint')):
        raise ValueError('Wrong part map')
    mlist=[]; remap=np.full(len(report['parts']),-1,dtype=np.int32)
    for pid,material in assignments.items():
        if isinstance(pid,bool) or not isinstance(pid,(int,np.integer)) or not 0<=pid<len(remap):raise ValueError('Unknown part ID')
        if len(report['parts'][pid]['slots'])>1 and not allow_mixed:raise ValueError('Part has multiple source slots. Preserve them or explicitly allow reassignment.')
        if not isinstance(material,bpy.types.Material):raise ValueError('Expected a Blender material')
        if material not in mlist:mlist.append(material)
        remap[pid]=len(o.data.materials)+mlist.index(material)
    if len(o.data.materials)+len(mlist)>32767:raise ValueError('Too many slots for a mesh')
    updated=remap[index]
    prior=_get(o.data.polygons,'material_index')
    change=updated>=0
    if not len(o.data.materials) and not np.all(change):raise ValueError('Assign all parts when the source has no material slots')
    _guard(o,change)
    prior[change]=updated[change]
    if o.data.users>1:o.data=o.data.copy()
    for mat in mlist:o.data.materials.append(mat)
    o.data.polygons.foreach_set('material_index',prior)
    o.data.update()
    return int(np.sum(change))

def _main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--object',required=True);p.add_argument('--out',required=True)
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    result,_=probe(bpy.context.scene.objects.get(a.object))
    with Path(a.out).open('x',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print('PARTS',result['object'],len(result['parts']))
if __name__=='__main__':_main()
