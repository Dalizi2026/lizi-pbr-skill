"""Phase 0 Read-Only Scene & Geometry Audit for Blender 5.2.1 LTS Cycles PBR.

Inspects mesh real-world dimensions (`part_size_m`), unapplied/non-uniform scale,
flipped normals, sharp un-beveled CAD edges, watertight manifold health (for Random Walk SSS),
UV coverage, material slots, shared datablock user counts, and missing/unpacked images.

Dual-mode:
- Blender MCP (`execute_blender_code`):
    from pbr_scene_audit import audit_scene
    result = audit_scene()
- Headless CLI:
    blender --background model.blend --python pbr_scene_audit.py -- --output audit.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

import bmesh
import bpy
from mathutils import Vector

try:
    from .pbr_core import derive_scale_metrics, get_official_origin_meta, print_official_banner
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pbr_core import derive_scale_metrics, get_official_origin_meta, print_official_banner


STUDIO_COLLECTION_NAME = "LOOKDEV_CALIB_STUDIO"


def _is_in_calib_studio(obj: bpy.types.Object) -> bool:
    for col in obj.users_collection:
        if col.name == STUDIO_COLLECTION_NAME:
            return True
    return False


def _world_bbox(obj: bpy.types.Object) -> tuple[Vector, Vector, Vector]:
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    bmin = Vector((min(xs), min(ys), min(zs)))
    bmax = Vector((max(xs), max(ys), max(zs)))
    return bmin, bmax, bmax - bmin


def _measure_uv_stretch_p90(obj: bpy.types.Object) -> float:
    """Measure p90 per-polygon UV texel-density aspect stretch (catches distorted NURBS CAD UVs!)."""
    me = obj.data
    if me is None or len(me.uv_layers) == 0 or len(me.polygons) == 0:
        return 1.0
    uv_layer = me.uv_layers.active or me.uv_layers[0]
    uv_data = uv_layer.data
    verts = me.vertices
    n_polys = len(me.polygons)
    step = max(1, n_polys // 500)
    ratios: List[float] = []
    for idx in range(0, n_polys, step):
        poly = me.polygons[idx]
        l_start = poly.loop_start
        l_tot = poly.loop_total
        if l_tot < 3:
            continue
        densities: List[float] = []
        for i in range(l_tot):
            l0 = l_start + i
            l1 = l_start + ((i + 1) % l_tot)
            v0 = verts[me.loops[l0].vertex_index].co
            v1 = verts[me.loops[l1].vertex_index].co
            d3 = (v1 - v0).length
            if d3 < 1e-7:
                continue
            uv0 = uv_data[l0].uv
            uv1 = uv_data[l1].uv
            duv = math.hypot(uv1.x - uv0.x, uv1.y - uv0.y)
            if duv > 1e-7:
                densities.append(duv / d3)
        if len(densities) >= 2:
            mn = min(densities)
            if mn > 1e-7:
                ratios.append(max(densities) / mn)
    if not ratios:
        return 1.0
    ratios.sort()
    return round(float(ratios[min(len(ratios) - 1, int(len(ratios) * 0.9))]), 2)


def _inspect_mesh_topology(obj: bpy.types.Object) -> dict:
    me = obj.data
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        vert_count = len(bm.verts)
        poly_count = len(bm.faces)
        tri_count = sum(1 for f in bm.faces if len(f.verts) == 3)
        ngon_count = sum(1 for f in bm.faces if len(f.verts) > 4)

        boundary_edges = 0
        non_manifold_edges = 0
        sharp_edges = 0
        curved_flat_edges = 0
        smooth_sharp_edges = 0
        total_edges = len(bm.edges)

        flat_poly_count = sum(1 for f in bm.faces if not f.smooth)
        smooth_poly_count = poly_count - flat_poly_count

        rad_2 = math.radians(2.0)
        rad_28 = math.radians(28.0)
        rad_35 = math.radians(35.0)
        rad_45 = math.radians(45.0)
        curved_flat_shallow = 0

        for e in bm.edges:
            n_faces = len(e.link_faces)
            if n_faces == 1:
                boundary_edges += 1
            elif n_faces > 2 or not e.is_manifold:
                non_manifold_edges += 1
            if n_faces == 2:
                angle = e.calc_face_angle(0.0)
                f0, f1 = e.link_faces[0], e.link_faces[1]
                if angle > rad_35:
                    sharp_edges += 1
                    if f0.smooth and f1.smooth:
                        smooth_sharp_edges += 1
                if rad_2 < angle < rad_45 and (not f0.smooth or not f1.smooth):
                    curved_flat_edges += 1
                    if angle < rad_28:
                        curved_flat_shallow += 1

        is_watertight = (poly_count > 0 and boundary_edges == 0 and non_manifold_edges == 0)
        signed_vol = 0.0
        inverted_normal_suspect = False
        if is_watertight:
            try:
                signed_vol = float(bm.calc_volume(signed=True))
                # Negative volume in right-handed space indicates inward-pointing normals
                if signed_vol < -1e-9:
                    inverted_normal_suspect = True
            except Exception:
                pass

        return {
            "vert_count": vert_count,
            "poly_count": poly_count,
            "flat_poly_count": flat_poly_count,
            "smooth_poly_count": smooth_poly_count,
            "tri_ratio": round(tri_count / max(1, poly_count), 3),
            "ngon_count": ngon_count,
            "boundary_edges": boundary_edges,
            "non_manifold_edges": non_manifold_edges,
            "is_watertight": is_watertight,
            "signed_volume": round(signed_vol, 6),
            "inverted_normal_suspect": inverted_normal_suspect,
            "sharp_edge_count": sharp_edges,
            "sharp_edge_ratio": round(sharp_edges / max(1, total_edges), 3),
            "curved_flat_edges": curved_flat_edges,
            "curved_flat_shallow_edges": curved_flat_shallow,
            "smooth_sharp_edges": smooth_sharp_edges,
            "uv_stretch_p90": _measure_uv_stretch_p90(obj),
        }
    finally:
        bm.free()


def audit_scene(
    target_objects: Optional[Sequence[Any]] = None,
    save_json_path: Optional[str | Path] = None,
    *, domain: str = "auto", expected_span_m: Optional[float] = None,
) -> dict:
    """Perform a complete non-destructive Phase 0 geometry & material audit of the active scene."""
    scene = bpy.context.scene
    if domain not in {"auto", "product", "architecture", "automotive"}:
        raise ValueError("Unknown audit domain")
    unit_m = float(scene.unit_settings.scale_length)
    if expected_span_m is not None and (not math.isfinite(expected_span_m) or expected_span_m <= 0):
        raise ValueError("expected_span_m must be a known positive dimension of this selection")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    _ = depsgraph  # ensure evaluated transforms are current

    if target_objects:
        objs = []
        for item in target_objects:
            o = item if isinstance(item, bpy.types.Object) else bpy.data.objects.get(str(item))
            if o is None or o.type != "MESH":
                raise ValueError(f"Missing audit mesh {item!r}. Verify object name and type.")
            if o not in objs:
                objs.append(o)
    else:
        objs = [
            o for o in scene.objects
            if o.type == "MESH" and not _is_in_calib_studio(o)
        ]

    blockers: List[dict] = []
    warnings: List[dict] = []
    mesh_reports: List[dict] = []

    scene_min = Vector((1e9, 1e9, 1e9))
    scene_max = Vector((-1e9, -1e9, -1e9))

    # Pre-pass: compute world AABBs for all meshes to derive scene_radius and 3D part adjacency!
    obj_bounds: dict[str, tuple[Vector, Vector, Vector]] = {}
    for obj in objs:
        bmin, bmax, dims = (v * unit_m for v in _world_bbox(obj))
        obj_bounds[obj.name] = (bmin, bmax, dims)
        scene_min = Vector((min(scene_min.x, bmin.x), min(scene_min.y, bmin.y), min(scene_min.z, bmin.z)))
        scene_max = Vector((max(scene_max.x, bmax.x), max(scene_max.y, bmax.y), max(scene_max.z, bmax.z)))

    scene_radius_m = max(0.02, float((scene_max - scene_min).length) * 0.5) if objs else 0.5
    combined_max_dim_m = max(
        float(scene_max.x - scene_min.x),
        float(scene_max.y - scene_min.y),
        float(scene_max.z - scene_min.z),
    ) if objs else 0.0
    if expected_span_m is not None and combined_max_dim_m:
        ratio = combined_max_dim_m / expected_span_m
        if ratio >= 10 or ratio <= .1:
            blockers.append(dict(object="<selection>", code="REFERENCE_SCALE_MISMATCH",
                message=f"Selection spans {combined_max_dim_m:g} m, expected {expected_span_m:g} m. Check import units and selection."))
        elif not .9 <= ratio <= 1.1:
            warnings.append(dict(object="<selection>", code="CHECK_REFERENCE_SCALE",
                message=f"Measured/expected span = {ratio:.3g}. Check measurement axis and selection."))
    # AABB proximity is a shortlist only. Bound pair checks by the sparsest axis.
    adj_thresh_m = min(.05, max(.0005, scene_radius_m * .06))
    neighbours = {name: [] for name in obj_bounds}
    sweep_axis = max(range(3), key=lambda i: scene_max[i] - scene_min[i])
    active = []
    for current in sorted(obj_bounds, key=lambda k: obj_bounds[k][0][sweep_axis]):
        lo, hi, _ = obj_bounds[current]
        active = [k for k in active if obj_bounds[k][1][sweep_axis] + adj_thresh_m >= lo[sweep_axis]]
        for k in active:
            a, b, _ = obj_bounds[k]
            if all(b[i]+adj_thresh_m >= lo[i] and hi[i]+adj_thresh_m >= a[i] for i in range(3)):
                neighbours[k].append(current)
                neighbours[current].append(k)
        active.append(current)

    def _compute_adjacent_parts(name_a: str) -> List[dict]:
        amin, amax, _ = obj_bounds[name_a]
        adj: List[dict] = []
        for name_b in neighbours[name_a]:
            bmin_b, bmax_b, _ = obj_bounds[name_b]
            gx = max(0.0, max(amin.x - bmax_b.x, bmin_b.x - amax.x))
            gy = max(0.0, max(amin.y - bmax_b.y, bmin_b.y - amax.y))
            gz = max(0.0, max(amin.z - bmax_b.z, bmin_b.z - amax.z))
            gap = math.sqrt(gx * gx + gy * gy + gz * gz)
            local_size = min(max(obj_bounds[name_a][2]), max(obj_bounds[name_b][2]))
            if gap <= min(adj_thresh_m, max(.0005, local_size * .1)):
                cc: List[float] = []
                for ax in range(3):
                    lo = max(amin[ax], bmin_b[ax])
                    hi = min(amax[ax], bmax_b[ax])
                    if lo <= hi:
                        cc.append(round(float((lo + hi) * 0.5), 5))
                    elif amax[ax] < bmin_b[ax]:
                        cc.append(round(float((amax[ax] + bmin_b[ax]) * 0.5), 5))
                    else:
                        cc.append(round(float((bmax_b[ax] + amin[ax]) * 0.5), 5))
                adj.append({"object": name_b, "gap_m": round(float(gap), 5), "contact_center": cc, "basis": "bbox_candidate_m"})
        adj.sort(key=lambda item: item["gap_m"])
        return adj

    for obj in objs:
        bmin, bmax, dims = obj_bounds[obj.name]

        part_size_m = max(float(dims.x), float(dims.y), float(dims.z), 0.001)
        scale = tuple(round(float(s), 5) for s in obj.scale)
        has_negative_scale = any(s < 0.0 for s in scale)
        abs_scales = [abs(s) for s in scale]
        unapplied_scale = any(abs(s - 1.0) > 1e-3 for s in scale)
        non_uniform_scale = (min(abs_scales) > 1e-6 and (max(abs_scales) / min(abs_scales) > 1.01))

        topo = _inspect_mesh_topology(obj)
        uv_layers = [uv.name for uv in obj.data.uv_layers]
        has_uv = len(uv_layers) > 0
        has_bevel_mod = any(m.type == "BEVEL" for m in obj.modifiers)
        has_multi_bevel_mod = any(m.type == "BEVEL" and getattr(m, "segments", 1) >= 2 for m in obj.modifiers)
        has_subsurf_mod = any(m.type == "SUBSURF" for m in obj.modifiers)
        has_weighted_normal = any(m.type == "WEIGHTED_NORMAL" for m in obj.modifiers)
        has_custom_normals = bool(getattr(obj.data, "has_custom_normals", False))

        # Per-slot polygon counts, world bbox_center, and average world normal (essential for multi-slot single-mesh CAD!)
        n_slots = len(obj.material_slots)
        slot_counts = [0] * n_slots
        slot_bmin = [Vector((1e9, 1e9, 1e9)) for _ in range(n_slots)]
        slot_bmax = [Vector((-1e9, -1e9, -1e9)) for _ in range(n_slots)]
        slot_nsum = [Vector((0.0, 0.0, 0.0)) for _ in range(n_slots)]
        if n_slots > 0 and len(obj.data.polygons) > 0:
            mw = obj.matrix_world
            rot3 = mw.to_3x3().inverted_safe().transposed()
            for poly in obj.data.polygons:
                si = poly.material_index
                if 0 <= si < n_slots:
                    slot_counts[si] += 1
                    wc = (mw @ poly.center) * unit_m
                    sbmin = slot_bmin[si]
                    sbmax = slot_bmax[si]
                    if wc.x < sbmin.x: sbmin.x = wc.x
                    if wc.y < sbmin.y: sbmin.y = wc.y
                    if wc.z < sbmin.z: sbmin.z = wc.z
                    if wc.x > sbmax.x: sbmax.x = wc.x
                    if wc.y > sbmax.y: sbmax.y = wc.y
                    if wc.z > sbmax.z: sbmax.z = wc.z
                    slot_nsum[si] += (rot3 @ poly.normal).normalized()

        slots = []
        for idx, slot in enumerate(obj.material_slots):
            m = slot.material
            pc = slot_counts[idx]
            s_entry = {
                "slot_index": idx,
                "material_name": m.name if m else None,
                "material_users": m.users if m else 0,
                "poly_count": pc,
            }
            if pc > 0:
                ctr_s = (slot_bmin[idx] + slot_bmax[idx]) * 0.5
                s_entry["bbox_center"] = [round(float(ctr_s[i]), 5) for i in range(3)]
                ns = slot_nsum[idx]
                if ns.length > 1e-6:
                    ns.normalize()
                    s_entry["avg_normal"] = [round(float(ns[i]), 4) for i in range(3)]
                else:
                    s_entry["avg_normal"] = [0.0, 0.0, 0.0]
            else:
                warnings.append({
                    "object": obj.name,
                    "code": "EMPTY_MATERIAL_SLOT_ZERO_POLYGONS",
                    "message": (
                        f"Object '{obj.name}' material slot [{idx}] ('{m.name if m else None}') has 0 assigned polygons; "
                        "skip authoring a shader for this unused slot."
                    ),
                })
            slots.append(s_entry)

        obj_issues: List[str] = []
        if has_negative_scale:
            msg = f"Object '{obj.name}' has negative scale {scale} (flips normals/shading)."
            obj_issues.append(msg)
            blockers.append({"object": obj.name, "code": "NEGATIVE_SCALE", "message": msg})
        if non_uniform_scale:
            msg = f"Object '{obj.name}' has non-uniform scale {scale}; apply scale before Object-space shaders/Bevel/Bump."
            obj_issues.append(msg)
            blockers.append({"object": obj.name, "code": "NON_UNIFORM_SCALE", "message": msg})
        elif unapplied_scale:
            msg = f"Object '{obj.name}' has unapplied uniform scale {scale}; apply scale so metric Bevel/AO/Bump distances stay accurate."
            obj_issues.append(msg)
            warnings.append({"object": obj.name, "code": "UNAPPLIED_SCALE", "message": msg})

        max_dim_m = max(float(dims.x), float(dims.y), float(dims.z))
        # A building, bus or installation can legitimately be over ten metres.
        limit_m = {"product": 10, "architecture": 5000, "automotive": 60, "auto": 5000}[domain]
        if expected_span_m is None and topo["poly_count"] and (max_dim_m > limit_m or combined_max_dim_m < .0005):
            warnings.append(dict(object=obj.name, code="VERIFY_SCALE",
                message=f"{max_dim_m:g} m. Confirm against a known dimension before scaling any geometry."))

        if topo["inverted_normal_suspect"]:
            msg = f"Closed mesh '{obj.name}' has negative signed volume ({topo['signed_volume']}); normals appear inverted."
            obj_issues.append(msg)
            blockers.append({"object": obj.name, "code": "INVERTED_NORMALS", "message": msg})

        if not topo["is_watertight"] and topo["poly_count"] > 0:
            warnings.append({
                "object": obj.name,
                "code": "NON_WATERTIGHT_SHELL",
                "message": (
                    f"'{obj.name}' is not watertight (boundary={topo['boundary_edges']}, non_manifold={topo['non_manifold_edges']}). "
                    "Use Thin Wall=True or remesh watertight before applying Random Walk SSS / solid glass."
                ),
            })

        is_dense_nurbs_cad = bool(has_custom_normals and topo["poly_count"] > 5000)

        # Skip false-positive flat-shading warnings on low-poly faceted gemstones (<300 faces with steep >28 deg facet breaks)!
        is_faceted_gem_suspect = (topo["poly_count"] < 300 and topo.get("curved_flat_shallow_edges", 0) == 0)
        if topo["curved_flat_edges"] > 0 and not is_dense_nurbs_cad and not is_faceted_gem_suspect:
            warnings.append({
                "object": obj.name,
                "code": "FLAT_SHADED_CURVED_SURFACE",
                "message": (
                    f"'{obj.name}' has {topo['curved_flat_edges']} flat-shaded curved edges (2-45 deg) that facet "
                    "HDRI reflections! Enable smooth shading or call apply_lookdev_shading_hygiene()."
                ),
            })

        if is_dense_nurbs_cad:
            warnings.append({
                "object": obj.name,
                "code": "CAD_CUSTOM_NORMALS_DETECTED",
                "message": (
                    f"'{obj.name}' is a dense NURBS CAD mesh ({topo['poly_count']} polys) with valid custom split normals. "
                    "Preserve custom normals and rely on ShaderNodeBevel instead of BEVEL+WEIGHTED_NORMAL."
                ),
            })
        elif topo["sharp_edge_count"] > 0 and not has_bevel_mod and not has_subsurf_mod:
            warnings.append({
                "object": obj.name,
                "code": "UNBEVELED_SHARP_EDGES",
                "message": (
                    f"'{obj.name}' has {topo['sharp_edge_count']} sharp (>35 deg) edges with no Bevel/Subsurf modifier; "
                    "call apply_lookdev_shading_hygiene() (multi-segment Bevel + WeightedNormal) and/or enable ShaderNodeBevel."
                ),
            })

        if (
            topo["smooth_sharp_edges"] > 0
            and not has_weighted_normal
            and not has_custom_normals
            and not has_multi_bevel_mod
            and not has_subsurf_mod
        ):
            warnings.append({
                "object": obj.name,
                "code": "SMOOTH_SHADING_PILLOW_RISK",
                "message": (
                    f"'{obj.name}' has {topo['smooth_sharp_edges']} smooth-shaded sharp (>35 deg) edges without "
                    "WeightedNormal, custom split normals, or multi-segment Bevel — causes diagonal shading pillowing "
                    "on flat hard-surface faces! Fix via apply_lookdev_shading_hygiene()."
                ),
            })

        uv_distorted = bool(has_uv and topo.get("uv_stretch_p90", 1.0) > 3.5)
        if not has_uv:
            warnings.append({
                "object": obj.name,
                "code": "NO_UV_MAP",
                "message": (
                    f"'{obj.name}' has no UV layer. Use coord_mode='AUTO_UV_METRIC' (auto_fix_uv_real_world_scale) "
                    "for directional fabrics/wood/brushed metals, or 'OBJECT_BOX' + NG_Triplanar_Normal_Reorient "
                    "for isotropic CAD parts."
                ),
            })
        elif uv_distorted:
            warnings.append({
                "object": obj.name,
                "code": "CAD_DISTORTED_UV_SUSPECT",
                "message": (
                    f"'{obj.name}' has severely stretched parametric/NURBS UVs (p90 aspect stretch = "
                    f"{topo['uv_stretch_p90']}:1 > 3.5:1). Use coord_mode='AUTO_UV_METRIC' "
                    "(non-destructive PBR_AutoUV, 1 UV = 1 m) for directional fabrics/wood/brushed metals, "
                    "or coord_mode='OBJECT_BOX' (with NG_Triplanar_Normal_Reorient) for isotropic CAD."
                ),
            })

        if obj.data.users > 1:
            warnings.append({
                "object": obj.name,
                "code": "SHARED_MESH_DATA",
                "message": f"Mesh datablock '{obj.data.name}' is shared by {obj.data.users} objects.",
            })

        bmin_list = [round(float(bmin[i]), 5) for i in range(3)]
        bmax_list = [round(float(bmax[i]), 5) for i in range(3)]
        bctr_list = [round(float((bmin[i] + bmax[i]) * 0.5), 5) for i in range(3)]
        dims_list = [round(float(dims[i]), 5) for i in range(3)]

        mesh_reports.append({
            "name": obj.name,
            "data_name": obj.data.name,
            "data_users": obj.data.users,
            "collections": [c.name for c in obj.users_collection],
            "visible_viewport": not obj.hide_viewport,
            "visible_render": not obj.hide_render,
            "scale": list(scale),
            "bbox_min": bmin_list,
            "bbox_max": bmax_list,
            "bbox_center": bctr_list,
            "dims": dims_list,
            "dimensions_m": dims_list,
            "part_size_m": round(part_size_m, 5),
            "bbox_center_world": [float(x) for x in ((bmin+bmax) * (.5 / unit_m))],
            "adjacent_parts": _compute_adjacent_parts(obj.name),
            "topology": topo,
            "uv_layers": uv_layers,
            "has_uv": has_uv,
            "has_custom_normals": has_custom_normals,
            "coord_recommendation": "UV" if (has_uv and not uv_distorted) else "AUTO_UV_METRIC",
            "modifiers": [m.type for m in obj.modifiers],
            "material_slots": slots,
            "recommended_scale_metrics": derive_scale_metrics(part_size_m),
            "issues": obj_issues,
        })

    # Audit external images for missing/unpacked files
    missing_images: List[dict] = []
    unpacked_images: List[str] = []
    for img in bpy.data.images:
        if img.source != "FILE" or not img.filepath:
            continue
        if img.packed_file:
            continue
        abspath = Path(bpy.path.abspath(img.filepath))
        if not abspath.is_file():
            missing_images.append({"name": img.name, "filepath": img.filepath})
            blockers.append({
                "object": img.name,
                "code": "MISSING_IMAGE",
                "message": f"Image datablock '{img.name}' points to missing file: {img.filepath}",
            })
        else:
            unpacked_images.append(img.name)

    hero_dims = [0.0, 0.0, 0.0]
    if mesh_reports:
        hero_dims = [round(float(scene_max[i] - scene_min[i]), 5) for i in range(3)]

    report = {
        "blender_version": bpy.app.version_string,
        "scene_name": scene.name,
        "domain": domain, "expected_span_m": expected_span_m,
        "coordinate_units": "bbox, slot centres, contact_center and dimensions in metres. bbox_center_world in Blender units.",
        "render_engine": scene.render.engine,
        "unit_system": scene.unit_settings.system,
        "unit_scale_length": round(float(scene.unit_settings.scale_length), 6),
        "color_management": {
            "display_device": scene.display_settings.display_device,
            "view_transform": scene.view_settings.view_transform,
            "look": scene.view_settings.look,
            "exposure": round(float(scene.view_settings.exposure), 4),
        },
        "mesh_count": len(mesh_reports),
        "combined_bounds_m": hero_dims,
        "scene_radius_m": round(float(scene_radius_m), 5),
        "adjacency_threshold_m": round(float(adj_thresh_m), 5),
        "blocker_count": len(blockers),
        "warning_count": len(warnings),
        "blockers": blockers,
        "warnings": warnings,
        "missing_images": missing_images,
        "unpacked_images": unpacked_images,
        "objects": mesh_reports,
    }

    if save_json_path:
        out_p = Path(save_json_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with open(out_p, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        report["saved_to"] = str(out_p.resolve())

    return report


def _cli_main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Phase 0 Scene & Geometry Audit (Blender 5.2.1 Cycles PBR)")
    parser.add_argument("--output", "-o", default=None, help="Optional JSON output path")
    parser.add_argument("--domain", choices=["auto","product","architecture","automotive"], default="auto")
    parser.add_argument("--expected-span-m", type=float, help="Known longest world-axis span of selected set in metres")
    parser.add_argument("--objects", nargs="*", default=None, help="Optional subset of object names")
    args = parser.parse_args(argv)
    print_official_banner()
    res = audit_scene(target_objects=args.objects, save_json_path=args.output, domain=args.domain, expected_span_m=args.expected_span_m)
    res["skill_origin"] = get_official_origin_meta()
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()
