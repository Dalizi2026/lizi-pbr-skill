"""Surface-local contact marks. All distances in metres, centre in local Blender units."""
import math


# Maximum change in roughness at T3 and strength=1. Starting points, not measurements.
RESPONSE = {
    "stone": (0.047, -0.019), "metal": (0.065, -0.032), "coating": (0.042, -0.024),
    "glass": (0.022, 0.012), "plastic": (-0.040, -0.040),
    "rubber": (-0.024, -0.024), "leather": (-0.046, -0.046),
    "fabric": (0.035, 0.035), "wood": (-0.030, -0.030),
}
TRACKS = {"slide", "insert", "pivot", "wipe", "drag"}
PATCHES = {"touch", "grip", "press", "rest"}
HARD = {"metal", "glass", "coating", "stone"}


def surface_kind(family, variant, profile, coat):
    if family == "leather_fabric":
        return "leather" if "leather" in variant else "fabric"
    if profile == "none":
        return None
    if family == "rubber_road_water" or "rubber" in variant:
        return "rubber"
    if family == "automotive_paint" or any(k in variant for k in ("enamel", "lacquer", "painted", "powder_coat", "crinkle", "wrinkle")):
        return "coating"
    if profile == "glass_sleek":
        return "glass"
    if coat > 0.0 and profile in ("metal_linear", "car_swirl", "wood_varnish"):
        return "coating"
    return {"metal_linear": "metal", "wood_varnish": "wood", "plastic_scuff": "plastic",
            "leather_scuff": "leather", "fabric_wear": "fabric", "car_swirl": "coating"}.get(profile)


def _num(v):
    x = float(v)
    if not math.isfinite(x):
        raise ValueError("Non-finite contact parameter")
    return x


def _vec(v, unit=False):
    if not isinstance(v, (tuple, list)) or len(v) != 3:
        raise ValueError("Expected local XYZ triple")
    xyz = [_num(x) for x in v]
    length = math.hypot(*xyz)
    if unit and length < 1e-8:
        raise ValueError("Zero contact vector")
    return [x / length for x in xyz] if unit else xyz


def anchor_on_mesh(obj, center, direction, *, max_distance_m, expected_normal=None, slot=None, include_face=False):
    """Project a candidate point and motion onto the evaluated target. No mesh writes."""
    import bpy
    from mathutils import Vector
    if obj is None or obj.type != "MESH" or not 0 < max_distance_m:
        raise ValueError("Provide a mesh and a positive search distance")
    point = Vector(_vec(center))
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    ok, hit, normal, face = mesh.closest_point_on_mesh(point)
    if not ok or face < 0:
        raise ValueError("No local surface. Check target object.")
    distance = (mesh.matrix_world.to_3x3() @ (point-hit)).length * bpy.context.scene.unit_settings.scale_length
    if distance > max_distance_m:
        raise ValueError(f"Nearest face at {distance:.6g} m outside contact tolerance.")
    if slot is not None and mesh.data.polygons[face].material_index != slot:
        raise ValueError("Nearest face has a different material slot.")
    if expected_normal is not None and normal.dot(Vector(_vec(expected_normal,True))) < .65:
        raise ValueError("Nearest face points away. Check the other side or a neighbouring part.")
    axis = Vector(_vec(direction,True))
    tangent = axis - axis.dot(normal)*normal
    if tangent.length < .1:
        raise ValueError("Motion is head-on. Use a pressure patch along the contact surface.")
    result=dict(center=list(hit), normal=list(normal), direction=list(tangent.normalized()))
    if include_face:result['face']=int(face)
    return result


