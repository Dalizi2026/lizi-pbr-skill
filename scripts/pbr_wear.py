"""Local use marks for custom Blender shaders and read-only scratch-path review.

No API calls. No image or mesh edits. The review is a conservative wiring check,
not evidence that a material looks right. A verified gate bounds only its output.
"""
import json
import math
import re
if __package__:
    from . import pbr_contact as pc
else:
    import pbr_contact as pc


def trace(pattern, contact, *, protected=0., through=None, evidence=None, tree=None):
    """Intersect traces with a real footprint. Return intact marks and through-wear.
    Scalar / NumPy arrays or a Blender tree with scalar sockets. This does not
    connect a shader. 'through' is the independent, conditional fraction of the
    mark that reveals the next layer. Leave it out if the finish is continuous.
    The caller chooses the outer response, e.g. a nap shift, scuff or burnish.
    """
    values=[pattern,contact,protected]
    if through is not None:
        if not isinstance(evidence,str) or not evidence.strip():
            raise ValueError('Identify separate evidence of a breach')
        values.append(through)
    scalar=lambda x:type(x) in (float,int)
    if tree is not None:
        for val in values:
            if scalar(val):
                if not 0<=val<=1:raise ValueError('Invalid fraction')
            elif not (getattr(val,'is_output',False) and val.id_data==tree and val.type=='VALUE'):
                raise ValueError('Use scalar outputs of this tree')
        if through is not None and not scalar(through) and through in (pattern,contact,protected):
            raise ValueError('Use an independent break mask')
        made=[]
        def op(kind,a,b,title):
            n=tree.nodes.new('ShaderNodeMath')
            n.operation=kind
            n.use_clamp=True
            n.label=title
            n.location=(max([p.node.location.x+205 for p in (a,b) if not scalar(p)] or [0]),-166*len(made))
            made.append(n)
            for i,v in enumerate((a,b)):
                if scalar(v):n.inputs[i].default_value=v
                else:tree.links.new(v,n.inputs[i])
            return n.outputs[0]
        def unit(x):
            return x if scalar(x) else op('MULTIPLY',x,1.,'Coverage')
        a,b,c=map(unit,values[:3])
        area=op('MULTIPLY',op('MULTIPLY',a,b,'Trace within contact'),
                op('SUBTRACT',1.,c,'Outside protected area'),'Affected surface')
        lost=op('MULTIPLY',area,unit(through) if through is not None else 0.,'Confirmed through-wear')
        if through is not None:lost.node['lizi_loss_basis']=evidence
        return dict(intact=op('SUBTRACT',area,lost,'Mark on outer finish'),loss=lost)
    import numpy as np
    if through is not None and not scalar(through) and any(through is v for v in values[:3]):
        raise ValueError('Use an independent break mask')
    arrays=[]
    shape=None
    for x in values:
        arr=np.asarray(x)
        if arr.dtype.kind not in 'fiub' or arr.ndim not in (0,2) or not arr.size:
            raise ValueError('Use a scalar or 2D coverage')
        if arr.ndim:
            if shape is not None and arr.shape!=shape:raise ValueError('Align mask grids first')
            shape=arr.shape
        if not np.isfinite(arr).all() or arr.min()<0 or arr.max()>1:
            raise ValueError('Coverage must be normalized to [0,1]')
        arrays.append(arr.astype(np.float32,copy=False))
    area=arrays[0]*arrays[1]*(1.-arrays[2])
    lost=area*(arrays[3] if through is not None else 0.)
    return dict(intact=area-lost,loss=lost)


