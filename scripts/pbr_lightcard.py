"""Optional, scene-relative reflection strips for look development in Blender / Cycles.

Dimensions, position and target are in scene units. Coordinates are world-space.
This does not change the world, existing lights, exposure, camera or materials.
"""
from math import radians, isfinite
import bpy
from mathutils import Vector, Quaternion


def reflection_center(point, normal, eye, distance):
    """First placement guess for a specular highlight on a visible surface.

    All arguments must share a coordinate system. Use a world-space shading
    normal (inverse transpose for non-uniform transforms) facing the camera.
    For an orthographic view supply point + world_direction_to_camera as eye.
    This does not test occlusion, refraction or the angular extent of a source.
    """
    p, n = Vector(point), Vector(normal)
    v = Vector(eye)-p
    if (n.length < 1e-10 or v.length < 1e-10 or distance <= 0
            or not all(map(isfinite, [*p, *n, *v, distance]))):
        raise ValueError("Supply a world normal, eye and positive distance")
    n.normalize()
    v.normalize()
    if v.dot(n) <= 0:
        raise ValueError("Expected a visible outward-facing normal")
    return p + (2.0 * n.dot(v) * n - v) * distance


def reflection_strip(name, center, target, width, height, strength, *,
                     roll=0.0, tint=(1., 1., 1.), peak=.68, feather=.17,
                     collection=None, illuminate=True, camera_visible=False,
                     transmission_visible=False, density=None):
    """Make one feathered emitter. The width axis runs along the strip.

    Peak and feather are fractions across height and along each end. Strength
    is shader emission, not lux or watts. Keep the source outside the subject.
    illuminate=False isolates glossy response for diagnosis (artistic light linking).
    """
    if density is not None and (illuminate or not 0<float(density)<=1):
        raise ValueError("Use density 0..1 with illuminate=False, on a private studio only")
    axis = Vector(target) - Vector(center)
    if (axis.length < 1e-8 or not 0 < peak < 1 or not 0 < feather < .5
            or len(tint) != 3 or min(tint) < 0 or strength < 0
            or min(width, height) <= 0 or not all(map(isfinite, [
                *center, *target, *tint, width, height, roll, strength]))):
        raise ValueError("Check strip dimensions, target, tint and ramp fractions")
    w, h = width / 2., height / 2.
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-w,-h,0), (w,-h,0), (w,h,0), (-w,h,0)], [], [(0,1,2,3)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    (collection if collection is not None else bpy.context.scene.collection).objects.link(obj)
    obj.location = center
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = axis.to_track_quat('Z','Y') @ Quaternion((0,0,1), radians(roll))
    obj.visible_camera = camera_visible
    obj.visible_shadow = False
    obj.visible_diffuse = illuminate
    obj.visible_transmission = transmission_visible
    obj.visible_volume_scatter = illuminate
    obj['lizi_lookdev_source'] = True

    mat = bpy.data.materials.new(name)
    mesh.materials.append(mat)
    nt = mat.node_tree
    nt.nodes.clear()
    def new(kind,x,y):
        n = nt.nodes.new('ShaderNode'+kind)
        n.location = (x,y)
        return n
    coord = new('TexCoord',-950,0)
    sep = new('SeparateXYZ',-740,0)
    nt.links.new(coord.outputs['Generated'],sep.inputs[0])
    def ramp(source, stops, y):
        node = new('ValToRGB',-520,y)
        cr = node.color_ramp
        cr.interpolation = 'EASE'
        cr.elements[1].color = (0.,0.,0.,1.)
        for x in stops:
            cr.elements.new(x).color = (1.,1.,1.,1.)
        nt.links.new(source,node.inputs[0])
        return node.outputs['Color']
    end = ramp(sep.outputs['X'],(feather,1.-feather),180)
    rise = ramp(sep.outputs['Y'],(peak,),-110)
    mix = new('Math',-190,0)
    mix.operation = 'MULTIPLY'
    nt.links.new(end,mix.inputs[0])
    nt.links.new(rise,mix.inputs[1])
    # Suppress emission behind the strip.
    geo = new('NewGeometry',-180,-230)
    scale = new('Math',30,-200)
    scale.operation = 'MULTIPLY_ADD'
    nt.links.new(geo.outputs['Backfacing'],scale.inputs[0])
    scale.inputs[1].default_value = -strength
    scale.inputs[2].default_value = strength
    total = new('Math',240,0)
    total.operation = 'MULTIPLY'
    nt.links.new(mix.outputs[0],total.inputs[0])
    nt.links.new(scale.outputs[0],total.inputs[1])
    emit = new('Emission',440,0)
    emit.inputs['Color'].default_value = (*tint,1)
    nt.links.new(total.outputs[0],emit.inputs['Strength'])
    output = new('OutputMaterial',660,0)
    if density is None:
        nt.links.new(emit.outputs[0],output.inputs['Surface'])
    else:
        # Feather the visibility as well as the luminance. A black strip can then
        # subtract smoothly from a bright floor reflection without printing a rectangle.
        factor=new('Math',295,-340)
        factor.operation='MULTIPLY'
        factor.inputs[1].default_value=density
        nt.links.new(mix.outputs[0],factor.inputs[0])
        clear=new('BsdfTransparent',490,-235)
        blend=new('MixShader',758,0)
        nt.links.new(factor.outputs[0],blend.inputs[0])
        nt.links.new(clear.outputs[0],blend.inputs[1])
        nt.links.new(emit.outputs[0],blend.inputs[2])
        output.location=(990,0)
        nt.links.new(blend.outputs[0],output.inputs['Surface'])
    return obj