def plan_contacts(zones, kind, tier, part_size, strength=None):
    """Validate before touching the material. Unsupported wear stays off and is reported."""
    result = {"surface": kind, "zones": [], "notes": [], "tier": tier}
    notes = result["notes"]
    if not tier or not kind:
        if zones:
            notes.append("Wear disabled by T0 or protected surface")
        return result
    if not zones and tier >= 1:
        notes.append("No verified contact. No use marks generated.")
    for i, raw in enumerate(zones):
        if not isinstance(raw, dict):
            raise ValueError(f"wear_zones[{i}] must be an object")
        z = dict(raw)
        typ = z.get("zone_type")
        if typ not in ("contact_track", "contact_patch", "hotspot_sphere", "proximity_part"):
            notes.append(f"Zone {i}: broad or unrecognised mask skipped. Specify a contact.")
            continue
        if z.get("effect") in ("edge_chip_metal", "crevice_dust_grime"):
            notes.append(f"Zone {i}: chipping/dirt requires a separate evidenced layer. Skipped.")
            continue
        track = typ == "contact_track"
        if typ in ("contact_track", "contact_patch"):
            action = z.get("action")
            if action not in (TRACKS if track else PATCHES):
                raise ValueError(f"Zone {i}: specify a valid contact action")
            if not str(z.get("evidence") or "").strip():
                raise ValueError(f"Zone {i}: describe the contacting part or observed mark")
            z["center"] = _vec(z.get("center"))
            z["normal"] = _vec(z.get("normal"), True)
            z["direction"] = _vec(z.get("direction"), True)
            if abs(sum(a*b for a,b in zip(z["normal"], z["direction"]))) > 0.1:
                raise ValueError(f"Zone {i}: direction must be tangent to the surface")
            length, width = _num(z["length_m"]), _num(z["width_m"])
            depth = _num(z.get("depth_m", min(0.0005, width * 0.5)))
            radius = _num(z.get("radius_m", 0))
            if not 0 < width <= length <= part_size or not 0 < depth <= length:
                raise ValueError(f"Zone {i}: check metric footprint and part_size_m")
            if action == "pivot":
                if radius <= 0 or length > radius * 1.5:
                    raise ValueError(f"Zone {i}: use a short pivot segment with its real radius")
            elif radius:
                raise ValueError(f"Zone {i}: radius_m only applies to pivot")
            z.update(length_m=length, width_m=width, depth_m=depth, radius_m=radius)
            if track and kind not in HARD:
                notes.append(f"Zone {i}: use a contact_patch for {kind}. Hard track skipped.")
                continue
            if track and width > min(0.00025, length * 0.15):
                raise ValueError(f"Zone {i}: oversized scratch. Use a patch for broad contact.")
        elif typ == "hotspot_sphere":
            z["center"] = _vec(z.get("center"))
            if not z.get("use_object_space",False):
                notes.append(f"Zone {i}: world-space hotspot. Check motion or use a local contact_patch.")
            r = z.get("radius_xyz", z.get("radius"))
            radii = _vec(r) if isinstance(r, (list, tuple)) else [_num(r)] * 3
            if min(radii) <= 0:
                raise ValueError(f"Zone {i}: invalid radius")
        elif not z.get("source_objects") or _num(z.get("max_dist_m", 0)) <= 0:
            raise ValueError(f"Zone {i}: proximity needs source_objects and max_dist_m")
        if not track and z.get("effect") == "linear_scratches":
            notes.append(f"Zone {i}: no motion path. Using local gloss only.")
        weight = max(0, min(1, _num(z.get("strength", 0.6))))
        if track and strength is not None:
            weight *= max(0, min(1, _num(strength)))
        if weight:
            z.update(effect="contact_trace", strength=weight, channel="track" if track else "patch")
            result["zones"].append(z)
    return result