def fracture(tree, area, feature, *, evidence, area_range=(.50,.82), feature_range=(.68,.95)):
    """Sparse physical breaks inside a verified loss envelope, for native shader trees.
    Inputs are independent scalar outputs normalized to 0..1. Inspect both masks first.
    Ranges are thresholds on the inputs, NOT area fractions. Use only for resolved
    broken islands. Do not threshold scanned coverage or already filtered microdetail.
    """
    if not isinstance(evidence,str) or not evidence.strip():
        raise ValueError('Describe evidence of exposed substrate and affected region')
    if area==feature or not all(getattr(p,'is_output',False) and p.id_data==tree and
                                p.type=='VALUE' for p in (area,feature)):
        raise ValueError('Supply separate scalar outputs for damage area and fracture pattern')
    for lo,hi in (area_range,feature_range):
        if not 0. <= lo < hi <= 1.:
            raise ValueError('Use increasing normalized thresholds')
    def cut(value,limits,title,dy):
        n=tree.nodes.new('ShaderNodeMapRange')
        n.interpolation_type='SMOOTHSTEP'
        n.label=title
        n.location=(value.node.location.x+230,value.node.location.y+dy)
        tree.links.new(value,n.inputs[0])
        n.inputs[1].default_value=limits[0]
        n.inputs[2].default_value=limits[1]
        n.inputs[3].default_value=0.
        n.inputs[4].default_value=1.
        return n.outputs[0]
    bound=cut(area,area_range,'Loss envelope',0)
    island=cut(feature,feature_range,'Breaks inside envelope',-250)
    n=tree.nodes.new('ShaderNodeMath')
    n.operation='MULTIPLY'
    n.use_clamp=True
    n.label='Exposed substrate only'
    n.location=(max(bound.node.location.x,island.node.location.x)+245,bound.node.location.y)
    n['lizi_loss_basis']=evidence
    for i,p in enumerate((bound,island)):tree.links.new(p,n.inputs[i])
    return n.outputs[0]


def layer_masks(tree, *, film, deposit=0., polish=0., loss=0., protected=0., evidence):
    """Coverage sockets for a finish on a solid substrate. Supply values or scalar outputs.
    'film' is the intended surface, including under deposits. Independent loss reveals
    the substrate. Pressure removes loose deposits first, preserving the intact film.
    Use the resulting polish for the finish response, never as a metallic mask.
    """
    if not isinstance(evidence,str) or not evidence.strip():
        raise ValueError('Identify observed surface, contact and any breaks')
    values=(film,deposit,polish,loss,protected)
    for x in values:
        if type(x) in (int,float):
            if not 0<=x<=1:raise ValueError('Use normalized coverage')
        elif not (getattr(x,'is_output',False) and x.id_data==tree and x.type=='VALUE'):
            raise ValueError('Use scalar output sockets in this tree')
    if not isinstance(loss,(int,float)) and loss==polish:
        raise ValueError('Supply separate evidence of a break, independent of polishing')
    def op(kind,a,b,title):
        n=tree.nodes.new('ShaderNodeMath')
        n.operation=kind
        n.use_clamp=True
        n.label=title
        for p,x in zip(n.inputs,(a,b)):
            if type(x) in (int,float):p.default_value=x
            else:tree.links.new(x,p)
        return n.outputs[0]
    def unit(a):
        return a if type(a) in (int,float) else op('MULTIPLY',a,1.,'Coverage')
    def mul(a,b,name):return op('MULTIPLY',a,b,name)
    def inv(a):return op('SUBTRACT',1.,a,'Complement')
    cover,dust,touch,breaks,keep=map(unit,values)
    free=inv(keep)
    remove=mul(free,breaks,'Localized loss')
    left=mul(cover,inv(remove),'Remaining surface')
    rub=mul(free,touch,'Contact only')
    # Collapse the reachable deposit, including any loose powder. No spill onto
    # intact areas. Intermediate values are subpixel coverages, not extra coats.
    on_top=mul(op('MINIMUM',dust,cover,'Bounded deposit'),inv(remove),'Remaining deposit')
    return dict(film=left,deposit=mul(on_top,inv(rub),'Sheltered deposit'),
                polish=mul(left,rub,'Compacted finish'),loss=mul(cover,remove,'Exposed substrate'))


