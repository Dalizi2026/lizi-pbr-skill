"""Material-specific effective RGB optical constants, not arbitrary base tint.
See assets/optical/conductors.json and assets/optical/fitted.json for the wavelength and angular fits.
"""
import math, json
from pathlib import Path
from functools import lru_cache

ROOT=Path(__file__).resolve().parents[1]/'assets'/'optical'
@lru_cache(None)
def _table(name):
    return json.loads((ROOT/(name+'.json')).read_text(encoding='utf8'))
def metals():
    return sorted(_table('conductors')['materials'])
LOBE={'aluminium_sheet':'aniso_brushed_aluminium_1','copper_sheet':'aniso_copper_sheet',
      'satin_steel':'weta_brushed_steel_satin_pink'}

def prepare(optics,process,has_finish,color,o):
    if isinstance(optics,str):optics={'metal':optics}
    if not isinstance(optics,dict) or set(optics)-{'metal','shape','evidence'}:raise ValueError('Check metal, shape and evidence')
    if process not in {'brushed_metal','turned_metal','bead_blast','polished_metal'}:
        raise ValueError('Use optical constants for the bare substrate only')
    metal=optics.get('metal')
    if not metal and color is None:raise ValueError('Name the conductor or provide an independently known colour')
    if color is not None and metal:raise ValueError('Set metal for measured optical response or color for a tint, not both')
    if metal:
        if metal not in metals():raise ValueError('Choose from '+str(metals()))
        record=_table('conductors')['materials'][metal]
        color=[min(1.,v) for v in record['linear_f0']]
    else:record=None
    shape=optics.get('shape')
    out=dict(metal=metal,optical_source=record,shape=shape,evidence=optics.get('evidence'),matching=None,
             implementation='effective eta/k' if not has_finish and metal else 'linear F0 at substrate')
    if shape:
        if process not in ('brushed_metal','turned_metal') or shape not in LOBE or has_finish:
            raise ValueError('Select the second response only on a bare directional finish')
        if not isinstance(out['evidence'],str) or not out['evidence'].strip():
            raise ValueError('Describe strong narrow and broad reflection in the comparable sample')
        if metal and (shape,metal) not in {('aluminium_sheet','Al'),('copper_sheet','Cu'),('satin_steel','Fe')}:
            raise ValueError('Metal does not match this finish. Use an artist-tinted directional finish instead')
        fit=_table('fitted')['items'][LOBE[shape]]
        lobe=fit['conductor']
        if any(a>=b for a,b in zip(lobe['dual_error_stops'],lobe['single_error_stops'])):raise ValueError('Prefer a single surface response')
        out.update(matching=LOBE[shape],measurement=fit['source'],result=lobe)
        o.setdefault('anisotropy',lobe['dual'][1])
    elif not metal:raise ValueError('Empty optics request')
    return color,out

def apply(m,info):
    """Mix two *alternative* local slope populations, never add two reflective lobes."""
    ng=m.node_tree
    out=next(n for n in ng.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
    principal=out.inputs['Surface'].links[0].from_node
    if principal.type!='BSDF_PRINCIPLED':raise RuntimeError('Expected exposed substrate')
    full=info['implementation']=='effective eta/k'
    old=principal.inputs
    record=info['optical_source']
    def carry(k,u,dst):
        if old[k].is_linked:ng.links.new(old[k].links[0].from_socket,dst.inputs[u])
        elif k not in ('Normal','Tangent'):dst.inputs[u].default_value=old[k].default_value
    def new(y):
        bs=ng.nodes.new('ShaderNodeBsdfMetallic')
        bs.location=(145,y);bs.width=255
        bs.distribution='MULTI_GGX'
        if full:
            bs.fresnel_type='PHYSICAL_CONDUCTOR'
            for key,field in [('IOR','eta'),('Extinction','k')]:
                bs.inputs[key].default_value=record[field]
                if max(abs(a-b) for a,b in zip(bs.inputs[key].default_value,record[field]))>.0001:
                    raise RuntimeError('Optical values were clipped. Check target Blender version')
        else:
            bs.fresnel_type='F82'
            carry('Base Color','Base Color',bs)
        for k,u in [('Tangent','Tangent'),('Normal','Normal'),('Anisotropic','Anisotropy'),
                    ('Anisotropic Rotation','Rotation'),('Roughness','Roughness')]:carry(k,u,bs)
        return bs
    if full or info['shape']:
        bs=new(410)
        bs.label=(info['metal'] or 'Sample')+' / working finish'
        signal=bs.outputs[0]
        if info['shape']:
            p,an,_,_,q,wide,weight=info['result']['dual']
            other=new(-135)
            other.label='Broader population / same metal'
            shift=ng.nodes.new('ShaderNodeMath');shift.operation='ADD';shift.use_clamp=True
            shift.label='Common gloss shift';shift.location=(-69,-204)
            pin=bs.inputs['Roughness']
            if pin.is_linked:ng.links.new(pin.links[0].from_socket,shift.inputs[0])
            else:shift.inputs[0].default_value=pin.default_value
            shift.inputs[1].default_value=q-p
            ng.links.new(shift.outputs[0],other.inputs['Roughness'])
            other.inputs['Anisotropy'].default_value=wide
            mix=ng.nodes.new('ShaderNodeMixShader');mix.label='Area weights / no extra energy'
            mix.location=(486,225);mix.inputs[0].default_value=1.-weight
            ng.links.new(signal,mix.inputs[1]);ng.links.new(other.outputs[0],mix.inputs[2])
            signal=mix.outputs[0]
        out.location=(815,255)
        ng.links.new(signal,out.inputs[0]);ng.nodes.remove(principal)
    m['lizi_optics']=json.dumps(info,ensure_ascii=False)