def build_footprint(nt, z, index, parent, metres_per_unit):
    """Bounded path in a moving object's tangent plane. No generated coordinates or random angle."""
    prefix = f"Contact_{index}_"

    def node(typ, label, x, y):
        n = nt.nodes.new("ShaderNode" + typ)
        n.label = prefix + label
        n.parent = parent
        n.location = (x, y - 1700 - index * 1550)
        return n

    def feed(socket, value):
        if hasattr(value, "node"):
            nt.links.new(value, socket)
        else:
            socket.default_value = value

    def vmath(op, a, b, label, x, y):
        n = node("VectorMath", label, x, y)
        n.operation = op
        feed(n.inputs[0], a)
        if b is not None:
            feed(n.inputs[1], b)
        return n.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]

    def scalar(op, a, b, label, x, y):
        n = node("Math", label, x, y)
        n.operation = op
        feed(n.inputs[0], a)
        if b is not None:
            feed(n.inputs[1], b)
        return n.outputs[0]

    def transform(v, kind, y):
        n = node("VectorTransform", kind, -2920, y)
        n.vector_type = kind
        n.convert_from, n.convert_to = "OBJECT", "WORLD"
        feed(n.inputs[0], v)
        return n.outputs[0]

    def falloff(distance, inner, outer, label, x, y):
        n = node("MapRange", label, x, y)
        n.interpolation_type, n.clamp = "SMOOTHERSTEP", True
        for j, v in enumerate([distance, inner, outer, 1.0, 0.0]):
            feed(n.inputs[j], v)
        return n.outputs["Result"]

    # Difference first, then metric world vectors. Handles rotation and nonuniform object scale.
    pos = node("TexCoord", "Local", -3370, 0).outputs["Object"]
    diff = vmath("SUBTRACT", pos, z["center"], "Offset", -3140, 0)
    rel = transform(diff, "VECTOR", 0)
    nrm = vmath("NORMALIZE", transform(z["normal"], "NORMAL", -380), None, "N", -2710, -380)
    side = vmath("CROSS_PRODUCT", nrm, transform(z["direction"], "VECTOR", -700), "Cross", -2500, -700)
    side = vmath("NORMALIZE", side, None, "B", -2290, -700)
    along = vmath("CROSS_PRODUCT", side, nrm, "T", -2070, -200)
    u = vmath("DOT_PRODUCT", rel, along, "Along", -1850, 0)
    v = vmath("DOT_PRODUCT", rel, side, "Across", -1850, -340)
    h = vmath("DOT_PRODUCT", rel, nrm, "Depth", -1850, -750)
    geo = node("NewGeometry", "Surface", -2250, -1010)
    facing = vmath("DOT_PRODUCT", geo.outputs["True Normal"], nrm, "Facing", -1850, -1040)
    # All distances below are in Blender world units.
    length, width, depth, radius = (z[k] / metres_per_unit for k in ("length_m","width_m","depth_m","radius_m"))
    ua = scalar("ABSOLUTE", u, None, "AbsAlong", -1610, 0)
    end = falloff(ua, length * (0.29 if z["channel"] == "track" else 0.08), length/2, "EndFade", -770, 0)
    if radius:
        # Signed arc distance to centre (0,r), discard the opposite side of the circle.
        dy = scalar("SUBTRACT", v, radius, "Pivot", -1650, -370)
        a = scalar("MULTIPLY", u, u, "U2", -1450, -140)
        b = scalar("MULTIPLY", dy, dy, "V2", -1450, -420)
        d = scalar("ADD", a, b, "Distance2", -1240, -310)
        d = scalar("SQRT", d, None, "Radius", -1040, -310)
        v = scalar("SUBTRACT", d, radius, "ArcOffset", -830, -310)
        near = scalar("LESS_THAN", dy, 0.0, "NearArc", -1020, -610)
        end = scalar("MULTIPLY", end, near, "ArcEnd", -510, 0)
    band = falloff(scalar("ABSOLUTE", v, None, "AbsAcross", -610, -360), 0, width/2, "Band", -380, -350)
    skin = falloff(scalar("ABSOLUTE", h, None, "AbsDepth", -1090, -870), depth/4, depth, "DepthFade", -780, -890)
    front = falloff(facing, 0.92, 0.60, "Front", -770, -1240)
    visible = scalar("MULTIPLY", skin, front, "SurfaceGate", -400, -900)
    mask = scalar("MULTIPLY", band, end, "Path", -145, -60)
    return scalar("MULTIPLY", mask, visible, "Footprint", 55, -460)