def local(tree, obj, kind, *, action, center, motion, length_mm, width_mm, depth_mm,
          evidence, normal=None, slot=None, strength=.45, radius_mm=0.,
          max_gap_mm=.5, mark=None):
    """Return a bounded mask and a signed roughness delta. No colour or metal change.

    Distances in mm except local center (scene units). Input mark, if supplied,
    is a scalar scratch texture modulating the inside of a verified hard track.
    Use a dedicated material per part. For intact finishes target the outer lobe.
    """
    import bpy
    if kind not in pc.RESPONSE or action not in pc.TRACKS|pc.PATCHES:
        raise ValueError('Specify exterior surface and contact action')
    if not isinstance(evidence,str) or not evidence.strip():
        raise ValueError('Describe actual surface contact or the reference mark')
    if not math.isfinite(max_gap_mm) or max_gap_mm<=0 or not 0<strength<=1:
        raise ValueError('Invalid projection tolerance or strength')
    track=action in pc.TRACKS
    if mark is not None:
        if not track or kind not in pc.HARD:
            raise ValueError('Scratch modulation requires hard surface travel')
        if not getattr(mark,'is_output',False) or mark.id_data!=tree or mark.type not in ('RGBA','VALUE'):
            raise ValueError('Supply a local scalar or greyscale image output')
    if slot is not None and not 0<=slot<len(obj.material_slots):
        raise ValueError('Unknown material slot')
    unit=bpy.context.scene.unit_settings.scale_length
    hit=pc.anchor_on_mesh(obj,list(center),list(motion),max_distance_m=max_gap_mm*.001,
        expected_normal=None if normal is None else list(normal),slot=slot,include_face=True)
    zone=dict(**hit,action=action,zone_type='contact_track' if track else 'contact_patch',
              evidence=evidence,length_m=length_mm*.001,width_m=width_mm*.001,
              depth_m=depth_mm*.001,radius_m=radius_mm*.001,strength=strength)
    checked=pc.plan_contacts([zone],kind,1,max(obj.dimensions)*unit)
    if not checked['zones']:
        raise ValueError(str(checked['notes']))
    z=checked['zones'][0]
    idx=sum(n.get('lizi_footprint') is not None for n in tree.nodes)
    band=pc.build_footprint(tree,z,idx,None,unit)
    band.node['lizi_footprint']=json.dumps(dict(**z,surface=kind,part=obj.name,slot=slot),ensure_ascii=False)
    def multiply(a,b,label,x,clamp=False):
        n=tree.nodes.new('ShaderNodeMath')
        n.operation='MULTIPLY'
        n.label=label
        n.use_clamp=clamp
        n.location=(x,band.node.location.y)
        tree.links.new(a,n.inputs[0])
        if hasattr(b,'node'):tree.links.new(b,n.inputs[1])
        else:n.inputs[1].default_value=b
        return n.outputs[0]
    if mark is not None:
        band=multiply(mark,band,'Within verified travel',275,True)
        band.node['lizi_gate']='track'
    mask=multiply(band,strength,'Use intensity',505,True)
    amount=pc.RESPONSE[kind][0 if track else 1]
    delta=multiply(mask,amount,'Roughness change',730)
    return dict(mask=mask,delta=delta,zone=z)


def apply(tree, shader, obj, kind, **zone):
    """Add the localized delta to an existing Principled or Metallic BSDF roughness network."""
    if shader.id_data!=tree or shader.type not in ('BSDF_PRINCIPLED','BSDF_METALLIC'):
        raise ValueError('Choose a Principled or Metallic BSDF in this tree')
    if shader.type=='BSDF_PRINCIPLED':
        coat=shader.inputs['Coat Weight']
        if (coat.is_linked or coat.default_value>0) and kind!='coating':
            raise ValueError('Check top coat. Use coating for an intact clear finish or use local() explicitly.')
        key='Coat Roughness' if kind=='coating' and (coat.is_linked or coat.default_value>0) else 'Roughness'
    else:
        key='Roughness'
    out=local(tree,obj,kind,**zone)
    inp=shader.inputs[key]
    n=tree.nodes.new('ShaderNodeMath')
    n.operation='ADD'
    n.use_clamp=True
    n.label='Local '+key
    n.location=(shader.location.x-205,shader.location.y-150)
    if inp.is_linked:tree.links.new(inp.links[0].from_socket,n.inputs[0])
    else:n.inputs[0].default_value=inp.default_value
    tree.links.new(out['delta'],n.inputs[1])
    tree.links.new(n.outputs[0],inp)
    return out


_MARK=re.compile(r'scratch(?:es|ed|ing)?|scuffs?|划痕|刮痕|擦痕|刮花',re.I)


def _source(n):
    """Name evidence is limited to texture producers, not entire shader names."""
    if n.get('lizi_role')=='scratch':return n.label or n.name
    if n.type=='TEX_IMAGE' and n.image:
        name=n.image.filepath.replace('\\','/').rsplit('/',1)[-1]
        if _MARK.search(name+' '+n.image.name):return name or n.image.name
    if n.type.startswith('TEX_') and _MARK.search(n.label+' '+n.name):return n.label or n.name
    return None


