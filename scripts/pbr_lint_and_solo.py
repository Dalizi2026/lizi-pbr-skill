"""Phase 5 Automated Cycles 5.2.1 Physical Linter, Non-Destructive Solo Mask Renderer,
4-Camera Calibration Suite Renderer & `SUB 3C` Lighting Handoff Generator.

Dual-mode: callable from Blender MCP (`execute_blender_code`) AND headless CLI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import bpy

try:
    from .pbr_calib_studio import CALIB_CAM_NAMES, switch_calib_camera
    from .pbr_core import (
        OFFICIAL_FREE_NOTICE,
        OFFICIAL_REPO_URL,
        OFFICIAL_DOUYIN,
        GpuCyclesMutex,
        add_node,
        get_official_origin_meta,
        print_official_banner,
        sock_by_id,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pbr_calib_studio import CALIB_CAM_NAMES, switch_calib_camera
    from pbr_core import (
        OFFICIAL_FREE_NOTICE,
        OFFICIAL_REPO_URL,
        OFFICIAL_DOUYIN,
        GpuCyclesMutex,
        add_node,
        get_official_origin_meta,
        print_official_banner,
        sock_by_id,
    )


DATA_INPUT_NAMES = {
    "Roughness", "Metallic", "Normal", "Coat Normal", "Coat Roughness",
    "Sheen Roughness", "Height", "Alpha", "Anisotropic", "Anisotropic Rotation",
    "Rotation", "Specular IOR Level", "Scale", "Distance", "Factor", "Fac",
}


# ---------------------------------------------------------------------------
# 1. Automated Cycles 5.2.1 Physical & API Linter
# ---------------------------------------------------------------------------

def _parse_mat_meta(mat: bpy.types.Material) -> dict:
    raw = mat.get("_pbr_spec_json")
    if not raw:
        return {}
    try:
        return json.loads(str(raw))
    except Exception:
        return {}


def _is_directional_material_meta(mat: bpy.types.Material) -> bool:
    meta = _parse_mat_meta(mat)
    fam = str(meta.get("family", "")).lower()
    var = str(meta.get("variant", "")).lower()
    if fam == "leather_fabric" and "leather" not in var:
        return True
    if fam == "architecture_mineral_wood" and any(k in var for k in ("wood", "plywood", "ply_", "walnut", "oak", "birch", "rosewood")):
        return True
    if fam == "automotive_paint" and "carbon" in var:
        return True
    if fam in ("precision_metal", "electronics_backplate") and any(k in var for k in ("brush", "cnc", "perlage", "sunburst", "radial")):
        return True
    return False


def _is_crinkle_material_meta(mat: bpy.types.Material) -> bool:
    meta = _parse_mat_meta(mat)
    var = str(meta.get("variant", "")).lower()
    return ("crinkle" in var) or ("wrinkle" in var)


def _is_optical_baffle_meta(mat: bpy.types.Material) -> bool:
    meta = _parse_mat_meta(mat)
    var = str(meta.get("variant", "")).lower()
    nm = mat.name.lower()
    return any(k in var or k in nm for k in ("baffle", "optical_black", "lens_shroud"))


def _classify_anti_cg_flags(mat: bpy.types.Material) -> dict:
    """Classify material semantic tags for v2.1.0 automated Anti-CG guardrails."""
    meta = _parse_mat_meta(mat)
    fam = str(meta.get("family", "")).lower()
    var = str(meta.get("variant", "")).lower()
    sprof = str(meta.get("scratch_profile", "")).lower()
    nm = mat.name.lower()
    combined = f"{var} {nm}"

    is_hardwood = (
        (fam == "architecture_mineral_wood" or "wood" in combined or "walnut" in combined or "rosewood" in combined)
        and any(k in combined for k in ("wood", "walnut", "oak", "birch", "rosewood", "mahogany", "hardwood", "plywood"))
        and not ("plywood_edge" in combined or "ply_edge" in combined)
    )
    is_dark_abs = (
        fam not in ("packaging_decal", "stylized_commercial_pbr", "leather_fabric", "architecture_mineral_wood")
        and (sprof == "plastic_scuff" or any(k in combined for k in ("abs", "plastic", "polymer", "molded")))
        and any(k in combined for k in ("dark", "black", "charcoal", "graphite", "usb"))
    )
    is_ceramic = (
        any(k in combined for k in ("stoneware", "ceramic", "wabi", "pottery", "clay", "terracotta", "vase", "porcelain"))
    )
    is_carbon = any(k in combined for k in ("carbon", "twill", "cf_"))
    is_leather = any(
        k in combined for k in (
            "leather", "vulcanite", "leatherette", "togo", "pebble", "calf",
            "hide", "nappa", "aniline", "bridle", "saddle", "harness", "strap",
        )
    )
    is_mineral_stone = any(k in combined for k in ("marble", "travertine", "stone", "granite", "ceramic"))
    is_organic_stone_leather = is_leather or is_mineral_stone
    is_marble_travertine = any(k in combined for k in ("marble", "travertine"))
    return {
        "is_directional": _is_directional_material_meta(mat),
        "is_hardwood": is_hardwood,
        "is_dark_abs": is_dark_abs,
        "is_ceramic": is_ceramic,
        "is_carbon": is_carbon,
        "is_leather": is_leather,
        "is_mineral_stone": is_mineral_stone,
        "is_organic_stone_leather": is_organic_stone_leather,
        "is_marble_travertine": is_marble_travertine,
    }


def _voronoi_has_coord_warp(vor_node: Any) -> bool:
    """Return True if Voronoi Vector input traces upstream to any procedural/image perturbation node."""
    vec_in = sock_by_id(vor_node.inputs, "Vector")
    if not vec_in.is_linked:
        return False
    direct_src = vec_in.links[0].from_node
    if direct_src.bl_idname in ("ShaderNodeTexCoord", "ShaderNodeNewGeometry"):
        return False
    visited = set()
    queue = [direct_src]
    while queue:
        cur = queue.pop(0)
        if cur in visited:
            continue
        visited.add(cur)
        st = cur.bl_idname
        if st in (
            "ShaderNodeTexNoise", "ShaderNodeTexVoronoi", "ShaderNodeTexWave",
            "ShaderNodeTexImage", "ShaderNodeTexMusgrave", "ShaderNodeTexGabor",
            "ShaderNodeGroup",
        ):
            return True
        if st in ("ShaderNodeTexCoord", "ShaderNodeNewGeometry", "NodeGroupInput"):
            continue
        for inp in cur.inputs:
            if inp.is_linked:
                queue.append(inp.links[0].from_node)
    return False


def _voronoi_reaches_sink_unrounded(vor_node: Any) -> bool:
    """Return True if Voronoi outputs reach Bump/BSDF/Displacement without passing through a rounding/shaping node."""
    rounding_types = {"ShaderNodeMapRange", "ShaderNodeValToRGB", "ShaderNodeFloatCurve", "ShaderNodeGroup"}
    sink_types = {"ShaderNodeBump", "ShaderNodeBsdfPrincipled", "ShaderNodeBsdfMetallic", "ShaderNodeDisplacement"}
    queue = [vor_node]
    visited = {vor_node}
    while queue:
        cur = queue.pop(0)
        for out_s in cur.outputs:
            for lk in out_s.links:
                dst = lk.to_node
                if dst in visited:
                    continue
                st = dst.bl_idname
                if st in rounding_types:
                    continue
                if st == "ShaderNodeMath" and getattr(dst, "operation", "") in ("POWER", "SMOOTH_MIN", "SMOOTH_MAX", "SQRT"):
                    continue
                if st in sink_types:
                    return True
                visited.add(dst)
                queue.append(dst)
    return False


def _bump_upstream_high_scale_voronoi(bump_node: Any, min_scale: float = 100.0) -> Optional[Tuple[str, float]]:
    """Return `(voronoi_name, scale)` if Bump.Height traces upstream to a Voronoi with unlinked Scale >= min_scale."""
    h_in = sock_by_id(bump_node.inputs, "Height")
    if not h_in.is_linked:
        return None
    visited = set()
    queue = [h_in.links[0].from_node]
    while queue:
        cur = queue.pop(0)
        if cur in visited:
            continue
        visited.add(cur)
        if cur.bl_idname == "ShaderNodeTexVoronoi":
            sc_s = sock_by_id(cur.inputs, "Scale")
            if not sc_s.is_linked and float(sc_s.default_value) >= min_scale:
                return cur.name, float(sc_s.default_value)
            continue
        if cur.bl_idname in ("ShaderNodeTexCoord", "ShaderNodeNewGeometry", "NodeGroupInput"):
            continue
        for inp in cur.inputs:
            if inp.is_linked:
                queue.append(inp.links[0].from_node)
    return None


def _get_narrow_leather_part_widths(mat_name: str) -> List[Tuple[str, float, bool]]:
    """Return `[(obj_name, narrow_width_m, is_curved_strap_tag), ...]` for mesh objects assigned `mat_name`."""
    from mathutils import Vector

    mat = bpy.data.materials.get(mat_name)
    if mat is None:
        return []
    out: List[Tuple[str, float, bool]] = []
    strap_tags = ("strap", "watch_band", "watchband", "belt", "band", "harness", "lanyard", "trim")
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        if not any(slot.material == mat for slot in obj.material_slots):
            continue
        if not obj.bound_box:
            continue
        pts = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        d_min, d_mid, d_max = sorted(
            max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3)
        )
        # Straight narrow strip/strap/watch-band/trim: distinguish flat strap thickness (<5mm) from actual strip width (5..45mm)
        if 0.005 <= d_min < 0.045:
            out.append((obj.name, d_min, False))
        elif d_min < 0.005 and 0.005 <= d_mid < 0.045:
            out.append((obj.name, d_mid, False))
        elif 0.002 < d_min < 0.005 and d_mid < 0.005:
            out.append((obj.name, d_min, False))
        elif any(k in f"{obj.name} {mat_name}".lower() for k in strap_tags):
            # Curved 3D strap loop whose global bbox wraps the whole arc (d_min >= 45mm)
            out.append((obj.name, 0.011, True))
    return out


def _check_leather_grain_vs_part_width(
    mat_name: str,
    node_name: str,
    grain_scale: float,
    warnings: List[dict],
) -> None:
    """Warn `LEATHER_GRAIN_TOO_COARSE_FOR_PART` if narrow strap/band/trim has < 10 grain cells across its width."""
    narrow_parts = _get_narrow_leather_part_widths(mat_name)
    for obj_name, width_m, is_curved_strap in narrow_parts:
        if is_curved_strap:
            # For curved 3D strap loops (global bbox > 45mm), flag coarse grain (< 950 -> >1.05mm cells across ~10-18mm strap)
            if grain_scale < 950.0:
                warnings.append({
                    "material": mat_name, "node": node_name, "code": "LEATHER_GRAIN_TOO_COARSE_FOR_PART",
                    "message": (
                        f"Strap/band object '{obj_name}' uses coarse leather Grain Scale={grain_scale:.0f} "
                        f"(~{1000.0/max(1.0, grain_scale):.2f}mm cells). Narrow straps/watch bands/belts need "
                        "NG_LeatherGrain_Smooth (Scale 1400–2400, 0.03–0.07mm) or a real 2K scan via pf.fetch_scan()."
                    ),
                })
        else:
            cells_across = width_m * grain_scale
            if cells_across < 10.0:
                warnings.append({
                    "material": mat_name, "node": node_name, "code": "LEATHER_GRAIN_TOO_COARSE_FOR_PART",
                    "message": (
                        f"Narrow leather part '{obj_name}' (width={width_m*1000.0:.2f}mm) with Grain Scale={grain_scale:.0f} "
                        f"fits only {cells_across:.1f} cells across (<10 cells — looks warty/oversized!). "
                        "Use NG_LeatherGrain_Smooth (Scale 1400–2400, 0.03–0.07mm) or a real 2K scan via pf.fetch_scan()."
                    ),
                })


def _coat_normal_has_surface_bump(coat_n_sock: Any) -> tuple[bool, str]:
    """Return `(is_bumped_violation, reason)` if `Coat Normal` carries weave/image/coarse bump.

    Exempts:
    - Unlinked `Coat Normal`
    - Pure geometric `ShaderNodeBevel` or `NG_CAD_Curvature_AO_Mask` (`Bevel Normal`)
    - Ultra-fine orange-peel `ShaderNodeBump` driven ONLY by `ShaderNodeTexNoise` with `Distance <= 0.000015 m`
    """
    if not coat_n_sock.is_linked:
        return False, ""
    visited = set()
    queue = [coat_n_sock.links[0]]
    while queue:
        lk = queue.pop(0)
        src = lk.from_node
        src_sock = lk.from_socket
        if src in visited:
            continue
        visited.add(src)
        st = src.bl_idname
        if st == "ShaderNodeBevel":
            continue
        if st == "ShaderNodeGroup":
            gname = src.node_tree.name if src.node_tree else ""
            if gname == "NG_CAD_Curvature_AO_Mask" and src_sock.name == "Bevel Normal":
                continue
            if "carbon" in gname.lower() or "weave" in gname.lower() or "normal" in gname.lower():
                return True, f"NodeGroup '{gname}' wired into Coat Normal"
            # Recurse group inputs if passthrough; otherwise flag unknown normal modifier
            return True, f"NodeGroup '{gname}' wired into Coat Normal"
        if st == "ShaderNodeNormalMap":
            return True, f"NormalMap '{src.name}' wired into Coat Normal"
        if st in ("ShaderNodeTexImage", "ShaderNodeTexChecker", "ShaderNodeTexBrick", "ShaderNodeTexWave", "ShaderNodeTexVoronoi"):
            return True, f"Pattern texture '{src.name}' ({st}) wired into Coat Normal"
        if st == "ShaderNodeBump":
            dist_s = sock_by_id(src.inputs, "Distance")
            h_s = sock_by_id(src.inputs, "Height")
            if dist_s.is_linked or float(dist_s.default_value) > 0.000015:
                d_txt = "linked" if dist_s.is_linked else f"{float(dist_s.default_value):.6f}m"
                return True, f"Bump '{src.name}' Distance={d_txt} (> 15 um) wired into Coat Normal"
            if h_s.is_linked:
                h_src = h_s.links[0].from_node
                if h_src.bl_idname != "ShaderNodeTexNoise":
                    return True, f"Bump '{src.name}' driven by {h_src.bl_idname} (not pure micro orange-peel TexNoise)"
            # Also inspect chained Normal input
            n_in = sock_by_id(src.inputs, "Normal")
            if n_in.is_linked:
                queue.append(n_in.links[0])
            continue
        # Follow vector/normal combiners upstream
        for inp in src.inputs:
            if inp.is_linked:
                queue.append(inp.links[0])
    return False, ""


def _resolve_thinfilm_nm_and_ior(bsdf_node: Any) -> tuple[Optional[float], float]:
    """Extract effective `(thickness_nm, tf_ior)` from Principled BSDF or BsdfGlass."""
    tf_s = sock_by_id(bsdf_node.inputs, "Thin Film Thickness")
    tf_ior_s = sock_by_id(bsdf_node.inputs, "Thin Film IOR")
    tf_ior = float(tf_ior_s.default_value) if not tf_ior_s.is_linked else 1.33
    if not tf_s.is_linked:
        val = float(tf_s.default_value)
        return (val if val > 10.0 else None), tf_ior
    src = tf_s.links[0].from_node
    if src.bl_idname == "ShaderNodeGroup" and src.node_tree and src.node_tree.name == "NG_ThinFilm_Angle_NM":
        lo = float(src.inputs["Min NM"].default_value) if "Min NM" in src.inputs and not src.inputs["Min NM"].is_linked else None
        hi = float(src.inputs["Max NM"].default_value) if "Max NM" in src.inputs and not src.inputs["Max NM"].is_linked else None
        if lo is not None and hi is not None:
            avg = 0.5 * (lo + hi)
            return (avg if avg > 10.0 else None), tf_ior
    return None, tf_ior


def _walk_tree_and_lint(
    nt: bpy.types.NodeTree,
    mat_name: str,
    errors: List[dict],
    warnings: List[dict],
    info_notes: List[dict],
    strict_albedo_floor: float,
    visited_groups: set,
    is_subgroup: bool = False,
    check_packed: bool = False,
    is_directional_mat: bool = False,
    anti_cg_flags: Optional[dict] = None,
) -> None:
    flags = anti_cg_flags or {}
    is_hardwood = bool(flags.get("is_hardwood", False)) and not is_subgroup
    is_dark_abs = bool(flags.get("is_dark_abs", False)) and not is_subgroup
    is_ceramic = bool(flags.get("is_ceramic", False)) and not is_subgroup
    is_carbon = bool(flags.get("is_carbon", False)) and not is_subgroup
    is_leather = bool(flags.get("is_leather", False))
    is_mineral_stone = bool(flags.get("is_mineral_stone", False))
    is_organic_stone_leather = bool(flags.get("is_organic_stone_leather", False))
    is_marble_travertine = bool(flags.get("is_marble_travertine", False))

    has_srgb_albedo_image = False
    if is_hardwood:
        for n_scan in nt.nodes:
            if n_scan.bl_idname == "ShaderNodeTexImage" and n_scan.image is not None:
                if n_scan.image.colorspace_settings.name in ("sRGB", "Linear Rec.709", "scene_linear"):
                    has_srgb_albedo_image = True
                    break

    for node in nt.nodes:
        ntype = node.bl_idname

        # 1. Forbidden Cycles 5.2.1 nodes
        if ntype == "ShaderNodeShaderToRGB":
            errors.append({
                "material": mat_name, "node": node.name, "code": "BANNED_SHADER_TO_RGB",
                "message": "ShaderNodeShaderToRGB is broken in Cycles (silently outputs flat white).",
            })
        elif ntype == "ShaderNodeBsdfGlossy":
            errors.append({
                "material": mat_name, "node": node.name, "code": "REMOVED_BSDF_GLOSSY",
                "message": "ShaderNodeBsdfGlossy was removed in Blender 5.2.1 (use ShaderNodeBsdfAnisotropic or BsdfMetallic).",
            })
        elif ntype == "ShaderNodeMixRGB":
            errors.append({
                "material": mat_name, "node": node.name, "code": "REMOVED_MIX_RGB",
                "message": "ShaderNodeMixRGB was removed in Blender 5.2.1 (use ShaderNodeMix with data_type='RGBA' via add_mix()).",
            })

        # 2. Recurse into ShaderNodeGroup sub-trees (+ v1.2 directional Voronoi anti-tile ban + v1.3 diamond dispersion boost check!)
        if ntype == "ShaderNodeGroup" and node.node_tree is not None:
            if is_directional_mat and node.node_tree.name == "NG_AntiTile_VoronoiUV":
                errors.append({
                    "material": mat_name, "node": node.name, "code": "DIRECTIONAL_VORONOI_ANTITILE_BANNED",
                    "message": (
                        "NG_AntiTile_VoronoiUV random-rotation cells are STRICTLY BANNED on directional fabrics, "
                        "wood grain, carbon twill, and brushed metals (breaks weave/grain continuity into square patches)."
                    ),
                })
            if node.node_tree.name == "NG_Dispersion_Glass_RGB" and "Dispersion Boost" in node.inputs:
                db_s = node.inputs["Dispersion Boost"]
                if not db_s.is_linked and float(db_s.default_value) > 1.35:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "DIAMOND_DISPERSION_BOOST_HIGH",
                        "message": (
                            f"NG_Dispersion_Glass_RGB Dispersion Boost={float(db_s.default_value):.2f} exceeds 1.35 "
                            "(use 1.0 for physically accurate 6-band Cauchy diamond fire without harsh RGB fringes)."
                        ),
                    })
            if node.node_tree.name in ("NG_LeatherGrain_Soft", "NG_LeatherGrain_Embossed", "NG_LeatherGrain_Smooth"):
                gs_s = node.inputs.get("Grain Scale")
                bd_s = node.inputs.get("Bump Distance mm")
                if gs_s is not None and not gs_s.is_linked:
                    gs_val = float(gs_s.default_value)
                    if not is_subgroup:
                        _check_leather_grain_vs_part_width(mat_name, node.name, gs_val, warnings)
                    if bd_s is not None and not bd_s.is_linked:
                        bd_mm = float(bd_s.default_value)
                        aspect = (bd_mm * 0.001) * gs_val
                        if aspect > 0.16:
                            pitch_mm = 1000.0 / max(1.0, gs_val)
                            warnings.append({
                                "material": mat_name, "node": node.name, "code": "LEATHER_BUMP_ASPECT_EXCESSIVE",
                                "message": (
                                    f"{node.node_tree.name} has Grain Scale={gs_val:.0f} (~{pitch_mm:.2f}mm pitch) with "
                                    f"Bump Distance={bd_mm:.3f}mm (relief-to-pitch aspect={aspect:.2f} > 0.16), causing "
                                    "spongy/warty lumps. Use NG_LeatherGrain_Embossed (0.08–0.14mm) for vulcanite, "
                                    "NG_LeatherGrain_Soft (0.10–0.18mm) for bags/sofas, or NG_LeatherGrain_Smooth (0.03–0.07mm) for straps."
                                ),
                            })
            gkey = (mat_name, node.node_tree.name)
            if gkey not in visited_groups:
                visited_groups.add(gkey)
                _walk_tree_and_lint(
                    node.node_tree, f"{mat_name}::{node.node_tree.name}",
                    errors, warnings, info_notes, strict_albedo_floor, visited_groups,
                    is_subgroup=True, check_packed=check_packed,
                    is_directional_mat=is_directional_mat,
                    anti_cg_flags=flags,
                )

        # 2b. Anti-CG Guardrail (b): Hardwood using procedural ShaderNodeTexWave without a scanned image texture!
        if is_hardwood and ntype == "ShaderNodeTexWave" and not has_srgb_albedo_image:
            warnings.append({
                "material": mat_name, "node": node.name, "code": "WOOD_PROCEDURAL_WAVE_CARTOON",
                "message": (
                    f"Hardwood material uses procedural ShaderNodeTexWave ('{node.name}') without a scanned "
                    "wood image texture. Review grain continuity and optionally pin a matching "
                    "`polyhaven_texture_id`."
                ),
            })

        # 2c. Anti-CG Guardrail (d): Unwarped raw TexVoronoi wired straight to ValToRGB on ceramic/stoneware!
        if is_ceramic and ntype == "ShaderNodeTexVoronoi":
            feeds_ramp = False
            for out_s in node.outputs:
                for lk in out_s.links:
                    if lk.to_node.bl_idname == "ShaderNodeValToRGB":
                        feeds_ramp = True
            if feeds_ramp:
                vec_in = sock_by_id(node.inputs, "Vector")
                is_warped = False
                if vec_in.is_linked:
                    v_src = vec_in.links[0].from_node.bl_idname
                    if v_src not in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeNewGeometry"):
                        is_warped = True
                if not is_warped:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "CERAMIC_UNWARPED_VORONOI_POLKADOTS",
                        "message": (
                            f"Ceramic/stoneware '{node.name}' wires unwarped TexVoronoi straight into ValToRGB "
                            "(produces uniform digital polka-dot measles!). Domain-warp coordinates with TexNoise "
                            "BEFORE Voronoi and gate specks by an organic cluster mask."
                        ),
                    })

        # 2d. v2.1.0 Anti-CG Guardrail: Sharp Voronoi DISTANCE_TO_EDGE on mineral/marble (always) or unwarped/unrounded leather!
        if is_organic_stone_leather and ntype == "ShaderNodeTexVoronoi":
            feat = getattr(node, "feature", "F1")
            if feat == "DISTANCE_TO_EDGE":
                if is_mineral_stone and not is_leather:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "VORONOI_SHARP_EDGE_ORGANIC",
                        "message": (
                            f"Mineral/stone material uses ShaderNodeTexVoronoi(feature='DISTANCE_TO_EDGE') ('{node.name}'), "
                            "creating sharp polygonal giraffe-cell artifacts. Use NG_NaturalMarble_Stratified "
                            "(domain-warped strata) or a real 2K scan via pf.fetch_scan()."
                        ),
                    })
                elif is_leather:
                    is_warped = _voronoi_has_coord_warp(node)
                    has_unrounded = _voronoi_reaches_sink_unrounded(node)
                    if (not is_warped) or has_unrounded:
                        reason = (
                            "unwarped coordinates" if not is_warped
                            else "feeds Bump/BSDF directly without MapRange/ColorRamp/Power rounding"
                        )
                        warnings.append({
                            "material": mat_name, "node": node.name, "code": "VORONOI_SHARP_EDGE_ORGANIC",
                            "message": (
                                f"Leather material uses raw ShaderNodeTexVoronoi(feature='DISTANCE_TO_EDGE') ('{node.name}') "
                                f"with {reason}, creating sharp polygonal cells. Use NG_LeatherGrain_Embossed "
                                "(scale-coupled warp + SMOOTHERSTEP/Power rounding at 0.08–0.14mm) or NG_LeatherGrain_Soft."
                            ),
                        })
            elif is_marble_travertine and feat == "F1":
                feeds_ramp = any(lk.to_node.bl_idname == "ShaderNodeValToRGB" for out_s in node.outputs for lk in out_s.links)
                is_warped = _voronoi_has_coord_warp(node)
                if feeds_ramp and not is_warped:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "VORONOI_SHARP_EDGE_ORGANIC",
                        "message": (
                            f"Marble/travertine '{node.name}' wires unwarped Voronoi F1 into ValToRGB (polygonal cells). "
                            "Use NG_NaturalMarble_Stratified or a real 2K scan via pf.fetch_scan()."
                        ),
                    })
        # 3. Box Projection -> Tangent-Space NormalMap corruption trap!
        if ntype == "ShaderNodeNormalMap" and node.space == "TANGENT":
            col_in = sock_by_id(node.inputs, "Color")
            if col_in.is_linked:
                src = col_in.links[0].from_node
                if src.bl_idname == "ShaderNodeTexImage" and src.projection == "BOX":
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "BOX_TO_TANGENT_NORMAL",
                        "message": (
                            f"TexImage('{src.name}', projection='BOX') wired directly into Tangent-Space "
                            "NormalMap corrupts normals! Use UV FLAT projection or NG_Triplanar_Normal_Reorient."
                        ),
                    })

        # 4. Image Texture colorspace & missing-file checks
        if ntype == "ShaderNodeTexImage":
            img = node.image
            if img is None:
                warnings.append({
                    "material": mat_name, "node": node.name, "code": "EMPTY_TEX_IMAGE",
                    "message": f"ShaderNodeTexImage '{node.name}' has no image assigned.",
                })
            else:
                if img.source == "FILE" and img.filepath and not img.packed_file:
                    abspath = Path(bpy.path.abspath(img.filepath))
                    if not abspath.is_file():
                        errors.append({
                            "material": mat_name, "node": node.name, "code": "MISSING_IMAGE_FILE",
                            "message": f"Missing image file '{img.filepath}' on '{img.name}'.",
                        })
                    elif check_packed:
                        warnings.append({
                            "material": mat_name, "node": node.name, "code": "UNPACKED_IMAGE",
                            "message": f"Image '{img.name}' is unpacked (run pack_all_with_fonts() before archiving).",
                        })

                # Check if image feeds any data socket (must be Non-Color!)
                feeds_data = False
                for out_s in node.outputs:
                    for lk in out_s.links:
                        to_node = lk.to_node
                        to_sock = lk.to_socket
                        if to_node.bl_idname in ("ShaderNodeNormalMap", "ShaderNodeBump", "ShaderNodeDisplacement"):
                            feeds_data = True
                        elif to_node.bl_idname == "ShaderNodeRGBToBW":
                            feeds_data = True
                        elif to_sock.name in DATA_INPUT_NAMES:
                            feeds_data = True
                if feeds_data and img.colorspace_settings.name not in ("Non-Color", "Linear Rec.709", "scene_linear"):
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "DATA_IMAGE_WRONG_COLORSPACE",
                        "message": (
                            f"Data texture '{img.name}' has colorspace '{img.colorspace_settings.name}' "
                            "instead of 'Non-Color'."
                        ),
                    })

                # Skill v1.3: 3D wear-breakup / chip-mask grunge textures MUST sample in 3D BOX space, NEVER 2D UV FLAT!
                tex_tag = f"{node.name} {node.label} {img.name}".lower()
                if any(k in tex_tag for k in ("edge_wear_grunge", "impact_chips_dents", "chip_breakup")):
                    if getattr(node, "projection", "FLAT") != "BOX":
                        errors.append({
                            "material": mat_name, "node": node.name, "code": "WEAR_BREAKUP_UV_SEAM_RISK",
                            "message": (
                                f"Wear/chip breakup texture '{node.name}' uses projection='{node.projection}' instead of 3D 'BOX' "
                                "(causes razor-straight UV-seam cuts on cylindrical/revolved meshes; sample in continuous 3D OBJECT_BOX)."
                            ),
                        })

                # Guardrail: Unmasked scratch/scuff texture wired directly to Bump/Roughness without contact/edge gate!
                if not is_subgroup and any(k in tex_tag for k in ("scratch", "scuff", "划痕", "刮痕", "擦痕", "刮花")):
                    q = [node]
                    seen_fwd = {node}
                    unguarded_target = None
                    while q and unguarded_target is None:
                        cur_n = q.pop(0)
                        for out_s in cur_n.outputs:
                            for lk in out_s.links:
                                dst_n = lk.to_node
                                if dst_n in seen_fwd:
                                    continue
                                # A 2-input MULTIPLY math/mix node or NodeGroup acts as a spatial/contact gate
                                if dst_n.bl_idname == "ShaderNodeMath" and dst_n.operation == "MULTIPLY":
                                    if sum(1 for inp in dst_n.inputs[:2] if inp.is_linked) >= 2:
                                        continue
                                if dst_n.bl_idname == "ShaderNodeMix" and dst_n.blend_type == "MULTIPLY":
                                    if sum(1 for inp in dst_n.inputs if inp.is_linked) >= 2:
                                        continue
                                if dst_n.bl_idname == "ShaderNodeGroup":
                                    continue
                                if dst_n.bl_idname in ("ShaderNodeBump", "ShaderNodeBsdfPrincipled", "ShaderNodeBsdfMetallic", "ShaderNodeDisplacement"):
                                    unguarded_target = f"{dst_n.name}.{lk.to_socket.name}"
                                    break
                                seen_fwd.add(dst_n)
                                q.append(dst_n)
                    if unguarded_target is not None:
                        warnings.append({
                            "material": mat_name, "node": node.name, "code": "UNMASKED_SCRATCH_TEXTURE",
                            "message": (
                                f"Scratch/scuff texture '{node.name}' reaches '{unguarded_target}' without a spatial/contact "
                                "MULTIPLY gate (risks physically wrong random scratches across sheltered surfaces; gate with pbr_wear)."
                            ),
                        })

        # 5. Bump Distance physical scale check (catches legacy 1.0m bug + Anti-CG dark ABS coarse bump check!)
        if ntype == "ShaderNodeBump":
            dist_sock = sock_by_id(node.inputs, "Distance")
            if not dist_sock.is_linked:
                dval = float(dist_sock.default_value)
                if dval > 0.01:
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "IMPLAUSIBLE_BUMP_DISTANCE",
                        "message": (
                            f"Bump '{node.name}' Distance={dval:.4f}m exceeds 0.01m (1 cm). "
                            "Use real metric micro-bump distances (0.00001–0.001m)."
                        ),
                    })
                elif is_dark_abs and dval > 0.00003 and "chip" not in node.name.lower() and "underlayer" not in node.name.lower():
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "DARK_ABS_BUMP_TOO_COARSE",
                        "message": (
                            f"Dark matte plastic/ABS Bump '{node.name}' Distance={dval:.6f}m exceeds 0.00003m (30 um), "
                            "risking coarse concrete/stucco texture. Clamp SPI D1/D2 mold grain & scuffs to 8–18 um."
                        ),
                    })
                elif is_leather and not is_subgroup:
                    hi_vor = _bump_upstream_high_scale_voronoi(node, min_scale=100.0)
                    if hi_vor is not None:
                        vname, vscale = hi_vor
                        aspect = dval * vscale
                        if aspect > 0.16:
                            warnings.append({
                                "material": mat_name, "node": node.name, "code": "LEATHER_BUMP_ASPECT_EXCESSIVE",
                                "message": (
                                    f"Leather Bump '{node.name}' Distance={dval*1000.0:.3f}mm fed by Voronoi '{vname}' "
                                    f"(Scale={vscale:.0f}, relief-to-pitch aspect={aspect:.2f} > 0.16) creates excessive "
                                    "spongy/warty lumps. Keep leather bump relief <= 16% of grain pitch."
                                ),
                            })
                        _check_leather_grain_vs_part_width(mat_name, vname, vscale, warnings)

        # 6. Displacement Midlevel centering check
        if ntype == "ShaderNodeDisplacement":
            mid_s = sock_by_id(node.inputs, "Midlevel")
            if not mid_s.is_linked and abs(float(mid_s.default_value) - 0.5) > 0.08:
                warnings.append({
                    "material": mat_name, "node": node.name, "code": "DISPLACEMENT_UNCENTERED",
                    "message": f"Displacement '{node.name}' Midlevel={mid_s.default_value:.3f} (recommended 0.5 for symmetric relief).",
                })

        # 7. Principled BSDF dielectric albedo physical bounds & Thin Film nanometer unit check
        if ntype == "ShaderNodeBsdfPrincipled" and not is_subgroup:
            met_s = sock_by_id(node.inputs, "Metallic")
            tr_s = sock_by_id(node.inputs, "Transmission Weight")
            bc_s = sock_by_id(node.inputs, "Base Color")
            em_s = sock_by_id(node.inputs, "Emission Strength")
            is_diel = (
                (not met_s.is_linked and float(met_s.default_value) < 0.1)
                and (not tr_s.is_linked and float(tr_s.default_value) < 0.5)
                and (not em_s.is_linked and float(em_s.default_value) < 0.1)
            )
            if is_diel and not bc_s.is_linked:
                rgb = [float(bc_s.default_value[i]) for i in range(3)]
                if max(rgb) > 0.855:
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "DIELECTRIC_ALBEDO_OUT_OF_BOUNDS",
                        "message": (
                            f"Dielectric Base Color {[round(x, 4) for x in rgb]} exceeds AgX physical upper bound 0.85."
                        ),
                    })
                elif max(rgb) < strict_albedo_floor:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "DIELECTRIC_ALBEDO_ZERO",
                        "message": (
                            f"Dielectric Base Color {[round(x, 4) for x in rgb]} is literal pitch zero (< {strict_albedo_floor}). "
                            "Use physically dark albedo >= 0.001 (optical black) to 0.015 (carbon-black rubber)."
                        ),
                    })
                elif is_dark_abs and max(rgb) > 0.09:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "DARK_ABS_ALBEDO_WASHED_OUT",
                        "message": (
                            f"Dark/black ABS Base Color {[round(x, 4) for x in rgb]} exceeds 0.09 linear "
                            "(looks washed-out mid-grey instead of deep charcoal 0.022–0.038 linear)."
                        ),
                    })
            elif is_diel and is_dark_abs and bc_s.is_linked:
                # Inspect Albedo_TwoTone_Mottle constant stops if wired from builder to catch washed-out dark ABS!
                for n_chk in nt.nodes:
                    if n_chk.bl_idname == "ShaderNodeMix" and n_chk.data_type == "RGBA" and n_chk.name == "Albedo_TwoTone_Mottle":
                        a_s = sock_by_id(n_chk.inputs, "A_Color")
                        b_s = sock_by_id(n_chk.inputs, "B_Color")
                        if not a_s.is_linked and not b_s.is_linked:
                            peak_c = max(max(a_s.default_value[:3]), max(b_s.default_value[:3]))
                            if peak_c > 0.09:
                                warnings.append({
                                    "material": mat_name, "node": n_chk.name, "code": "DARK_ABS_ALBEDO_WASHED_OUT",
                                    "message": (
                                        f"Dark/black ABS mottle peak linear Albedo ({peak_c:.4f}) exceeds 0.09 "
                                        "(keep dark molded ABS in deep charcoal 0.022–0.038 linear)."
                                    ),
                                })
                        break

            # Thin Film nanometer range trap check
            tf_s = sock_by_id(node.inputs, "Thin Film Thickness")
            if tf_s.is_linked:
                src_tf = tf_s.links[0].from_node
                if src_tf.bl_idname in ("ShaderNodeValToRGB", "ShaderNodeLayerWeight", "ShaderNodeFresnel"):
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "THIN_FILM_UNIT_TRAP",
                        "message": (
                            f"Thin Film Thickness driven directly by '{src_tf.bl_idname}' outputs 0–1 nm (invisible!). "
                            "Remap via MapRange / NG_ThinFilm_Angle_NM into 95–550 nm."
                        ),
                    })

            # v1.3 Guardrail: Optical Thin Film 560-640nm Green-Cancellation Magenta Trap!
            if (not tr_s.is_linked and float(tr_s.default_value) > 0.5) or tr_s.is_linked:
                tf_nm, tf_ior = _resolve_thinfilm_nm_and_ior(node)
                if tf_nm is not None:
                    cancel_nm = 4.0 * tf_ior * tf_nm
                    if 560.0 <= cancel_nm <= 640.0:
                        warnings.append({
                            "material": mat_name, "node": node.name, "code": "OPTICAL_THINFILM_MAGENTA_TRAP",
                            "message": (
                                f"Transmissive optical glass Thin Film ({tf_nm:.1f}nm @ IOR {tf_ior:.2f} -> 4*n*d={cancel_nm:.0f}nm) "
                                "cancels green and reflects garish pink/magenta! Use NG_OpticalLens_AR or emerald (85–95nm) / cool-blue (125–138nm)."
                            ),
                        })

            # v1.3 Guardrail: CARBON_COAT_NORMAL_BUMPED (ERROR) — real clearcoated carbon has a glass-flat resin topcoat!
            cw_s = sock_by_id(node.inputs, "Coat Weight")
            cr_s = sock_by_id(node.inputs, "Coat Roughness")
            cn_s = sock_by_id(node.inputs, "Coat Normal")
            has_coat = cw_s.is_linked or float(cw_s.default_value) > 0.1
            if is_carbon and has_coat and cn_s.is_linked:
                is_bumped, bump_reason = _coat_normal_has_surface_bump(cn_s)
                if is_bumped:
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "CARBON_COAT_NORMAL_BUMPED",
                        "message": (
                            f"Clearcoated carbon material wires weave/bump into Coat Normal ({bump_reason}). "
                            "Real carbon fiber clearcoat is glass-flat: keep Coat Normal unconnected (or pure Bevel Normal) "
                            "and put fiber weave strictly on Base Normal underneath (use NG_CarbonWeave_Clearcoat)."
                        ),
                    })

            # Guardrail: Hazy clearcoat check (detect over-rough clear coats on carbon and rims)
            nm_low = mat_name.lower()
            if not cw_s.is_linked and not cr_s.is_linked:
                cw_val = float(cw_s.default_value)
                cr_val = float(cr_s.default_value)
                is_gloss_coat_family = any(
                    k in nm_low for k in ("carbon", "automotive", "car_paint", "car", "auto", "paint", "gloss", "clearcoat", "lacquer", "piano", "shell", "ceramic", "glaze")
                )
                is_satin_exempt = any(
                    k in nm_low for k in ("satin", "matte", "frosted", "enamel", "wood", "leather", "stone", "ceramic", "skin", "organic", "rubber", "soft_touch", "fabric", "cloth", "linen", "suede")
                )
                if (cw_val >= 0.5 and cr_val > 0.08 and (is_gloss_coat_family or cw_val >= 0.85)) or (
                    cw_val >= 0.15 and cr_val > 0.14 and not is_satin_exempt
                ):
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "HAZY_CLEARCOAT_SUSPECT",
                        "message": (
                            f"Principled '{node.name}' has Coat Weight={cw_val:.2f} with hazy unlinked "
                            f"Coat Roughness={cr_val:.3f}. Real commercial clearcoat / 3K carbon resin sits at 0.015–0.05."
                        ),
                    })

            # v1.3 De-escalated Non-Blocking INFO: Partial Metallic (0.25..0.75) on uncoated raw materials
            if not met_s.is_linked:
                m_val = float(met_s.default_value)
                cw_unlinked_low = (not cw_s.is_linked) and float(cw_s.default_value) < 0.1
                is_partial_met_exempt = any(
                    k in nm_low for k in (
                        "enamel", "anodiz", "dial", "print", "ink", "barrel", "lid", "pearl", "carbon",
                        "paint", "coated", "patina", "oxide", "flake", "lacquer", "car", "velvet",
                        "ag_glass", "frosted_ag", "dust", "rust",
                    )
                )
                if cw_unlinked_low and 0.25 < m_val < 0.75 and not is_partial_met_exempt:
                    info_notes.append({
                        "material": mat_name, "node": node.name, "code": "PARTIAL_METALLIC_NONPHYSICAL",
                        "message": (
                            f"Principled '{node.name}' has partial Metallic={m_val:.3f} in (0.25, 0.75) without Coat. "
                            "Verify intentional (e.g., thin enamel/anodize/pad-print); raw bare metals use 1.0, dielectrics 0.0."
                        ),
                    })

            # Empirical Guardrail (#17/#19): Clear optical glass/lens too rough (>0.03 -> frosted fog!)
            r_s = sock_by_id(node.inputs, "Roughness")
            if not tr_s.is_linked and float(tr_s.default_value) > 0.5 and not r_s.is_linked:
                r_val = float(r_s.default_value)
                is_frosted_exempt = any(
                    k in nm_low for k in ("frosted", "matte", "ground", "opal", "ag_glass", "ag", "etched", "sandblast", "acrylic", "jar", "milk", "rough", "ice", "wax", "sss", "translucent", "cream", "balm", "agate", "jade")
                )
                if r_val > 0.03 and not is_frosted_exempt:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "OPTICAL_GLASS_TOO_ROUGH",
                        "message": (
                            f"Clear optical glass/lens '{node.name}' has Roughness={r_val:.3f} (>0.03, appears frosted/foggy). "
                            "Keep clear optics <=0.015 (or tag material 'frosted'/'ag_glass' if matte glass is intentional)."
                        ),
                    })

        # 7b. Thin Film nanometer range trap + clear BsdfGlass roughness check on BsdfGlass & BsdfMetallic
        if ntype in ("ShaderNodeBsdfGlass", "ShaderNodeBsdfMetallic") and not is_subgroup:
            tf_s = sock_by_id(node.inputs, "Thin Film Thickness")
            if tf_s.is_linked:
                src_tf = tf_s.links[0].from_node
                if src_tf.bl_idname in ("ShaderNodeValToRGB", "ShaderNodeLayerWeight", "ShaderNodeFresnel"):
                    errors.append({
                        "material": mat_name, "node": node.name, "code": "THIN_FILM_UNIT_TRAP",
                        "message": (
                            f"Thin Film Thickness driven directly by '{src_tf.bl_idname}' outputs 0–1 nm (invisible!). "
                            "Remap via MapRange / NG_ThinFilm_Angle_NM into 95–550 nm."
                        ),
                    })
            if ntype == "ShaderNodeBsdfGlass":
                tf_nm, tf_ior = _resolve_thinfilm_nm_and_ior(node)
                if tf_nm is not None:
                    cancel_nm = 4.0 * tf_ior * tf_nm
                    if 560.0 <= cancel_nm <= 640.0:
                        warnings.append({
                            "material": mat_name, "node": node.name, "code": "OPTICAL_THINFILM_MAGENTA_TRAP",
                            "message": (
                                f"BsdfGlass Thin Film ({tf_nm:.1f}nm @ IOR {tf_ior:.2f} -> 4*n*d={cancel_nm:.0f}nm) "
                                "cancels green and reflects garish pink/magenta! Use NG_OpticalLens_AR or emerald (85–95nm) / cool-blue (125–138nm)."
                            ),
                        })
                gr_s = sock_by_id(node.inputs, "Roughness")
                nm_low = mat_name.lower()
                is_frosted_exempt = any(
                    k in nm_low for k in ("frosted", "matte", "ground", "opal", "ag_glass", "ag", "etched", "sandblast", "acrylic", "jar", "milk", "rough", "ice", "wax")
                )
                if not gr_s.is_linked and float(gr_s.default_value) > 0.03 and not is_frosted_exempt:
                    warnings.append({
                        "material": mat_name, "node": node.name, "code": "OPTICAL_GLASS_TOO_ROUGH",
                        "message": (
                            f"BsdfGlass '{node.name}' has Roughness={float(gr_s.default_value):.3f} (>0.03, appears frosted/foggy). "
                            "Keep clear optical glass <=0.015."
                        ),
                    })

        # 8. Advisory WARNING on unlinked ShaderNodeMix.Factor_Float == 1.0 (5.2.1 default trap)
        if ntype == "ShaderNodeMix":
            fac_s = sock_by_id(node.inputs, "Factor_Float")
            if not fac_s.is_linked and abs(float(fac_s.default_value) - 1.0) < 1e-6:
                warnings.append({
                    "material": mat_name, "node": node.name, "code": "UNLINKED_MIX_FACTOR_ONE",
                    "message": (
                        f"ShaderNodeMix '{node.name}' has unlinked Factor_Float=1.0 (Blender 5.2.1 default) — "
                        "verify this override is intentional."
                    ),
                })


def lint_materials(
    material_names: Optional[Sequence[str]] = None,
    strict_albedo_floor: float = 0.0005,
    check_packed: bool = False,
    include_orphans: bool = False,
) -> dict:
    """Run automated Cycles 5.2.1 physical & API hygiene audit across target materials (v2.1.0).

    - `strict_albedo_floor=0.0005`: cleanly allows jet-black optical pupils (0.001), OLED (0.003),
      vulcanite leatherettes (0.003-0.012), and carbon-black tires (0.012-0.022) with 0E/0W!
    - `check_packed=False` (default): skips `UNPACKED_IMAGE` warnings during interactive lookdev
      (pass `check_packed=True` before final V3 archiving; missing files on disk ALWAYS error!).
    - `include_orphans=False` (default): skips zero-user orphan materials (e.g. unused imported `Default`).
    """
    if material_names:
        mats = [bpy.data.materials[n] for n in material_names if n in bpy.data.materials]
    else:
        scene_mats = {
            slot.material
            for obj in bpy.context.scene.objects
            if obj.type == "MESH"
            for slot in obj.material_slots
            if slot.material is not None
        }
        mats = [
            m for m in bpy.data.materials
            if not m.name.startswith("M_Calib_") and m.name != "Dots Stroke"
            and (include_orphans or (m in scene_mats) or ("_pbr_spec_json" in m))
        ]

    errors: List[dict] = []
    warnings: List[dict] = []
    info_notes: List[dict] = []
    checked: List[str] = []
    visited_groups: set = set()

    for mat in mats:
        checked.append(mat.name)
        for note in _parse_mat_meta(mat).get("evidence",{}).get("notes",[]):
            warnings.append(dict(material=mat.name, node=None, code="RESEARCH_REVIEW", message=note))
        for note in _parse_mat_meta(mat).get("contact_plan", {}).get("notes", []):
            warnings.append({"material": mat.name, "node": None, "code": "CONTACT_REVIEW", "message": note})
        if not mat.use_fake_user:
            warnings.append({
                "material": mat.name, "node": None, "code": "NO_FAKE_USER",
                "message": f"Material '{mat.name}' does not have use_fake_user=True.",
            })
        nt = mat.node_tree
        if nt is None:
            errors.append({
                "material": mat.name, "node": None, "code": "MISSING_NODE_TREE",
                "message": f"Material '{mat.name}' has no node_tree.",
            })
            continue
        mat_floor = float(strict_albedo_floor)
        acg_flags = _classify_anti_cg_flags(mat)
        _walk_tree_and_lint(
            nt, mat.name, errors, warnings, info_notes, mat_floor, visited_groups,
            check_packed=check_packed,
            is_directional_mat=acg_flags["is_directional"],
            anti_cg_flags=acg_flags,
        )
        # Empirical Guardrail (#17/#19): Scratch/abrasion bypass directly wired to Metallic without verified loss gate -> ERROR!
        try:
            if __package__:
                from . import pbr_wear as _pw
            else:
                import pbr_wear as _pw
            has_verified_loss_gate = any(bool(n.get("lizi_loss_basis")) for n in nt.nodes)
            w_rep = _pw.audit(mat)
            for item in w_rep.get("review", []):
                if str(item.get("sink", "")).endswith(".Metallic") and not has_verified_loss_gate:
                    errors.append({
                        "material": mat.name,
                        "node": item.get("node"),
                        "code": "SCRATCH_TO_METALLIC_BYPASS",
                        "message": (
                            f"Scratch/abrasion source '{item.get('source')}' drives '{item.get('sink')}' without a verified "
                            "lizi_loss_basis / pbr_wear.trace(through=...) / fracture() evidence gate."
                        ),
                    })
        except Exception:
            pass

    return {
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "checked_count": len(checked),
        "checked_materials": checked,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "info_count": len(info_notes),
        "errors": errors,
        "warnings": warnings,
        "info": info_notes,
    }


# ---------------------------------------------------------------------------
# 2. Non-Destructive Solo Mode Mask Renderer
# ---------------------------------------------------------------------------

def _find_mask_socket(nt: bpy.types.NodeTree, keyword: str) -> Optional[Any]:
    kw = keyword.lower().strip()
    # Priority 1: Match ShaderNodeOutputAOV by aov_name or label
    for n in nt.nodes:
        if n.bl_idname == "ShaderNodeOutputAOV":
            if kw in n.aov_name.lower() or kw in n.label.lower() or kw in n.name.lower():
                for inp in (sock_by_id(n.inputs, "Value"), sock_by_id(n.inputs, "Color")):
                    if inp.is_linked:
                        return inp.links[0].from_socket
    # Priority 2: Match any node output socket name directly (e.g. "Convex Wear Mask", "Dust Mask")
    for n in nt.nodes:
        for out_s in n.outputs:
            if out_s.type in ("VALUE", "RGBA", "VECTOR") and kw in out_s.name.lower():
                return out_s
    # Priority 3: Match by node label/name
    for n in nt.nodes:
        if kw in n.label.lower() or kw in n.name.lower():
            for out_s in n.outputs:
                if out_s.type in ("VALUE", "RGBA"):
                    return out_s
    return None


def render_solo_mask(
    material_name: str,
    mask_keyword: str = "Convex Wear Mask",
    output_path: str | Path = "solo_mask.png",
    samples: int = 24,
    resolution: Tuple[int, int] = (1024, 576),
    timeout_s: float = 600.0,
) -> dict:
    """Temporarily route a material's mask socket through linear Emission, render a diagnostic PNG,
    and cleanly restore the original shader graph & color management.
    """
    mat = bpy.data.materials.get(material_name)
    if mat is None or mat.node_tree is None:
        raise KeyError(f"Material '{material_name}' not found or has no node_tree.")

    nt = mat.node_tree
    out_node = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial" and n.is_active_output), None)
    if out_node is None:
        out_node = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
    if out_node is None:
        raise RuntimeError(f"Material '{material_name}' has no Material Output node.")

    mask_sock = _find_mask_socket(nt, mask_keyword)
    if mask_sock is None:
        raise KeyError(f"No mask socket matching '{mask_keyword}' found in '{material_name}'.")

    surf_in = sock_by_id(out_node.inputs, "Surface")
    orig_from_sock = surf_in.links[0].from_socket if surf_in.is_linked else None

    scene = bpy.context.scene
    orig_samples = scene.cycles.samples
    orig_rx, orig_ry = scene.render.resolution_x, scene.render.resolution_y
    orig_pct = scene.render.resolution_percentage
    orig_vt = scene.view_settings.view_transform
    orig_look = scene.view_settings.look
    orig_exp = scene.view_settings.exposure
    orig_fmt = scene.render.image_settings.file_format
    orig_fp = scene.render.filepath
    cam = scene.camera
    orig_dof = bool(cam.data.dof.use_dof) if (cam is not None and cam.type == "CAMERA" and hasattr(cam.data, "dof")) else None

    out_p = Path(output_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)

    temp_em = add_node(nt, "ShaderNodeEmission", (out_node.location.x - 220, out_node.location.y + 180), "__TEMP_SOLO_EM__")
    sock_by_id(temp_em.inputs, "Strength").default_value = 1.0
    try:
        nt.links.new(mask_sock, sock_by_id(temp_em.inputs, "Color"))
        nt.links.new(sock_by_id(temp_em.outputs, "Emission"), surf_in)

        if orig_dof is not None:
            cam.data.dof.use_dof = False

        scene.cycles.samples = int(samples)
        scene.render.resolution_x = int(resolution[0])
        scene.render.resolution_y = int(resolution[1])
        scene.render.resolution_percentage = 100
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        scene.view_settings.exposure = 0.0
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(out_p)

        with GpuCyclesMutex(timeout_s=timeout_s):
            bpy.ops.render.render(write_still=True)
    finally:
        # Always restore graph, DoF, and scene cleanly
        nt.nodes.remove(temp_em)
        if orig_from_sock is not None:
            nt.links.new(orig_from_sock, surf_in)
        if orig_dof is not None and cam is not None and cam.data is not None:
            cam.data.dof.use_dof = orig_dof
        scene.cycles.samples = orig_samples
        scene.render.resolution_x = orig_rx
        scene.render.resolution_y = orig_ry
        scene.render.resolution_percentage = orig_pct
        try:
            scene.view_settings.view_transform = orig_vt
            scene.view_settings.look = orig_look
        except TypeError:
            pass
        scene.view_settings.exposure = orig_exp
        scene.render.image_settings.file_format = orig_fmt
        scene.render.filepath = orig_fp

    return {
        "status": "ok",
        "material": material_name,
        "mask_keyword": mask_keyword,
        "resolved_socket": f"{mask_sock.node.name}.{mask_sock.name}",
        "output_path": str(out_p),
    }


# ---------------------------------------------------------------------------
# 3. Multi-Angle Calibration Suite Renderer & Clipping Diagnostics
# ---------------------------------------------------------------------------

def _measure_png_exposure_stats(png_path: Path) -> dict:
    """Measure pixel highlight-clipping (>248/255) & mean luma using Blender's built-in image API."""
    im = bpy.data.images.load(str(png_path), check_existing=False)
    try:
        px = list(im.pixels)
        n_pix = len(px) // 4
        if n_pix == 0:
            return {"clip_pct": 0.0, "mean_luma": 0.0}
        step = max(1, n_pix // 40000)  # fast uniform subsample (~40k pixels)
        clipped = 0
        total = 0
        luma_sum = 0.0
        thresh = 248.0 / 255.0
        for i in range(0, n_pix, step):
            base = i * 4
            r, g, b = px[base], px[base + 1], px[base + 2]
            if r > thresh and g > thresh and b > thresh:
                clipped += 1
            luma_sum += 0.2126 * r + 0.7152 * g + 0.0722 * b
            total += 1
        return {
            "clip_gt248_pct": round(100.0 * clipped / max(1, total), 3),
            "mean_luma": round(luma_sum / max(1, total), 4),
        }
    finally:
        bpy.data.images.remove(im)


def _stitch_contact_sheet(image_paths: Sequence[Path], out_path: Path) -> Optional[str]:
    """Stitch up to 4 calibration PNGs into a 2x2 contact sheet using Blender's bundled numpy + bpy.data.images
    (ZERO external PIL dependency required!).
    """
    valid = [p for p in image_paths if p.is_file()]
    if len(valid) < 2:
        return None
    import numpy as np

    loaded_arrays = []
    target_w = target_h = 0
    for p in valid:
        im = bpy.data.images.load(str(p), check_existing=False)
        try:
            w, h = int(im.size[0]), int(im.size[1])
            if w <= 0 or h <= 0:
                continue
            arr = np.empty(w * h * 4, dtype=np.float32)
            im.pixels.foreach_get(arr)
            arr = arr.reshape((h, w, 4))
            if target_w == 0:
                target_w, target_h = w, h
            elif (w, h) != (target_w, target_h):
                # Simple nearest-neighbor resize via numpy index grid
                yi = np.linspace(0, h - 1, target_h).astype(np.int32)
                xi = np.linspace(0, w - 1, target_w).astype(np.int32)
                arr = arr[np.ix_(yi, xi)]
            loaded_arrays.append(arr)
        finally:
            bpy.data.images.remove(im)

    if len(loaded_arrays) < 2:
        return None

    cols = 2
    rows = (len(loaded_arrays) + 1) // 2
    sheet_w = target_w * cols
    sheet_h = target_h * rows
    # Blender pixel buffers are bottom-up (y=0 is bottom row), dark neutral border fill
    canvas = np.zeros((sheet_h, sheet_w, 4), dtype=np.float32)
    canvas[:, :, 0:3] = 0.08
    canvas[:, :, 3] = 1.0

    for idx, arr in enumerate(loaded_arrays):
        r, c = divmod(idx, cols)
        # Visual top row (r=0) maps to highest y slice in bottom-up buffer
        y0 = (rows - 1 - r) * target_h
        x0 = c * target_w
        canvas[y0 : y0 + target_h, x0 : x0 + target_w, :] = arr

    out_p = Path(out_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    sheet_img = bpy.data.images.new("__tmp_pbr_contact_sheet__", width=sheet_w, height=sheet_h, alpha=False)
    try:
        sheet_img.pixels.foreach_set(canvas.ravel())
        sheet_img.filepath_raw = str(out_p)
        sheet_img.file_format = "PNG"
        sheet_img.save()
    finally:
        bpy.data.images.remove(sheet_img)
    return str(out_p)


def render_calib_suite(
    output_dir: str | Path,
    cameras: Sequence[str] = ("Hero34", "Grazing80", "Macro", "BackRim"),
    samples: int = 64,
    resolution: Tuple[int, int] = (1280, 720),
    make_contact_sheet: bool = True,
) -> dict:
    """Render standardized Neutral HDRI lookdev views (`Hero34`, `Grazing80`, `Macro`, `BackRim`)
    serialized by `GpuCyclesMutex`, returning exact paths & highlight clipping telemetry.
    """
    scene = bpy.context.scene
    out_d = Path(output_dir).resolve()
    out_d.mkdir(parents=True, exist_ok=True)

    orig_cam = scene.camera
    orig_samples = scene.cycles.samples
    orig_rx, orig_ry = scene.render.resolution_x, scene.render.resolution_y
    orig_pct = scene.render.resolution_percentage
    orig_fmt = scene.render.image_settings.file_format
    orig_fp = scene.render.filepath

    rendered: List[dict] = []
    rendered_paths: List[Path] = []

    try:
        scene.cycles.samples = int(samples)
        scene.render.resolution_x = int(resolution[0])
        scene.render.resolution_y = int(resolution[1])
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"

        with GpuCyclesMutex():
            for cam_key in cameras:
                cam_name = CALIB_CAM_NAMES.get(cam_key, cam_key)
                if cam_name not in bpy.data.objects:
                    continue
                switch_calib_camera(cam_key)
                fp = out_d / f"calib_{cam_key}.png"
                scene.render.filepath = str(fp)
                bpy.ops.render.render(write_still=True)
                stats = _measure_png_exposure_stats(fp)
                rendered.append({
                    "camera_key": cam_key,
                    "camera_name": cam_name,
                    "path": str(fp),
                    **stats,
                })
                rendered_paths.append(fp)
    finally:
        scene.camera = orig_cam
        scene.cycles.samples = orig_samples
        scene.render.resolution_x = orig_rx
        scene.render.resolution_y = orig_ry
        scene.render.resolution_percentage = orig_pct
        scene.render.image_settings.file_format = orig_fmt
        scene.render.filepath = orig_fp

    sheet_path = None
    if make_contact_sheet and len(rendered_paths) >= 2:
        sheet_path = _stitch_contact_sheet(rendered_paths, out_d / "calib_contact_sheet.png")

    return {
        "status": "ok",
        "render_count": len(rendered),
        "renders": rendered,
        "contact_sheet": sheet_path,
    }


# ---------------------------------------------------------------------------
# 4. `SUB 3C` Lighting Handoff Report Generator
# ---------------------------------------------------------------------------

def generate_handoff_report(
    spec_or_bom: str | Path | dict,
    output_path: str | Path,
    lint_result: Optional[dict] = None,
) -> dict:
    """Emit source evidence, fit assumptions, bindings and domain-specific viewing checks."""
    if isinstance(spec_or_bom, (str, Path)):
        with open(spec_or_bom, "r", encoding="utf-8") as f:
            doc = json.load(f)
    else:
        doc = dict(spec_or_bom)

    mats = doc.get("materials", [])
    optics_mats = [m["material_name"] for m in mats if m.get("family") in ("optical_glass_liquid", "diamond_gemstone")]
    has_diamond = any(m.get("family") == "diamond_gemstone" for m in mats)
    rec_bounces = (
        "max=24, diffuse=6, glossy=12, transmission=16, volume=4, blur_glossy=0.05, sample_clamp_indirect=0.0 "
        "(Pure Path Tracing + jewelry_caustics for 6-band Cauchy TIR fire & table caustics)"
        if has_diamond
        else (
            "max=16, diffuse=6, glossy=12, transmission=16, volume=4"
            if optics_mats
            else "max=12, diffuse=4, glossy=8, transmission=12, volume=2"
        )
    )

    lines = [
        f"# Material Handoff — {doc.get('project_name', 'Lookdev')}",
        "",
        f"> **由「栗子老师的材质 Skill (`lizi-pbr-skill`)」自动生成** · 完全免费开源 · 严禁任何形式倒卖  ",
        f"> 官方正版仓库：{OFFICIAL_REPO_URL} | 抖音：**{OFFICIAL_DOUYIN}**（若为花钱购买请立刻退款举报）",
        "",
        "## 1. Scene",
        f"- Color management {doc.get('color_management') or 'use working scene settings'}",
        f"- **Suggested Cycles test bounces**: `{rec_bounces}`",
        f"- **Default Wear Tier**: `{doc.get('default_wear_tier', 0)}`",
        f"- **Automated Linter Status**: `{lint_result['status'] if lint_result else 'NOT_RUN'}`"
        + (f" (`errors={lint_result['error_count']}`, `warnings={lint_result['warning_count']}`)" if lint_result else ""),
        "",
        "## 2. Material summary",
        "| Material | Family / Variant | Wear Tier | Target Objects |",
        "|---|---|:-:|---|",
    ]
    for m in mats:
        wt = m.get("wear_tier") if m.get("wear_tier") is not None else doc.get("default_wear_tier", 0)
        obj_list = list(m.get("target_objects") or m.get("assigned_objects") or [])
        for ta in m.get("target_assignments") or []:
            if isinstance(ta, dict) and ta.get("object"):
                slot_tag = f"[{ta['slot']}]" if "slot" in ta else (f"{ta['slots']}" if "slots" in ta else "")
                obj_list.append(f"{ta['object']}{slot_tag}")
        objs = ", ".join(obj_list) if obj_list else "(unassigned)"
        lines.append(f"| `{m['material_name']}` | `{m.get('family')}` / `{m.get('variant', '-')}` | `{wt}` | {objs} |")

    lines += ["", "## 3. Material evidence"]
    for m in mats:
        r = m.get("research") or {}
        lines += ["", "### "+m["material_name"]]
        for lane in ("appearance","parameters","textures"):
            for row in r.get(lane,[]):
                keys = ("finding","field","value","unit","condition","basis","decision","asset_id","reason","license","source")
                lines.append("- "+lane+" · "+" · ".join(str(row[k]) for k in keys if k in row))
        if not r:
            lines.append("- No evidence supplied. Treat values as provisional.")
        if m.get("evidence"):
            lines.append("- Resolved inputs "+json.dumps(m["evidence"]["resolved"],ensure_ascii=False))
            lines.extend("- Check "+s for s in m["evidence"].get("notes",[]))
    lines += ["", "## 4. Verification"]
    for domain in sorted({m.get("domain") or doc.get("domain","auto") for m in mats}):
        lines.append("- "+domain+" · "+{
            "architecture":"Inspect real module dimensions, grazing daylight, visible seams and repetition at room scale.",
            "automotive":"Inspect facing, grazing and moving strip reflections, flake aliasing and clearcoat continuity.",
            "product":"Inspect silhouette, contact, feature size, edge highlights and the delivery crop."
        }.get(domain,"Match the actual camera and test another lighting direction."))
    lines += ["", "---", f"*{OFFICIAL_FREE_NOTICE}*"]

    out_p = Path(output_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"status": "ok", "output_path": str(out_p), "material_count": len(mats), "skill_origin": get_official_origin_meta()}


def _cli_main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Cycles 5.2.1 Physical Linter, Solo Mask & Calibration Suite")
    parser.add_argument("action", choices=["lint", "solo", "calib", "handoff"], default="lint", nargs="?")
    parser.add_argument("--material", default=None)
    parser.add_argument("--mask", default="Convex Wear Mask")
    parser.add_argument("--output", default="calib_out")
    parser.add_argument("--samples", type=int, default=48)
    parser.add_argument("--spec", default=None)
    parser.add_argument("--check-packed", action="store_true", help="Flag unpacked images as warnings (for final V3 lock)")
    parser.add_argument("--include-orphans", action="store_true", help="Include zero-user orphan materials during lint")
    args = parser.parse_args(argv)
    print_official_banner()

    if args.action == "lint":
        res = lint_materials(
            [args.material] if args.material else None,
            check_packed=args.check_packed,
            include_orphans=args.include_orphans,
        )
    elif args.action == "solo":
        if not args.material:
            raise ValueError("--material is required for solo action")
        res = render_solo_mask(args.material, mask_keyword=args.mask, output_path=args.output, samples=args.samples)
    elif args.action == "calib":
        res = render_calib_suite(args.output, samples=args.samples)
    else:
        if not args.spec:
            raise ValueError("--spec is required for handoff action")
        res = generate_handoff_report(args.spec, args.output, lint_result=lint_materials())
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()