def _incoming(pin):
    return [l.from_socket for l in pin.links if l.is_valid and not l.is_muted]


def _mul(n):
    return n.type=='MATH' and n.operation=='MULTIPLY' and not n.mute and all(
           len(_incoming(pin))==1 for pin in list(n.inputs)[:2])


def _gate(n):
    # An arbitrary multiply or a node label is not a verified footprint.
    if n.get('lizi_gate')!='track' or not n.use_clamp or not _mul(n):return False
    node=_incoming(n.inputs[1])[0].node
    if not _mul(node):return False
    try:
        z=json.loads(node.get('lizi_footprint',''))
        if z.get('channel')!='track' or not z.get('evidence') or z['surface'] not in pc.HARD:return False
        return all(_mul(_incoming(x)[0].node) for x in list(node.inputs)[:2])
    except (ValueError,TypeError,KeyError,AttributeError):return False


def _pin(pins,key):
    return next((q for q in pins if q.identifier==key),None)


def audit(material,*,_visit=None,_trace=None):
    """Trace active output paths, including nested groups and bypass branches.
    Unknown procedural intent and manual masks require inspection, never auto-fail.
    """
    findings=set()
    metal_mix=set()
    notes=set()
    sources=set()
    tree=material.node_tree
    todo=[]
    def enqueue(pin,stack,sink,gated):
        if pin is not None:
            for out in _incoming(pin):todo.append((out,stack,sink,gated))
    if tree:
        for node in tree.nodes:
            if node.type=='OUTPUT_MATERIAL' and node.is_active_output:
                for p in node.inputs:enqueue(p,(),p.name,False)
    if not todo:notes.add('No linked active material output')
    seen=set()
    while todo:
        out,stack,sink,gated=todo.pop()
        token=(out,stack,sink,gated)
        if token in seen:continue
        seen.add(token)
        n=out.node
        if n.mute:
            for link in n.internal_links:
                if link.to_socket==out:enqueue(link.from_socket,stack,sink,gated)
            continue
        if _visit is not None:_visit(n)
        if _trace is not None:_trace(n,sink)
        if sink.endswith('.Metallic') and n.type=='MATH' and n.operation in ('ADD','MULTIPLY_ADD'):
            if sum(bool(_incoming(pin)) for pin in n.inputs if pin.enabled)>=2:
                metal_mix.add(' / '.join([p.name for p in stack]+[n.name]))
        src=_source(n)
        if src:
            sources.add(src)
            if not gated or sink.endswith(".Metallic"):findings.add((src,sink,' / '.join([p.name for p in stack]+[n.name])))
        if n.type=='GROUP':
            if not n.node_tree or n in stack:
                notes.add('Missing or recursive group: '+n.name)
                continue
            for no in n.node_tree.nodes:
                if no.type=='GROUP_OUTPUT' and no.is_active_output:
                    enqueue(_pin(no.inputs,out.identifier),stack+(n,),sink,gated)
            continue
        if n.type=='GROUP_INPUT':
            if stack:enqueue(_pin(stack[-1].inputs,out.identifier),stack[:-1],sink,gated)
            continue
        if n.type=='SCRIPT':notes.add('Inspect shader script: '+n.name)
        valid=n.type=='MATH' and _gate(n)
        for i,p in enumerate(n.inputs):
            if not p.is_linked or not p.enabled:continue
            target=sink
            if n.type.startswith('BSDF_') or n.type in ('EMISSION','BUMP','MIX_SHADER','DISPLACEMENT'):
                target=n.type+'.'+p.name
            enqueue(p,stack,target,gated or (valid and i==0))
    return dict(material=material.name,detected=sorted(sources),metal_mix=sorted(metal_mix),
        review=[dict(source=a,sink=b,node=c) for a,b,c in sorted(findings)],notes=sorted(notes))


def inspect_materials(materials):
    rows=[audit(m) for m in sorted(set(m for m in materials if m),key=lambda m:m.name)]
    return dict(scanned=len(rows),review_paths=sum(len(x['review']) for x in rows),
                metal_review=sum(bool(x['metal_mix']) for x in rows),
                materials=[x for x in rows if x['detected'] or x['notes'] or x['metal_mix']],
                limits='Trace named or tagged scratches. Metallic additions need a region check, not automatic rejection. Review custom masks, active slots, scale, exposure and procedural marks by eye.')
