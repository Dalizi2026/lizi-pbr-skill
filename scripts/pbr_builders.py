"""Parameterized 3-Tier Modular Composite PBR Material Builders for Blender 5.2.1 LTS Cycles.

Contact mode defaults to new product surfaces. Local wear strength is selected
by tier and contact evidence. Set wear_mode="legacy" to replay v1.3 defect stacks.

3-Tier Texture Priority:
  1. `assets/textures/custom/<slot>.*` (or user `custom_texture_dir`)
  2. `assets/manifest.json` bundled 100% CC0 imperfection pack
  3. 100% Procedural Cycles 5.2.1 fallback (TexGabor / RadialTiling / Voronoi / Noise)
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import bpy

try:
    from .pbr_core import (
        add_bump,
        add_map_range,
        add_mix,
        add_node,
        add_wear_proximity_attribute,
        auto_fix_uv_real_world_scale,
        clamp_dielectric_linear,
        configure_cycles_engine,
        derive_scale_metrics,
        ensure_material,
        load_image_datablock,
        make_frame,
        mix_sockets,
        parse_linear_rgb,
        resolve_imperfection_texture,
        resolve_polyhaven_pbr_set,
        sock_by_id,
        to_rgba,
    )
    from .pbr_nodegroups import (
        get_or_create_nodegroup,
        wire_triplanar_normal_map,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pbr_core import (
        add_bump,
        add_map_range,
        add_mix,
        add_node,
        add_wear_proximity_attribute,
        auto_fix_uv_real_world_scale,
        clamp_dielectric_linear,
        configure_cycles_engine,
        derive_scale_metrics,
        ensure_material,
        load_image_datablock,
        make_frame,
        mix_sockets,
        parse_linear_rgb,
        resolve_imperfection_texture,
        resolve_polyhaven_pbr_set,
        sock_by_id,
        to_rgba,
    )
    from pbr_nodegroups import (
        get_or_create_nodegroup,
        wire_triplanar_normal_map,
    )


if __package__:
    from . import pbr_contact
else:
    import pbr_contact


def _normalize_evidence(mat_spec: dict) -> tuple[dict, dict]:
    """Lightweight evidence passthrough."""
    spec = dict(mat_spec)
    ev = {
        "notes": [],
        "sources": list(spec.get("research_sources") or []),
    }
    return spec, ev


WEAR_TIERS: Dict[int, str] = {
    0: "pristine",
    1: "studio_handling",
    2: "authentic_used",
    3: "heavy_weathered",
}

MATERIAL_FAMILIES: Tuple[str, ...] = (
    "surface",
    "precision_metal",
    "automotive_paint",
    "electronics_backplate",
    "optical_glass_liquid",
    "diamond_gemstone",
    "subsurface_organic",
    "rubber_road_water",
    "leather_fabric",
    "packaging_decal",
    "screen_emissive_powder",
    "architecture_mineral_wood",
    "stylized_commercial_pbr",
)

# Per-tier numeric control profiles (v1.1: surgical scratch strength/contrast, sharp chips, visible crevice dust)
WEAR_PROFILES: Dict[int, Dict[str, float]] = {
    0: {
        "roughness_var_mult": 0.35,
        "smudge_rough_add": 0.0,
        "smudge_strength": 0.0,
        "scratch_strength": 0.0,
        "scratch_contrast": 2.0,
        "scratch_roughness_delta": 0.0,
        "pitting_strength": 0.0,
        "edge_wear_strength": 0.0,
        "chip_underlayer_mix": 0.0,
        "chip_bump_mult": 0.0,
        "chip_sharpness": 0.80,
        "dust_strength": 0.0,
        "dust_crevice_weight": 0.45,
        "crevice_darken": 0.04,
    },
    1: {
        "roughness_var_mult": 0.85,
        "smudge_rough_add": 0.055,
        "smudge_strength": 0.70,
        "scratch_strength": 0.22,
        "scratch_contrast": 1.8,
        "scratch_roughness_delta": 0.06,
        "pitting_strength": 0.08,
        "edge_wear_strength": 0.14,
        "chip_underlayer_mix": 0.0,
        "chip_bump_mult": 0.0,
        "chip_sharpness": 0.78,
        "dust_strength": 0.08,
        "dust_crevice_weight": 0.50,
        "crevice_darken": 0.10,
    },
    2: {
        "roughness_var_mult": 1.15,
        "smudge_rough_add": 0.095,
        "smudge_strength": 1.0,
        "scratch_strength": 0.55,
        "scratch_contrast": 1.5,
        "scratch_roughness_delta": 0.14,
        "pitting_strength": 0.18,
        "edge_wear_strength": 0.72,
        "chip_underlayer_mix": 0.78,
        "chip_bump_mult": 0.65,
        "chip_sharpness": 0.80,
        "dust_strength": 0.25,
        "dust_crevice_weight": 0.62,
        "crevice_darken": 0.20,
    },
    3: {
        "roughness_var_mult": 1.45,
        "smudge_rough_add": 0.14,
        "smudge_strength": 1.25,
        "scratch_strength": 0.85,
        "scratch_contrast": 1.3,
        "scratch_roughness_delta": 0.22,
        "pitting_strength": 0.38,
        "edge_wear_strength": 1.05,
        "chip_underlayer_mix": 0.98,
        "chip_bump_mult": 1.0,
        "chip_sharpness": 0.85,
        "dust_strength": 0.65,
        "dust_crevice_weight": 0.78,
        "crevice_darken": 0.34,
    },
}


# ---------------------------------------------------------------------------
# Internal Helpers: Coordinates, Normal Layering, 3-Tier Texture Sampling, Assignment
# ---------------------------------------------------------------------------

def _mesh_has_distorted_uv(obj: bpy.types.Object, stretch_threshold: float = 3.5) -> bool:
    """Fast stride-sampled UV anisotropic stretch detector for NURBS CAD `.obj` meshes (v1.2 threshold 3.5:1)."""
    me = obj.data
    if me is None or len(me.uv_layers) == 0 or len(me.polygons) == 0:
        return False
    uv_layer = me.uv_layers.active or me.uv_layers[0]
    uv_data = uv_layer.data
    verts = me.vertices
    n_polys = len(me.polygons)
    step = max(1, n_polys // 120)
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
        return False
    ratios.sort()
    p90 = ratios[min(len(ratios) - 1, int(len(ratios) * 0.9))]
    return p90 > stretch_threshold


def _collect_target_mesh_objects(spec: dict) -> List[bpy.types.Object]:
    objs: List[bpy.types.Object] = []
    for obj_name in spec.get("target_objects", []) or []:
        obj = bpy.data.objects.get(str(obj_name))
        if obj is not None and obj.type == "MESH" and obj.data is not None and obj not in objs:
            objs.append(obj)
    for item in spec.get("target_assignments", []) or []:
        if isinstance(item, dict) and item.get("object"):
            obj = bpy.data.objects.get(str(item["object"]))
            if obj is not None and obj.type == "MESH" and obj.data is not None and obj not in objs:
                objs.append(obj)
    return objs


def _is_directional_substrate(family: str, variant: str, cfg: dict, spec: dict) -> bool:
    """Detect directional weaves, wood grain, carbon twill, and brushed metals where Voronoi random-rotation
    anti-tiling blocks and coarse painted-concrete roughness overlays are STRICTLY BANNED (directional fabric/wood law).
    """
    v = variant.lower()
    if family == "leather_fabric":
        return "leather" not in v
    if family == "architecture_mineral_wood":
        return any(k in v for k in ("wood", "plywood", "ply_", "walnut", "oak", "birch", "mahogany", "maple", "timber", "veneer"))
    if family == "automotive_paint" and "carbon" in v:
        return True
    if family in ("precision_metal", "electronics_backplate"):
        if float(cfg.get("anisotropy", 0.0)) > 0.10:
            return True
        if any(k in v for k in ("brush", "cnc", "perlage", "sunburst", "radial", "geneva")):
            return True
    return False


def _resolve_coord_mode(
    spec: dict,
    family: str = "",
    variant: str = "",
    cfg: Optional[dict] = None,
    has_photogrammetry_maps: bool = False,
) -> Tuple[str, str, List[dict]]:
    """Resolve coordinate mapping mode (`UV` | `OBJECT_BOX` | `AUTO_UV_METRIC`).

    When `AUTO_UV_METRIC` is requested (or auto-triggered on directional/textured meshes with missing
    or >3.5:1 stretched UVs), automatically invokes `auto_fix_uv_real_world_scale()` on target meshes
    writing a non-destructive `PBR_AutoUV` layer (`1.0 UV unit = 1.0 real meter`)!
    """
    fparams = spec.get("family_params") or {}
    raw_mode = str(spec.get("coord_mode", "AUTO")).upper().strip()
    uv_layer_name = str(spec.get("uv_layer_name") or fparams.get("uv_layer_name") or "PBR_AutoUV")
    auto_uv_mode = str(spec.get("auto_uv_mode") or fparams.get("auto_uv_mode") or "auto").lower().strip()
    auto_uv_axis = spec.get("auto_uv_axis") if spec.get("auto_uv_axis") is not None else fparams.get("auto_uv_axis")

    alias_map = {
        "AUTO_UV": "auto",
        "AUTO_UV_CYLINDER": "cylinder",
        "AUTO_UV_BOX_PCA": "box_pca",
        "AUTO_UV_SMART": "smart",
    }
    if raw_mode in alias_map:
        if spec.get("auto_uv_mode") is None and fparams.get("auto_uv_mode") is None:
            auto_uv_mode = alias_map[raw_mode]
        raw_mode = "AUTO_UV_METRIC"

    target_objs = _collect_target_mesh_objects(spec)
    auto_uv_reports: List[dict] = []
    # All bound meshes must use the same layer name, including when one already has a user-authored layer.
    if not spec.get("replace_uv") and raw_mode not in ("UV","OBJECT_BOX"):
        taken = {uv.name for obj in target_objs for uv in obj.data.uv_layers}
        stem, index = uv_layer_name, 0
        while uv_layer_name in taken:
            index += 1
            uv_layer_name = f"{stem[:50]}_{index:02d}"

    if raw_mode == "AUTO_UV_METRIC":
        for obj in target_objs:
            auto_uv_reports.append(
                auto_fix_uv_real_world_scale(
                    obj,
                    mode=auto_uv_mode,
                    uv_layer_name=uv_layer_name,
                    axis_override=auto_uv_axis,
                    replace_uv=bool(spec.get("replace_uv")),
                )
            )
        return "AUTO_UV_METRIC", uv_layer_name, auto_uv_reports

    if raw_mode in ("UV", "OBJECT_BOX"):
        return raw_mode, uv_layer_name, auto_uv_reports

    # AUTO decision: Tier 1 clean UV -> UV; Tier 2B missing/stretched (>3.5:1) directional/photogrammetry -> AUTO_UV_METRIC; Tier 2A isotropic -> OBJECT_BOX
    is_dir = _is_directional_substrate(family, variant, cfg or {}, spec)
    needs_uv_fix = False
    found_clean_uv = False
    for obj in target_objs:
        if len(obj.data.uv_layers) == 0 or _mesh_has_distorted_uv(obj, stretch_threshold=3.5):
            needs_uv_fix = True
        else:
            found_clean_uv = True

    if needs_uv_fix and (is_dir or has_photogrammetry_maps):
        for obj in target_objs:
            auto_uv_reports.append(
                auto_fix_uv_real_world_scale(
                    obj,
                    mode=auto_uv_mode,
                    uv_layer_name=uv_layer_name,
                    axis_override=auto_uv_axis,
                    replace_uv=bool(spec.get("replace_uv")),
                )
            )
        return "AUTO_UV_METRIC", uv_layer_name, auto_uv_reports

    if found_clean_uv and not needs_uv_fix:
        return "UV", uv_layer_name, auto_uv_reports
    return "OBJECT_BOX", uv_layer_name, auto_uv_reports


def _combine_world_normals(
    nt: bpy.types.ShaderNodeTree,
    base_normal_sock: Any,
    detail_normal_sock: Any,
    loc: Tuple[float, float] = (0.0, -640.0),
    label: str = "Combine_Normals",
    parent: Any = None,
) -> Any:
    """Layer a tangent/triplanar normal perturbation onto an existing world normal (preserving Bevel/OrangePeel!).

    Formula: `normalize(base_normal + (detail_normal - Geometry.Normal))`.
    """
    geom = add_node(nt, "ShaderNodeNewGeometry", (loc[0] - 220, loc[1] - 100), f"{label}_Geom", parent=parent)
    sub = add_node(nt, "ShaderNodeVectorMath", (loc[0] - 40, loc[1] - 40), f"{label}_Delta", parent=parent)
    sub.operation = "SUBTRACT"
    nt.links.new(detail_normal_sock, sock_by_id(sub.inputs, "Vector"))
    nt.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(sub.inputs, "Vector_001"))

    add_n = add_node(nt, "ShaderNodeVectorMath", (loc[0] + 130, loc[1]), f"{label}_Add", parent=parent)
    add_n.operation = "ADD"
    nt.links.new(base_normal_sock, sock_by_id(add_n.inputs, "Vector"))
    nt.links.new(sock_by_id(sub.outputs, "Vector"), sock_by_id(add_n.inputs, "Vector_001"))

    norm = add_node(nt, "ShaderNodeVectorMath", (loc[0] + 300, loc[1]), f"{label}_Norm", parent=parent)
    norm.operation = "NORMALIZE"
    nt.links.new(sock_by_id(add_n.outputs, "Vector"), sock_by_id(norm.inputs, "Vector"))
    return sock_by_id(norm.outputs, "Vector")


def _radial_axis_index(aniso_mode: str) -> Optional[float]:
    m = aniso_mode.upper().strip()
    if m == "RADIAL_Z":
        return 0.0
    if m == "RADIAL_X":
        return 1.0
    if m == "RADIAL_Y":
        return 2.0
    return None


VALID_SCRATCH_PROFILES: Tuple[str, ...] = (
    "auto",
    "metal_linear",
    "plastic_scuff",
    "car_swirl",
    "glass_sleek",
    "leather_scuff",
    "wood_varnish",
    "fabric_wear",
    "none",
)

# Skill v1.3: Continuous 3D wear-breakup & chip-mask grunge textures MUST ALWAYS be sampled
# in 3D OBJECT_BOX (triplanar Object space), NEVER 2D UV space — eliminates razor-straight UV-seam cuts!
ALWAYS_3D_OBJECT_BOX_SLOTS: Tuple[str, ...] = (
    "edge_wear_grunge",
    "impact_chips_dents",
    "chip_breakup",
)

# Deterministic independent rotation/scale/offset presets per stacked imperfection layer (prevents repeating overlap!)
_STACK_LAYER_TRANSFORMS: Tuple[Tuple[float, float, Tuple[float, float, float]], ...] = (
    (0.0, 1.00, (0.00, 0.00, 0.00)),
    (37.0, 1.37, (0.31, 0.73, 0.19)),
    (113.0, 0.78, (0.67, 0.29, 0.53)),
    (211.0, 1.67, (0.13, 0.89, 0.41)),
    (283.0, 1.19, (0.59, 0.17, 0.71)),
    (157.0, 0.91, (0.83, 0.47, 0.23)),
)


def _resolve_scratch_profile(
    spec: dict,
    family: str,
    variant: str,
    is_conductor: bool,
    is_transmissive_optic: bool,
    coat_weight: float,
    cfg: dict,
) -> str:
    """Resolve physical category-aware scratch & multi-defect profile (`scratch_profile="auto"` or explicit)."""
    fparams = spec.get("family_params") or {}
    raw = str(spec.get("scratch_profile") or fparams.get("scratch_profile") or "auto").strip().lower()
    if raw not in VALID_SCRATCH_PROFILES:
        raise ValueError(f"Unknown scratch_profile '{raw}'. Valid: {VALID_SCRATCH_PROFILES}")
    if raw != "auto":
        return raw

    # 1. Fabrics -> organic pilling/nap wear ONLY (STRICTLY ZERO hard scratches!)
    if family == "leather_fabric":
        if "velvet" in variant:
            return "fabric_wear"
        if "leather" in variant or "suede" in variant or "nubuck" in variant:
            return "leather_scuff"
        return "fabric_wear"

    # 2. Pure optics/liquids/powders/stoneware that never get hard metallic scratches
    if family == "diamond_gemstone" and not is_conductor:
        return "none"
    if family == "optical_glass_liquid":
        return "none" if "liquid" in variant else "glass_sleek"
    if family == "rubber_road_water":
        return "none" if "water" in variant else "plastic_scuff"
    if family == "screen_emissive_powder":
        if "powder" in variant or ("led" in variant and "oled" not in variant):
            return "none"
        return "glass_sleek"  # OLED cover glass / optical display!
    if family == "architecture_mineral_wood":
        if "wood" in variant or "plywood" in variant or "lacquer" in variant:
            return "wood_varnish"
        return "none"  # Unglazed stoneware, ceramic, stucco, raw mineral!
    if family == "subsurface_organic":
        if any(k in variant for k in ("cream", "balloon", "jade", "agate", "parallax")):
            return "none"
        return "plastic_scuff"  # TPU / wax / polymer casing!

    # 3. Automotive clearcoat & luxury piano lacquer -> rotary clearcoat swirls + water spots + faint sleeks
    if family == "automotive_paint":
        return "car_swirl"
    if family == "electronics_backplate":
        if "lacquer" in variant:
            return "car_swirl"
        if "cnc" in variant:
            return "metal_linear"
        if any(k in variant for k in ("frosted", "flake", "iridescent", "coated")):
            return "glass_sleek"
        return "metal_linear" if is_conductor else "plastic_scuff"

    # 4. Metals & painted industrial chassis -> sharp concave linear scrapes + micro-dents + grime
    if family == "surface" and not is_conductor:
        return "none"  # Unknown surface response. Require a supported finish for procedural wear.
    if family == "precision_metal" or is_conductor:
        return "metal_linear"
    if float(cfg.get("underlayer_metallic", 0.0)) >= 0.5 and coat_weight <= 0.15 and "foil" not in variant:
        return "metal_linear"

    # 5. Default matte/glossy polymers, packaging, plastics -> pits + scuff bands + hairlines + wipe haze!
    return "plastic_scuff"


def _resolve_imperfection_stack(
    spec: dict,
    scratch_profile: str,
    wear_tier: int,
    variant: str,
    mat_name: str,
) -> List[str]:
    """Resolve the multi-layer imperfection slot stack (`imperfection_stack` explicit list OR profile auto-stack)."""
    fparams = spec.get("family_params") or {}
    explicit = spec.get("imperfection_stack") if spec.get("imperfection_stack") is not None else fparams.get("imperfection_stack")
    if explicit is not None:
        return [str(s).strip() for s in explicit if str(s).strip()]

    tag_str = f"{variant} {mat_name}".lower()
    is_aged_metal = any(k in tag_str for k in ("brass", "bronze", "copper", "aged", "vintage", "patina", "weathered", "oxid"))

    if scratch_profile == "none":
        return []

    if scratch_profile == "wood_varnish":
        if wear_tier == 0:
            return ["wood_grain_pores"]
        if wear_tier == 1:
            return ["wood_grain_pores", "micro_scratches", "fingerprints_smudges"]
        return ["wood_grain_pores", "impact_chips_dents", "micro_scratches", "fingerprints_smudges"]

    if scratch_profile == "fabric_wear":
        return [] if wear_tier == 0 else ["fabric_pilling_fuzz"]

    if wear_tier == 0:
        if scratch_profile == "car_swirl" and (fparams.get("enable_swirls", False) or "swirl" in variant):
            return ["swirl_marks_normal"]
        return []

    if scratch_profile == "plastic_scuff":
        if wear_tier == 1:
            return ["pitting_micro_dents", "scratch_plastic_scuffs", "wipe_marks_directional", "fingerprints_smudges"]
        return ["pitting_micro_dents", "scratch_plastic_scuffs", "micro_scratches", "wipe_marks_directional", "fingerprints_smudges"]

    if scratch_profile == "metal_linear":
        layers = ["micro_scratches", "pitting_micro_dents", "fingerprints_smudges"] if wear_tier == 1 else [
            "heavy_wear_scratches" if wear_tier == 3 else "micro_scratches",
            "pitting_micro_dents",
            "impact_chips_dents",
            "oil_grime_streaks",
            "fingerprints_smudges",
        ]
        if is_aged_metal or wear_tier == 3:
            if "oxidized_patina_mottle" not in layers:
                layers.append("oxidized_patina_mottle")
        return layers

    if scratch_profile == "car_swirl":
        if wear_tier == 1:
            return ["swirl_marks_normal", "water_spots_mineral", "fingerprints_smudges"]
        return ["swirl_marks_normal", "scratch_glass_sleeks", "water_spots_mineral", "fingerprints_smudges"]

    if scratch_profile == "glass_sleek":
        if wear_tier == 1:
            return ["scratch_glass_sleeks", "wipe_marks_directional", "fingerprints_smudges"]
        return ["scratch_glass_sleeks", "wipe_marks_directional", "water_spots_mineral", "fingerprints_smudges"]

    if scratch_profile == "leather_scuff":
        return ["scratch_leather_creases", "fingerprints_smudges"]

    return []


def _add_coord_hub(
    nt: bpy.types.ShaderNodeTree,
    coord_mode: str,
    part_size_m: float,
    frame: Any,
    uv_layer_name: str = "PBR_AutoUV",
    mapping_space: str = "object", random_offset: bool = False,
) -> Tuple[Any, Any, Any, Any]:
    """Build L0 coordinate hub returning `(main_vec_sock, obj_vec_sock, uv_vec_sock, gen_vec_sock)`."""
    tc = add_node(nt, "ShaderNodeTexCoord", (-1750, 120), "TexCoord", parent=frame)
    obj_info = add_node(nt, "ShaderNodeObjectInfo", (-1750, -180), "ObjectInfo", parent=frame)
    geom = add_node(nt, "ShaderNodeNewGeometry", (-1750, -340), "Geometry_PerIsland", parent=frame)

    # Combine ObjectInfo.Random + Random Per Island for zero-cost multi-part anti-tiling offset
    rand_add = add_node(nt, "ShaderNodeMath", (-1540, -240), "PerPart_Rand_Offset", parent=frame)
    rand_add.operation = "ADD"
    nt.links.new(sock_by_id(obj_info.outputs, "Random"), sock_by_id(rand_add.inputs, "Value"))
    nt.links.new(sock_by_id(geom.outputs, "Random Per Island"), sock_by_id(rand_add.inputs, "Value_001"))

    rand_vec = add_node(nt, "ShaderNodeCombineXYZ", (-1360, -240), "Rand_Offset_Vec", parent=frame)
    nt.links.new(sock_by_id(rand_add.outputs, "Value"), sock_by_id(rand_vec.inputs, "X"))
    nt.links.new(sock_by_id(rand_add.outputs, "Value"), sock_by_id(rand_vec.inputs, "Y"))

    obj_map = add_node(nt, "ShaderNodeMapping", (-1360, 180), "Object_Mapping", parent=frame)
    if mapping_space not in ("object","world"):
        raise ValueError("mapping_space must be object or world")
    source = sock_by_id(geom.outputs, "Position") if mapping_space == "world" else sock_by_id(tc.outputs, "Object")
    nt.links.new(source, sock_by_id(obj_map.inputs, "Vector"))
    sock_by_id(obj_map.inputs, "Scale").default_value = (bpy.context.scene.unit_settings.scale_length,) * 3
    if random_offset:
        nt.links.new(sock_by_id(rand_vec.outputs, "Vector"), sock_by_id(obj_map.inputs, "Location"))

    uv_map = add_node(nt, "ShaderNodeMapping", (-1360, -40), "UV_Mapping", parent=frame)
    if coord_mode == "AUTO_UV_METRIC":
        # Wire dedicated non-destructive real-world-scale UV layer (`PBR_AutoUV`, 1 UV unit = 1 real meter!)
        uv_node = add_node(nt, "ShaderNodeUVMap", (-1560, -40), f"AutoUV_{uv_layer_name}", parent=frame)
        uv_node.uv_map = uv_layer_name
        nt.links.new(sock_by_id(uv_node.outputs, "UV"), sock_by_id(uv_map.inputs, "Vector"))
    else:
        nt.links.new(sock_by_id(tc.outputs, "UV"), sock_by_id(uv_map.inputs, "Vector"))

    obj_out = sock_by_id(obj_map.outputs, "Vector")
    uv_out = sock_by_id(uv_map.outputs, "Vector")
    gen_out = sock_by_id(tc.outputs, "Generated")
    main_out = uv_out if coord_mode in ("UV", "AUTO_UV_METRIC") else obj_out
    return main_out, obj_out, uv_out, gen_out


def _sample_scalar_texture_or_procedural(
    nt: bpy.types.ShaderNodeTree,
    slot_name: str,
    coord_socket: Any,
    coord_mode: str,
    part_size_m: float,
    explicit_path: Optional[str] = None,
    custom_dir: Optional[str] = None,
    is_gloss: bool = False,
    interpolation: str = "Cubic",
    procedural_scale: float = 25.0,
    procedural_detail: float = 8.0,
    tile_size_m_override: Optional[float] = None,
    rot_deg: float = 0.0,
    scale_mult: float = 1.0,
    offset_xyz: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    loc: Tuple[float, float] = (-900, 0),
    parent: Any = None,
    used_textures: Optional[List[dict]] = None,
) -> Tuple[Any, dict]:
    """3-Tier scalar/grayscale map loader: explicit/custom -> bundled CC0 -> procedural fallback.

    Supports per-layer independent rotation, scale multiplier, and phase offset for multi-defect stacking.
    Enforces `Non-Color` colorspace and auto-inverts `GLOSS` maps.
    """
    path: Optional[Path] = None
    meta: dict = {}
    if explicit_path:
        p = Path(explicit_path)
        if p.is_file():
            path = p.resolve()
            meta = {"source": "spec_explicit", "colorspace": "Non-Color"}
    if path is None:
        path, meta = resolve_imperfection_texture(slot_name, custom_dir=custom_dir)

    if path is not None and path.is_file():
        default_tile = float(meta.get("tile_size_m", max(0.05, part_size_m * 0.85)))
        tile_m = max(0.0005, float(tile_size_m_override) if tile_size_m_override is not None else default_tile)
        is_metric_coords = coord_mode in ("OBJECT_BOX", "AUTO_UV_METRIC")
        scale_val = ((1.0 / tile_m) if is_metric_coords else max(1.0, part_size_m / tile_m)) * float(scale_mult)

        mp = add_node(nt, "ShaderNodeMapping", (loc[0] - 200, loc[1]), f"Map_{slot_name}", parent=parent)
        sock_by_id(mp.inputs, "Location").default_value = tuple(float(v) for v in offset_xyz)
        if abs(rot_deg) > 1e-4:
            rad = math.radians(float(rot_deg))
            sock_by_id(mp.inputs, "Rotation").default_value = (rad * 0.37, rad * 0.61, rad) if coord_mode == "OBJECT_BOX" else (0.0, 0.0, rad)
        sock_by_id(mp.inputs, "Scale").default_value = (scale_val, scale_val, scale_val)
        nt.links.new(coord_socket, sock_by_id(mp.inputs, "Vector"))

        tex = add_node(nt, "ShaderNodeTexImage", loc, f"Tex_{slot_name}", parent=parent)
        img = load_image_datablock(path, colorspace="Non-Color", pack=False)
        tex.image = img
        if coord_mode == "OBJECT_BOX":
            tex.projection = "BOX"
            tex.projection_blend = 0.25
        else:
            tex.projection = "FLAT"
        tex.interpolation = interpolation
        nt.links.new(sock_by_id(mp.outputs, "Vector"), sock_by_id(tex.inputs, "Vector"))

        bw = add_node(nt, "ShaderNodeRGBToBW", (loc[0] + 240, loc[1]), f"BW_{slot_name}", parent=parent)
        nt.links.new(sock_by_id(tex.outputs, "Color"), sock_by_id(bw.inputs, "Color"))
        out_sock = sock_by_id(bw.outputs, "Val")

        if is_gloss or meta.get("map_type") == "gloss":
            inv = add_map_range(nt, 0.0, 1.0, 1.0, 0.0, "LINEAR", True, (loc[0] + 400, loc[1]), f"GlossToRough_{slot_name}", parent=parent)
            nt.links.new(out_sock, sock_by_id(inv.inputs, "Value"))
            out_sock = sock_by_id(inv.outputs, "Result")

        if used_textures is not None:
            used_textures.append({"slot": slot_name, "file": str(path), "mode": "image", "source": meta.get("source", "bundled_cc0")})
        return out_sock, meta

    # Tier 3: 100% Procedural Cycles 5.2.1 Fallback
    noise = add_node(nt, "ShaderNodeTexNoise", loc, f"Proc_{slot_name}", parent=parent)
    noise.noise_type = "FBM"
    sock_by_id(noise.inputs, "Scale").default_value = float(procedural_scale)
    sock_by_id(noise.inputs, "Detail").default_value = float(procedural_detail)
    sock_by_id(noise.inputs, "Roughness").default_value = 0.62
    if "scratch" in slot_name or "wear" in slot_name:
        sock_by_id(noise.inputs, "Distortion").default_value = 0.45
    nt.links.new(coord_socket, sock_by_id(noise.inputs, "Vector"))
    if used_textures is not None:
        used_textures.append({"slot": slot_name, "file": None, "mode": "procedural_fallback"})
    return sock_by_id(noise.outputs, "Fac"), meta


def _sample_normal_slot(
    nt: bpy.types.ShaderNodeTree,
    slot_name: str,
    obj_coord_socket: Any,
    uv_coord_socket: Any,
    coord_mode: str,
    part_size_m: float,
    strength: float = 0.5,
    convention: str = "OPENGL",
    explicit_path: Optional[str] = None,
    custom_dir: Optional[str] = None,
    tile_size_m_override: Optional[float] = None,
    uv_layer_name: str = "PBR_AutoUV",
    loc: Tuple[float, float] = (-600, -350),
    parent: Any = None,
    used_textures: Optional[List[dict]] = None,
) -> Optional[Any]:
    """Safe Tangent-Space Normal Map loader.

    STRICTLY ENFORCES Verifier Fix #1:
    - `UV` / `AUTO_UV_METRIC` mode -> `TexImage(FLAT) -> ShaderNodeNormalMap(TANGENT, convention=OPENGL|DIRECTX)`
      (binds `nm.uv_map = uv_layer_name` for `AUTO_UV_METRIC` so tangent basis matches `PBR_AutoUV`!)
    - UV-less `OBJECT_BOX` mode -> `wire_triplanar_normal_map()` (`NG_Triplanar_Normal_Reorient`)
    - NEVER wires `TexImage(BOX)` into `ShaderNodeNormalMap(TANGENT)`!
    """
    path: Optional[Path] = None
    meta: dict = {}
    if explicit_path:
        p = Path(explicit_path)
        if p.is_file():
            path = p.resolve()
            meta = {"source": "spec_explicit"}
    if path is None:
        path, meta = resolve_imperfection_texture(slot_name, custom_dir=custom_dir)

    if path is None or not path.is_file():
        return None

    img = load_image_datablock(path, colorspace="Non-Color", pack=False)
    default_tile = float(meta.get("tile_size_m", max(0.05, part_size_m * 0.6)))
    tile_m = max(0.0005, float(tile_size_m_override) if tile_size_m_override is not None else default_tile)
    if used_textures is not None:
        used_textures.append({"slot": slot_name, "file": str(path), "mode": f"normal_{coord_mode}"})

    if coord_mode in ("UV", "AUTO_UV_METRIC"):
        uv_scale = (1.0 / tile_m) if coord_mode == "AUTO_UV_METRIC" else max(1.0, part_size_m / tile_m)
        mp = add_node(nt, "ShaderNodeMapping", (loc[0] - 240, loc[1]), f"MapN_{slot_name}", parent=parent)
        sock_by_id(mp.inputs, "Scale").default_value = (uv_scale, uv_scale, uv_scale)
        nt.links.new(uv_coord_socket, sock_by_id(mp.inputs, "Vector"))

        tex = add_node(nt, "ShaderNodeTexImage", loc, f"TexN_{slot_name}", parent=parent)
        tex.image = img
        tex.projection = "FLAT"
        tex.interpolation = "Linear"
        nt.links.new(sock_by_id(mp.outputs, "Vector"), sock_by_id(tex.inputs, "Vector"))

        nm = add_node(nt, "ShaderNodeNormalMap", (loc[0] + 260, loc[1]), f"NormalMap_{slot_name}", parent=parent)
        nm.space = "TANGENT"
        nm.convention = "DIRECTX" if convention.upper() == "DIRECTX" else "OPENGL"
        if coord_mode == "AUTO_UV_METRIC" and hasattr(nm, "uv_map"):
            nm.uv_map = uv_layer_name
        sock_by_id(nm.inputs, "Strength").default_value = float(strength)
        nt.links.new(sock_by_id(tex.outputs, "Color"), sock_by_id(nm.inputs, "Color"))
        return sock_by_id(nm.outputs, "Normal")

    # UV-less CAD geometry: True 3-axis tangent normal reorientation!
    tri_scale = 1.0 / tile_m
    return wire_triplanar_normal_map(
        nt=nt,
        image=img,
        object_coord_socket=obj_coord_socket,
        scale=tri_scale,
        strength=strength,
        convention=convention,
        sharpness=4.0,
        loc=loc,
        parent=parent,
    )


def _assign_material(mat: bpy.types.Material, spec: dict) -> List[str]:
    assigned: List[str] = []
    target_objs = spec.get("target_objects") or []
    target_slots = spec.get("target_slots") or []
    target_assignments = spec.get("target_assignments") or []
    enable_caustics = bool((spec.get("family_params") or {}).get("enable_shadow_caustics", False))

    def _assign_one(obj: bpy.types.Object, slots_list: List[int]) -> None:
        if slots_list:
            for s_idx in slots_list:
                if int(s_idx)<0:
                    raise ValueError("Material slot indices are nonnegative")
                idx_i = int(s_idx)
                while len(obj.data.materials) <= idx_i:
                    obj.data.materials.append(None)
                obj.data.materials[idx_i] = mat
        else:
            if len(obj.data.materials) == 0:
                obj.data.materials.append(mat)
            else:
                obj.data.materials[0] = mat
        if enable_caustics and hasattr(obj, "cycles") and hasattr(obj.cycles, "is_caustics_caster"):
            obj.cycles.is_caustics_caster = True
        if obj.name not in assigned:
            assigned.append(obj.name)

    for obj_name in target_objs:
        obj = bpy.data.objects.get(obj_name)
        if obj is None or obj.type != "MESH":
            continue
        _assign_one(obj, [int(s) for s in target_slots])

    for entry in target_assignments:
        if not isinstance(entry, dict) or not entry.get("object"):
            continue
        obj = bpy.data.objects.get(str(entry["object"]))
        if obj is None or obj.type != "MESH":
            continue
        if "slots" in entry and entry["slots"] is not None:
            e_slots = [int(s) for s in entry["slots"]]
        elif "slot" in entry and entry["slot"] is not None:
            e_slots = [int(entry["slot"])]
        else:
            e_slots = []
        _assign_one(obj, e_slots)

    return assigned


# ---------------------------------------------------------------------------
# Family Default Presets (Physically Grounded Baseline Before Spec Overrides)
# ---------------------------------------------------------------------------

def _family_defaults(family: str, variant: str) -> dict:
    d: Dict[str, Any] = {
        "is_conductor": False,
        "base_color_linear": (0.28, 0.28, 0.28),
        "edge_tint_linear": (0.92, 0.92, 0.92),
        "metallic": 0.0,
        "roughness": 0.35,
        "roughness_delta": 0.05,
        "diffuse_roughness": 0.0,
        "ior": 1.50,
        "anisotropy": 0.0,
        "anisotropy_mode": "LINEAR_UV",
        "coat_weight": 0.0,
        "coat_roughness": 0.025,
        "coat_ior": 1.50,
        "thin_film_thickness_nm": 0.0,
        "thin_film_ior": 1.38,
        "thin_wall": False,
        "transmission_weight": 0.0,
        "sss_weight": 0.0,
        "sss_scale_m": 0.005,
        "sss_radius": (1.0, 0.35, 0.2),
        "sheen_weight": 0.0,
        "sheen_roughness": 0.5,
        # Default non-metallic underlayer & opt-in auto metal chipping (prevents chrome patches on leather/linen/plastic!)
        "allow_auto_chip_underlayer": False,
        "underlayer_color_linear": (0.28, 0.28, 0.28),
        "underlayer_metallic": 0.0,
        "underlayer_roughness": 0.55,
    }

    if family == "precision_metal":
        d.update(
            is_conductor=True, metallic=1.0, base_color_linear=(0.63, 0.62, 0.60),
            edge_tint_linear=(0.82, 0.83, 0.85), roughness=0.22, anisotropy=0.65,
            allow_auto_chip_underlayer=True, underlayer_color_linear=(0.74, 0.73, 0.72),
            underlayer_metallic=1.0, underlayer_roughness=0.16,
        )
        if "crinkle" in variant or "wrinkle" in variant:
            # Vintage jet-black baked crinkle enamel (true jet-black 0.016, glossy satin ridges, brushed brass chip base!)
            d.update(
                is_conductor=False, metallic=0.0, base_color_linear=(0.016, 0.017, 0.019),
                roughness=0.28, specular_ior_level=0.55, anisotropy=0.0,
                coat_weight=0.18, coat_roughness=0.20, coat_ior=1.52,
                allow_auto_chip_underlayer=True, underlayer_color_linear=(0.82, 0.60, 0.22),
                underlayer_metallic=1.0, underlayer_roughness=0.16,
            )
        elif any(k in variant for k in ("antique_gold", "carved_gold", "gilded", "gilt", "oxidized_bronze", "antique_bronze", "aged_bronze", "aged_brass")):
            is_gold_v = any(k in variant for k in ("gold", "gilt", "gilded"))
            d.update(
                is_conductor=True, metallic=1.0,
                base_color_linear=(0.88, 0.66, 0.24) if is_gold_v else (0.72, 0.50, 0.20),
                edge_tint_linear=(1.0, 0.88, 0.56) if is_gold_v else (0.94, 0.78, 0.48),
                roughness=0.17 if is_gold_v else 0.20, anisotropy=0.0,
                allow_auto_chip_underlayer=False,
            )
        elif "sunburst" in variant:
            # Refined horology sunburst dial (metallic sheen + center-pinch-free fade + clearcoat lacquer glaze!)
            d.update(
                is_conductor=True, metallic=0.92, base_color_linear=(0.055, 0.135, 0.295),
                edge_tint_linear=(0.34, 0.52, 0.82), roughness=0.20, anisotropy=0.72,
                anisotropy_mode="RADIAL_Z", coat_weight=0.60, coat_roughness=0.04, coat_ior=1.52,
                allow_auto_chip_underlayer=False,
            )
        elif "titanium" in variant:
            d.update(base_color_linear=(0.542, 0.497, 0.449), edge_tint_linear=(0.695, 0.726, 0.770), conductor_ior=(2.74, 2.54, 2.27), conductor_extinction=(3.81, 3.43, 3.04), roughness=0.24)
            if "thinfilm" in variant or "anodized" in variant:
                d.update(thin_film_thickness_nm=62.0, thin_film_ior=2.45)
        elif "baffle" in variant or "optical_black" in variant or "shroud" in variant:
            # Ultra-dark anti-reflective optical black lens baffle (AR glass glints pop against pitch black!)
            d.update(
                is_conductor=False, metallic=0.08, base_color_linear=(0.010, 0.010, 0.011),
                roughness=0.62, diffuse_roughness=0.55, specular_ior_level=0.12, anisotropy=0.0,
                coat_weight=0.0, allow_auto_chip_underlayer=False, underlayer_metallic=0.0,
            )
        elif "anodized" in variant or "sandblast" in variant or "beadblast" in variant:
            is_dark_anod = ("black" in variant) or ("dark" in variant) or ("obsidian" in variant)
            d.update(
                is_conductor=True,
                metallic=0.92 if is_dark_anod else 1.0,
                base_color_linear=(0.020, 0.021, 0.024) if is_dark_anod else (0.35, 0.36, 0.38),
                edge_tint_linear=(0.14, 0.145, 0.155) if is_dark_anod else (0.78, 0.79, 0.81),
                roughness=0.27 if is_dark_anod else 0.30,
                anisotropy=0.0 if ("beadblast" in variant or "sandblast" in variant) else 0.15,
            )
        elif "perlage" in variant or "geneva" in variant:
            d.update(base_color_linear=(0.78, 0.77, 0.75), roughness=0.26, anisotropy=0.88, anisotropy_mode="PERLAGE" if "perlage" in variant else "LINEAR_UV")
        elif "radial_x" in variant:
            d.update(anisotropy=0.75, anisotropy_mode="RADIAL_X", roughness=0.22)
        elif "radial_y" in variant:
            d.update(anisotropy=0.75, anisotropy_mode="RADIAL_Y", roughness=0.22)
        elif "radial" in variant:
            d.update(anisotropy=0.75, anisotropy_mode="RADIAL_Z", roughness=0.22)
        elif "forged" in variant:
            d.update(base_color_linear=(0.24, 0.24, 0.25), roughness=0.42, anisotropy=0.0)
        elif "polished" in variant:
            d.update(base_color_linear=(0.913, 0.921, 0.925), roughness=0.05, anisotropy=0.0)

    elif family == "automotive_paint":
        d.update(
            is_conductor=False, metallic=0.0, base_color_linear=(0.032, 0.036, 0.042),
            roughness=0.32, coat_weight=1.0, coat_roughness=0.02, coat_ior=1.65,
            allow_auto_chip_underlayer=True, underlayer_color_linear=(0.68, 0.69, 0.70),
            underlayer_metallic=1.0, underlayer_roughness=0.22,
        )
        if "metallic" in variant or "flake" in variant:
            d.update(is_conductor=True, metallic=0.88, base_color_linear=(0.045, 0.052, 0.062), roughness=0.28)
        elif "pearl" in variant:
            d.update(base_color_linear=(0.78, 0.79, 0.81), roughness=0.25, coat_ior=1.80, thin_film_thickness_nm=320.0, thin_film_ior=1.30)
        elif "carbon" in variant:
            d.update(
                is_conductor=False, metallic=0.52, base_color_linear=(0.032, 0.033, 0.035),
                roughness=0.34, anisotropy=0.70, coat_weight=1.0, coat_roughness=0.02, coat_ior=1.54,
                allow_auto_chip_underlayer=False, underlayer_metallic=0.0, underlayer_color_linear=(0.055, 0.055, 0.060),
            )
        if "swirl" in variant:
            d.update(is_conductor=True, metallic=0.85, roughness=0.24, coat_roughness=0.032, coat_ior=1.75)

    elif family == "electronics_backplate":
        d.update(
            is_conductor=True, metallic=1.0, base_color_linear=(0.24, 0.25, 0.27), roughness=0.26,
            allow_auto_chip_underlayer=True, underlayer_color_linear=(0.74, 0.75, 0.77),
            underlayer_metallic=1.0, underlayer_roughness=0.16,
        )
        if "crinkle" in variant or "wrinkle" in variant:
            d.update(
                is_conductor=False, metallic=0.0, base_color_linear=(0.016, 0.017, 0.019),
                roughness=0.28, specular_ior_level=0.55, anisotropy=0.0,
                coat_weight=0.18, coat_roughness=0.20, coat_ior=1.52,
                allow_auto_chip_underlayer=True, underlayer_color_linear=(0.82, 0.60, 0.22),
                underlayer_metallic=1.0, underlayer_roughness=0.16,
            )
        elif "powder_coat" in variant or "painted" in variant:
            d.update(
                is_conductor=False, metallic=0.0, base_color_linear=(0.14, 0.17, 0.11),
                roughness=0.33, specular_ior_level=0.48, coat_weight=0.0,
                allow_auto_chip_underlayer=True, underlayer_color_linear=(0.76, 0.77, 0.79),
                underlayer_metallic=1.0, underlayer_roughness=0.16,
            )
        elif any(k in variant for k in ("abs", "plastic", "polymer", "molded")):
            d.update(
                is_conductor=False, metallic=0.0, base_color_linear=(0.028, 0.029, 0.032),
                roughness=0.46, diffuse_roughness=0.25, specular_ior_level=0.45,
                allow_auto_chip_underlayer=False, underlayer_metallic=0.0,
            )
        elif "baffle" in variant or "optical_black" in variant or "shroud" in variant:
            d.update(
                is_conductor=False, metallic=0.08, base_color_linear=(0.010, 0.010, 0.011),
                roughness=0.62, diffuse_roughness=0.55, specular_ior_level=0.12, anisotropy=0.0,
                coat_weight=0.0, allow_auto_chip_underlayer=False, underlayer_metallic=0.0,
            )
        elif "frosted" in variant or "ag_glass" in variant:
            # Precision acid-etched satin AG frosted glass (v1.3: macro-resolved crystal grain, ZERO blurry fog!)
            d.update(
                is_conductor=False, metallic=0.34, base_color_linear=(0.24, 0.27, 0.25),
                roughness=0.25, roughness_delta=0.025, specular_ior_level=0.52,
                coat_weight=0.40, coat_roughness=0.16, coat_ior=1.52,
                allow_auto_chip_underlayer=False, underlayer_metallic=0.0,
            )
        elif "flake" in variant:
            d.update(roughness=0.20, coat_weight=1.0, coat_roughness=0.015, coat_ior=1.52)
        elif "iridescent" in variant or "coated" in variant:
            d.update(roughness=0.14, anisotropy=0.55, thin_film_thickness_nm=340.0, thin_film_ior=1.45)
        elif "cnc" in variant:
            d.update(base_color_linear=(0.56, 0.54, 0.50), roughness=0.22, anisotropy=0.65, coat_weight=0.25)
        elif "lacquer" in variant:
            # Dielectric black obsidian piano lacquer (metallic=0.02 prevents silver-grey washout!)
            d.update(is_conductor=False, metallic=0.02, base_color_linear=(0.024, 0.025, 0.028), roughness=0.18, coat_weight=1.0, coat_roughness=0.014, coat_ior=1.60)

    elif family == "optical_glass_liquid":
        d.update(is_conductor=False, base_color_linear=(0.99, 0.99, 0.99), roughness=0.01, ior=1.52, transmission_weight=1.0)
        if variant in {"pmma","acrylic"}:
            d.update(ior=1.49, specular_ior_level=.50)
        elif "liquid_water" in variant:
            d.update(ior=1.333, roughness=0.0, volume_absorption_linear=(0.92, 0.97, 0.98), volume_density=1.2)
        elif "liquid_amber" in variant:
            d.update(ior=1.355, roughness=0.0, volume_absorption_linear=(0.82, 0.36, 0.06), volume_density=18.0)
        elif "colored_bottle" in variant:
            d.update(ior=1.52, roughness=0.015, volume_absorption_linear=(0.45, 0.72, 0.50), volume_density=12.0)
        elif "frosted" in variant:
            d.update(roughness=0.32, coat_weight=1.0, coat_roughness=0.02)
        elif "sapphire" in variant:
            # Restrained horology sapphire AR (102-118 nm @ IOR 1.38 -> whisper-subtle navy glint, ZERO neon purple!)
            d.update(ior=1.77, roughness=0.004, thin_film_thickness_nm=108.0, thin_film_ior=1.38)
        elif "ar_camera" in variant:
            d.update(ior=1.55, roughness=0.0, thin_film_thickness_nm=110.0, thin_film_ior=1.38)
        elif "fluted" in variant or "headlight" in variant:
            d.update(ior=1.54, roughness=0.03)

    elif family == "diamond_gemstone":
        if "metal" in variant or "jewelry" in variant:
            d.update(is_conductor=True, metallic=1.0, base_color_linear=(0.98, 0.76, 0.56), edge_tint_linear=(1.0, 0.90, 0.78), roughness=0.03)
        else:
            d.update(is_conductor=False, base_color_linear=(1.0, 1.0, 1.0), roughness=0.0, ior=2.4175, abbe_number=55.3, transmission_weight=1.0)

    elif family == "subsurface_organic":
        d.update(is_conductor=False, base_color_linear=(0.18, 0.52, 0.30), roughness=0.14, ior=1.52, sss_weight=0.85, sss_scale_m=0.008, sss_radius=(0.35, 0.95, 0.45))
        if any(k in variant for k in ("agate", "malachite", "carnelian", "chalcedony", "jade")):
            # Crystalline banded agate / chalcedony (real Transmission 0.58 + Volume Absorption + restrained SSS!)
            if "malachite" in variant or "emerald" in variant or "jade" in variant:
                d.update(
                    base_color_linear=(0.032, 0.24, 0.12), roughness=0.045, ior=1.54,
                    transmission_weight=0.56, sss_weight=0.34, sss_scale_m=0.005, sss_radius=(0.25, 0.90, 0.45),
                    volume_absorption_linear=(0.18, 0.68, 0.42), volume_density=16.0,
                    coat_weight=0.35, coat_roughness=0.018, coat_ior=1.54,
                )
            elif "carnelian" in variant or "amber" in variant or "red" in variant:
                d.update(
                    base_color_linear=(0.42, 0.068, 0.018), roughness=0.045, ior=1.54,
                    transmission_weight=0.60, sss_weight=0.36, sss_scale_m=0.0055, sss_radius=(1.0, 0.32, 0.08),
                    volume_absorption_linear=(0.82, 0.24, 0.06), volume_density=18.0,
                    coat_weight=0.35, coat_roughness=0.018, coat_ior=1.54,
                )
            else:  # smoky_banded_agate / gemstone_agate_3s
                d.update(
                    base_color_linear=(0.18, 0.15, 0.12), roughness=0.045, ior=1.54,
                    transmission_weight=0.58, sss_weight=0.34, sss_scale_m=0.005, sss_radius=(0.85, 0.62, 0.40),
                    volume_absorption_linear=(0.72, 0.58, 0.44), volume_density=16.0,
                    coat_weight=0.35, coat_roughness=0.018, coat_ior=1.54,
                )
        elif "tpu" in variant:
            d.update(base_color_linear=(0.76, 0.44, 0.08), roughness=0.22, sss_weight=0.90, sss_radius=(1.0, 0.55, 0.15), sss_scale_m=0.008)
        elif "cream" in variant:
            d.update(base_color_linear=(0.82, 0.65, 0.56), ior=1.0, roughness=0.35, sss_weight=1.0, coat_weight=1.0, coat_roughness=0.08, coat_ior=1.45)
        elif "lipstick" in variant or "wax" in variant:
            d.update(base_color_linear=(0.52, 0.045, 0.065), roughness=0.24, sss_weight=0.75, sss_scale_m=0.004, sss_radius=(1.0, 0.18, 0.14))
        elif "balloon" in variant or "thin" in variant:
            d.update(base_color_linear=(0.16, 0.54, 0.78), roughness=0.04, ior=1.48, thin_wall=True, transmission_weight=0.65, sss_weight=0.35, sss_radius=(1.0, 1.0, 1.0), sss_scale_m=0.015)

    elif family == "rubber_road_water":
        if "water" in variant:
            d.update(base_color_linear=(0.98, 0.99, 0.99), roughness=0.0, ior=1.333, transmission_weight=1.0, volume_absorption_linear=(0.40, 0.52, 0.42), volume_density=4.0)
        elif "asphalt" in variant:
            d.update(base_color_linear=(0.048, 0.048, 0.050), roughness=0.68, diffuse_roughness=0.55)
        elif "elastomer" in variant or "soft" in variant:
            d.update(base_color_linear=(0.036, 0.038, 0.042), roughness=0.52, ior=1.42, diffuse_roughness=0.35, sheen_weight=0.22, sheen_roughness=0.65, sss_weight=0.08, sss_scale_m=0.002)
        else:  # tire_rubber_dusty
            d.update(base_color_linear=(0.028, 0.028, 0.030), roughness=0.68, diffuse_roughness=0.48)

    elif family == "leather_fabric":
        if "leather" in variant:
            d.update(base_color_linear=(0.085, 0.045, 0.028), roughness=0.42, diffuse_roughness=0.28, specular_ior_level=0.38, sheen_weight=0.14, sheen_roughness=0.52)
        elif "silk" in variant or "satin" in variant:
            d.update(base_color_linear=(0.68, 0.50, 0.22), roughness=0.28, diffuse_roughness=0.35, specular_ior_level=0.32, anisotropy=0.42, sheen_weight=0.65, sheen_roughness=0.32, thin_wall=True, fabric_tile_m=0.02)
        elif "velvet" in variant or "suede" in variant:
            d.update(base_color_linear=(0.035, 0.175, 0.110), roughness=0.84, diffuse_roughness=0.88, specular_ior_level=0.10, sheen_weight=1.0, sheen_roughness=0.38, fabric_tile_m=0.025)
        elif "linen" in variant or "canvas" in variant or "cotton" in variant:
            d.update(base_color_linear=(0.48, 0.44, 0.37), roughness=0.82, diffuse_roughness=0.72, specular_ior_level=0.16, sheen_weight=0.72, sheen_roughness=0.48, thin_wall=True, fabric_tile_m=0.032)
        elif "nylon" in variant or "ripstop" in variant or "cordura" in variant:
            d.update(base_color_linear=(0.14, 0.15, 0.17), roughness=0.46, diffuse_roughness=0.55, specular_ior_level=0.28, anisotropy=0.32, sheen_weight=0.55, sheen_roughness=0.40, fabric_tile_m=0.025)
        elif "acoustic" in variant or "spacer" in variant or "mesh" in variant:
            d.update(base_color_linear=(0.075, 0.078, 0.085), roughness=0.78, diffuse_roughness=0.68, specular_ior_level=0.18, sheen_weight=0.58, sheen_roughness=0.48, fabric_tile_m=0.014)
        else:  # boucle_wool / terry_boucle_wool
            d.update(base_color_linear=(0.60, 0.54, 0.44), roughness=0.88, diffuse_roughness=0.82, specular_ior_level=0.14, sheen_weight=0.95, sheen_roughness=0.55, fabric_tile_m=0.045)

    elif family == "packaging_decal":
        d.update(base_color_linear=(0.038, 0.038, 0.042), roughness=0.74, diffuse_roughness=0.55)
        if "foil" in variant:
            d.update(underlayer_color_linear=(0.94, 0.74, 0.34), underlayer_metallic=1.0, underlayer_roughness=0.12)

    elif family == "screen_emissive_powder":
        if "glass" in variant:
            d.update(base_color_linear=(0.99, 0.99, 0.99), roughness=0.02, ior=1.52, transmission_weight=1.0)
        elif "powder" in variant:
            d.update(base_color_linear=(0.56, 0.30, 0.22), roughness=0.98, diffuse_roughness=0.85, sheen_weight=0.25)
        elif "led" in variant and "oled" not in variant:
            d.update(base_color_linear=(0.05, 0.05, 0.05), roughness=0.15, emission_strength=12.0)
        else:  # oled_screen_base (off-state glossy black glass unless emission texture or explicit strength provided!)
            d.update(base_color_linear=(0.022, 0.024, 0.028), roughness=0.08, coat_weight=1.0, coat_roughness=0.015, emission_strength=0.0)

    elif family == "architecture_mineral_wood":
        if variant in {"mineral","ore","mineral_ore","mineral_vein","ore_veins"} or variant.startswith(("ore_", "mineral_vein_")):
            d.update(base_color_linear=(0.038, 0.040, 0.044), roughness=0.58, diffuse_roughness=0.45, underlayer_color_linear=(0.58, 0.54, 0.46), underlayer_metallic=1.0, underlayer_roughness=0.24)
        elif "plywood_edge" in variant or "ply_edge" in variant:
            d.update(base_color_linear=(0.24, 0.14, 0.075), roughness=0.48, diffuse_roughness=0.35, coat_weight=0.08, coat_roughness=0.28)
        elif "plywood" in variant or "wood" in variant or "walnut" in variant or "oak" in variant or "birch" in variant:
            d.update(base_color_linear=(0.22, 0.11, 0.052), roughness=0.36, coat_weight=0.32, coat_roughness=0.12)
        elif any(t in variant for t in ("stoneware", "wabi", "pottery", "unglazed")):
            d.update(base_color_linear=(0.52, 0.46, 0.38), roughness=0.82, diffuse_roughness=0.76, specular_ior_level=0.26)
        else:
            # Starting hypotheses only. A scan or explicit finish can replace these.
            d.update(base_color_linear=(.32,.31,.29), roughness=.66, diffuse_roughness=.23)
            if any(t in variant for t in ("plaster","stucco","limewash")):
                d.update(base_color_linear=(.62,.60,.56), roughness=.76)
            elif "brick" in variant:
                d.update(base_color_linear=(.31,.125,.07), roughness=.71)
            elif any(t in variant for t in ("polished","glazed","honed")):
                d.update(roughness=.32 if "honed" in variant else .16, diffuse_roughness=.04)
    elif family == "surface":
        d.update(roughness=.45, roughness_delta=0., specular_ior_level=.5)

    elif family == "stylized_commercial_pbr":
        d.update(base_color_linear=(0.68, 0.32, 0.42), roughness=0.36, diffuse_roughness=0.25)
        if "metal" in variant:
            d.update(is_conductor=True, metallic=1.0, base_color_linear=(0.82, 0.83, 0.85), roughness=0.18, thin_film_thickness_nm=260.0, thin_film_ior=1.45)

    return d


# ---------------------------------------------------------------------------
# Skill v1.2 Specialized Shader Component Builders
# (Crinkle Enamel, Laminated Plywood Edge, Cathedral Hardwood, Pinch-Free Sunburst)
# ---------------------------------------------------------------------------

def _build_crinkle_enamel_nodes(
    nt: bpy.types.ShaderNodeTree,
    obj_coord: Any,
    albedo_sock: Any,
    base_normal_sock: Any,
    fparams: dict,
    parent: Any,
) -> Tuple[Any, Any, Any]:
    """Build authentic vintage baked jet-black Crinkle Enamel (v1.3).

    - 3x tighter cellular wrinkle pitch (`0.4-0.7 mm`, default `0.55 mm` -> `Scale ~ 1818`).
    - Domain-warped 3D `Voronoi(DISTANCE_TO_EDGE)` inverted into crisp narrow glossy ridges.
    - Glossy satin ridge tops (`Roughness 0.22-0.30`, default `0.24`) vs dark matte troughs (`0.55`).
    - Subtle trough cavity darkening keeping deep jet-black enamel (`0.014-0.022`) NEVER grey concrete!
    """
    pitch_m = max(0.00025, min(0.0012, float(fparams.get("crinkle_scale_m", 0.00055))))
    vor_scale = 1.0 / pitch_m
    ridge_r = max(0.16, min(0.34, float(fparams.get("crinkle_ridge_roughness", 0.24))))
    trough_r = max(0.45, min(0.70, float(fparams.get("crinkle_trough_roughness", 0.55))))

    # Subtle organic domain warp so baked-tung-oil wrinkles squiggle organically
    w_noise = add_node(nt, "ShaderNodeTexNoise", (-920, -680), "Crinkle_Warp_Noise", parent=parent)
    w_noise.noise_type = "FBM"
    sock_by_id(w_noise.inputs, "Scale").default_value = vor_scale * 0.42
    sock_by_id(w_noise.inputs, "Detail").default_value = 5.0
    sock_by_id(w_noise.inputs, "Roughness").default_value = 0.55
    nt.links.new(obj_coord, sock_by_id(w_noise.inputs, "Vector"))

    w_ctr = add_node(nt, "ShaderNodeVectorMath", (-740, -680), "Crinkle_Warp_Center", parent=parent)
    w_ctr.operation = "SUBTRACT"
    sock_by_id(w_ctr.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)
    nt.links.new(sock_by_id(w_noise.outputs, "Color"), sock_by_id(w_ctr.inputs, "Vector"))

    w_sc = add_node(nt, "ShaderNodeVectorMath", (-560, -680), "Crinkle_Warp_Amp", parent=parent)
    w_sc.operation = "SCALE"
    sock_by_id(w_sc.inputs, "Scale").default_value = pitch_m * 0.42
    nt.links.new(sock_by_id(w_ctr.outputs, "Vector"), sock_by_id(w_sc.inputs, "Vector"))

    w_pos = add_node(nt, "ShaderNodeVectorMath", (-380, -640), "Crinkle_Warped_Pos", parent=parent)
    w_pos.operation = "ADD"
    nt.links.new(obj_coord, sock_by_id(w_pos.inputs, "Vector"))
    nt.links.new(sock_by_id(w_sc.outputs, "Vector"), sock_by_id(w_pos.inputs, "Vector_001"))

    # Cellular wrinkle ridges via Voronoi DISTANCE_TO_EDGE inverted sharply
    vor = add_node(nt, "ShaderNodeTexVoronoi", (-200, -640), "Crinkle_Voronoi_D2E", parent=parent)
    vor.voronoi_dimensions = "3D"
    vor.feature = "DISTANCE_TO_EDGE"
    sock_by_id(vor.inputs, "Scale").default_value = vor_scale
    sock_by_id(vor.inputs, "Randomness").default_value = 0.92
    nt.links.new(sock_by_id(w_pos.outputs, "Vector"), sock_by_id(vor.inputs, "Vector"))

    ridge = add_map_range(nt, 0.0, 0.24, 1.0, 0.0, "SMOOTHERSTEP", True, (0, -640), "Crinkle_Crisp_Ridges", parent=parent)
    nt.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(ridge.inputs, "Value"))
    ridge_sock = sock_by_id(ridge.outputs, "Result")

    # High-frequency baked-lacquer micro-ripple inside ridges & troughs
    mrip = add_node(nt, "ShaderNodeTexNoise", (-200, -860), "Crinkle_MicroRipple", parent=parent)
    mrip.noise_type = "FBM"
    sock_by_id(mrip.inputs, "Scale").default_value = vor_scale * 3.6
    sock_by_id(mrip.inputs, "Detail").default_value = 6.0
    sock_by_id(mrip.inputs, "Roughness").default_value = 0.60
    nt.links.new(obj_coord, sock_by_id(mrip.inputs, "Vector"))

    h_mix = add_mix(nt, "FLOAT", factor=0.22, loc=(180, -720), label="Crinkle_Height_Combine", parent=parent)
    _, ah, bh, rh = mix_sockets(h_mix)
    nt.links.new(ridge_sock, ah)
    nt.links.new(sock_by_id(mrip.outputs, "Fac"), bh)

    cbump = add_bump(
        nt,
        strength=float(fparams.get("crinkle_bump_strength", 0.92)),
        distance_m=float(fparams.get("crinkle_bump_distance_m", 0.00018)),
        filter_width=0.05,
        invert=False,
        loc=(360, -700),
        label="Crinkle_Enamel_Bump",
        parent=parent,
    )
    nt.links.new(rh, sock_by_id(cbump.inputs, "Height"))
    nt.links.new(base_normal_sock, sock_by_id(cbump.inputs, "Normal"))

    # Glossy satin ridge tops (0.24) vs darker matte troughs (0.55)
    cr_rough = add_map_range(nt, 0.0, 1.0, trough_r, ridge_r, "SMOOTHERSTEP", True, (180, -520), "Crinkle_RidgeTrough_Rough", parent=parent)
    nt.links.new(ridge_sock, sock_by_id(cr_rough.inputs, "Value"))

    # Subtle cavity darkening in troughs so jet-black enamel stays deep obsidian (ZERO grey washout!)
    tr_dark = add_map_range(nt, 0.0, 1.0, 0.65, 1.0, "LINEAR", True, (180, -380), "Crinkle_Trough_AO", parent=parent)
    nt.links.new(ridge_sock, sock_by_id(tr_dark.inputs, "Value"))

    alb_m = add_mix(nt, "RGBA", "MULTIPLY", factor=0.88, loc=(360, -380), label="Crinkle_Trough_Darken", parent=parent)
    _, aal, bal, ral = mix_sockets(alb_m)
    nt.links.new(albedo_sock, aal)
    nt.links.new(sock_by_id(tr_dark.outputs, "Result"), bal)

    return ral, sock_by_id(cr_rough.outputs, "Result"), sock_by_id(cbump.outputs, "Normal")


def _build_plywood_edge_nodes(
    nt: bpy.types.ShaderNodeTree,
    obj_coord: Any,
    base_rgb: Tuple[float, float, float],
    fparams: dict,
    parent: Any,
    tag: str = "PlyEdge",
) -> Tuple[Any, Any, Any]:
    """Build authentic laminated multi-ply birch/walnut plywood edge (multi-ply veneer edge).

    - High-frequency `1.5-2.5 mm` plies (default `2.0 mm`) with subtle organic press undulation.
    - Razor-thin dark phenolic glue seams (`~0.13 mm`) with micro-recess groove.
    - Alternating longitudinal-grain vs porous end-grain anisotropic wood fibers (`modulo(ply_idx, 2)`).
    - Per-ply random shade & roughness variation via 1D `ShaderNodeTexWhiteNoise`.
    NEVER smooth brown sine-wave zebra stripes!
    """
    ply_mm = max(0.8, min(5.0, float(fparams.get("ply_thickness_mm", 2.0))))
    ply_m = ply_mm / 1000.0
    ply_axis = str(fparams.get("ply_axis", "Z")).strip().upper()
    if ply_axis not in ("X", "Y", "Z"):
        ply_axis = "Z"

    sep = add_node(nt, "ShaderNodeSeparateXYZ", (-980, -600), f"{tag}_CoordXYZ", parent=parent)
    nt.links.new(obj_coord, sock_by_id(sep.inputs, "Vector"))

    # Microscopic press-veneer undulation so plies look real, not laser-straight synthetic lines
    und = add_node(nt, "ShaderNodeTexNoise", (-980, -760), f"{tag}_Undulation", parent=parent)
    sock_by_id(und.inputs, "Scale").default_value = 6.5
    sock_by_id(und.inputs, "Detail").default_value = 3.0
    nt.links.new(obj_coord, sock_by_id(und.inputs, "Vector"))

    und_off = add_map_range(nt, 0.0, 1.0, -0.06, 0.06, "LINEAR", True, (-780, -760), f"{tag}_UndOffset", parent=parent)
    nt.links.new(sock_by_id(und.outputs, "Fac"), sock_by_id(und_off.inputs, "Value"))

    coord_div = add_node(nt, "ShaderNodeMath", (-780, -580), f"{tag}_StackCoord", parent=parent)
    coord_div.operation = "DIVIDE"
    nt.links.new(sock_by_id(sep.outputs, ply_axis), sock_by_id(coord_div.inputs, "Value"))
    sock_by_id(coord_div.inputs, "Value_001").default_value = ply_m

    stack_w = add_node(nt, "ShaderNodeMath", (-600, -620), f"{tag}_StackWarped", parent=parent)
    stack_w.operation = "ADD"
    nt.links.new(sock_by_id(coord_div.outputs, "Value"), sock_by_id(stack_w.inputs, "Value"))
    nt.links.new(sock_by_id(und_off.outputs, "Result"), sock_by_id(stack_w.inputs, "Value_001"))

    ply_idx = add_node(nt, "ShaderNodeMath", (-420, -540), f"{tag}_PlyIndex", parent=parent)
    ply_idx.operation = "FLOOR"
    nt.links.new(sock_by_id(stack_w.outputs, "Value"), sock_by_id(ply_idx.inputs, "Value"))

    ply_frac = add_node(nt, "ShaderNodeMath", (-420, -700), f"{tag}_PlyFrac", parent=parent)
    ply_frac.operation = "FRACT"
    nt.links.new(sock_by_id(stack_w.outputs, "Value"), sock_by_id(ply_frac.inputs, "Value"))

    # 1. Razor-thin dark phenolic glue seam at ply boundaries (d_edge = min(frac, 1 - frac))
    inv_f = add_node(nt, "ShaderNodeMath", (-240, -760), f"{tag}_OneMinusFrac", parent=parent)
    inv_f.operation = "SUBTRACT"
    sock_by_id(inv_f.inputs, "Value").default_value = 1.0
    nt.links.new(sock_by_id(ply_frac.outputs, "Value"), sock_by_id(inv_f.inputs, "Value_001"))

    d_edge = add_node(nt, "ShaderNodeMath", (-80, -720), f"{tag}_DistToGlue", parent=parent)
    d_edge.operation = "MINIMUM"
    nt.links.new(sock_by_id(ply_frac.outputs, "Value"), sock_by_id(d_edge.inputs, "Value"))
    nt.links.new(sock_by_id(inv_f.outputs, "Value"), sock_by_id(d_edge.inputs, "Value_001"))

    glue_mask = add_map_range(nt, 0.0, 0.068, 1.0, 0.0, "SMOOTHERSTEP", True, (100, -720), f"{tag}_GlueLineMask", parent=parent)
    nt.links.new(sock_by_id(d_edge.outputs, "Value"), sock_by_id(glue_mask.inputs, "Value"))
    glue_sock = sock_by_id(glue_mask.outputs, "Result")

    # 2. Per-ply random shade & parity (cross-banded even=long-grain vs odd=porous end-grain!)
    wn = add_node(nt, "ShaderNodeTexWhiteNoise", (-240, -500), f"{tag}_PerPlyRand", parent=parent)
    wn.noise_dimensions = "1D"
    nt.links.new(sock_by_id(ply_idx.outputs, "Value"), sock_by_id(wn.inputs, "W"))

    parity_raw = add_node(nt, "ShaderNodeMath", (-240, -620), f"{tag}_PlyParityRaw", parent=parent)
    parity_raw.operation = "MODULO"
    nt.links.new(sock_by_id(ply_idx.outputs, "Value"), sock_by_id(parity_raw.inputs, "Value"))
    sock_by_id(parity_raw.inputs, "Value_001").default_value = 2.0

    parity = add_node(nt, "ShaderNodeMath", (-80, -620), f"{tag}_PlyParity", parent=parent)
    parity.operation = "ABSOLUTE"
    parity.use_clamp = True
    nt.links.new(sock_by_id(parity_raw.outputs, "Value"), sock_by_id(parity.inputs, "Value"))
    parity_sock = sock_by_id(parity.outputs, "Value")

    # Even plies: elongated longitudinal sanded wood fibers
    m_long = add_node(nt, "ShaderNodeMapping", (-640, -960), f"{tag}_LongFiberMap", parent=parent)
    if ply_axis == "Z":
        sock_by_id(m_long.inputs, "Scale").default_value = (45.0, 420.0, 520.0)
    elif ply_axis == "X":
        sock_by_id(m_long.inputs, "Scale").default_value = (520.0, 45.0, 420.0)
    else:
        sock_by_id(m_long.inputs, "Scale").default_value = (45.0, 520.0, 420.0)
    nt.links.new(obj_coord, sock_by_id(m_long.inputs, "Vector"))

    n_long = add_node(nt, "ShaderNodeTexNoise", (-440, -960), f"{tag}_LongGrainFibers", parent=parent)
    n_long.noise_type = "FBM"
    sock_by_id(n_long.inputs, "Scale").default_value = 1.0
    sock_by_id(n_long.inputs, "Detail").default_value = 9.0
    sock_by_id(n_long.inputs, "Roughness").default_value = 0.65
    nt.links.new(sock_by_id(m_long.outputs, "Vector"), sock_by_id(n_long.inputs, "Vector"))

    # Odd plies: porous cross-cut end-grain vessels (fine micro-dots!)
    m_end = add_node(nt, "ShaderNodeMapping", (-640, -1140), f"{tag}_EndGrainMap", parent=parent)
    if ply_axis == "Z":
        sock_by_id(m_end.inputs, "Scale").default_value = (580.0, 580.0, 220.0)
    elif ply_axis == "X":
        sock_by_id(m_end.inputs, "Scale").default_value = (220.0, 580.0, 580.0)
    else:
        sock_by_id(m_end.inputs, "Scale").default_value = (580.0, 220.0, 580.0)
    nt.links.new(obj_coord, sock_by_id(m_end.inputs, "Vector"))

    n_end = add_node(nt, "ShaderNodeTexNoise", (-440, -1140), f"{tag}_EndGrainPores", parent=parent)
    n_end.noise_type = "FBM"
    sock_by_id(n_end.inputs, "Scale").default_value = 1.0
    sock_by_id(n_end.inputs, "Detail").default_value = 10.0
    sock_by_id(n_end.inputs, "Roughness").default_value = 0.72
    nt.links.new(sock_by_id(m_end.outputs, "Vector"), sock_by_id(n_end.inputs, "Vector"))

    fiber_mix = add_mix(nt, "FLOAT", factor=0.5, loc=(-140, -1040), label=f"{tag}_AltPlyFibers", parent=parent)
    ff, af, bf, rf = mix_sockets(fiber_mix)
    nt.links.new(parity_sock, ff)
    nt.links.new(sock_by_id(n_long.outputs, "Fac"), af)
    nt.links.new(sock_by_id(n_end.outputs, "Fac"), bf)

    # 3. Color: alternating light/dark plies + per-ply random tone + fibrous micro-streaks + razor dark glue line
    col_light = tuple(min(0.82, c * 1.24) for c in base_rgb)
    col_dark = tuple(max(0.024, c * 0.66) for c in base_rgb)
    col_glue = tuple(max(0.020, c * 0.16) for c in base_rgb)

    ply_tone_f = add_mix(nt, "FLOAT", factor=0.45, loc=(60, -520), label=f"{tag}_PlyShadeFac", parent=parent)
    _, apt, bpt, rpt = mix_sockets(ply_tone_f)
    nt.links.new(parity_sock, apt)
    nt.links.new(sock_by_id(wn.outputs, "Value"), bpt)

    ply_col = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(240, -520), label=f"{tag}_PlyBaseTone", parent=parent)
    fpc, apc, bpc, rpc = mix_sockets(ply_col)
    nt.links.new(rpt, fpc)
    apc.default_value = to_rgba(col_light)
    bpc.default_value = to_rgba(col_dark)

    # Modulate ply color by wood fiber streaks (0.76..1.12)
    fib_tone = add_map_range(nt, 0.20, 0.82, 0.76, 1.12, "SMOOTHERSTEP", True, (80, -940), f"{tag}_FiberTint", parent=parent)
    nt.links.new(rf, sock_by_id(fib_tone.inputs, "Value"))

    ply_fib_col = add_mix(nt, "RGBA", "MULTIPLY", factor=0.88, loc=(420, -560), label=f"{tag}_WoodFiberColor", parent=parent)
    _, apf, bpf, rpf = mix_sockets(ply_fib_col)
    nt.links.new(rpc, apf)
    nt.links.new(sock_by_id(fib_tone.outputs, "Result"), bpf)

    # Apply razor-thin dark phenolic glue line
    ply_glue_col = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(600, -560), label=f"{tag}_GlueLineColor", parent=parent)
    fpg, apg, bpg, rpg = mix_sockets(ply_glue_col)
    nt.links.new(glue_sock, fpg)
    nt.links.new(rpf, apg)
    bpg.default_value = to_rgba(col_glue)

    # 4. Roughness: long-grain plies smoother (0.38..0.48), porous end-grain plies rougher (0.54..0.68), glue satin-matte (0.58)
    r_ply = add_map_range(nt, 0.0, 1.0, 0.40, 0.62, "LINEAR", True, (240, -820), f"{tag}_PlyRough", parent=parent)
    nt.links.new(rpt, sock_by_id(r_ply.inputs, "Value"))

    r_glue = add_mix(nt, "FLOAT", factor=0.5, loc=(440, -820), label=f"{tag}_FinalRough", parent=parent)
    frg, arg, brg, rrg = mix_sockets(r_glue)
    nt.links.new(glue_sock, frg)
    nt.links.new(sock_by_id(r_ply.outputs, "Result"), arg)
    brg.default_value = 0.58

    # 5. Sanded fibrous height minus glue-seam micro-groove
    glue_recess = add_node(nt, "ShaderNodeMath", (260, -1040), f"{tag}_GlueRecess", parent=parent)
    glue_recess.operation = "MULTIPLY"
    nt.links.new(glue_sock, sock_by_id(glue_recess.inputs, "Value"))
    sock_by_id(glue_recess.inputs, "Value_001").default_value = 0.45

    h_final = add_node(nt, "ShaderNodeMath", (440, -1040), f"{tag}_FiberHeight", parent=parent)
    h_final.operation = "SUBTRACT"
    h_final.use_clamp = True
    nt.links.new(rf, sock_by_id(h_final.inputs, "Value"))
    nt.links.new(sock_by_id(glue_recess.outputs, "Value"), sock_by_id(h_final.inputs, "Value_001"))

    return rpg, rrg, sock_by_id(h_final.outputs, "Value")


def _build_hardwood_procedural_nodes(
    nt: bpy.types.ShaderNodeTree,
    main_coord: Any,
    base_rgb: Tuple[float, float, float],
    fparams: dict,
    parent: Any,
) -> Tuple[Any, Any, Any]:
    """Multi-octave distorted cathedral growth-ring hardwood + stretched Gabor open-pore bump
    (used ONLY as procedural fallback when no Poly Haven wood photogrammetry map is provided!).
    """
    # Lengthwise grain stretch (U / X along rail length when PBR_AutoUV box_pca is active!)
    wmap = add_node(nt, "ShaderNodeMapping", (-960, -540), "Wood_Grain_Stretch", parent=parent)
    sock_by_id(wmap.inputs, "Scale").default_value = (
        float(fparams.get("wood_grain_u_scale", 1.2)),
        float(fparams.get("wood_grain_v_scale", 9.5)),
        float(fparams.get("wood_grain_v_scale", 9.5)),
    )
    nt.links.new(main_coord, sock_by_id(wmap.inputs, "Vector"))

    # Domain warp for organic cathedral growth rings (NEVER straight Wave stripes!)
    warp_n = add_node(nt, "ShaderNodeTexNoise", (-760, -680), "Wood_Cathedral_Warp", parent=parent)
    warp_n.noise_type = "FBM"
    sock_by_id(warp_n.inputs, "Scale").default_value = 2.4
    sock_by_id(warp_n.inputs, "Detail").default_value = 5.0
    sock_by_id(warp_n.inputs, "Distortion").default_value = 0.65
    nt.links.new(sock_by_id(wmap.outputs, "Vector"), sock_by_id(warp_n.inputs, "Vector"))

    w_mix = add_mix(nt, "VECTOR", factor=0.22, loc=(-540, -580), label="Wood_Warped_Coords", parent=parent)
    _, aw, bw, rw = mix_sockets(w_mix)
    nt.links.new(sock_by_id(wmap.outputs, "Vector"), aw)
    nt.links.new(sock_by_id(warp_n.outputs, "Color"), bw)

    ring_n = add_node(nt, "ShaderNodeTexNoise", (-340, -540), "Wood_GrowthRings_Oct", parent=parent)
    ring_n.noise_type = "FBM"
    sock_by_id(ring_n.inputs, "Scale").default_value = 5.8
    sock_by_id(ring_n.inputs, "Detail").default_value = 8.0
    sock_by_id(ring_n.inputs, "Roughness").default_value = 0.55
    sock_by_id(ring_n.inputs, "Distortion").default_value = 1.4
    nt.links.new(rw, sock_by_id(ring_n.inputs, "Vector"))

    # Multi-harmonic ring profile via fract(ring_n * 6.0)
    r_mul = add_node(nt, "ShaderNodeMath", (-140, -540), "Wood_Ring_Freq", parent=parent)
    r_mul.operation = "MULTIPLY"
    nt.links.new(sock_by_id(ring_n.outputs, "Fac"), sock_by_id(r_mul.inputs, "Value"))
    sock_by_id(r_mul.inputs, "Value_001").default_value = 6.5

    r_frac = add_node(nt, "ShaderNodeMath", (40, -540), "Wood_Ring_Bands", parent=parent)
    r_frac.operation = "PINGPONG"
    nt.links.new(sock_by_id(r_mul.outputs, "Value"), sock_by_id(r_frac.inputs, "Value"))
    sock_by_id(r_frac.inputs, "Value_001").default_value = 1.0

    # Rich organic dark heartwood vs warm latewood color blend
    w_col = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(240, -540), label="Wood_Cathedral_Color", parent=parent)
    fwc, awc, bwc, rwc = mix_sockets(w_col)
    nt.links.new(sock_by_id(r_frac.outputs, "Value"), fwc)
    awc.default_value = to_rgba(tuple(max(0.022, c * 0.52) for c in base_rgb))
    bwc.default_value = to_rgba(tuple(min(0.82, c * 1.28) for c in base_rgb))

    # Stretched Blender 5.2.1 TexGabor open-pore grain bump
    gab = add_node(nt, "ShaderNodeTexGabor", (-340, -780), "Wood_OpenPore_Gabor", parent=parent)
    gab.gabor_type = "2D"
    sock_by_id(gab.inputs, "Scale").default_value = float(fparams.get("wood_pore_scale", 180.0))
    sock_by_id(gab.inputs, "Frequency").default_value = 2.8
    sock_by_id(gab.inputs, "Anisotropy").default_value = 0.94
    sock_by_id(gab.inputs, "Orientation 2D").default_value = 0.0
    nt.links.new(sock_by_id(wmap.outputs, "Vector"), sock_by_id(gab.inputs, "Vector"))

    # Subtle satin coat roughness variation driven by growth rings (0.08..0.18)
    coat_r = add_map_range(nt, 0.0, 1.0, 0.08, 0.18, "SMOOTHERSTEP", True, (240, -760), "Wood_Coat_RoughVar", parent=parent)
    nt.links.new(sock_by_id(r_frac.outputs, "Value"), sock_by_id(coat_r.inputs, "Value"))

    return rwc, sock_by_id(gab.outputs, "Value"), sock_by_id(coat_r.outputs, "Result")


def _build_sunburst_radial_nodes(
    nt: bpy.types.ShaderNodeTree,
    obj_coord: Any,
    aniso_mode: str,
    base_aniso: float,
    base_rough: float,
    base_normal_sock: Any,
    fparams: dict,
    parent: Any,
) -> Tuple[Any, Any, Any, Any]:
    """Refined horology sunburst radial dial (pinch-free radial sunburst):
    - Periodic `(cos(theta), sin(theta))` seamless 360-deg radial sunrays (ZERO atan2 seam!).
    - Soft center fade (`radius < 1.5 mm`) smoothly relaxing BOTH `Anisotropic` and bump to 0.0
      at the hand pinion -> 100% eliminates the harsh geometric center cone pinch!
    - Blended metallic micro-grain keeping `Roughness` smoothly in `0.16-0.24`.
    Returns `(rough_sock, normal_sock, aniso_weight_sock, radial_tangent_sock)`.
    """
    rad_idx = _radial_axis_index(aniso_mode)
    axis_letter = "Z" if (rad_idx is None or rad_idx < 0.5) else ("X" if rad_idx < 1.5 else "Y")

    sep = add_node(nt, "ShaderNodeSeparateXYZ", (-960, -560), "Sunburst_ObjXYZ", parent=parent)
    nt.links.new(obj_coord, sock_by_id(sep.inputs, "Vector"))

    if axis_letter == "Z":
        ax1, ax2 = sock_by_id(sep.outputs, "X"), sock_by_id(sep.outputs, "Y")
    elif axis_letter == "X":
        ax1, ax2 = sock_by_id(sep.outputs, "Y"), sock_by_id(sep.outputs, "Z")
    else:
        ax1, ax2 = sock_by_id(sep.outputs, "X"), sock_by_id(sep.outputs, "Z")

    plane_v = add_node(nt, "ShaderNodeCombineXYZ", (-760, -500), "Sunburst_Plane2D", parent=parent)
    nt.links.new(ax1, sock_by_id(plane_v.inputs, "X"))
    nt.links.new(ax2, sock_by_id(plane_v.inputs, "Y"))

    rad_len = add_node(nt, "ShaderNodeVectorMath", (-560, -480), "Sunburst_Radius_M", parent=parent)
    rad_len.operation = "LENGTH"
    nt.links.new(sock_by_id(plane_v.outputs, "Vector"), sock_by_id(rad_len.inputs, "Vector"))

    # Soft center fade (radius < 1.5 mm -> 0.0..1.0 across 0.3 mm..2.2 mm) killing geometric center cone pinch!
    fade_r = float(fparams.get("sunburst_center_fade_m", 0.0015))
    c_fade = add_map_range(
        nt, max(0.0001, fade_r * 0.20), max(0.0005, fade_r * 1.45), 0.0, 1.0,
        "SMOOTHERSTEP", True, (-340, -460), "Sunburst_CenterFade", parent=parent,
    )
    nt.links.new(sock_by_id(rad_len.outputs, "Value"), sock_by_id(c_fade.inputs, "Value"))
    fade_sock = sock_by_id(c_fade.outputs, "Result")

    aniso_w = add_node(nt, "ShaderNodeMath", (-120, -460), "Sunburst_AnisoWeight", parent=parent)
    aniso_w.operation = "MULTIPLY"
    aniso_w.use_clamp = True
    nt.links.new(fade_sock, sock_by_id(aniso_w.inputs, "Value"))
    sock_by_id(aniso_w.inputs, "Value_001").default_value = float(base_aniso)

    # Periodic (cos(theta), sin(theta)) seamless 360-deg radial sunrays!
    theta = add_node(nt, "ShaderNodeMath", (-760, -680), "Sunburst_Theta", parent=parent)
    theta.operation = "ARCTAN2"
    nt.links.new(ax2, sock_by_id(theta.inputs, "Value"))
    nt.links.new(ax1, sock_by_id(theta.inputs, "Value_001"))

    cos_t = add_node(nt, "ShaderNodeMath", (-560, -640), "Sunburst_Cos", parent=parent)
    cos_t.operation = "COSINE"
    nt.links.new(sock_by_id(theta.outputs, "Value"), sock_by_id(cos_t.inputs, "Value"))

    sin_t = add_node(nt, "ShaderNodeMath", (-560, -760), "Sunburst_Sin", parent=parent)
    sin_t.operation = "SINE"
    nt.links.new(sock_by_id(theta.outputs, "Value"), sock_by_id(sin_t.inputs, "Value"))

    r_slow = add_node(nt, "ShaderNodeMath", (-560, -880), "Sunburst_RadSlow", parent=parent)
    r_slow.operation = "MULTIPLY"
    nt.links.new(sock_by_id(rad_len.outputs, "Value"), sock_by_id(r_slow.inputs, "Value"))
    sock_by_id(r_slow.inputs, "Value_001").default_value = 0.15

    ray_coord = add_node(nt, "ShaderNodeCombineXYZ", (-360, -700), "Sunburst_PeriodicVec", parent=parent)
    nt.links.new(sock_by_id(cos_t.outputs, "Value"), sock_by_id(ray_coord.inputs, "X"))
    nt.links.new(sock_by_id(sin_t.outputs, "Value"), sock_by_id(ray_coord.inputs, "Y"))
    nt.links.new(sock_by_id(r_slow.outputs, "Value"), sock_by_id(ray_coord.inputs, "Z"))

    ray_n = add_node(nt, "ShaderNodeTexNoise", (-160, -660), "Sunburst_FineRays", parent=parent)
    ray_n.noise_type = "FBM"
    sock_by_id(ray_n.inputs, "Scale").default_value = float(fparams.get("sunburst_ray_density", 56.0))
    sock_by_id(ray_n.inputs, "Detail").default_value = 6.0
    sock_by_id(ray_n.inputs, "Roughness").default_value = 0.55
    nt.links.new(sock_by_id(ray_coord.outputs, "Vector"), sock_by_id(ray_n.inputs, "Vector"))

    # Subtle isotropic metallic micro-grain (blended 35% with radial sunrays -> 0.16..0.24 silky shimmer!)
    grain_n = add_node(nt, "ShaderNodeTexNoise", (-160, -880), "Sunburst_MetalMicroGrain", parent=parent)
    sock_by_id(grain_n.inputs, "Scale").default_value = 3400.0
    sock_by_id(grain_n.inputs, "Detail").default_value = 5.0
    nt.links.new(obj_coord, sock_by_id(grain_n.inputs, "Vector"))

    sheen_mix = add_mix(nt, "FLOAT", factor=0.35, loc=(40, -720), label="Sunburst_RayPlusGrain", parent=parent)
    _, asb, bsb, rsb = mix_sockets(sheen_mix)
    nt.links.new(sock_by_id(ray_n.outputs, "Fac"), asb)
    nt.links.new(sock_by_id(grain_n.outputs, "Fac"), bsb)

    r_lo = max(0.12, min(0.20, float(base_rough) - 0.04))
    r_hi = max(r_lo + 0.04, min(0.28, float(base_rough) + 0.04))
    sb_rough = add_map_range(nt, 0.0, 1.0, r_lo, r_hi, "SMOOTHERSTEP", True, (240, -640), "Sunburst_RoughMap", parent=parent)
    nt.links.new(rsb, sock_by_id(sb_rough.inputs, "Value"))

    # Soft center-faded delicate radial micro-bump (ZERO bump singularity at pinion!)
    b_str = add_node(nt, "ShaderNodeMath", (220, -800), "Sunburst_BumpStrFade", parent=parent)
    b_str.operation = "MULTIPLY"
    nt.links.new(fade_sock, sock_by_id(b_str.inputs, "Value"))
    sock_by_id(b_str.inputs, "Value_001").default_value = 0.24

    sb_bump = add_bump(nt, strength=0.24, distance_m=0.000010, filter_width=0.06, invert=False, loc=(400, -780), label="Sunburst_MicroBump", parent=parent)
    nt.links.new(sock_by_id(b_str.outputs, "Value"), sock_by_id(sb_bump.inputs, "Strength"))
    nt.links.new(rsb, sock_by_id(sb_bump.inputs, "Height"))
    nt.links.new(base_normal_sock, sock_by_id(sb_bump.inputs, "Normal"))

    tan = add_node(nt, "ShaderNodeTangent", (240, -960), f"Sunburst_Radial_{axis_letter}_Tangent", parent=parent)
    tan.direction_type = "RADIAL"
    tan.axis = axis_letter

    return (
        sock_by_id(sb_rough.outputs, "Result"),
        sock_by_id(sb_bump.outputs, "Normal"),
        sock_by_id(aniso_w.outputs, "Value"),
        sock_by_id(tan.outputs, "Tangent"),
    )


def _build_crystalline_agate_nodes(
    nt: bpy.types.ShaderNodeTree,
    obj_coord: Any,
    variant: str,
    base_rgb: Tuple[float, float, float],
    has_explicit_color: bool,
    metrics: dict,
    fparams: dict,
    parent: Any,
) -> Tuple[Any, Any, Any]:
    """Sharp crystalline banded chalcedony / mineral strata (ZERO blurry cartoon orange stripes!).

    Supports realistic geological presets (`malachite_emerald`, `deep_carnelian`, `smoky_banded_agate`)
    OR derives a sharp 6-stop chalcedony mineral palette from custom `base_color_linear`.
    Returns `(albedo_sock, rough_sock, transmission_sock)`.
    """
    preset = str(fparams.get("mineral_preset") or "").strip().lower()
    if not preset:
        if any(k in variant for k in ("malachite", "emerald", "jade")):
            preset = "malachite_emerald"
        elif any(k in variant for k in ("carnelian", "ruby", "red")):
            preset = "deep_carnelian"
        elif "smoky" in variant or not has_explicit_color:
            preset = "smoky_banded_agate"
        else:
            preset = "custom"

    # 2-stage geological strata domain warp
    w1 = add_node(nt, "ShaderNodeTexNoise", (-1020, 620), "Agate_Strata_Warp1", parent=parent)
    w1.noise_type = "FBM"
    sock_by_id(w1.inputs, "Scale").default_value = max(4.0, metrics["macro_scale"] * 1.4)
    sock_by_id(w1.inputs, "Detail").default_value = 5.0
    sock_by_id(w1.inputs, "Roughness").default_value = 0.55
    nt.links.new(obj_coord, sock_by_id(w1.inputs, "Vector"))

    w_mix = add_mix(nt, "VECTOR", factor=0.28, loc=(-800, 620), label="Agate_Warped_Pos", parent=parent)
    _, aw, bw, rw = mix_sockets(w_mix)
    nt.links.new(obj_coord, aw)
    nt.links.new(sock_by_id(w1.outputs, "Color"), bw)

    # High-detail crystalline chalcedony FBM strata (Detail=10, Roughness=0.62)
    strata_n = add_node(nt, "ShaderNodeTexNoise", (-580, 620), "Agate_Chalcedony_Strata", parent=parent)
    strata_n.noise_type = "FBM"
    sock_by_id(strata_n.inputs, "Scale").default_value = float(fparams.get("agate_band_scale", max(8.0, metrics["macro_scale"] * 2.2)))
    sock_by_id(strata_n.inputs, "Detail").default_value = 10.0
    sock_by_id(strata_n.inputs, "Roughness").default_value = 0.62
    sock_by_id(strata_n.inputs, "Distortion").default_value = 1.35
    nt.links.new(rw, sock_by_id(strata_n.inputs, "Vector"))

    s_mul = add_node(nt, "ShaderNodeMath", (-380, 620), "Agate_Band_Freq", parent=parent)
    s_mul.operation = "MULTIPLY"
    nt.links.new(sock_by_id(strata_n.outputs, "Fac"), sock_by_id(s_mul.inputs, "Value"))
    sock_by_id(s_mul.inputs, "Value_001").default_value = float(fparams.get("agate_band_count", 4.6))

    s_pp = add_node(nt, "ShaderNodeMath", (-200, 620), "Agate_Band_Fold", parent=parent)
    s_pp.operation = "PINGPONG"
    nt.links.new(sock_by_id(s_mul.outputs, "Value"), sock_by_id(s_pp.inputs, "Value"))
    sock_by_id(s_pp.inputs, "Value_001").default_value = 1.0
    band_sock = sock_by_id(s_pp.outputs, "Value")

    # Sharp 6-stop crystalline mineral ValToRGB (tight geological quartz/chalcedony veins!)
    ramp = add_node(nt, "ShaderNodeValToRGB", (20, 660), "Agate_Mineral_Strata_Ramp", parent=parent)
    cr = ramp.color_ramp
    cr.interpolation = "LINEAR"
    if preset == "malachite_emerald":
        stops = [
            (0.00, (0.014, 0.068, 0.036, 1.0)),
            (0.18, (0.022, 0.145, 0.072, 1.0)),
            (0.42, (0.042, 0.280, 0.145, 1.0)),
            (0.64, (0.120, 0.420, 0.255, 1.0)),
            (0.84, (0.025, 0.110, 0.055, 1.0)),
            (0.94, (0.520, 0.680, 0.560, 1.0)),
        ]
    elif preset == "deep_carnelian":
        stops = [
            (0.00, (0.110, 0.020, 0.008, 1.0)),
            (0.22, (0.340, 0.052, 0.014, 1.0)),
            (0.48, (0.540, 0.125, 0.028, 1.0)),
            (0.70, (0.680, 0.240, 0.058, 1.0)),
            (0.85, (0.180, 0.032, 0.010, 1.0)),
            (0.94, (0.740, 0.620, 0.480, 1.0)),
        ]
    elif preset == "smoky_banded_agate":
        stops = [
            (0.00, (0.032, 0.028, 0.025, 1.0)),
            (0.20, (0.135, 0.112, 0.095, 1.0)),
            (0.45, (0.320, 0.255, 0.185, 1.0)),
            (0.68, (0.520, 0.430, 0.310, 1.0)),
            (0.84, (0.085, 0.070, 0.058, 1.0)),
            (0.94, (0.760, 0.730, 0.680, 1.0)),
        ]
    else:
        c0, c1, c2 = base_rgb
        stops = [
            (0.00, (max(0.020, c0 * 0.22), max(0.020, c1 * 0.22), max(0.020, c2 * 0.22), 1.0)),
            (0.22, (max(0.022, c0 * 0.62), max(0.022, c1 * 0.62), max(0.022, c2 * 0.62), 1.0)),
            (0.50, (min(0.82, c0 * 1.05), min(0.82, c1 * 1.05), min(0.82, c2 * 1.05), 1.0)),
            (0.72, (min(0.84, c0 * 1.32 + 0.08), min(0.84, c1 * 1.32 + 0.08), min(0.84, c2 * 1.32 + 0.08), 1.0)),
            (0.85, (max(0.022, c0 * 0.35), max(0.022, c1 * 0.35), max(0.022, c2 * 0.35), 1.0)),
            (0.94, (min(0.84, c0 * 0.45 + 0.48), min(0.84, c1 * 0.45 + 0.48), min(0.84, c2 * 0.45 + 0.48), 1.0)),
        ]
    cr.elements[0].position = stops[0][0]
    cr.elements[0].color = stops[0][1]
    cr.elements[1].position = stops[-1][0]
    cr.elements[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = col
    nt.links.new(band_sock, sock_by_id(ramp.inputs, "Fac"))

    # Crisp lapidary polish roughness (0.03-0.07) + crystalline quartz transmission (0.45-0.72)
    r_map = add_map_range(nt, 0.0, 1.0, 0.068, 0.032, "SMOOTHERSTEP", True, (60, 460), "Agate_Crystal_Rough", parent=parent)
    nt.links.new(band_sock, sock_by_id(r_map.inputs, "Value"))

    tr_map = add_map_range(nt, 0.0, 1.0, 0.45, 0.72, "SMOOTHERSTEP", True, (60, 320), "Agate_Quartz_Trans", parent=parent)
    nt.links.new(band_sock, sock_by_id(tr_map.inputs, "Value"))

    return sock_by_id(ramp.outputs, "Color"), sock_by_id(r_map.outputs, "Result"), sock_by_id(tr_map.outputs, "Result")


def _build_wabi_sabi_stoneware_nodes(
    nt: bpy.types.ShaderNodeTree,
    obj_coord: Any,
    albedo_sock: Any,
    cur_rough_sock: Any,
    base_normal_sock: Any,
    base_rgb: Tuple[float, float, float],
    metrics: dict,
    fparams: dict,
    has_photo_normal: bool,
    parent: Any,
) -> Tuple[Any, Any, Any]:
    """Organic Wabi-Sabi Unglazed Stoneware (v1.3 — crisp porous raw sandy clay + warm Shigaraki kiln mottling!).

    - Strong coordinate domain-warp BEFORE 2 irregular scales of Voronoi mineral grog/iron specks.
    - Multiplies ALL specks by a low-frequency organic kiln-ash/iron cluster mask -> varied shapes & density pockets (ZERO polka-dots!).
    - Warm Shigaraki kiln-ash mottling across cream/buff/terracotta clay (luminous warm tonal depth — NEVER muddy flat dark brown!).
    - Subtle horizontal potter's-wheel throwing rings (Z-axis warped micro-grooves, `0.00007-0.00012 m`).
    - ALWAYS layers a crisp 2-octave gritty raw sandy clay micro-relief (`0.15-0.55 mm` porous feldspar/quartz sand grain,
      `bump_distance 0.00024-0.00034 m`, `strength 0.65-0.85`) ON TOP of throwing rings AND any Poly Haven plaster/clay map!
    """
    # 1. Organic domain warp BEFORE Voronoi (destroys uniform circular polka-dots!)
    sw_warp = add_node(nt, "ShaderNodeTexNoise", (-1040, -560), "Stoneware_MineralWarp", parent=parent)
    sw_warp.noise_type = "FBM"
    sock_by_id(sw_warp.inputs, "Scale").default_value = max(18.0, metrics["meso_scale"] * 1.4)
    sock_by_id(sw_warp.inputs, "Detail").default_value = 6.0
    sock_by_id(sw_warp.inputs, "Distortion").default_value = 0.85
    nt.links.new(obj_coord, sock_by_id(sw_warp.inputs, "Vector"))

    sw_ctr = add_node(nt, "ShaderNodeVectorMath", (-860, -560), "Stoneware_WarpCenter", parent=parent)
    sw_ctr.operation = "SUBTRACT"
    sock_by_id(sw_ctr.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)
    nt.links.new(sock_by_id(sw_warp.outputs, "Color"), sock_by_id(sw_ctr.inputs, "Vector"))

    sw_amp = add_node(nt, "ShaderNodeVectorMath", (-680, -560), "Stoneware_WarpAmp", parent=parent)
    sw_amp.operation = "SCALE"
    sock_by_id(sw_amp.inputs, "Scale").default_value = 0.009
    nt.links.new(sock_by_id(sw_ctr.outputs, "Vector"), sock_by_id(sw_amp.inputs, "Vector"))

    warped_p = add_node(nt, "ShaderNodeVectorMath", (-500, -540), "Stoneware_WarpedPos", parent=parent)
    warped_p.operation = "ADD"
    nt.links.new(obj_coord, sock_by_id(warped_p.inputs, "Vector"))
    nt.links.new(sock_by_id(sw_amp.outputs, "Vector"), sock_by_id(warped_p.inputs, "Vector_001"))

    # 2. Low-frequency organic kiln-ash / Shigaraki warmth cluster masks
    cl_n = add_node(nt, "ShaderNodeTexNoise", (-720, -340), "Stoneware_KilnCluster", parent=parent)
    cl_n.noise_type = "FBM"
    sock_by_id(cl_n.inputs, "Scale").default_value = max(3.5, metrics["macro_scale"] * 1.6)
    sock_by_id(cl_n.inputs, "Detail").default_value = 5.0
    sock_by_id(cl_n.inputs, "Distortion").default_value = 1.2
    nt.links.new(obj_coord, sock_by_id(cl_n.inputs, "Vector"))

    warm_n = add_node(nt, "ShaderNodeTexNoise", (-720, -140), "Stoneware_WarmMottle", parent=parent)
    warm_n.noise_type = "FBM"
    sock_by_id(warm_n.inputs, "Scale").default_value = max(6.5, metrics["macro_scale"] * 2.8)
    sock_by_id(warm_n.inputs, "Detail").default_value = 6.0
    sock_by_id(warm_n.inputs, "Roughness").default_value = 0.58
    sock_by_id(warm_n.inputs, "Distortion").default_value = 0.65
    nt.links.new(obj_coord, sock_by_id(warm_n.inputs, "Vector"))

    iron_cluster = add_map_range(nt, 0.34, 0.72, 0.0, 1.0, "SMOOTHERSTEP", True, (-500, -340), "Stoneware_IronClusterMask", parent=parent)
    nt.links.new(sock_by_id(cl_n.outputs, "Fac"), sock_by_id(iron_cluster.inputs, "Value"))

    feld_cluster = add_map_range(nt, 0.28, 0.68, 1.0, 0.0, "SMOOTHERSTEP", True, (-500, -200), "Stoneware_FeldClusterMask", parent=parent)
    nt.links.new(sock_by_id(cl_n.outputs, "Fac"), sock_by_id(feld_cluster.inputs, "Value"))

    # 3. Two irregular warped Voronoi scales (fine iron specks + coarse feldspar grog) gated by cluster masks!
    v_iron = add_node(nt, "ShaderNodeTexVoronoi", (-300, -500), "Stoneware_IronSpecks_Vor", parent=parent)
    v_iron.voronoi_dimensions = "3D"
    v_iron.feature = "F1"
    sock_by_id(v_iron.inputs, "Scale").default_value = float(fparams.get("iron_speck_scale", max(240.0, metrics["micro_scale"] * 0.85)))
    sock_by_id(v_iron.inputs, "Randomness").default_value = 1.0
    nt.links.new(sock_by_id(warped_p.outputs, "Vector"), sock_by_id(v_iron.inputs, "Vector"))

    iron_raw = add_map_range(nt, 0.0, 0.14, 1.0, 0.0, "SMOOTHERSTEP", True, (-100, -500), "Stoneware_IronRaw", parent=parent)
    nt.links.new(sock_by_id(v_iron.outputs, "Distance"), sock_by_id(iron_raw.inputs, "Value"))

    iron_mask = add_node(nt, "ShaderNodeMath", (80, -460), "Stoneware_IronClustered", parent=parent)
    iron_mask.operation = "MULTIPLY"
    iron_mask.use_clamp = True
    nt.links.new(sock_by_id(iron_raw.outputs, "Result"), sock_by_id(iron_mask.inputs, "Value"))
    nt.links.new(sock_by_id(iron_cluster.outputs, "Result"), sock_by_id(iron_mask.inputs, "Value_001"))

    v_feld = add_node(nt, "ShaderNodeTexVoronoi", (-300, -700), "Stoneware_FeldsparGrog_Vor", parent=parent)
    v_feld.voronoi_dimensions = "3D"
    v_feld.feature = "F1"
    sock_by_id(v_feld.inputs, "Scale").default_value = float(fparams.get("feldspar_grog_scale", max(75.0, metrics["meso_scale"] * 1.8)))
    sock_by_id(v_feld.inputs, "Randomness").default_value = 1.0
    nt.links.new(sock_by_id(warped_p.outputs, "Vector"), sock_by_id(v_feld.inputs, "Vector"))

    feld_raw = add_map_range(nt, 0.0, 0.11, 1.0, 0.0, "SMOOTHERSTEP", True, (-100, -700), "Stoneware_FeldRaw", parent=parent)
    nt.links.new(sock_by_id(v_feld.outputs, "Distance"), sock_by_id(feld_raw.inputs, "Value"))

    feld_mask = add_node(nt, "ShaderNodeMath", (80, -660), "Stoneware_FeldClustered", parent=parent)
    feld_mask.operation = "MULTIPLY"
    feld_mask.use_clamp = True
    nt.links.new(sock_by_id(feld_raw.outputs, "Result"), sock_by_id(feld_mask.inputs, "Value"))
    nt.links.new(sock_by_id(feld_cluster.outputs, "Result"), sock_by_id(feld_mask.inputs, "Value_001"))

    # 4. Rich 2-octave gritty raw sandy clay micro-relief (0.15-0.55 mm porous feldspar/quartz sand grain!)
    # ALWAYS layered crisply ON TOP of throwing rings AND any smooth Poly Haven plaster/clay map!
    sand_coarse = add_node(nt, "ShaderNodeTexNoise", (-320, -1140), "Stoneware_SandGrit_Coarse", parent=parent)
    sand_coarse.noise_type = "FBM"
    sock_by_id(sand_coarse.inputs, "Scale").default_value = float(fparams.get("clay_coarse_scale", 2000.0))  # ~0.50 mm
    sock_by_id(sand_coarse.inputs, "Detail").default_value = 8.0
    sock_by_id(sand_coarse.inputs, "Roughness").default_value = 0.68
    sock_by_id(sand_coarse.inputs, "Distortion").default_value = 0.25
    nt.links.new(obj_coord, sock_by_id(sand_coarse.inputs, "Vector"))

    sand_fine = add_node(nt, "ShaderNodeTexNoise", (-320, -1340), "Stoneware_SandGrit_Fine", parent=parent)
    sand_fine.noise_type = "FBM"
    sock_by_id(sand_fine.inputs, "Scale").default_value = float(fparams.get("clay_tooth_scale", 5400.0))  # ~0.18 mm
    sock_by_id(sand_fine.inputs, "Detail").default_value = 10.0
    sock_by_id(sand_fine.inputs, "Roughness").default_value = 0.74
    sock_by_id(sand_fine.inputs, "Distortion").default_value = 0.15
    nt.links.new(obj_coord, sock_by_id(sand_fine.inputs, "Vector"))

    sand_comb = add_mix(nt, "FLOAT", factor=0.48, loc=(-100, -1220), label="Stoneware_SandGrit_2Oct", parent=parent)
    _, asg, bsg, rsg = mix_sockets(sand_comb)
    nt.links.new(sock_by_id(sand_coarse.outputs, "Fac"), asg)
    nt.links.new(sock_by_id(sand_fine.outputs, "Fac"), bsg)

    sand_crisp = add_map_range(nt, 0.22, 0.78, 0.0, 1.0, "SMOOTHERSTEP", True, (80, -1220), "Stoneware_SandPore_Crisp", parent=parent)
    nt.links.new(rsg, sock_by_id(sand_crisp.inputs, "Value"))
    sand_sock = sock_by_id(sand_crisp.outputs, "Result")

    # 5. Luminous warm Shigaraki kiln-ash mottling across cream/buff/terracotta clay (NEVER muddy dark flat brown!)
    kiln_warm_fac = add_map_range(nt, 0.22, 0.78, 0.0, 1.0, "SMOOTHERSTEP", True, (-220, 680), "Stoneware_WarmMottle_Fac", parent=parent)
    nt.links.new(sock_by_id(warm_n.outputs, "Fac"), sock_by_id(kiln_warm_fac.inputs, "Value"))

    # Balanced warm multiplicative tint: terracotta blush (1.08, 0.90, 0.74) <-> luminous cream/buff (1.16, 1.13, 1.06)
    warm_palette = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(-40, 720), label="Stoneware_KilnPalette", parent=parent)
    fwp, awp, bwp, rwp = mix_sockets(warm_palette)
    nt.links.new(sock_by_id(kiln_warm_fac.outputs, "Result"), fwp)
    awp.default_value = (1.08, 0.90, 0.74, 1.0)
    bwp.default_value = (1.16, 1.13, 1.06, 1.0)

    warm_mul = add_mix(nt, "RGBA", "MULTIPLY", factor=0.72, loc=(140, 680), label="Stoneware_WarmKilnMottle", parent=parent)
    _, awm, bwm, rwm = mix_sockets(warm_mul)
    nt.links.new(albedo_sock, awm)
    nt.links.new(rwp, bwm)

    # Subtle kiln-ash edge modulation (0.86..1.08 -> preserves bright warm clay luminance!)
    ash_mod = add_map_range(nt, 0.20, 0.80, 0.86, 1.08, "SMOOTHERSTEP", True, (140, 500), "Stoneware_YohenFlash_Mod", parent=parent)
    nt.links.new(sock_by_id(cl_n.outputs, "Fac"), sock_by_id(ash_mod.inputs, "Value"))

    yohen_m = add_mix(nt, "RGBA", "MULTIPLY", factor=0.55, loc=(300, 620), label="Stoneware_YohenFlash", parent=parent)
    _, ay, by, ry = mix_sockets(yohen_m)
    nt.links.new(rwm, ay)
    nt.links.new(sock_by_id(ash_mod.outputs, "Result"), by)

    # Tactile sandy micro-pore AO (subtle 0.87..1.05 relief shading inside micro-pores!)
    pore_ao = add_map_range(nt, 0.0, 1.0, 0.87, 1.05, "LINEAR", True, (300, 440), "Stoneware_SandPore_AO", parent=parent)
    nt.links.new(sand_sock, sock_by_id(pore_ao.inputs, "Value"))

    pore_ao_m = add_mix(nt, "RGBA", "MULTIPLY", factor=0.52, loc=(440, 620), label="Stoneware_SandPore_Tint", parent=parent)
    _, apa, bpa, rpa = mix_sockets(pore_ao_m)
    nt.links.new(ry, apa)
    nt.links.new(sock_by_id(pore_ao.outputs, "Result"), bpa)

    # Clustered pale quartz/feldspar grains + dark vitrified iron spots
    feld_col = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(580, 620), label="Stoneware_FeldsparTint", parent=parent)
    ffm, afm, bfm, rfm = mix_sockets(feld_col)
    nt.links.new(sock_by_id(feld_mask.outputs, "Value"), ffm)
    nt.links.new(rpa, afm)
    bfm.default_value = to_rgba(tuple(min(0.84, c * 1.28 + 0.14) for c in base_rgb))

    iron_col = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(720, 620), label="Stoneware_IronTint", parent=parent)
    fim, aim, bim, rim = mix_sockets(iron_col)
    nt.links.new(sock_by_id(iron_mask.outputs, "Value"), fim)
    nt.links.new(rfm, aim)
    bim.default_value = (0.048, 0.038, 0.030, 1.0)
    albedo_out = rim

    # 6. Subtle horizontal potter's-wheel throwing rings (Z-axis warped micro-grooves, 0.00007-0.00012 m!)
    sep_z = add_node(nt, "ShaderNodeSeparateXYZ", (-680, -920), "Stoneware_PosZ", parent=parent)
    nt.links.new(obj_coord, sock_by_id(sep_z.inputs, "Vector"))
    wob_n = add_node(nt, "ShaderNodeTexNoise", (-680, -1080), "Stoneware_RingWobble", parent=parent)
    sock_by_id(wob_n.inputs, "Scale").default_value = 5.5
    sock_by_id(wob_n.inputs, "Detail").default_value = 3.0
    nt.links.new(obj_coord, sock_by_id(wob_n.inputs, "Vector"))
    wob_s = add_map_range(nt, 0.0, 1.0, -0.0018, 0.0018, "LINEAR", True, (-480, -1080), "Stoneware_RingWobbleAmp", parent=parent)
    nt.links.new(sock_by_id(wob_n.outputs, "Fac"), sock_by_id(wob_s.inputs, "Value"))
    z_warped = add_node(nt, "ShaderNodeMath", (-300, -960), "Stoneware_ZWarped", parent=parent)
    z_warped.operation = "ADD"
    nt.links.new(sock_by_id(sep_z.outputs, "Z"), sock_by_id(z_warped.inputs, "Value"))
    nt.links.new(sock_by_id(wob_s.outputs, "Result"), sock_by_id(z_warped.inputs, "Value_001"))

    ring_1d = add_node(nt, "ShaderNodeTexNoise", (-120, -960), "Stoneware_ThrowingRings", parent=parent)
    ring_1d.noise_dimensions = "1D"
    sock_by_id(ring_1d.inputs, "Scale").default_value = float(fparams.get("throwing_ring_scale", 145.0))
    sock_by_id(ring_1d.inputs, "Detail").default_value = 4.0
    sock_by_id(ring_1d.inputs, "Roughness").default_value = 0.50
    nt.links.new(sock_by_id(z_warped.outputs, "Value"), sock_by_id(ring_1d.inputs, "W"))

    ring_b = add_bump(
        nt, strength=0.48,
        distance_m=max(0.00007, min(0.00012, float(fparams.get("throwing_ring_distance_m", 0.00010)))),
        filter_width=0.07, invert=False, loc=(120, -960), label="Stoneware_ThrowingRings_Bump", parent=parent,
    )
    nt.links.new(sock_by_id(ring_1d.outputs, "Fac"), sock_by_id(ring_b.inputs, "Height"))
    nt.links.new(base_normal_sock, sock_by_id(ring_b.inputs, "Normal"))
    n_cur = sock_by_id(ring_b.outputs, "Normal")

    # 7. Crisp 2-octave raw sandy clay bump (distance 0.00024-0.00034 m, strength 0.65-0.85) + proud feldspar grog!
    clay_str = max(0.65, min(0.85, float(fparams.get("clay_tooth_strength", 0.75 if has_photo_normal else 0.82))))
    clay_dist = max(0.00024, min(0.00034, float(fparams.get("clay_tooth_distance_m", 0.00028))))
    clay_b = add_bump(
        nt, strength=clay_str,
        distance_m=clay_dist, filter_width=0.05, invert=False,
        loc=(280, -1140), label="Stoneware_ClayTooth_Bump", parent=parent,
    )
    nt.links.new(sand_sock, sock_by_id(clay_b.inputs, "Height"))
    nt.links.new(n_cur, sock_by_id(clay_b.inputs, "Normal"))

    grog_b = add_bump(nt, strength=0.70, distance_m=0.00018, filter_width=0.05, invert=False, loc=(460, -1040), label="Stoneware_Grog_Bump", parent=parent)
    nt.links.new(sock_by_id(feld_mask.outputs, "Value"), sock_by_id(grog_b.inputs, "Height"))
    nt.links.new(sock_by_id(clay_b.outputs, "Normal"), sock_by_id(grog_b.inputs, "Normal"))

    # Tactile raw clay roughness (sandy pores rougher ~0.90, quartz/feldspar & iron specks subtly more satin ~0.56-0.76)
    r_sand = add_map_range(nt, 0.0, 1.0, 0.90, 0.76, "SMOOTHERSTEP", True, (120, 260), "Stoneware_Sand_Rough", parent=parent)
    nt.links.new(sand_sock, sock_by_id(r_sand.inputs, "Value"))

    r_blend = add_mix(nt, "FLOAT", factor=0.55, loc=(240, 260), label="Stoneware_Rough_Blend", parent=parent)
    _, arb, brb, rrb = mix_sockets(r_blend)
    nt.links.new(cur_rough_sock, arb)
    nt.links.new(sock_by_id(r_sand.outputs, "Result"), brb)

    r_iron = add_mix(nt, "FLOAT", factor=0.5, loc=(380, 260), label="Stoneware_Rough_Iron", parent=parent)
    fri, ari, bri, rri = mix_sockets(r_iron)
    nt.links.new(sock_by_id(iron_mask.outputs, "Value"), fri)
    nt.links.new(rrb, ari)
    bri.default_value = 0.56

    return albedo_out, rri, sock_by_id(grog_b.outputs, "Normal")


# ---------------------------------------------------------------------------
# Master Parameterized Builder (`build_material_from_spec`)
# ---------------------------------------------------------------------------

def _blend_scan_offsets(nt, coord, parent, tile_width_m):
    """For non-directional seamless scans. Share phase masks across all PBR channels."""
    masks = []
    for i, (low,high) in enumerate(((.45,.54),(.50,.59))):
        noise=add_node(nt,"ShaderNodeTexNoise",(-1380,-620-i*360),f"Scan_Phase_{i}",parent=parent)
        noise.noise_dimensions="3D"
        noise.inputs["Scale"].default_value=(1.23 if i==0 else 1.71)/tile_width_m
        noise.inputs["Detail"].default_value=2.
        nt.links.new(coord,noise.inputs["Vector"])
        band=add_map_range(nt,low,high,0.,1.,"SMOOTHERSTEP",True,
                           (-1120,-620-i*360),f"Scan_Blend_{i}",parent=parent)
        nt.links.new(noise.outputs["Fac"],band.inputs["Value"])
        masks.append(band.outputs["Result"])
    bases={"Albedo_Map","Tex_surface_roughness_var","TexN_user_normal","Tex_displacement_height"}
    layers=[n for n in nt.nodes if n.label in bases and n.type=="TEX_IMAGE"]
    for j,tex in enumerate(layers):
        old=tex.outputs["Color"]
        dest=[link.to_socket for link in old.links]
        vec=tex.inputs["Vector"].links[0].from_socket
        y=-1420-j*800
        for i,offset in enumerate(((.367,.581,0),(.742,.316,0))):
            move=add_node(nt,"ShaderNodeVectorMath",(-1000,y-i*370),f"Offset_{i}_{tex.label}",parent=parent)
            move.operation="ADD"
            move.inputs[1].default_value=offset
            nt.links.new(vec,move.inputs[0])
            sample=add_node(nt,"ShaderNodeTexImage",(-740,y-i*370),f"Sample_{i}_{tex.label}",parent=parent)
            sample.image=tex.image
            sample.interpolation=tex.interpolation
            nt.links.new(move.outputs["Vector"],sample.inputs["Vector"])
            mix=add_mix(nt,"RGBA","MIX",loc=(-370+i*250,y-i*270),label=f"Blend_{i}_{tex.label}",parent=parent)
            fac,a,b,r=mix_sockets(mix)
            nt.links.new(masks[i],fac)
            nt.links.new(old,a)
            nt.links.new(sample.outputs["Color"],b)
            old=r
        for socket in dest:
            nt.links.new(old,socket)
    return [n.label for n in layers]


def build_material_from_spec(
    mat_spec: dict,
    default_wear_tier: int = 0,
    custom_texture_dir: Optional[str] = None,
    assign_to_objects: bool = True,
) -> dict:
    """Build a complete, artist-framed Blender 5.2.1 Cycles material from a structured spec dict."""
    if "process" in mat_spec:
        raise ValueError(
            "Legacy 'process' specs are not supported in lizi-pbr-skill; "
            "use native Cycles nodes, pbr_skill.apply_factory_micro(), or family specs."
        )
    mat_spec, evidence = _normalize_evidence(mat_spec)
    mat_spec["_evidence"] = evidence
    unit_m = float(bpy.context.scene.unit_settings.scale_length)
    mat_name = mat_spec["material_name"]
    family = mat_spec.get("family", "surface")
    if family not in MATERIAL_FAMILIES:
        raise ValueError(f"Unknown material family '{family}'. Valid: {MATERIAL_FAMILIES}")
    variant = str(mat_spec.get("variant") or "").lower()

    # Merge family defaults + explicit user/researched overrides
    cfg = _family_defaults(family, variant)
    for k, v in mat_spec.items():
        if v is not None and k not in ("textures", "family_params"):
            cfg[k] = v

    # Merge top-level overrides into fparams as fallback so fresh agents never hit silent-ignore
    # whether they write dust_strength / dispersion_boost / etch_scale at top-level or in family_params.
    fparams = {
        k: v
        for k, v in mat_spec.items()
        if v is not None
        and k not in ("textures", "family_params", "target_objects", "target_assignments", "wear_zones", "research_sources")
    }
    fparams.update(mat_spec.get("family_params") or {})
    tex_cfg = dict(mat_spec.get("textures") or {})
    imp_overrides = dict(tex_cfg.get("imperfection_overrides") or {})

    # Skill v1.2 Upgrade 2: On-Demand Poly Haven Photogrammetry Base-Map Integration
    ph_id = mat_spec.get("polyhaven_texture_id") or tex_cfg.get("polyhaven_texture_id") or fparams.get("polyhaven_texture_id")
    ph_search = mat_spec.get("polyhaven_search") or tex_cfg.get("polyhaven_search") or fparams.get("polyhaven_search")
    ph_res = str(mat_spec.get("polyhaven_res") or tex_cfg.get("polyhaven_res") or fparams.get("polyhaven_res") or "2k")
    ph_cache_override = mat_spec.get("polyhaven_cache_dir") or tex_cfg.get("polyhaven_cache_dir") or fparams.get("polyhaven_cache_dir")
    ph_info: Optional[dict] = None
    if ph_search and not ph_id:
        raise ValueError("Review candidate previews and set polyhaven_texture_id before building "+mat_name)
    if ph_id:
        ph_info = resolve_polyhaven_pbr_set(
            polyhaven_texture_id=str(ph_id) if ph_id else None,
            polyhaven_search=str(ph_search) if ph_search else None,
            res=ph_res,
            cache_dir_override=ph_cache_override,
            offline=bool(mat_spec.get("offline")) or (mat_spec.get("research") or {}).get("mode")=="offline",
        )
        if ph_info and ph_info.get("actual_res") and ph_info["actual_res"]!=ph_res:
            evidence["notes"].append(f"Requested {ph_res}, actual albedo resolution {ph_info['actual_res']}")
        if not ph_info or ph_info.get("asset_id") != ph_id or not ph_info.get("albedo"):
            raise FileNotFoundError(f"Missing pinned base set {ph_id}. Check cache or specify a procedural alternative.")
        for ch in ("normal", "roughness"):
            if not ph_info.get(ch) and not tex_cfg.get(ch):
                evidence["notes"].append("Missing "+ch+" for "+str(ph_id))
        if ph_info:
            if ph_info.get("albedo") and not tex_cfg.get("albedo"):
                tex_cfg["albedo"] = ph_info["albedo"]
            if ph_info.get("normal") and not tex_cfg.get("normal"):
                tex_cfg["normal"] = ph_info["normal"]
                tex_cfg.setdefault("normal_convention", ph_info.get("normal_convention", "OPENGL"))
            if ph_info.get("roughness") and not tex_cfg.get("roughness"):
                tex_cfg["roughness"] = ph_info["roughness"]
            if ph_info.get("displacement"):
                if not tex_cfg.get("displacement"):
                    tex_cfg["displacement"] = ph_info["displacement"]
                if not tex_cfg.get("height"):
                    tex_cfg["height"] = ph_info["displacement"]

    user_tile_size_m_raw = (
        mat_spec.get("tile_size_m")
        or tex_cfg.get("tile_size_m")
        or fparams.get("tile_size_m")
        or (ph_info.get("tile_size_m") if ph_info else None)
    )
    user_tile_size_m = float(user_tile_size_m_raw) if user_tile_size_m_raw is not None else None
    if user_tile_size_m is not None and (not math.isfinite(user_tile_size_m) or user_tile_size_m < .0005):
        raise ValueError("Check tile width (m). Below 0.5 mm use a microstructure layer.")
    tile_xy = mat_spec.get("tile_size_xy_m") or tex_cfg.get("tile_size_xy_m")
    if not tile_xy and ph_info and not any(d.get("tile_size_m") for d in (mat_spec,tex_cfg,fparams)):
        tile_xy = ph_info.get("tile_size_xy_m")
    if tile_xy:
        if len(tile_xy)!=2 or any(not math.isfinite(float(v)) or float(v)<.0005 for v in tile_xy):
            raise ValueError("tile_size_xy_m requires two positive lengths >= 0.0005 m")
        tile_xy = list(map(float,tile_xy))
        user_tile_size_m = tile_xy[0]
        if tile_xy[0] != tile_xy[1] and str(mat_spec.get("coord_mode","AUTO")).upper()=="AUTO":
            mat_spec["coord_mode"]="AUTO_UV_METRIC"
    for channel in ("albedo","normal","roughness","gloss","height","displacement"):
        if tex_cfg.get(channel) and not Path(str(tex_cfg[channel])).is_file():
            raise FileNotFoundError(f"{mat_name} missing {channel} file {tex_cfg[channel]}")
    has_photogrammetry_albedo = bool(tex_cfg.get("albedo") and Path(str(tex_cfg["albedo"])).is_file())
    # Anchor a scan's colour without flattening the measured relief or gloss.
    pigment_mix = float(fparams.get("scan_pigment_mix", 0.0))
    if not 0.0 <= pigment_mix <= 1.0:
        raise ValueError("scan_pigment_mix must be in [0,1]")
    if pigment_mix:
        if not has_photogrammetry_albedo:
            raise ValueError("scan_pigment_mix needs a resolved albedo scan")
        if sum(fparams.get("scan_pigment_"+key) is not None for key in ("linear", "srgb")) != 1:
            raise ValueError("Choose one of scan_pigment_linear or scan_pigment_srgb as the colour anchor")
        pigment = parse_linear_rgb(linear_val=fparams.get("scan_pigment_linear"),
                                   srgb_val=fparams.get("scan_pigment_srgb"), default=(.18,.18,.18))
    has_photogrammetry_normal = bool(tex_cfg.get("normal") and Path(str(tex_cfg["normal"])).is_file())
    has_photogrammetry_rough = bool(
        (tex_cfg.get("roughness") and Path(str(tex_cfg["roughness"])).is_file())
        or (tex_cfg.get("gloss") and Path(str(tex_cfg["gloss"])).is_file())
    )
    has_explicit_base_tint = any(
        mat_spec.get(k) is not None
        for k in ("base_color_linear", "base_color_srgb", "albedo_tint_linear", "albedo_tint_srgb")
    )

    targets = _collect_target_mesh_objects(mat_spec)
    if assign_to_objects:
        expected = set(mat_spec.get("target_objects") or [])
        expected.update(e.get("object") for e in mat_spec.get("target_assignments") or [] if isinstance(e,dict))
        missing = expected.difference(o.name for o in targets)
        if missing:
            raise ValueError(f"Missing target mesh(es) for {mat_name}: {missing}")
        for o in targets:
            if len(o.material_slots)>1 and o.name in (mat_spec.get("target_objects") or []) and not mat_spec.get("target_slots"):
                evidence["notes"].append(f"{o.name} has multiple slots. Only slot 0 will change.")
        if not mat_spec.get("allow_shared_mesh") and any(obj.data.users > 1 for obj in targets):
            raise ValueError("Shared mesh. Isolate selected data on a copy or explicitly allow_shared_mesh to modify all instances.")
    inferred_span = max((max(o.dimensions)*unit_m for o in targets),default=0)
    part_size_m = float(cfg.get("part_size_m") or inferred_span or .15)
    if not inferred_span and not cfg.get("part_size_m"):
        evidence["notes"].append("Unbound material preview uses assumed size 0.15 m")
    mat_spec["_span_m"] = part_size_m
    metrics = derive_scale_metrics(part_size_m)
    wear_tier = int(mat_spec["wear_tier"]) if mat_spec.get("wear_tier") is not None else int(default_wear_tier)
    wear_tier = max(0, min(3, wear_tier))
    mode = str(fparams.get("wear_mode", "factory_micro")).lower()
    if mode not in ("factory_micro", "pristine", "contact", "legacy"):
        raise ValueError("wear_mode must be factory_micro, pristine, contact, or legacy")
    contact_mode = mode in ("factory_micro", "pristine", "contact")
    is_factory_micro = (mode == "factory_micro")
    is_pristine = (mode == "pristine")
    # Default factory_micro / pristine / contact modes NEVER inject unmasked global scratches/chips/dust.
    base_tier = 0 if contact_mode else wear_tier
    if is_factory_micro:
        wp = dict(WEAR_PROFILES[0], roughness_var_mult=0.60, crevice_darken=0.06)
    elif is_pristine:
        wp = dict(WEAR_PROFILES[0], roughness_var_mult=0.25, crevice_darken=0.0)
    else:
        wp = WEAR_PROFILES[base_tier]

    # Commercial luxury/jewelry or pristine override safety
    if family == "stylized_commercial_pbr" and mat_spec.get("wear_tier") is None:
        base_tier = wear_tier = 0
        wp = WEAR_PROFILES[0]

    coord_mode, uv_layer_name, auto_uv_reports = _resolve_coord_mode(
        mat_spec,
        family=family,
        variant=variant,
        cfg=cfg,
        has_photogrammetry_maps=(has_photogrammetry_albedo or has_photogrammetry_normal),
    )
    mat_spec["_mapped_uv"] = uv_layer_name if coord_mode=="AUTO_UV_METRIC" else None
    is_directional = _is_directional_substrate(family, variant, cfg, mat_spec)
    if mat_spec.get("scan_blend"):
        if (not has_photogrammetry_albedo or not user_tile_size_m or coord_mode!="AUTO_UV_METRIC"
            or is_directional or family not in {"surface","architecture_mineral_wood"}
            or any(v in variant for v in ("brick","tile","board","veneer","marble","vein","ore_"))):
            raise ValueError("scan_blend requires a seamless, non-directional scan, tile width and AUTO_UV_METRIC.")
    is_crinkle_enamel = ("crinkle" in variant or "wrinkle" in variant) and family in ("precision_metal", "electronics_backplate")
    is_antique_carved_metal = (
        family == "precision_metal"
        and any(k in variant for k in ("antique_gold", "carved_gold", "gilded", "gilt", "oxidized_bronze", "antique_bronze", "aged_bronze", "aged_brass"))
    )
    is_sunburst_dial = family == "precision_metal" and (
        "sunburst" in variant or str(cfg.get("anisotropy_mode", "")).upper() == "SUNBURST_RADIAL"
    )
    is_plywood_edge_primary = family == "architecture_mineral_wood" and ("plywood_edge" in variant or "ply_edge" in variant)
    is_wood_hardwood = family == "architecture_mineral_wood" and (
        not is_plywood_edge_primary
        and any(k in variant for k in ("wood", "plywood", "walnut", "oak", "birch", "mahogany", "maple", "timber", "veneer"))
    )
    is_sapphire_ar = family == "optical_glass_liquid" and any(
        k in variant for k in ("sapphire", "ar_camera")
    )
    is_optical_black_baffle = any(k in variant for k in ("baffle", "optical_black", "shroud"))
    is_frosted_ag_glass = (family == "electronics_backplate") and ("frosted" in variant or "ag_glass" in variant)
    is_flagship_electronics = is_frosted_ag_glass or (
        family == "electronics_backplate"
        and not is_crinkle_enamel
        and not any(k in variant for k in ("abs", "plastic", "polymer", "molded", "powder_coat", "painted"))
    )
    is_agate_gem = family == "subsurface_organic" and any(
        k in variant for k in ("agate", "malachite", "carnelian", "chalcedony", "jade")
    )
    is_wabi_stoneware = family == "architecture_mineral_wood" and any(
        t in variant for t in ("stoneware","wabi","pottery","unglazed"))

    is_conductor = bool(mat_spec.get("is_conductor",float(cfg.get("metallic",0)) >= .8 if "metallic" in mat_spec else cfg.get("is_conductor",False)))
    is_transmissive_optic = family in ("optical_glass_liquid", "diamond_gemstone") and not is_conductor

    # Resolve & clamp linear albedo (optical_black_baffle allows 0.008; crinkle_enamel allows 0.014!)
    raw_base_rgb = parse_linear_rgb(
        linear_val=mat_spec.get("base_color_linear"),
        srgb_val=mat_spec.get("base_color_srgb"),
        default=cfg["base_color_linear"],
    )
    diel_floor = 0.008 if is_optical_black_baffle else (0.014 if is_crinkle_enamel else 0.020)
    if not is_conductor and not is_transmissive_optic and family != "surface" and not mat_spec.get("preserve_albedo"):
        base_rgb = clamp_dielectric_linear(raw_base_rgb, floor=diel_floor, ceil=0.85)
    else:
        base_rgb = tuple(max(0.0, min(1.0, float(c))) for c in raw_base_rgb)

    edge_tint_rgb = parse_linear_rgb(
        linear_val=mat_spec.get("edge_tint_linear", cfg.get("edge_tint_linear")),
        default=(0.92, 0.92, 0.92),
    )

    bevel_radius = float(cfg.get("bevel_radius_m", metrics["bevel_radius_m"]))
    bevel_samples = int(cfg.get("bevel_samples") or 4)
    # Split AO distances: tight convex edge reach vs wide concave crevice reach (eliminates thin-wall punch-through!)
    legacy_ao = cfg.get("ao_distance_m")
    default_convex_ao = min(0.004, bevel_radius * 2.5)
    if cfg.get("convex_ao_distance_m") is not None:
        convex_ao_dist = float(cfg["convex_ao_distance_m"])
    elif fparams.get("convex_ao_distance_m") is not None:
        convex_ao_dist = float(fparams["convex_ao_distance_m"])
    elif legacy_ao is not None:
        convex_ao_dist = min(float(legacy_ao), default_convex_ao)
    else:
        convex_ao_dist = default_convex_ao

    if cfg.get("concave_ao_distance_m") is not None:
        concave_ao_dist = float(cfg["concave_ao_distance_m"])
    elif fparams.get("concave_ao_distance_m") is not None:
        concave_ao_dist = float(fparams["concave_ao_distance_m"])
    elif legacy_ao is not None:
        concave_ao_dist = float(legacy_ao)
    else:
        concave_ao_dist = metrics["concave_ao_distance_m"]

    chip_sharpness = float(
        cfg["chip_sharpness"] if cfg.get("chip_sharpness") is not None
        else fparams.get("chip_sharpness", wp["chip_sharpness"])
    )

    bump_dist = float(cfg.get("bump_distance_m") or metrics["micro_bump_m"])
    bump_fw = float(cfg.get("bump_filter_width") or 0.1)
    base_rough = float(cfg.get("roughness", 0.30))
    rough_delta = float(cfg.get("roughness_delta", 0.05)) * wp["roughness_var_mult"]

    # Surgical scratch intensity, contrast & localized roughness controls (top-level or family_params!)
    scratch_strength = float(
        cfg["scratch_strength"] if cfg.get("scratch_strength") is not None
        else fparams.get("scratch_strength", wp["scratch_strength"])
    )
    scratch_contrast = max(0.25, float(
        cfg["scratch_contrast"] if cfg.get("scratch_contrast") is not None
        else fparams.get("scratch_contrast", wp["scratch_contrast"])
    ))
    scratch_rough_delta = float(
        cfg["scratch_roughness_delta"] if cfg.get("scratch_roughness_delta") is not None
        else fparams.get("scratch_roughness_delta", wp["scratch_roughness_delta"])
    )
    pitting_strength = float(
        cfg["pitting_strength"] if cfg.get("pitting_strength") is not None
        else fparams.get("pitting_strength", wp["pitting_strength"])
    )
    smudge_strength = float(
        cfg["smudge_strength"] if cfg.get("smudge_strength") is not None
        else fparams.get("smudge_strength", wp["smudge_strength"])
    )
    # Skill v1.3: Clamp frosted_ag_glass / flagship electronics smudge_strength on Tier 0/1
    # so clean studio hero shots NEVER show blurry cloudy fog patches!
    if is_flagship_electronics:
        if wear_tier == 0:
            smudge_strength = 0.0
        elif wear_tier == 1:
            smudge_strength = min(smudge_strength, 0.025)
    coat_w_preview = float(cfg.get("coat_weight", 0.0))
    scratch_profile = _resolve_scratch_profile(
        mat_spec, family, variant, is_conductor, is_transmissive_optic, coat_w_preview, cfg
    )
    imperfection_stack = _resolve_imperfection_stack(
        mat_spec, scratch_profile, wear_tier, variant, mat_name
    )

    wear_zones_spec = list(mat_spec.get("wear_zones", fparams.get("wear_zones")) or [])
    if contact_mode:
        if is_pristine:
            wear_zones_spec = []
        # Reject missing targets before clearing any material nodes.
        for zone in wear_zones_spec if (wear_tier or wear_zones_spec) else []:
            if isinstance(zone, dict) and zone.get("zone_type") == "proximity_part":
                if not _collect_target_mesh_objects(mat_spec) or any(
                    name not in bpy.data.objects or bpy.data.objects[name].type != "MESH"
                    for name in zone.get("source_objects") or []):
                    raise ValueError("Contact proximity needs existing source and target meshes")
        # A material override must never turn a soft surface into a scored metal.
        native = _resolve_scratch_profile({}, family, variant, is_conductor, is_transmissive_optic, coat_w_preview, cfg)
        kind = pbr_contact.surface_kind(family, variant, native, coat_w_preview)
        eff_contact_tier = wear_tier if (wear_tier > 0 or not wear_zones_spec) else 1
        contact_plan = pbr_contact.plan_contacts(
            wear_zones_spec, None if scratch_profile == "none" else kind,
            eff_contact_tier, part_size_m, fparams.get("scratch_strength"))
        wear_zones_spec = contact_plan["zones"]
        if any(slot != "wood_grain_pores" for slot in fparams.get("imperfection_stack") or []):
            contact_plan["notes"].append(f"Global imperfection stack suppressed in {mode} mode.")
        imperfection_stack = [slot for slot in imperfection_stack if slot == "wood_grain_pores"]
        if not is_factory_micro:
            wp = dict(wp, crevice_darken=0.0)
    revised_leather = contact_mode and family == "leather_fabric" and "leather" in variant

    # Create clean Blender 5.2.1 Material (ZERO .use_nodes!)
    mat = ensure_material(mat_name, clear=True, new_version=not mat_spec.get("replace_existing",False))
    disp_method = str(cfg.get("displacement_method", "BUMP")).upper()
    if disp_method in ("BUMP", "DISPLACEMENT", "BOTH"):
        mat.displacement_method = disp_method

    nt = mat.node_tree
    used_textures: List[dict] = []

    # Color-coded NodeFrames for artist readability
    f_l0 = make_frame(nt, "L0_Coords", "L0 · Coordinates & Scale", (0.16, 0.22, 0.28))
    f_l1 = make_frame(nt, "L1_Base_Optics", f"L1 · Physical Base ({family})", (0.16, 0.28, 0.22))
    f_l2 = make_frame(nt, "L2_Micro_Structure", "L2 · Multi-Scale Micro Structure & Breakup", (0.26, 0.24, 0.16))
    f_l3 = make_frame(nt, "L3_Wear_And_Dust", f"L3 · Wear Tier {wear_tier} ({WEAR_TIERS[wear_tier]}) & Dust", (0.30, 0.18, 0.16))
    f_l4 = make_frame(nt, "L4_Coat_Imperfections", "L4 · Coat / Thin Film / Imperfections", (0.24, 0.18, 0.30))
    f_l5 = make_frame(nt, "L5_Output", "L5 · Output & Diagnostic AOVs", (0.18, 0.18, 0.20))

    main_coord, obj_coord, uv_coord, gen_coord = _add_coord_hub(
        nt, coord_mode, part_size_m, f_l0, uv_layer_name=uv_layer_name,
        mapping_space=mat_spec.get("mapping_space","object"), random_offset=bool(mat_spec.get("random_offset",not contact_mode)))
    # Keep procedural scales physical. Only the four base maps share this aspect correction.
    map_coord, map_uv = main_coord, uv_coord
    if tile_xy and tile_xy[0] != tile_xy[1]:
        if coord_mode != "AUTO_UV_METRIC":
            raise ValueError("Rectangular maps require AUTO_UV_METRIC for a known tangent and physical aspect ratio.")
        adjust = add_node(nt, "ShaderNodeMapping", (-1070, -40), "Physical_Tile_Aspect", parent=f_l0)
        sock_by_id(adjust.inputs,"Scale").default_value = (1.,tile_xy[0]/tile_xy[1],1.)
        nt.links.new(uv_coord,sock_by_id(adjust.inputs,"Vector"))
        map_coord = map_uv = sock_by_id(adjust.outputs,"Vector")
    mat_spec["_tile"] = tile_xy or ([user_tile_size_m]*2 if user_tile_size_m else None)
    out_node = add_node(nt, "ShaderNodeOutputMaterial", (1550, 120), "Material_Output", parent=f_l5)

    # -----------------------------------------------------------------------
    # SPECIALIZED OPTICAL SHORTCUTS: Diamond Dispersion / Caustic Proxy / LEDs
    # -----------------------------------------------------------------------
    if family == "diamond_gemstone" and "metal" not in variant and "jewelry" not in variant:
        ng_disp = get_or_create_nodegroup("NG_Dispersion_Glass_RGB")
        disp = add_node(nt, "ShaderNodeGroup", (350, 160), "Dispersion_Glass_RGB", parent=f_l1)
        disp.node_tree = ng_disp
        disp.inputs["Base IOR"].default_value = float(cfg.get("ior", 2.4175))
        disp.inputs["Abbe Number"].default_value = float(cfg.get("abbe_number") or 55.3)
        disp_boost = float(fparams.get("dispersion_boost", 1.0))
        disp.inputs["Dispersion Boost"].default_value = disp_boost
        disp.inputs["Roughness"].default_value = float(cfg.get("roughness", 0.0))
        disp.inputs["Tint"].default_value = to_rgba(base_rgb)
        disp.inputs["Fast Shadow Bypass"].default_value = 0.0  # Real Path-Traced 6-band spectral caustics!
        surf_sock = disp.outputs["Shader"]

        if "caustic_proxy" in variant:
            # Phantom Caustic Proxy: invisible to Camera & Shadow rays, projects living rainbow caustics!
            lp = add_node(nt, "ShaderNodeLightPath", (350, -140), "Proxy_LightPath", parent=f_l4)
            cam_or_sh = add_node(nt, "ShaderNodeMath", (580, -120), "Cam_Or_Shadow", parent=f_l4)
            cam_or_sh.operation = "MAXIMUM"
            cam_or_sh.use_clamp = True
            nt.links.new(sock_by_id(lp.outputs, "Is Camera Ray"), sock_by_id(cam_or_sh.inputs, "Value"))
            nt.links.new(sock_by_id(lp.outputs, "Is Shadow Ray"), sock_by_id(cam_or_sh.inputs, "Value_001"))

            tr = add_node(nt, "ShaderNodeBsdfTransparent", (580, -280), "Proxy_Invisible", parent=f_l4)
            sock_by_id(tr.inputs, "Color").default_value = (1.0, 1.0, 1.0, 1.0)
            px_mix = add_node(nt, "ShaderNodeMixShader", (860, 80), "Phantom_Caustic_Mix", parent=f_l4)
            nt.links.new(sock_by_id(cam_or_sh.outputs, "Value"), sock_by_id(px_mix.inputs, "Fac"))
            nt.links.new(surf_sock, sock_by_id(px_mix.inputs, "Shader"))
            nt.links.new(sock_by_id(tr.outputs, "BSDF"), sock_by_id(px_mix.inputs, "Shader_001"))
            surf_sock = sock_by_id(px_mix.outputs, "Shader")

        nt.links.new(surf_sock, sock_by_id(out_node.inputs, "Surface"))
        res_d = _finalize_material(mat, mat_spec, family, variant, wear_tier, coord_mode, used_textures, assign_to_objects)
        res_d["dispersion_boost"] = disp_boost
        if disp_boost > 1.35:
            res_d["soft_warnings"] = [
                f"dispersion_boost={disp_boost:.2f} exceeds 1.35 physical diamond threshold (recommended 1.0 for realistic 6-band Cauchy fire)."
            ]
        return res_d

    if family == "screen_emissive_powder" and "led" in variant and "oled" not in variant:
        em = add_node(nt, "ShaderNodeEmission", (450, 120), "LED_Emission", parent=f_l1)
        sock_by_id(em.inputs, "Strength").default_value = float(cfg.get("emission_strength", 12.0))
        if "blackbody" in variant or cfg.get("blackbody_kelvin"):
            bb = add_node(nt, "ShaderNodeBlackbody", (150, 160), "LED_Blackbody", parent=f_l1)
            sock_by_id(bb.inputs, "Temperature").default_value = float(cfg.get("blackbody_kelvin") or 6500.0)
            nt.links.new(sock_by_id(bb.outputs, "Color"), sock_by_id(em.inputs, "Color"))
        else:
            wl = add_node(nt, "ShaderNodeWavelength", (150, 160), "LED_Spectral", parent=f_l1)
            sock_by_id(wl.inputs, "Wavelength").default_value = float(fparams.get("wavelength_nm", 485.0))
            nt.links.new(sock_by_id(wl.outputs, "Color"), sock_by_id(em.inputs, "Color"))
        nt.links.new(sock_by_id(em.outputs, "Emission"), sock_by_id(out_node.inputs, "Surface"))
        return _finalize_material(mat, mat_spec, family, variant, wear_tier, coord_mode, used_textures, assign_to_objects)

    # -----------------------------------------------------------------------
    # L2: Multi-Scale Micro-Structure, Roughness Variation & Imperfections
    # -----------------------------------------------------------------------

    # 1. Surface Roughness Macro/Meso Variation (v1.2 HARD BAN on concrete blocks on directional fabrics/wood/crinkle/ABS!)
    if has_photogrammetry_rough:
        rvar_sock, _ = _sample_scalar_texture_or_procedural(
            nt,
            slot_name="surface_roughness_var",
            coord_socket=map_coord,
            coord_mode=coord_mode,
            part_size_m=part_size_m,
            explicit_path=tex_cfg.get("roughness") or tex_cfg.get("gloss"),
            custom_dir=custom_texture_dir,
            is_gloss=bool(tex_cfg.get("gloss") and not tex_cfg.get("roughness")),
            tile_size_m_override=user_tile_size_m,
            procedural_scale=3.2,
            procedural_detail=3.0,
            loc=(-920, 320),
            parent=f_l2,
            used_textures=used_textures,
        )
        # Preserve real scanned photogrammetry roughness detail around base_rough + gentle low-freq breathability!
        r_span = max(0.14, rough_delta * 2.2)
        r_lo = max(0.02, base_rough - r_span)
        r_hi = min(0.98, base_rough + r_span)
        if fparams.get("roughness_mode")=="map":
            r_lo, r_hi = 0., 1.
        rough_base_map = add_map_range(nt, 0.0, 1.0, r_lo, r_hi, "LINEAR", True, (-520, 320), "Base_Roughness_Range", parent=f_l2)
        nt.links.new(rvar_sock, sock_by_id(rough_base_map.inputs, "Value"))
        cur_rough_sock = sock_by_id(rough_base_map.outputs, "Result")
        if is_directional and fparams.get("roughness_mode")!="map":
            br_n = add_node(nt, "ShaderNodeTexNoise", (-720, 180), "Directional_Breath_RoughNoise", parent=f_l2)
            sock_by_id(br_n.inputs, "Scale").default_value = float(fparams.get("breath_noise_scale", 3.2))
            sock_by_id(br_n.inputs, "Detail").default_value = 3.0
            sock_by_id(br_n.inputs, "Roughness").default_value = 0.50
            nt.links.new(obj_coord, sock_by_id(br_n.inputs, "Vector"))
            br_d = add_map_range(nt, 0.0, 1.0, -0.025, 0.025, "SMOOTHERSTEP", True, (-520, 180), "Directional_Breath_RoughDelta", parent=f_l2)
            nt.links.new(sock_by_id(br_n.outputs, "Fac"), sock_by_id(br_d.inputs, "Value"))
            br_add = add_node(nt, "ShaderNodeMath", (-320, 260), "Rough_Plus_Breath", parent=f_l2)
            br_add.operation = "ADD"
            br_add.use_clamp = True
            nt.links.new(cur_rough_sock, sock_by_id(br_add.inputs, "Value"))
            nt.links.new(sock_by_id(br_d.outputs, "Result"), sock_by_id(br_add.inputs, "Value_001"))
            cur_rough_sock = sock_by_id(br_add.outputs, "Value")
    elif rough_delta == 0.0 or (is_transmissive_optic and "roughness_delta" not in mat_spec):
        const = add_node(nt, "ShaderNodeValue", (-520,320), "Base_Roughness", parent=f_l2)
        const.outputs[0].default_value = base_rough
        cur_rough_sock = const.outputs[0]
    elif is_directional or is_crinkle_enamel or is_frosted_ag_glass or scratch_profile == "plastic_scuff" or (contact_mode and not imp_overrides.get("surface_roughness_var")):
        # Smooth low-frequency 3D Noise (Scale 2-5) ONLY -> ZERO concrete-block, Voronoi seams, or cloudy AG-glass fog!
        br_n = add_node(nt, "ShaderNodeTexNoise", (-820, 320), "Smooth_Breath_RoughNoise", parent=f_l2)
        sock_by_id(br_n.inputs, "Scale").default_value = float(fparams.get("breath_noise_scale", 3.5))
        sock_by_id(br_n.inputs, "Detail").default_value = 3.0
        sock_by_id(br_n.inputs, "Roughness").default_value = 0.50
        nt.links.new(obj_coord, sock_by_id(br_n.inputs, "Vector"))
        eff_r_delta = min(rough_delta, 0.025) if is_frosted_ag_glass else rough_delta
        r_lo = max(0.005, base_rough - eff_r_delta)
        r_hi = min(0.98, base_rough + eff_r_delta)
        rough_base_map = add_map_range(nt, 0.0, 1.0, r_lo, r_hi, "SMOOTHERSTEP", True, (-520, 320), "Base_Roughness_Range", parent=f_l2)
        nt.links.new(sock_by_id(br_n.outputs, "Fac"), sock_by_id(rough_base_map.inputs, "Value"))
        cur_rough_sock = sock_by_id(rough_base_map.outputs, "Result")
    else:
        rvar_sock, _ = _sample_scalar_texture_or_procedural(
            nt,
            slot_name="surface_roughness_var",
            coord_socket=main_coord,
            coord_mode=coord_mode,
            part_size_m=part_size_m,
            explicit_path=imp_overrides.get("surface_roughness_var"),
            custom_dir=custom_texture_dir,
            is_gloss=False,
            procedural_scale=metrics["macro_scale"],
            procedural_detail=5.0,
            loc=(-920, 320),
            parent=f_l2,
            used_textures=used_textures,
        )
        r_lo = max(0.005, base_rough - rough_delta)
        r_hi = min(0.98, base_rough + rough_delta)
        rough_base_map = add_map_range(nt, 0.0, 1.0, r_lo, r_hi, "SMOOTHERSTEP", True, (-520, 320), "Base_Roughness_Range", parent=f_l2)
        nt.links.new(rvar_sock, sock_by_id(rough_base_map.inputs, "Value"))
        cur_rough_sock = sock_by_id(rough_base_map.outputs, "Result")

    # 2 & 3. Multi-Layer Imperfection Stack (independent scales/rotations, concave Math(MAXIMUM) pits+scuffs+scratches, haze, grime, patina!)
    smudge_sock = None
    scratch_bump_sock = None
    plastic_raw_scratch_sock = None
    scratch_coat_bump_sock = None
    scratch_coat_rough_sock = None
    scratch_albedo_mask_sock = None
    leather_crease_bump_sock = None
    wood_pore_bump_sock = None
    fabric_fuzz_bump_sock = None
    grime_albedo_sock = None
    patina_albedo_sock = None
    stack_wants_swirls = False

    def _accum_rough(delta_sock: Any, label: str, y_pos: float) -> None:
        nonlocal cur_rough_sock
        add_r = add_node(nt, "ShaderNodeMath", (-80, y_pos), label, parent=f_l3)
        add_r.operation = "ADD"
        add_r.use_clamp = True
        nt.links.new(cur_rough_sock, sock_by_id(add_r.inputs, "Value"))
        nt.links.new(delta_sock, sock_by_id(add_r.inputs, "Value_001"))
        cur_rough_sock = sock_by_id(add_r.outputs, "Value")

    def _accum_coat_rough(delta_sock: Any, label: str, y_pos: float) -> None:
        nonlocal scratch_coat_rough_sock
        if scratch_coat_rough_sock is None:
            scratch_coat_rough_sock = delta_sock
        else:
            add_cr = add_node(nt, "ShaderNodeMath", (-100, y_pos), label, parent=f_l4)
            add_cr.operation = "ADD"
            add_cr.use_clamp = True
            nt.links.new(scratch_coat_rough_sock, sock_by_id(add_cr.inputs, "Value"))
            nt.links.new(delta_sock, sock_by_id(add_cr.inputs, "Value_001"))
            scratch_coat_rough_sock = sock_by_id(add_cr.outputs, "Value")

    def _accum_concave(existing: Any, layer_sock: Any, weight: float, label: str, y_pos: float) -> Any:
        if weight <= 0.0:
            return existing
        if abs(weight - 1.0) > 1e-4:
            sc_n = add_node(nt, "ShaderNodeMath", (-280, y_pos), f"{label}_Wt", parent=f_l3)
            sc_n.operation = "MULTIPLY"
            sc_n.use_clamp = True
            nt.links.new(layer_sock, sock_by_id(sc_n.inputs, "Value"))
            sock_by_id(sc_n.inputs, "Value_001").default_value = min(1.5, float(weight))
            weighted = sock_by_id(sc_n.outputs, "Value")
        else:
            weighted = layer_sock
        if existing is None:
            return weighted
        mx = add_node(nt, "ShaderNodeMath", (-120, y_pos), label, parent=f_l3)
        mx.operation = "MAXIMUM"
        mx.use_clamp = True
        nt.links.new(existing, sock_by_id(mx.inputs, "Value"))
        nt.links.new(weighted, sock_by_id(mx.inputs, "Value_001"))
        return sock_by_id(mx.outputs, "Value")

    # Ensure explicit scratch_strength on wear_tier=0 still triggers primary scratch slot cleanly
    has_explicit_scratch = (
        mat_spec.get("scratch_strength") is not None
        or fparams.get("scratch_strength") is not None
        or mat_spec.get("scratch_roughness_delta") is not None
        or fparams.get("scratch_roughness_delta") is not None
    )
    active_stack = list(imperfection_stack)
    if not contact_mode and has_explicit_scratch and scratch_profile not in ("none", "fabric_wear") and not active_stack:
        fallback_slot = {
            "metal_linear": "micro_scratches",
            "plastic_scuff": "scratch_plastic_scuffs",
            "glass_sleek": "scratch_glass_sleeks",
            "car_swirl": "scratch_glass_sleeks",
            "leather_scuff": "scratch_leather_creases",
            "wood_varnish": "micro_scratches",
        }.get(scratch_profile)
        if fallback_slot:
            active_stack.append(fallback_slot)

    for l_idx, slot in enumerate(active_stack):
        rot_d, sc_m, off_xyz = _STACK_LAYER_TRANSFORMS[l_idx % len(_STACK_LAYER_TRANSFORMS)]
        y_row = 120 - l_idx * 130

        if slot == "swirl_marks_normal":
            stack_wants_swirls = True
            continue

        # A. Fingerprints & grazing smudges
        if slot == "fingerprints_smudges":
            sm_amt = wp["smudge_rough_add"] * max(0.0, smudge_strength)
            if sm_amt <= 0.0 and smudge_strength > 0.0:
                sm_amt = 0.055 * smudge_strength
            if sm_amt >= 0.002:
                smudge_sock, _ = _sample_scalar_texture_or_procedural(
                    nt, "fingerprints_smudges", main_coord, coord_mode, part_size_m,
                    explicit_path=imp_overrides.get("fingerprints_smudges"), custom_dir=custom_texture_dir,
                    procedural_scale=metrics["macro_scale"] * 1.8, procedural_detail=4.0,
                    rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                    loc=(-920, y_row), parent=f_l4, used_textures=used_textures,
                )
                if not is_transmissive_optic:
                    sm_d = add_map_range(nt, 0.38, 0.85, 0.0, min(0.22, sm_amt), "SMOOTHERSTEP", True, (-520, y_row), "Smudge_Rough_Add", parent=f_l4)
                    nt.links.new(smudge_sock, sock_by_id(sm_d.inputs, "Value"))
                    _accum_rough(sock_by_id(sm_d.outputs, "Result"), "Rough_Plus_Smudge", y_row + 20)
                else:
                    # Subtle grazing smudge on glass/lenses only
                    sm_g = add_map_range(nt, 0.42, 0.88, 0.0, min(0.06, sm_amt * 0.45), "SMOOTHERSTEP", True, (-520, y_row), "Glass_Smudge_Rough", parent=f_l4)
                    nt.links.new(smudge_sock, sock_by_id(sm_g.inputs, "Value"))
                    _accum_rough(sock_by_id(sm_g.outputs, "Result"), "Rough_Plus_GlassSmudge", y_row + 20)
            continue

        # B. Directional wipe haze & dried mineral water spots (ZERO diffuse shift!)
        if slot in ("wipe_marks_directional", "water_spots_mineral"):
            if smudge_strength <= 0.0:
                continue
            film_delta = (0.045 if slot == "wipe_marks_directional" else 0.065) * min(1.5, smudge_strength)
            if is_transmissive_optic:
                film_delta *= 0.55
            if film_delta < 0.002:
                continue
            film_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                procedural_scale=metrics["meso_scale"] * 1.6, procedural_detail=5.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l4, used_textures=used_textures,
            )
            f_map = add_map_range(nt, 0.20, 0.88, 0.0, film_delta, "SMOOTHERSTEP", True, (-520, y_row), f"{slot}_Rough", parent=f_l4)
            nt.links.new(film_sock, sock_by_id(f_map.inputs, "Value"))
            if coat_w_preview > 0.25 and not is_transmissive_optic:
                _accum_coat_rough(sock_by_id(f_map.outputs, "Result"), f"CoatRough_Plus_{slot}", y_row)
            else:
                _accum_rough(sock_by_id(f_map.outputs, "Result"), f"Rough_Plus_{slot}", y_row)
            continue

        # C. Oil/grime directional streaks (industrial props / rubber / painted metal)
        if slot == "oil_grime_streaks":
            if smudge_strength <= 0.0 or is_transmissive_optic:
                continue
            gr_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                procedural_scale=metrics["macro_scale"] * 2.2, procedural_detail=5.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            gr_clean = add_map_range(nt, 0.25, 0.88, 0.0, 1.0, "SMOOTHERSTEP", True, (-580, y_row), "OilGrime_Clean", parent=f_l3)
            nt.links.new(gr_sock, sock_by_id(gr_clean.inputs, "Value"))
            gr_r = add_map_range(nt, 0.0, 1.0, 0.0, min(0.14, 0.08 * smudge_strength), "LINEAR", True, (-340, y_row), "OilGrime_Rough", parent=f_l3)
            nt.links.new(sock_by_id(gr_clean.outputs, "Result"), sock_by_id(gr_r.inputs, "Value"))
            _accum_rough(sock_by_id(gr_r.outputs, "Result"), "Rough_Plus_OilGrime", y_row)
            grime_albedo_sock = sock_by_id(gr_clean.outputs, "Result")
            continue

        # D. Organic oxidized tarnish / patina mottle (aged brass, bronze, copper, weathered steel)
        if slot == "oxidized_patina_mottle":
            if is_transmissive_optic:
                continue
            pat_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                procedural_scale=metrics["macro_scale"] * 1.5, procedural_detail=6.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            pat_clean = add_map_range(nt, 0.28, 0.85, 0.0, 1.0, "SMOOTHERSTEP", True, (-580, y_row), "Patina_Clean", parent=f_l3)
            nt.links.new(pat_sock, sock_by_id(pat_clean.inputs, "Value"))
            pat_r = add_map_range(nt, 0.0, 1.0, 0.0, min(0.20, 0.12 * max(0.5, smudge_strength)), "LINEAR", True, (-340, y_row), "Patina_Rough", parent=f_l3)
            nt.links.new(sock_by_id(pat_clean.outputs, "Result"), sock_by_id(pat_r.inputs, "Value"))
            _accum_rough(sock_by_id(pat_r.outputs, "Result"), "Rough_Plus_Patina", y_row)
            patina_albedo_sock = sock_by_id(pat_clean.outputs, "Result")
            continue

        # E. Organic fabric pilling & nap-wear (ZERO hard scratches!)
        if slot == "fabric_pilling_fuzz":
            fp_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                procedural_scale=metrics["meso_scale"] * 1.8, procedural_detail=6.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            fp_r = add_map_range(nt, 0.25, 0.85, 0.0, min(0.10, 0.035 * max(1, wear_tier)), "SMOOTHERSTEP", True, (-520, y_row), "Fabric_Pilling_Rough", parent=f_l3)
            nt.links.new(fp_sock, sock_by_id(fp_r.inputs, "Value"))
            _accum_rough(sock_by_id(fp_r.outputs, "Result"), "Rough_Plus_FabricPilling", y_row)
            fabric_fuzz_bump_sock = fp_sock
            continue

        # F. Open-pore wood veneer grain (always concave pore relief, even pristine Tier 0!)
        if slot == "wood_grain_pores":
            wp_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                procedural_scale=metrics["micro_scale"] * 0.8, procedural_detail=8.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l2, used_textures=used_textures,
            )
            wood_pore_bump_sock = wp_sock
            continue

        # G. Leather organic flex-creases & pull-up patina
        if slot == "scratch_leather_creases":
            lc_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                interpolation="Linear", procedural_scale=metrics["meso_scale"] * 1.2, procedural_detail=8.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            lc_clean = add_map_range(nt, 0.08, 0.92, 0.0, 1.0, "SMOOTHERSTEP", True, (-620, y_row), "LeatherCrease_Clean", parent=f_l3)
            nt.links.new(lc_sock, sock_by_id(lc_clean.inputs, "Value"))
            lc_pow = add_node(nt, "ShaderNodeMath", (-420, y_row), "LeatherCrease_Pow", parent=f_l3)
            lc_pow.operation = "POWER"
            lc_pow.use_clamp = True
            nt.links.new(sock_by_id(lc_clean.outputs, "Result"), sock_by_id(lc_pow.inputs, "Value"))
            sock_by_id(lc_pow.inputs, "Value_001").default_value = max(0.85, scratch_contrast * 0.80)
            lc_shaped = sock_by_id(lc_pow.outputs, "Value")

            l_r_delta = min(0.16, max(0.04, scratch_rough_delta * 0.70))
            lc_r = add_map_range(nt, 0.0, 1.0, 0.0, l_r_delta, "LINEAR", True, (-240, y_row), "LeatherScuff_Rough_Add", parent=f_l3)
            nt.links.new(lc_shaped, sock_by_id(lc_r.inputs, "Value"))
            _accum_rough(sock_by_id(lc_r.outputs, "Result"), "Rough_Plus_LeatherScuff", y_row)
            scratch_albedo_mask_sock = lc_shaped
            if scratch_strength > 0.0:
                leather_crease_bump_sock = lc_shaped
            continue

        # H. Concave pinpoint micro-dents & impact dings (pitting_micro_dents / impact_chips_dents -> MAXIMUM concave stack!)
        if slot in ("pitting_micro_dents", "impact_chips_dents"):
            if is_crinkle_enamel:
                continue  # Never muddle crisp baked crinkle enamel ridges with coarse rock pitting!
            eff_pit = pitting_strength if pitting_strength > 0.0 else (0.18 if mat_spec.get("imperfection_stack") else 0.0)
            if eff_pit <= 0.0:
                continue
            # Skill v1.3: impact_chips_dents MUST ALWAYS sample in 3D OBJECT_BOX (NEVER 2D UV!)
            pit_use_3d = slot in ALWAYS_3D_OBJECT_BOX_SLOTS
            pit_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, obj_coord if pit_use_3d else main_coord, "OBJECT_BOX" if pit_use_3d else coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot), custom_dir=custom_texture_dir,
                interpolation="Linear", procedural_scale=metrics["micro_scale"] * 0.9, procedural_detail=6.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            pit_clean = add_map_range(nt, 0.30 if scratch_profile == "plastic_scuff" else 0.10, 0.95 if scratch_profile == "plastic_scuff" else 0.94, 0.0, 1.0, "SMOOTHERSTEP", True, (-620, y_row), f"{slot}_Clean", parent=f_l3)
            nt.links.new(pit_sock, sock_by_id(pit_clean.inputs, "Value"))
            pit_pow = add_node(nt, "ShaderNodeMath", (-440, y_row), f"{slot}_Contrast", parent=f_l3)
            pit_pow.operation = "POWER"
            pit_pow.use_clamp = True
            nt.links.new(sock_by_id(pit_clean.outputs, "Result"), sock_by_id(pit_pow.inputs, "Value"))
            sock_by_id(pit_pow.inputs, "Value_001").default_value = 2.0 if scratch_profile == "plastic_scuff" else 1.35
            # Restrain pitting tightly on matte molded ABS (never turn plastic into pumice concrete!)
            pit_wt = eff_pit * (0.28 if scratch_profile == "plastic_scuff" else (1.15 if slot == "impact_chips_dents" else 0.85))
            scratch_bump_sock = _accum_concave(scratch_bump_sock, sock_by_id(pit_pow.outputs, "Value"), pit_wt, f"Stack_Max_{slot}", y_row)
            continue

        # I. Linear scratches, heavy scrapes, plastic drag scuffs & glass micro-sleeks
        if slot in ("micro_scratches", "heavy_wear_scratches", "scratch_plastic_scuffs", "scratch_glass_sleeks"):
            eff_scr_str = scratch_strength if scratch_strength > 0.0 else (0.35 if mat_spec.get("imperfection_stack") else 0.0)
            if eff_scr_str <= 0.0 and scratch_rough_delta <= 0.0:
                continue
            is_scuff = (slot == "scratch_plastic_scuffs") or (scratch_profile == "plastic_scuff")
            is_sleek = (slot == "scratch_glass_sleeks")

            if is_scuff and scratch_profile == "plastic_scuff":
                # Skill v1.3: Blend 2 rotated scales with sparse threshold + 3D organic sparsity cloud,
                # then defer application so plastic scuffs are STRICTLY gated to contact/edge zones (ZERO rice-grain confetti!)
                s1_sock, _ = _sample_scalar_texture_or_procedural(
                    nt, slot, obj_coord, "OBJECT_BOX", part_size_m,
                    explicit_path=imp_overrides.get(slot) or imp_overrides.get("micro_scratches"),
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    procedural_scale=metrics["meso_scale"] * 1.4, procedural_detail=8.0,
                    rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                    loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
                )
                s2_off = (off_xyz[0] + 0.41, off_xyz[1] + 0.23, off_xyz[2] + 0.59)
                s2_sock, _ = _sample_scalar_texture_or_procedural(
                    nt, slot, obj_coord, "OBJECT_BOX", part_size_m,
                    explicit_path=imp_overrides.get(slot) or imp_overrides.get("micro_scratches"),
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    procedural_scale=metrics["meso_scale"] * 2.2, procedural_detail=8.0,
                    rot_deg=rot_d + 67.0, scale_mult=sc_m * 1.63, offset_xyz=s2_off,
                    loc=(-920, y_row - 80), parent=f_l3, used_textures=used_textures,
                )
                s1_clean = add_map_range(nt, 0.42, 0.94, 0.0, 1.0, "SMOOTHERSTEP", True, (-620, y_row), f"Plastic_Sparse1_{slot}", parent=f_l3)
                nt.links.new(s1_sock, sock_by_id(s1_clean.inputs, "Value"))
                s1_pow = add_node(nt, "ShaderNodeMath", (-460, y_row), f"Plastic_Pow1_{slot}", parent=f_l3)
                s1_pow.operation = "POWER"
                s1_pow.use_clamp = True
                nt.links.new(sock_by_id(s1_clean.outputs, "Result"), sock_by_id(s1_pow.inputs, "Value"))
                sock_by_id(s1_pow.inputs, "Value_001").default_value = max(1.65, scratch_contrast * 1.15)

                s2_clean = add_map_range(nt, 0.52, 0.95, 0.0, 1.0, "SMOOTHERSTEP", True, (-620, y_row - 80), f"Plastic_Sparse2_{slot}", parent=f_l3)
                nt.links.new(s2_sock, sock_by_id(s2_clean.inputs, "Value"))
                s2_pow = add_node(nt, "ShaderNodeMath", (-460, y_row - 80), f"Plastic_Pow2_{slot}", parent=f_l3)
                s2_pow.operation = "POWER"
                s2_pow.use_clamp = True
                nt.links.new(sock_by_id(s2_clean.outputs, "Result"), sock_by_id(s2_pow.inputs, "Value"))
                sock_by_id(s2_pow.inputs, "Value_001").default_value = max(1.85, scratch_contrast * 1.30)

                s2_wt = add_node(nt, "ShaderNodeMath", (-320, y_row - 80), f"Plastic_Wt2_{slot}", parent=f_l3)
                s2_wt.operation = "MULTIPLY"
                s2_wt.use_clamp = True
                nt.links.new(sock_by_id(s2_pow.outputs, "Value"), sock_by_id(s2_wt.inputs, "Value"))
                sock_by_id(s2_wt.inputs, "Value_001").default_value = 0.65

                s_comb = add_node(nt, "ShaderNodeMath", (-180, y_row - 20), f"Plastic_DualScale_{slot}", parent=f_l3)
                s_comb.operation = "MAXIMUM"
                s_comb.use_clamp = True
                nt.links.new(sock_by_id(s1_pow.outputs, "Value"), sock_by_id(s_comb.inputs, "Value"))
                nt.links.new(sock_by_id(s2_wt.outputs, "Value"), sock_by_id(s_comb.inputs, "Value_001"))

                # Organic sparsity breakup so marks never tile uniformly
                sp_n = add_node(nt, "ShaderNodeTexNoise", (-460, y_row - 160), f"Plastic_Sparsity_{slot}", parent=f_l3)
                sp_n.noise_type = "FBM"
                sock_by_id(sp_n.inputs, "Scale").default_value = max(8.0, metrics["meso_scale"] * 0.65)
                sock_by_id(sp_n.inputs, "Detail").default_value = 4.0
                nt.links.new(obj_coord, sock_by_id(sp_n.inputs, "Vector"))
                sp_m = add_map_range(nt, 0.46, 0.80, 0.0, 1.0, "SMOOTHERSTEP", True, (-280, y_row - 160), f"Plastic_SparsityGate_{slot}", parent=f_l3)
                nt.links.new(sock_by_id(sp_n.outputs, "Fac"), sock_by_id(sp_m.inputs, "Value"))

                s_sparse = add_node(nt, "ShaderNodeMath", (-40, y_row - 40), f"Plastic_SparseMask_{slot}", parent=f_l3)
                s_sparse.operation = "MULTIPLY"
                s_sparse.use_clamp = True
                nt.links.new(sock_by_id(s_comb.outputs, "Value"), sock_by_id(s_sparse.inputs, "Value"))
                nt.links.new(sock_by_id(sp_m.outputs, "Result"), sock_by_id(s_sparse.inputs, "Value_001"))

                if plastic_raw_scratch_sock is None:
                    plastic_raw_scratch_sock = sock_by_id(s_sparse.outputs, "Value")
                else:
                    p_un = add_node(nt, "ShaderNodeMath", (80, y_row - 40), f"Plastic_ScratchUnion_{slot}", parent=f_l3)
                    p_un.operation = "MAXIMUM"
                    p_un.use_clamp = True
                    nt.links.new(plastic_raw_scratch_sock, sock_by_id(p_un.inputs, "Value"))
                    nt.links.new(sock_by_id(s_sparse.outputs, "Value"), sock_by_id(p_un.inputs, "Value_001"))
                    plastic_raw_scratch_sock = sock_by_id(p_un.outputs, "Value")
                continue

            floor_lo = 0.06 if is_scuff else (0.10 if is_sleek else 0.08)
            floor_hi = 0.92 if is_scuff else 0.95
            eff_c = max(0.8, scratch_contrast * 0.85) if is_scuff else (scratch_contrast * 1.1 if is_sleek else scratch_contrast)

            scr_sock, _ = _sample_scalar_texture_or_procedural(
                nt, slot, main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get(slot) or imp_overrides.get("micro_scratches"),
                custom_dir=custom_texture_dir, interpolation="Linear",
                procedural_scale=metrics["meso_scale"] * (1.2 if is_scuff else 2.5), procedural_detail=10.0,
                rot_deg=rot_d, scale_mult=sc_m, offset_xyz=off_xyz,
                loc=(-920, y_row), parent=f_l3, used_textures=used_textures,
            )
            scr_clean = add_map_range(nt, floor_lo, floor_hi, 0.0, 1.0, "SMOOTHERSTEP", True, (-620, y_row), f"Scratch_Floor_Clean_{slot}" if l_idx > 0 else "Scratch_Floor_Clean", parent=f_l3)
            nt.links.new(scr_sock, sock_by_id(scr_clean.inputs, "Value"))

            pow_lbl = "Scratch_Contrast_Pow" if "Scratch_Contrast_Pow" not in {n.label for n in nt.nodes} else f"Scratch_Contrast_Pow_{slot}"
            scr_pow = add_node(nt, "ShaderNodeMath", (-440, y_row), pow_lbl, parent=f_l3)
            scr_pow.operation = "POWER"
            scr_pow.use_clamp = True
            nt.links.new(sock_by_id(scr_clean.outputs, "Result"), sock_by_id(scr_pow.inputs, "Value"))
            sock_by_id(scr_pow.inputs, "Value_001").default_value = eff_c
            scr_shaped = sock_by_id(scr_pow.outputs, "Value")

            if is_sleek:
                sleek_r_d = min(0.12, max(0.025, scratch_rough_delta * (0.30 if scratch_profile == "car_swirl" else 0.55)))
                sr_m = add_map_range(nt, 0.0, 1.0, 0.0, sleek_r_d, "LINEAR", True, (-240, y_row), "GlassSleek_Rough_Add", parent=f_l3)
                nt.links.new(scr_shaped, sock_by_id(sr_m.inputs, "Value"))
                if coat_w_preview > 0.25 and not is_transmissive_optic:
                    _accum_coat_rough(sock_by_id(sr_m.outputs, "Result"), "CoatRough_Plus_GlassSleek", y_row)
                    if eff_scr_str > 0.0:
                        scratch_coat_bump_sock = _accum_concave(scratch_coat_bump_sock, scr_shaped, eff_scr_str * 0.60, "Stack_Max_CoatSleek", y_row)
                else:
                    _accum_rough(sock_by_id(sr_m.outputs, "Result"), "Rough_Plus_GlassSleek", y_row)
                    if eff_scr_str > 0.0:
                        scratch_bump_sock = _accum_concave(scratch_bump_sock, scr_shaped, eff_scr_str * 0.75, "Stack_Max_GlassSleek", y_row)
            elif scratch_profile == "wood_varnish":
                v_r_d = min(0.24, max(0.08, scratch_rough_delta * 1.10))
                sr_m = add_map_range(nt, 0.0, 1.0, 0.0, v_r_d, "LINEAR", True, (-240, y_row), "WoodVarnish_Scratch_Rough", parent=f_l3)
                nt.links.new(scr_shaped, sock_by_id(sr_m.inputs, "Value"))
                if coat_w_preview > 0.10:
                    _accum_coat_rough(sock_by_id(sr_m.outputs, "Result"), "CoatRough_Plus_WoodScratch", y_row)
                    if eff_scr_str > 0.0:
                        scratch_coat_bump_sock = _accum_concave(scratch_coat_bump_sock, scr_shaped, eff_scr_str * 0.75, "Stack_Max_WoodCoat", y_row)
                else:
                    _accum_rough(sock_by_id(sr_m.outputs, "Result"), "Rough_Plus_WoodScratch", y_row)
                    if eff_scr_str > 0.0:
                        scratch_bump_sock = _accum_concave(scratch_bump_sock, scr_shaped, eff_scr_str, "Stack_Max_WoodScratch", y_row)
            else:
                if scratch_rough_delta > 0.0:
                    sr_m = add_map_range(nt, 0.0, 1.0, 0.0, scratch_rough_delta, "LINEAR", True, (-240, y_row), f"Scratch_Rough_Add_{slot}" if l_idx > 0 else "Scratch_Rough_Add", parent=f_l3)
                    nt.links.new(scr_shaped, sock_by_id(sr_m.inputs, "Value"))
                    _accum_rough(sock_by_id(sr_m.outputs, "Result"), f"Rough_Plus_{slot}", y_row)
                if eff_scr_str > 0.0:
                    scratch_bump_sock = _accum_concave(scratch_bump_sock, scr_shaped, eff_scr_str, f"Stack_Max_{slot}", y_row)

    # 4. CAD-Safe Bevel Curvature + Split Convex/Concave AO Mask NodeGroup
    curv_ng = get_or_create_nodegroup("NG_CAD_Curvature_AO_Mask")
    curv = add_node(nt, "ShaderNodeGroup", (-220, -320), "CAD_Curvature_AO_Mask", parent=f_l3)
    curv.node_tree = curv_ng
    curv.inputs["Bevel Radius"].default_value = bevel_radius / unit_m
    curv.inputs["Convex AO Distance"].default_value = convex_ao_dist / unit_m
    curv.inputs["Concave AO Distance"].default_value = concave_ao_dist / unit_m
    curv.inputs["Breakup Scale"].default_value = float(fparams.get("wear_breakup_scale", metrics["meso_scale"] * 0.42))
    curv.inputs["Breakup Strength"].default_value = 0.72 if base_tier >= 2 else 0.55
    curv.inputs["Edge Threshold"].default_value = 0.970 if base_tier >= 3 else (0.975 if base_tier == 2 else 0.982)
    curv.inputs["Chip Sharpness"].default_value = chip_sharpness
    raw_ew_strength = float(fparams.get("edge_wear_strength", wp["edge_wear_strength"]))
    curv.inputs["Wear Strength"].default_value = max(0.0, raw_ew_strength)

    if not contact_mode and wear_tier >= 2:
        # Skill v1.3: edge_wear_grunge MUST ALWAYS sample in continuous 3D OBJECT_BOX (NEVER 2D UV!)
        grunge_sock, _ = _sample_scalar_texture_or_procedural(
            nt,
            slot_name="edge_wear_grunge",
            coord_socket=obj_coord,
            coord_mode="OBJECT_BOX",
            part_size_m=part_size_m,
            explicit_path=imp_overrides.get("edge_wear_grunge"),
            custom_dir=custom_texture_dir,
            procedural_scale=metrics["meso_scale"],
            procedural_detail=8.0,
            loc=(-920, -440),
            parent=f_l3,
            used_textures=used_textures,
        )
        nt.links.new(grunge_sock, curv.inputs["External Grunge"])

    # Chain Base Normal: Optional User Normal Map -> Shared Bevel Normal -> Family Micro-Bump -> Inward Scratches
    base_normal_sock = curv.outputs["Bevel Normal"]

    if tex_cfg.get("normal"):
        user_n = _sample_normal_slot(
            nt,
            slot_name="user_normal",
            obj_coord_socket=obj_coord,
            uv_coord_socket=map_uv,
            coord_mode=coord_mode,
            part_size_m=part_size_m,
            strength=float(fparams.get("normal_strength", 0.55 if revised_leather else 0.80)),
            convention=str(tex_cfg.get("normal_convention", "OPENGL")),
            explicit_path=tex_cfg["normal"],
            custom_dir=custom_texture_dir,
            tile_size_m_override=user_tile_size_m,
            uv_layer_name=uv_layer_name,
            loc=(-620, -640),
            parent=f_l2,
            used_textures=used_textures,
        )
        if user_n is not None:
            nt.links.new(user_n, curv.inputs["Base Normal"])

    # 5. Family-Specific Micro-Structure, Normal/Bump, Anisotropy & Albedo Modulation
    albedo_sock = None
    coat_normal_sock = None
    coat_rough_override_sock = None
    metallic_override_sock = None
    transmission_override_sock = None
    aniso_weight_override_sock = None
    aniso_tangent_sock = None
    aniso_rot_sock = None
    thin_film_nm_sock = None
    extra_shader_blend = None
    fabric_disp_sock = None

    # Base Albedo: Photogrammetry map (+ optional non-destructive Multiply/HSV recolor) OR two-tone micro-mottling!
    if has_photogrammetry_albedo:
        alb_tile_m = float(user_tile_size_m or max(0.05, part_size_m))
        alb_scale = (1.0 / alb_tile_m) if coord_mode in ("OBJECT_BOX", "AUTO_UV_METRIC") else max(1.0, part_size_m / alb_tile_m)
        alb_mp = add_node(nt, "ShaderNodeMapping", (-760, 560), "Albedo_Metric_Map", parent=f_l1)
        sock_by_id(alb_mp.inputs, "Scale").default_value = (alb_scale, alb_scale, alb_scale)
        nt.links.new(map_coord, sock_by_id(alb_mp.inputs, "Vector"))

        alb_tex = add_node(nt, "ShaderNodeTexImage", (-520, 560), "Albedo_Map", parent=f_l1)
        alb_tex.image = load_image_datablock(tex_cfg["albedo"], colorspace="sRGB", pack=False)
        alb_tex.projection = "BOX" if coord_mode == "OBJECT_BOX" else "FLAT"
        if coord_mode == "OBJECT_BOX":
            alb_tex.projection_blend = 0.25
        nt.links.new(sock_by_id(alb_mp.outputs, "Vector"), sock_by_id(alb_tex.inputs, "Vector"))
        albedo_sock = sock_by_id(alb_tex.outputs, "Color")
        used_textures.append({
            "slot": "albedo",
            "file": str(tex_cfg["albedo"]),
            "mode": "polyhaven_srgb" if ph_info else "image_srgb",
            "tile_size_m": round(alb_tile_m, 5),
        })

        # Non-destructive Multiply + HueSaturation recoloring when user specifies base_color tint!
        recolor_str = float(fparams.get("recolor_strength", 0.85 if has_explicit_base_tint else 0.0))
        if has_explicit_base_tint or recolor_str > 0.0 or any(k in fparams for k in ("hue_shift", "saturation", "value_mult")):
            hsv = add_node(nt, "ShaderNodeHueSaturation", (-300, 620), "Albedo_Recolor_HSV", parent=f_l1)
            sock_by_id(hsv.inputs, "Hue").default_value = 0.5 + float(fparams.get("hue_shift", 0.0))
            default_desat = 0.55 if has_explicit_base_tint else 1.0
            sock_by_id(hsv.inputs, "Saturation").default_value = float(fparams.get("saturation", fparams.get("recolor_desat", default_desat)))
            default_val_mult = 1.22 if (is_wabi_stoneware and max(base_rgb) > 0.38) else 1.0
            sock_by_id(hsv.inputs, "Value").default_value = float(fparams.get("value_mult", fparams.get("recolor_value", default_val_mult)))
            sock_by_id(hsv.inputs, "Fac").default_value = 1.0
            nt.links.new(albedo_sock, sock_by_id(hsv.inputs, "Color"))
            albedo_sock = sock_by_id(hsv.outputs, "Color")

            if has_explicit_base_tint and recolor_str > 0.0:
                tint_rgb = parse_linear_rgb(
                    linear_val=mat_spec.get("albedo_tint_linear", mat_spec.get("base_color_linear")),
                    srgb_val=mat_spec.get("albedo_tint_srgb", mat_spec.get("base_color_srgb")),
                    default=base_rgb,
                )
                # Luminance-smart chromaticity multiply so light oatmeal stays luminous while dark charcoal/walnut deepens cleanly!
                tint_peak = max(tint_rgb[0], tint_rgb[1], tint_rgb[2], 1e-4)
                norm_denom = max(0.35, tint_peak)
                chroma_tint = tuple(min(1.0, max(0.02, c / norm_denom)) for c in tint_rgb)
                recol_mix = add_mix(
                    nt, "RGBA", "MULTIPLY",
                    factor=min(0.96, max(0.05, recolor_str)),
                    loc=(-100, 620), label="Albedo_Recolor_Multiply", parent=f_l1,
                )
                _, arc, brc, rrc = mix_sockets(recol_mix)
                nt.links.new(albedo_sock, arc)
                brc.default_value = to_rgba(chroma_tint)
                albedo_sock = rrc

        if pigment_mix:
            tint = add_mix(nt, "RGBA", "MIX", factor=pigment_mix, loc=(140, 960),
                           label="Scan_Pigment", parent=f_l1)
            _, original, solid, mixed = mix_sockets(tint)
            nt.links.new(albedo_sock, original)
            solid.default_value = to_rgba(pigment)
            albedo_sock = mixed

        # Gentle low-frequency large-scale breathability on directional substrates (ZERO Voronoi block seams!)
        if is_directional:
            ab_n = add_node(nt, "ShaderNodeTexNoise", (-300, 440), "Directional_Breath_AlbedoNoise", parent=f_l1)
            sock_by_id(ab_n.inputs, "Scale").default_value = float(fparams.get("breath_noise_scale", 3.0))
            sock_by_id(ab_n.inputs, "Detail").default_value = 3.0
            sock_by_id(ab_n.inputs, "Roughness").default_value = 0.50
            nt.links.new(obj_coord, sock_by_id(ab_n.inputs, "Vector"))
            ab_r = add_map_range(nt, 0.0, 1.0, 0.94, 1.06, "SMOOTHERSTEP", True, (-100, 440), "Directional_Breath_Factor", parent=f_l1)
            nt.links.new(sock_by_id(ab_n.outputs, "Fac"), sock_by_id(ab_r.inputs, "Value"))
            ab_m = add_mix(nt, "RGBA", "MULTIPLY", factor=0.45, loc=(80, 580), label="Directional_Albedo_Breath", parent=f_l1)
            _, aab_m, bab_m, rab_m = mix_sockets(ab_m)
            nt.links.new(albedo_sock, aab_m)
            nt.links.new(sock_by_id(ab_r.outputs, "Result"), bab_m)
            albedo_sock = rab_m
    elif family == "surface" or is_transmissive_optic or mat_spec.get("preserve_albedo"):
        plain = add_node(nt, "ShaderNodeRGB", (-460,560), "Base_Exact", parent=f_l1)
        plain.outputs[0].default_value = to_rgba(base_rgb)
        albedo_sock = plain.outputs[0]
    else:
        mottle_n = add_node(nt, "ShaderNodeTexNoise", (-720, 560), "Albedo_Mottle_Noise", parent=f_l1)
        sock_by_id(mottle_n.inputs, "Scale").default_value = (
            float(fparams.get("breath_noise_scale", 3.2)) if is_directional else metrics["macro_scale"] * 1.2
        )
        sock_by_id(mottle_n.inputs, "Detail").default_value = 3.0 if is_directional else 4.0
        nt.links.new(obj_coord, sock_by_id(mottle_n.inputs, "Vector"))

        mottle_mix = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(-460, 560), label="Albedo_TwoTone_Mottle", parent=f_l1)
        fm, am, bm, rm = mix_sockets(mottle_mix)
        nt.links.new(sock_by_id(mottle_n.outputs, "Fac"), fm)
        delta_col = 0.04 if not is_transmissive_optic else 0.0
        lo_c = tuple(max(diel_floor if not is_conductor else 0.0, c * (1.0 - delta_col)) for c in base_rgb)
        hi_c = tuple(min(0.85 if (not is_conductor and not is_transmissive_optic) else 1.0, c * (1.0 + delta_col)) for c in base_rgb)
        am.default_value = to_rgba(lo_c)
        bm.default_value = to_rgba(hi_c)
        albedo_sock = rm

    # Crevice subtle AO darkening on opaque materials
    if wp["crevice_darken"] > 0.0 and not is_transmissive_optic and not (contact_mode and family=="surface"):
        crev_dark = add_mix(nt, "RGBA", "MULTIPLY", factor=wp["crevice_darken"], loc=(-220, 560), label="Crevice_AO_Darken", parent=f_l3)
        fc, ac, bc, rc = mix_sockets(crev_dark)
        nt.links.new(albedo_sock, ac)
        # Invert Concave Crevice Mask -> dark in crevices, white on flats
        c_inv = add_map_range(nt, 0.0, 1.0, 1.0, 0.35, "LINEAR", True, (-420, 440), "Crevice_Mult_Tone", parent=f_l3)
        nt.links.new(curv.outputs["Concave Crevice Mask"], sock_by_id(c_inv.inputs, "Value"))
        nt.links.new(sock_by_id(c_inv.outputs, "Result"), bc)
        albedo_sock = rc

    # Category-aware scratch albedo response (v1.3: ZERO bright-grey diffuse stress-whitening on dark ABS & Tier 1/2!)
    if scratch_albedo_mask_sock is not None and not is_transmissive_optic:
        if scratch_profile == "plastic_scuff":
            # Only allow restrained stress-whitening on heavy Tier 3 light plastics (NEVER on dark ABS or Tier 0/1/2!)
            if wear_tier >= 3 and max(base_rgb) > 0.12 and float(fparams.get("plastic_stress_whitening", 0.008)) > 0.0:
                sw_peak = add_map_range(nt, 0.80, 0.98, 0.0, 0.75, "SMOOTHERSTEP", True, (-80, 480), "Plastic_StressWhite_PeakGate", parent=f_l3)
                nt.links.new(scratch_albedo_mask_sock, sock_by_id(sw_peak.inputs, "Value"))

                sw_mix = add_mix(nt, "RGBA", "MIX", factor=0.05, loc=(80, 560), label="Plastic_StressWhitening", parent=f_l3)
                fsw, asw, bsw, rsw = mix_sockets(sw_mix)
                nt.links.new(sock_by_id(sw_peak.outputs, "Result"), fsw)
                nt.links.new(albedo_sock, asw)
                pale_col = tuple(min(0.84, c + 0.008) for c in base_rgb)
                bsw.default_value = to_rgba(pale_col)
                albedo_sock = rsw
        elif scratch_profile == "leather_scuff":
            # Warm lighter pull-up patina on flexed/scuffed leather creases
            lp_fac = add_node(nt, "ShaderNodeMath", (-80, 480), "Leather_PullUp_Fac", parent=f_l3)
            lp_fac.operation = "MULTIPLY"
            lp_fac.use_clamp = True
            nt.links.new(scratch_albedo_mask_sock, sock_by_id(lp_fac.inputs, "Value"))
            sock_by_id(lp_fac.inputs, "Value_001").default_value = min(0.45, 0.14 + 0.10 * wear_tier)

            lp_mix = add_mix(nt, "RGBA", "MIX", factor=0.20, loc=(80, 560), label="Leather_PullUp_Patina", parent=f_l3)
            flp, alp, blp, rlp = mix_sockets(lp_mix)
            nt.links.new(sock_by_id(lp_fac.outputs, "Value"), flp)
            nt.links.new(albedo_sock, alp)
            pullup_col = (
                min(0.75, base_rgb[0] * 1.32 + 0.025),
                min(0.70, base_rgb[1] * 1.26 + 0.018),
                min(0.65, base_rgb[2] * 1.16 + 0.010),
            )
            blp.default_value = to_rgba(pullup_col)
            albedo_sock = rlp

    if grime_albedo_sock is not None and not is_transmissive_optic:
        gr_fac = add_node(nt, "ShaderNodeMath", (160, 480), "OilGrime_Dark_Fac", parent=f_l3)
        gr_fac.operation = "MULTIPLY"
        gr_fac.use_clamp = True
        nt.links.new(grime_albedo_sock, sock_by_id(gr_fac.inputs, "Value"))
        sock_by_id(gr_fac.inputs, "Value_001").default_value = min(0.16, 0.06 + 0.03 * wear_tier)

        gr_mix = add_mix(nt, "RGBA", "MULTIPLY", factor=0.10, loc=(260, 560), label="OilGrime_Albedo_Darken", parent=f_l3)
        fgr, agr, bgr, rgr = mix_sockets(gr_mix)
        nt.links.new(sock_by_id(gr_fac.outputs, "Value"), fgr)
        nt.links.new(albedo_sock, agr)
        bgr.default_value = (0.36, 0.34, 0.30, 1.0)
        albedo_sock = rgr

    if patina_albedo_sock is not None and not is_transmissive_optic:
        pt_fac = add_node(nt, "ShaderNodeMath", (260, 440), "Patina_Tint_Fac", parent=f_l3)
        pt_fac.operation = "MULTIPLY"
        pt_fac.use_clamp = True
        nt.links.new(patina_albedo_sock, sock_by_id(pt_fac.inputs, "Value"))
        sock_by_id(pt_fac.inputs, "Value_001").default_value = min(0.40, 0.14 + 0.08 * wear_tier)

        pt_mix = add_mix(nt, "RGBA", "MIX", factor=0.22, loc=(360, 560), label="Oxidized_Patina_Tone", parent=f_l3)
        fpt, apt, bpt, rpt = mix_sockets(pt_mix)
        nt.links.new(sock_by_id(pt_fac.outputs, "Value"), fpt)
        nt.links.new(albedo_sock, apt)
        # Organic darker tarnished patina (warm bronze/brown-olive for brass/copper, deeper slate for steel)
        tarnish_col = (
            max(0.025, base_rgb[0] * 0.56),
            max(0.025, base_rgb[1] * 0.54),
            max(0.022, base_rgb[2] * 0.46),
        )
        bpt.default_value = to_rgba(tarnish_col)
        albedo_sock = rpt

    # --- Family-Specific Branches ---
    if family == "precision_metal":
        aniso_mode = str(cfg.get("anisotropy_mode", "LINEAR_UV")).upper()
        if is_crinkle_enamel:
            albedo_sock, cur_rough_sock, base_normal_sock = _build_crinkle_enamel_nodes(
                nt, obj_coord, albedo_sock, base_normal_sock, fparams, f_l2,
            )
        elif is_antique_carved_metal:
            # Antique Carved Gold / Oxidized Bronze (deep espresso-brown concave AO patina vs burnished ridges!)
            ao_pat = add_node(nt, "ShaderNodeAmbientOcclusion", (-720, -480), "Antique_Concave_AO", parent=f_l2)
            ao_pat.samples = 16
            ao_pat.inside = False
            ao_pat.only_local = False
            pat_dist = float(fparams.get("patina_ao_distance_m", max(0.004, part_size_m * 0.08)))
            sock_by_id(ao_pat.inputs, "Distance").default_value = pat_dist
            nt.links.new(base_normal_sock, sock_by_id(ao_pat.inputs, "Normal"))

            ao_inv = add_map_range(nt, 0.30, 0.88, 1.0, 0.0, "SMOOTHERSTEP", True, (-480, -480), "Antique_Recess_Raw", parent=f_l2)
            nt.links.new(sock_by_id(ao_pat.outputs, "AO"), sock_by_id(ao_inv.inputs, "Value"))

            pat_n = add_node(nt, "ShaderNodeTexNoise", (-720, -680), "Antique_Patina_Breakup", parent=f_l2)
            sock_by_id(pat_n.inputs, "Scale").default_value = max(12.0, metrics["meso_scale"] * 0.85)
            sock_by_id(pat_n.inputs, "Detail").default_value = 6.0
            sock_by_id(pat_n.inputs, "Roughness").default_value = 0.60
            nt.links.new(obj_coord, sock_by_id(pat_n.inputs, "Vector"))

            pat_mod = add_map_range(nt, 0.0, 1.0, 0.76, 1.08, "SMOOTHERSTEP", True, (-480, -680), "Antique_Patina_Mod", parent=f_l2)
            nt.links.new(sock_by_id(pat_n.outputs, "Fac"), sock_by_id(pat_mod.inputs, "Value"))

            pat_mul = add_node(nt, "ShaderNodeMath", (-280, -540), "Antique_Patina_Modulated", parent=f_l2)
            pat_mul.operation = "MULTIPLY"
            pat_mul.use_clamp = True
            nt.links.new(sock_by_id(ao_inv.outputs, "Result"), sock_by_id(pat_mul.inputs, "Value"))
            nt.links.new(sock_by_id(pat_mod.outputs, "Result"), sock_by_id(pat_mul.inputs, "Value_001"))

            # Sharp contrast ramp isolating deep carved scroll recesses from gleaming raised ridges
            pat_ramp = add_map_range(nt, 0.16, 0.66, 0.0, 1.0, "SMOOTHERSTEP", True, (-100, -540), "Antique_Patina_Mask", parent=f_l2)
            nt.links.new(sock_by_id(pat_mul.outputs, "Value"), sock_by_id(pat_ramp.inputs, "Value"))
            pat_mask = sock_by_id(pat_ramp.outputs, "Result")

            # 1. Albedo: gleaming burnished gold/bronze -> dark oxidized espresso-brown patina (Albedo x0.14)
            espresso_col = (
                max(0.020, base_rgb[0] * 0.16),
                max(0.020, base_rgb[1] * 0.13),
                max(0.020, base_rgb[2] * 0.10),
            )
            p_alb = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(120, 620), label="Antique_Crevice_Espresso", parent=f_l2)
            fpa, apa, bpa, rpa = mix_sockets(p_alb)
            nt.links.new(pat_mask, fpa)
            nt.links.new(albedo_sock, apa)
            bpa.default_value = to_rgba(espresso_col)
            albedo_sock = rpa

            # 2. Metallic: 1.0 gleaming gold ridges -> 0.25 oxidized crevice patina
            p_met = add_map_range(nt, 0.0, 1.0, 1.0, 0.25, "SMOOTHERSTEP", True, (120, -440), "Antique_Metallic_Map", parent=f_l2)
            nt.links.new(pat_mask, sock_by_id(p_met.inputs, "Value"))
            metallic_override_sock = sock_by_id(p_met.outputs, "Result")

            # 3. Roughness: burnished ridges (0.14-0.22) -> oxidized matte patina recesses (0.72)
            ridge_r = max(0.14, min(0.22, base_rough))
            p_r = add_map_range(nt, 0.0, 1.0, ridge_r, 0.72, "SMOOTHERSTEP", True, (120, 260), "Antique_Roughness_Map", parent=f_l2)
            nt.links.new(pat_mask, sock_by_id(p_r.inputs, "Value"))
            r_blend = add_mix(nt, "FLOAT", factor=0.82, loc=(280, 260), label="Antique_Rough_Final", parent=f_l2)
            _, arb, brb, rrb = mix_sockets(r_blend)
            nt.links.new(cur_rough_sock, arb)
            nt.links.new(sock_by_id(p_r.outputs, "Result"), brb)
            cur_rough_sock = rrb

            # Subtle hand-burnished ridge micro-luster + gritty oxide texture inside recesses
            pat_b_str = add_map_range(nt, 0.0, 1.0, 0.16, 0.70, "LINEAR", True, (120, -640), "Antique_BumpStr", parent=f_l2)
            nt.links.new(pat_mask, sock_by_id(pat_b_str.inputs, "Value"))
            ab = add_bump(nt, strength=0.45, distance_m=0.000075, filter_width=0.08, invert=False, loc=(300, -640), label="Antique_Patina_Bump", parent=f_l2)
            nt.links.new(sock_by_id(pat_b_str.outputs, "Result"), sock_by_id(ab.inputs, "Strength"))
            nt.links.new(sock_by_id(pat_n.outputs, "Fac"), sock_by_id(ab.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(ab.inputs, "Normal"))
            base_normal_sock = sock_by_id(ab.outputs, "Normal")
        elif is_sunburst_dial:
            # Refined Horology Sunburst Dial (pinch-free center fade + seamless periodic sunrays + clearcoat!)
            sb_r, base_normal_sock, aniso_weight_override_sock, aniso_tangent_sock = _build_sunburst_radial_nodes(
                nt, obj_coord, aniso_mode, float(cfg.get("anisotropy", 0.72)), base_rough, base_normal_sock, fparams, f_l2,
            )
            rmix = add_mix(nt, "FLOAT", factor=0.72, loc=(140, 260), label="Rough_Blend_Sunburst", parent=f_l2)
            _, ar, br_s, rr = mix_sockets(rmix)
            nt.links.new(cur_rough_sock, ar)
            nt.links.new(sb_r, br_s)
            cur_rough_sock = rr
            coat_normal_sock = curv.outputs["Bevel Normal"]
        elif "forged" in variant:
            # 3-scale forged iron (base grain + Voronoi hammer cells + masked pits)
            n_g = add_node(nt, "ShaderNodeTexNoise", (-600, -480), "Forged_BaseGrain", parent=f_l2)
            sock_by_id(n_g.inputs, "Scale").default_value = metrics["micro_scale"] * 1.4
            sock_by_id(n_g.inputs, "Detail").default_value = 8.0
            nt.links.new(obj_coord, sock_by_id(n_g.inputs, "Vector"))
            v_ham = add_node(nt, "ShaderNodeTexVoronoi", (-600, -680), "Forged_HammerCells", parent=f_l2)
            v_ham.feature = "SMOOTH_F1"
            sock_by_id(v_ham.inputs, "Scale").default_value = metrics["meso_scale"] * 0.9
            nt.links.new(obj_coord, sock_by_id(v_ham.inputs, "Vector"))
            hmix = add_mix(nt, "FLOAT", factor=0.45, loc=(-360, -560), label="Forged_Combine", parent=f_l2)
            _, ah, bh, rh = mix_sockets(hmix)
            nt.links.new(sock_by_id(n_g.outputs, "Fac"), ah)
            nt.links.new(sock_by_id(v_ham.outputs, "Distance"), bh)
            fbump = add_bump(nt, 0.85, bump_dist * 3.5, bump_fw, False, (-120, -560), "Forged_Bump", parent=f_l2)
            nt.links.new(rh, sock_by_id(fbump.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(fbump.inputs, "Normal"))
            base_normal_sock = sock_by_id(fbump.outputs, "Normal")
        elif "anodized" in variant or "sandblast" in variant or "beadblast" in variant:
            # Scale-aware ultra-fine micro-bead grain (0.08-0.18 mm, scale >= 5000, bump_distance <= 10 um!)
            default_bead_scale = 8200.0 if part_size_m < 0.15 else 5500.0
            bead_scale = max(5000.0, float(fparams.get("beadblast_scale", default_bead_scale)))
            default_bead_dist = min(0.000010, max(0.000004, part_size_m * 0.00008))
            bead_dist = min(0.000010, float(fparams.get("beadblast_distance_m", default_bead_dist)))
            sb = add_node(nt, "ShaderNodeTexNoise", (-420, -560), "Anodized_BeadBlast", parent=f_l2)
            sock_by_id(sb.inputs, "Scale").default_value = bead_scale
            sock_by_id(sb.inputs, "Detail").default_value = 6.0
            nt.links.new(obj_coord, sock_by_id(sb.inputs, "Vector"))
            sbb = add_bump(nt, 0.35, bead_dist, 0.05, False, (-160, -560), "BeadBlast_Bump", parent=f_l2)
            nt.links.new(sock_by_id(sb.outputs, "Fac"), sock_by_id(sbb.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(sbb.inputs, "Normal"))
            base_normal_sock = sock_by_id(sbb.outputs, "Normal")
        elif float(cfg.get("anisotropy", 0.0)) > 0.05:
            # Native 5.2.1 Gabor / Radial brushed metal + optional CC0 perlage/brushed map
            if aniso_mode == "PERLAGE" or "perlage" in variant:
                # CRITICAL FIX #2 (2.2 mm Swiss Perlage linear rotation):
                # Lock authentic Swiss horology 2.2 mm per circle -> tile_size_m = 0.0088 m (tile_scale = 1 / 0.0088)!
                # Cyclic [0..1] rotation map -> Linear interpolation ONLY, NEVER into Bump.Height!
                perlage_tile_m = float(fparams.get("perlage_tile_m", 0.0088))
                prot_sock, _ = _sample_scalar_texture_or_procedural(
                    nt, "perlage_rotation", main_coord, coord_mode, part_size_m,
                    explicit_path=tex_cfg.get("aniso_rotation") or imp_overrides.get("perlage_rotation"),
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    tile_size_m_override=perlage_tile_m,
                    procedural_scale=1.0 / max(0.001, perlage_tile_m),
                    loc=(-580, -640), parent=f_l2, used_textures=used_textures,
                )
                aniso_rot_sock = prot_sock
                # Ultra-subtle isotropic micro-machining grain only (avoids sawtooth crater artifacts)
                pg = add_node(nt, "ShaderNodeTexNoise", (-360, -760), "Perlage_Fine_Luster", parent=f_l2)
                sock_by_id(pg.inputs, "Scale").default_value = max(1800.0, metrics["micro_scale"] * 2.2)
                sock_by_id(pg.inputs, "Detail").default_value = 4.0
                nt.links.new(obj_coord, sock_by_id(pg.inputs, "Vector"))
                pb = add_bump(nt, 0.14, min(0.000012, bump_dist * 0.25), bump_fw, False, (-140, -760), "Perlage_Fine_MicroBump", parent=f_l2)
                nt.links.new(sock_by_id(pg.outputs, "Fac"), sock_by_id(pb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(pb.inputs, "Normal"))
                base_normal_sock = sock_by_id(pb.outputs, "Normal")
            else:
                rad_idx = _radial_axis_index(aniso_mode)
                is_radial = rad_idx is not None
                ng_br = get_or_create_nodegroup("NG_Aniso_Radial_Brushed")
                br = add_node(nt, "ShaderNodeGroup", (-360, -580), "Aniso_Brushed_52", parent=f_l2)
                br.node_tree = ng_br
                br.inputs["Mode Radial"].default_value = 1.0 if is_radial else 0.0
                br.inputs["Radial Axis"].default_value = rad_idx if is_radial else 0.0
                br.inputs["Scale"].default_value = float(fparams.get("brushed_scale", metrics["meso_scale"] * 2.2))
                br.inputs["Frequency"].default_value = 3.0
                br.inputs["Gabor Anisotropy"].default_value = 0.94
                br.inputs["Base Roughness"].default_value = base_rough
                br.inputs["Roughness Delta"].default_value = rough_delta
                brush_coord = main_coord
                if not is_radial and coord_mode in ("AUTO_UV_METRIC","UV"):
                    # Keep image grain, Gabor ridges and the lobe tangent in one UV basis.
                    axis = str(fparams.get("brush_axis","U")).upper()
                    if axis not in {"U","V"}:
                        raise ValueError("brush_axis must be U or V")
                    tangent = add_node(nt,"ShaderNodeTangent",(-910,-980),"Brush_Tangent",parent=f_l2)
                    tangent.direction_type = "UV_MAP"
                    tangent.uv_map = uv_layer_name if coord_mode=="AUTO_UV_METRIC" else ""
                    aniso_tangent_sock = tangent.outputs["Tangent"]
                    br.inputs["Orientation Rad"].default_value = math.pi/2
                    if axis=="V":
                        rot = add_node(nt,"ShaderNodeMapping",(-920,-780),"Brush_Axis_V",parent=f_l2)
                        rot.inputs["Rotation"].default_value[2] = -math.pi/2
                        nt.links.new(main_coord,rot.inputs["Vector"])
                        brush_coord = rot.outputs["Vector"]
                        geo = add_node(nt,"ShaderNodeNewGeometry",(-900,-1140),"Surface_Normal",parent=f_l2)
                        cross = add_node(nt,"ShaderNodeVectorMath",(-620,-980),"Brush_V_Tangent",parent=f_l2)
                        cross.operation="CROSS_PRODUCT"
                        nt.links.new(geo.outputs["Normal"],cross.inputs[0])
                        nt.links.new(aniso_tangent_sock,cross.inputs[1])
                        aniso_tangent_sock = cross.outputs["Vector"]
                nt.links.new(obj_coord if is_radial else brush_coord, br.inputs["Vector"])

                # Combine brushed roughness with smudge/scratch roughness cleanly
                rmix = add_mix(nt, "FLOAT", factor=0.55, loc=(40, 260), label="Rough_Blend_Brushed", parent=f_l2)
                _, ar, br_s, rr = mix_sockets(rmix)
                nt.links.new(cur_rough_sock, ar)
                nt.links.new(br.outputs["Roughness"], br_s)
                cur_rough_sock = rr

                br_bump_height = br.outputs["Bump Height"]
                if not is_radial and fparams.get("use_brush_map",True):
                    bl_sock, _ = _sample_scalar_texture_or_procedural(
                        nt, "brushed_linear", brush_coord, coord_mode, part_size_m,
                        explicit_path=imp_overrides.get("brushed_linear"), custom_dir=custom_texture_dir,
                        procedural_scale=metrics["micro_scale"], loc=(-640, -760), parent=f_l2, used_textures=used_textures,
                    )
                    bmix = add_mix(nt, "FLOAT", factor=0.45, loc=(-240, -720), label="Gabor_Plus_BrushedMap", parent=f_l2)
                    _, ab_h, bb_h, rb_h = mix_sockets(bmix)
                    nt.links.new(br_bump_height, ab_h)
                    nt.links.new(bl_sock, bb_h)
                    br_bump_height = rb_h

                bb = add_bump(nt, 0.45, bump_dist * 0.65, bump_fw, False, (-80, -580), "Brushed_MicroBump", parent=f_l2)
                nt.links.new(br_bump_height, sock_by_id(bb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(bb.inputs, "Normal"))
                base_normal_sock = sock_by_id(bb.outputs, "Normal")
                if is_radial:
                    aniso_tangent_sock = br.outputs["Radial Tangent"]

    elif family == "automotive_paint":
        # Approximate angular value change while preserving the base texture. No measured BRDF implied.
        flop = float(fparams.get("paint_flop", .38 if any(t in variant for t in ("metallic","pearl","flake")) else 0.))
        if flop:
            if not 0 <= flop <= 1:
                raise ValueError("paint_flop must be 0..1")
            lw = add_node(nt, "ShaderNodeLayerWeight", (-680, 740), "Paint_Facing", parent=f_l1)
            sock_by_id(lw.inputs, "Blend").default_value = .35
            mix = add_mix(nt, "RGBA", "MULTIPLY", factor=.5, loc=(-420,720), label="Paint_Flop", parent=f_l1)
            ff, af, bf, rf = mix_sockets(mix)
            nt.links.new(sock_by_id(lw.outputs, "Facing"), ff)
            nt.links.new(albedo_sock,af)
            bf.default_value = to_rgba((1.-flop,)*3)
            albedo_sock = rf

        # Base Normal: Flakes OR Carbon Fiber Weave (strictly decoupled from Coat Normal!)
        if "carbon" in variant:
            # Exact metric tow_width_mm scaling (32 visible ribs per tile -> 2.5mm tow = 0.08m default tile)
            tow_mm = fparams.get("tow_width_mm")
            carbon_tile_override = (32.0 * float(tow_mm) / 1000.0) if tow_mm is not None else None

            cmask, _ = _sample_scalar_texture_or_procedural(
                nt, "carbon_twill_mask", main_coord, coord_mode, part_size_m,
                explicit_path=imp_overrides.get("carbon_twill_mask"), custom_dir=custom_texture_dir,
                procedural_scale=metrics["meso_scale"] * 4.0,
                tile_size_m_override=carbon_tile_override,
                loc=(-700, -520), parent=f_l2, used_textures=used_textures,
            )
            # Orthogonal warp/weft Anisotropic Rotation (0.0 vs 0.25) + subtle Albedo/Roughness twill contrast!
            crot = add_map_range(nt, 0.0, 1.0, 0.0, 0.25, "LINEAR", True, (-360, -480), "Carbon_Aniso_Rot", parent=f_l2)
            nt.links.new(cmask, sock_by_id(crot.inputs, "Value"))
            aniso_rot_sock = sock_by_id(crot.outputs, "Result")

            # Warp vs weft ±18% Albedo & ±0.05 Roughness modulation so 2x2 twill reads at all studio angles
            calb_mix = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(-160, 680), label="Carbon_Twill_Albedo", parent=f_l2)
            fc_a, ac_a, bc_a, rc_a = mix_sockets(calb_mix)
            nt.links.new(cmask, fc_a)
            ac_a.default_value = to_rgba(tuple(max(0.020, c * 0.82) for c in base_rgb))
            bc_a.default_value = to_rgba(tuple(min(0.85, c * 1.18) for c in base_rgb))
            albedo_sock = rc_a

            cr_map = add_map_range(nt, 0.0, 1.0, max(0.08, base_rough - 0.05), min(0.75, base_rough + 0.05), "LINEAR", True, (-140, 320), "Carbon_Twill_Rough", parent=f_l2)
            nt.links.new(cmask, sock_by_id(cr_map.inputs, "Value"))
            crmix = add_mix(nt, "FLOAT", factor=0.65, loc=(80, 280), label="Carbon_Rough_Blend", parent=f_l2)
            _, acr, bcr, rcr = mix_sockets(crmix)
            nt.links.new(cur_rough_sock, acr)
            nt.links.new(sock_by_id(cr_map.outputs, "Result"), bcr)
            cur_rough_sock = rcr

            cnorm = _sample_normal_slot(
                nt, "carbon_twill_normal", obj_coord, uv_coord, coord_mode, part_size_m,
                strength=float(fparams.get("carbon_normal_strength", 0.65)), convention="OPENGL",
                explicit_path=imp_overrides.get("carbon_twill_normal"),
                custom_dir=custom_texture_dir, tile_size_m_override=carbon_tile_override,
                uv_layer_name=uv_layer_name,
                loc=(-540, -720), parent=f_l2, used_textures=used_textures,
            )
            if cnorm is not None:
                # Preserve Bevel Normal! Combine carbon weave perturbation onto Bevel Normal instead of overwriting!
                base_normal_sock = _combine_world_normals(
                    nt, base_normal_sock, cnorm, loc=(-120, -700), label="Carbon_Plus_Bevel", parent=f_l2
                )
            else:
                cb = add_bump(nt, 0.55, 0.00018, bump_fw, False, (-160, -640), "Carbon_Weave_Bump", parent=f_l2)
                nt.links.new(cmask, sock_by_id(cb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(cb.inputs, "Normal"))
                base_normal_sock = sock_by_id(cb.outputs, "Normal")
        elif "metallic" in variant or "flake" in variant or "swirl" in variant:
            ng_fl = get_or_create_nodegroup("NG_DualNormal_MetalFlakes")
            fl = add_node(nt, "ShaderNodeGroup", (-220, -580), "Metallic_Flakes", parent=f_l2)
            fl.node_tree = ng_fl
            fl.inputs["Flake Scale"].default_value = float(fparams.get("flake_scale", max(1800.0, 350.0 / max(0.05, part_size_m))))
            fl.inputs["Flake Strength"].default_value = float(fparams.get("flake_strength", 0.10))
            nt.links.new(obj_coord, fl.inputs["Vector"])
            nt.links.new(base_normal_sock, fl.inputs["Base Normal"])
            base_normal_sock = fl.outputs["Flake Normal"]

        # Independent Clearcoat Normal: real clearcoated carbon fiber has a glass-flat resin topcoat (NO weave/orange-peel bump!)
        if "carbon" in variant:
            coat_normal_sock = curv.outputs["Bevel Normal"]
        else:
            # Scale-aware anti-orange-peel clamp (<= 4 um on small precision lacquer!)
            is_small_lacquer = ("lacquer" in variant) or (part_size_m < 0.15)
            op_default_str = 0.10 if is_small_lacquer else 0.28
            op_default_dist = 0.000003 if is_small_lacquer else 0.000014
            op_dist = float(fparams.get("orange_peel_distance_m", op_default_dist))
            if is_small_lacquer and "orange_peel_distance_m" not in fparams:
                op_dist = min(0.000004, op_dist)
            op_n = add_node(nt, "ShaderNodeTexNoise", (-540, -820), "OrangePeel_Noise", parent=f_l4)
            sock_by_id(op_n.inputs, "Scale").default_value = float(fparams.get("orange_peel_scale", 520.0 if is_small_lacquer else 350.0))
            sock_by_id(op_n.inputs, "Detail").default_value = 1.5
            sock_by_id(op_n.inputs, "Roughness").default_value = 0.4
            nt.links.new(obj_coord, sock_by_id(op_n.inputs, "Vector"))
            op_b = add_bump(
                nt,
                float(fparams.get("orange_peel_strength", op_default_str)),
                op_dist,
                bump_fw, False, (-280, -820), "OrangePeel_CoatBump", parent=f_l4,
            )
            nt.links.new(sock_by_id(op_n.outputs, "Fac"), sock_by_id(op_b.inputs, "Height"))
            nt.links.new(curv.outputs["Bevel Normal"], sock_by_id(op_b.inputs, "Normal"))
            coat_normal_sock = sock_by_id(op_b.outputs, "Normal")

        # Swirl Marks on Coat Normal (explicit enable_swirls / "swirl" variant OR automatic on car_swirl wear_tier >= 1!)
        should_apply_swirls = not contact_mode and bool(
            fparams.get("enable_swirls", False)
            or "swirl" in variant
            or (scratch_profile == "car_swirl" and wear_tier >= 1 and fparams.get("enable_swirls") is not False)
        )
        if should_apply_swirls:
            default_sw_str = 0.05 if wear_tier <= 1 else (0.07 if wear_tier == 2 else 0.085)
            sw_n = _sample_normal_slot(
                nt, "swirl_marks_normal", obj_coord, uv_coord, coord_mode, part_size_m,
                strength=float(fparams.get("swirl_strength", default_sw_str)), convention="OPENGL",
                explicit_path=imp_overrides.get("swirl_marks_normal"), custom_dir=custom_texture_dir,
                uv_layer_name=uv_layer_name,
                loc=(-180, -1040), parent=f_l4, used_textures=used_textures,
            )
            if sw_n is not None:
                coat_normal_sock = _combine_world_normals(
                    nt, coat_normal_sock, sw_n, loc=(120, -900), label="Swirl_Plus_OrangePeel", parent=f_l4
                )

    elif family == "electronics_backplate":
        if is_crinkle_enamel:
            albedo_sock, cur_rough_sock, base_normal_sock = _build_crinkle_enamel_nodes(
                nt, obj_coord, albedo_sock, base_normal_sock, fparams, f_l2,
            )
        elif "iridescent" in variant or "coated" in variant:
            # Critical Verifier Fix #2: Safe nanometer range [150..550 nm] via NG_ThinFilm_Angle_NM!
            ng_tf = get_or_create_nodegroup("NG_ThinFilm_Angle_NM")
            tf = add_node(nt, "ShaderNodeGroup", (-160, -760), "ThinFilm_Angle_NM", parent=f_l4)
            tf.node_tree = ng_tf
            tf.inputs["Min Thickness nm"].default_value = float(fparams.get("thin_film_min_nm", 180.0))
            tf.inputs["Max Thickness nm"].default_value = float(fparams.get("thin_film_max_nm", 520.0))
            tf.inputs["Use Camera Z"].default_value = 1.0
            tf.inputs["Noise Variation nm"].default_value = float(fparams.get("thin_film_noise_nm", 35.0))
            thin_film_nm_sock = tf.outputs["Thickness nm"]
        elif "frosted" in variant or "ag_glass" in variant:
            # Precision Flagship Acid-Etched AG Frosted Glass (v1.3):
            # Macro-resolved crystalline satin frost (etch_scale=3200-5200 -> 0.18-0.30 mm,
            # flake_scale=5500-8000, flake_strength=0.09-0.14) — crisp etched micro-sparkle, ZERO blurry plastic or coarse sandpaper!
            etch_scale = float(fparams.get("etch_scale", 4200.0))
            ag_scale = float(fparams.get("flake_scale", 6800.0))
            ag_strength = float(fparams.get("flake_strength", 0.115))

            etch_n = add_node(nt, "ShaderNodeTexNoise", (-560, -820), "AcidEtch_SilkyFrost", parent=f_l4)
            etch_n.noise_type = "FBM"
            sock_by_id(etch_n.inputs, "Scale").default_value = etch_scale
            sock_by_id(etch_n.inputs, "Detail").default_value = 6.0
            sock_by_id(etch_n.inputs, "Roughness").default_value = 0.58
            nt.links.new(obj_coord, sock_by_id(etch_n.inputs, "Vector"))

            etch_b = add_bump(
                nt,
                strength=float(fparams.get("etch_bump_strength", 0.34)),
                distance_m=float(fparams.get("etch_bump_distance_m", 0.000018)),
                filter_width=0.04,
                invert=False,
                loc=(-340, -820),
                label="Frosted_Etch_CoatBump",
                parent=f_l4,
            )
            nt.links.new(sock_by_id(etch_n.outputs, "Fac"), sock_by_id(etch_b.inputs, "Height"))
            nt.links.new(curv.outputs["Bevel Normal"], sock_by_id(etch_b.inputs, "Normal"))

            ng_fl = get_or_create_nodegroup("NG_DualNormal_MetalFlakes")
            fl = add_node(nt, "ShaderNodeGroup", (-100, -780), "AG_Glass_MicroSparkle", parent=f_l4)
            fl.node_tree = ng_fl
            fl.inputs["Flake Scale"].default_value = ag_scale
            fl.inputs["Flake Strength"].default_value = ag_strength
            fl.inputs["Sparkle Threshold"].default_value = 0.74
            nt.links.new(obj_coord, fl.inputs["Vector"])
            nt.links.new(sock_by_id(etch_b.outputs, "Normal"), fl.inputs["Base Normal"])
            coat_normal_sock = fl.outputs["Flake Normal"]

            # Drive subsurface metallic backing normal with 0.58x micro-crystal facets so macro sparkles pop crisply!
            ag_base_mix = add_mix(nt, "VECTOR", factor=0.58, loc=(140, -760), label="AG_Subsurface_CrystalNrm", parent=f_l4)
            _, abn, bbn, rbn = mix_sockets(ag_base_mix)
            nt.links.new(base_normal_sock, abn)
            nt.links.new(fl.outputs["Flake Normal"], bbn)
            ag_base_norm = add_node(nt, "ShaderNodeVectorMath", (320, -760), "AG_Subsurface_Norm", parent=f_l4)
            ag_base_norm.operation = "NORMALIZE"
            nt.links.new(rbn, sock_by_id(ag_base_norm.inputs, "Vector"))
            base_normal_sock = sock_by_id(ag_base_norm.outputs, "Vector")

            # Modulate base roughness subtly by aligned micro-crystal sparkle glints (keeps satin 0.22-0.28!)
            sp_drop = add_node(nt, "ShaderNodeMath", (-160, 180), "AG_Sparkle_RoughDrop", parent=f_l4)
            sp_drop.operation = "MULTIPLY"
            nt.links.new(fl.outputs["Sparkle Mask"], sock_by_id(sp_drop.inputs, "Value"))
            sock_by_id(sp_drop.inputs, "Value_001").default_value = 0.065
            sp_sub = add_node(nt, "ShaderNodeMath", (20, 180), "AG_Rough_Sparkle", parent=f_l4)
            sp_sub.operation = "SUBTRACT"
            nt.links.new(cur_rough_sock, sock_by_id(sp_sub.inputs, "Value"))
            nt.links.new(sock_by_id(sp_drop.outputs, "Value"), sock_by_id(sp_sub.inputs, "Value_001"))
            sp_cl = add_node(nt, "ShaderNodeClamp", (180, 180), "AG_Rough_Clamp", parent=f_l4)
            sock_by_id(sp_cl.inputs, "Min").default_value = 0.14
            sock_by_id(sp_cl.inputs, "Max").default_value = 0.40
            nt.links.new(sock_by_id(sp_sub.outputs, "Value"), sock_by_id(sp_cl.inputs, "Value"))
            cur_rough_sock = sock_by_id(sp_cl.outputs, "Result")
        elif "flake" in variant:
            ng_fl = get_or_create_nodegroup("NG_DualNormal_MetalFlakes")
            fl = add_node(nt, "ShaderNodeGroup", (-220, -580), "Backplate_Flakes", parent=f_l2)
            fl.node_tree = ng_fl
            fl.inputs["Flake Scale"].default_value = float(fparams.get("flake_scale", 32000.0))
            fl.inputs["Flake Strength"].default_value = float(fparams.get("flake_strength", 0.045))
            nt.links.new(obj_coord, fl.inputs["Vector"])
            nt.links.new(base_normal_sock, fl.inputs["Base Normal"])
            base_normal_sock = fl.outputs["Flake Normal"]
            # Coat Normal stays clean Bevel Normal for crisp glass-over-microflake depth!
            coat_normal_sock = curv.outputs["Bevel Normal"]
        elif "lacquer" in variant:
            # Piano / luxury pen lacquer (scale-aware anti-orange-peel: <= 4 um micro-wave -> razor-clean reflections!)
            is_small_pen = part_size_m < 0.15
            ng_fl = get_or_create_nodegroup("NG_DualNormal_MetalFlakes")
            fl = add_node(nt, "ShaderNodeGroup", (-320, -580), "Lacquer_SubCoat_MicroGrain", parent=f_l2)
            fl.node_tree = ng_fl
            fl.inputs["Flake Scale"].default_value = float(fparams.get("flake_scale", 36000.0 if is_small_pen else 22000.0))
            fl.inputs["Flake Strength"].default_value = float(fparams.get("flake_strength", 0.015 if is_small_pen else 0.035))
            nt.links.new(obj_coord, fl.inputs["Vector"])
            nt.links.new(base_normal_sock, fl.inputs["Base Normal"])

            ln = add_node(nt, "ShaderNodeTexNoise", (-320, -780), "Lacquer_Tooth_Noise", parent=f_l2)
            sock_by_id(ln.inputs, "Scale").default_value = float(fparams.get("micro_grain_scale", 24000.0 if is_small_pen else 18000.0))
            sock_by_id(ln.inputs, "Detail").default_value = 5.0
            sock_by_id(ln.inputs, "Roughness").default_value = 0.50
            nt.links.new(obj_coord, sock_by_id(ln.inputs, "Vector"))
            lac_dist = min(0.000004, float(fparams.get("orange_peel_distance_m", 0.0000035)))
            lb = add_bump(nt, 0.10 if is_small_pen else 0.14, lac_dist, 0.05, False, (-80, -640), "Lacquer_Tooth_Bump", parent=f_l2)
            nt.links.new(sock_by_id(ln.outputs, "Fac"), sock_by_id(lb.inputs, "Height"))
            nt.links.new(fl.outputs["Flake Normal"], sock_by_id(lb.inputs, "Normal"))
            base_normal_sock = sock_by_id(lb.outputs, "Normal")
            coat_normal_sock = curv.outputs["Bevel Normal"]
            # Optional delicate rotary clearcoat swirls on piano lacquer when worn (car_swirl profile)
            if not contact_mode and (fparams.get("enable_swirls", False) or (scratch_profile == "car_swirl" and wear_tier >= 2 and fparams.get("enable_swirls") is not False)):
                sw_lac = _sample_normal_slot(
                    nt, "swirl_marks_normal", obj_coord, uv_coord, coord_mode, part_size_m,
                    strength=float(fparams.get("swirl_strength", 0.055)), convention="OPENGL",
                    explicit_path=imp_overrides.get("swirl_marks_normal"), custom_dir=custom_texture_dir,
                    uv_layer_name=uv_layer_name,
                    loc=(-160, -980), parent=f_l4, used_textures=used_textures,
                )
                if sw_lac is not None:
                    coat_normal_sock = _combine_world_normals(
                        nt, coat_normal_sock, sw_lac, loc=(120, -920), label="Lacquer_Coat_Swirls", parent=f_l4
                    )
        elif "cnc" in variant:
            cnc_aniso = str(cfg.get("anisotropy_mode", "LINEAR_UV")).upper()
            rad_idx = _radial_axis_index(cnc_aniso)
            is_radial = rad_idx is not None
            ng_br = get_or_create_nodegroup("NG_Aniso_Radial_Brushed")
            br = add_node(nt, "ShaderNodeGroup", (-360, -580), "CNC_Brushed_52", parent=f_l2)
            br.node_tree = ng_br
            br.inputs["Mode Radial"].default_value = 1.0 if is_radial else 0.0
            br.inputs["Radial Axis"].default_value = rad_idx if is_radial else 0.0
            br.inputs["Scale"].default_value = float(fparams.get("brushed_scale", metrics["meso_scale"] * 2.5))
            nt.links.new(obj_coord if is_radial else main_coord, br.inputs["Vector"])
            bb = add_bump(nt, 0.40, bump_dist * 0.55, bump_fw, False, (-120, -580), "CNC_Hairline_Bump", parent=f_l2)
            nt.links.new(br.outputs["Bump Height"], sock_by_id(bb.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(bb.inputs, "Normal"))
            base_normal_sock = sock_by_id(bb.outputs, "Normal")
            if is_radial:
                aniso_tangent_sock = br.outputs["Radial Tangent"]

    elif family == "optical_glass_liquid":
        if "fluted" in variant:
            # Parametric fluted/reeded glass (`长虹玻璃`): SeparateXYZ -> Multiply(N) -> Modulo(1.0) -> Bump
            sep = add_node(nt, "ShaderNodeSeparateXYZ", (-720, -560), "Flute_Axis", parent=f_l2)
            nt.links.new(obj_coord, sock_by_id(sep.inputs, "Vector"))
            mul = add_node(nt, "ShaderNodeMath", (-520, -560), "Flute_Count", parent=f_l2)
            mul.operation = "MULTIPLY"
            sock_by_id(mul.inputs, "Value_001").default_value = float(fparams.get("flute_count", 28.0))
            nt.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(mul.inputs, "Value"))
            mod = add_node(nt, "ShaderNodeMath", (-340, -560), "Flute_Modulo", parent=f_l2)
            mod.operation = "MODULO"
            sock_by_id(mod.inputs, "Value_001").default_value = 1.0
            nt.links.new(sock_by_id(mul.outputs, "Value"), sock_by_id(mod.inputs, "Value"))
            # Smooth arch profile sin(pi * u) via Sine(pi * mod)
            pi_m = add_node(nt, "ShaderNodeMath", (-180, -560), "Flute_Pi", parent=f_l2)
            pi_m.operation = "MULTIPLY"
            sock_by_id(pi_m.inputs, "Value_001").default_value = math.pi
            nt.links.new(sock_by_id(mod.outputs, "Value"), sock_by_id(pi_m.inputs, "Value"))
            arch = add_node(nt, "ShaderNodeMath", (-20, -560), "Flute_Arch", parent=f_l2)
            arch.operation = "SINE"
            nt.links.new(sock_by_id(pi_m.outputs, "Value"), sock_by_id(arch.inputs, "Value"))
            fb = add_bump(nt, 0.85, max(0.0005, part_size_m * 0.004), bump_fw, False, (160, -560), "Fluted_Glass_Bump", parent=f_l2)
            nt.links.new(sock_by_id(arch.outputs, "Value"), sock_by_id(fb.inputs, "Height"))
            base_normal_sock = sock_by_id(fb.outputs, "Normal")
        elif "headlight" in variant:
            # Crossed 90-deg SineWave diamond optical prism grid
            w1 = add_node(nt, "ShaderNodeTexWave", (-580, -520), "Prism_Wave_X", parent=f_l2)
            w1.bands_direction = "X"
            sock_by_id(w1.inputs, "Scale").default_value = float(fparams.get("prism_scale", 35.0))
            nt.links.new(obj_coord, sock_by_id(w1.inputs, "Vector"))
            w2 = add_node(nt, "ShaderNodeTexWave", (-580, -720), "Prism_Wave_Y", parent=f_l2)
            w2.bands_direction = "Y"
            sock_by_id(w2.inputs, "Scale").default_value = float(fparams.get("prism_scale", 35.0))
            nt.links.new(obj_coord, sock_by_id(w2.inputs, "Vector"))
            wa = add_node(nt, "ShaderNodeMath", (-320, -620), "Prism_Grid_Add", parent=f_l2)
            wa.operation = "ADD"
            nt.links.new(sock_by_id(w1.outputs, "Fac"), sock_by_id(wa.inputs, "Value"))
            nt.links.new(sock_by_id(w2.outputs, "Fac"), sock_by_id(wa.inputs, "Value_001"))
            pb = add_bump(nt, 0.65, 0.00012, bump_fw, False, (-100, -620), "Headlight_Prism_Bump", parent=f_l2)
            nt.links.new(sock_by_id(wa.outputs, "Value"), sock_by_id(pb.inputs, "Height"))
            base_normal_sock = sock_by_id(pb.outputs, "Normal")
        elif "frosted" in variant:
            # Origin-invariant Generated-Z [0..1] gradient frost roughness (works whether origin is at base or center!)
            sep = add_node(nt, "ShaderNodeSeparateXYZ", (-600, 120), "Frost_Gen_Z", parent=f_l2)
            nt.links.new(gen_coord, sock_by_id(sep.inputs, "Vector"))
            fm = add_map_range(nt, 0.12, 0.88, 0.03, base_rough, "SMOOTHERSTEP", True, (-340, 120), "Frost_Gradient_Rough", parent=f_l2)
            nt.links.new(sock_by_id(sep.outputs, "Z"), sock_by_id(fm.inputs, "Value"))
            cur_rough_sock = sock_by_id(fm.outputs, "Result")

    elif family == "subsurface_organic":
        if is_agate_gem:
            # Sharp crystalline banded chalcedony / mineral strata (real Transmission + Volume Absorption!)
            albedo_sock, ag_r, transmission_override_sock = _build_crystalline_agate_nodes(
                nt, obj_coord, variant, base_rgb, has_explicit_base_tint, metrics, fparams, f_l1,
            )
            cur_rough_sock = ag_r
            coat_normal_sock = curv.outputs["Bevel Normal"]
        elif "parallax" in variant:
            # 3-slice multi-depth parallax internal inclusions via NG_Parallax_Depth
            ng_px = get_or_create_nodegroup("NG_Parallax_Depth")
            px = add_node(nt, "ShaderNodeGroup", (-780, 560), "Parallax_Slices", parent=f_l1)
            px.node_tree = ng_px
            px.inputs["Depth"].default_value = float(fparams.get("parallax_depth", 0.025))
            nt.links.new(main_coord, px.inputs["UV"])
            s1 = add_node(nt, "ShaderNodeTexNoise", (-540, 680), "Slice1_Vein", parent=f_l1)
            s2 = add_node(nt, "ShaderNodeTexNoise", (-540, 480), "Slice2_Deep", parent=f_l1)
            sock_by_id(s1.inputs, "Scale").default_value = metrics["meso_scale"] * 0.6
            sock_by_id(s2.inputs, "Scale").default_value = metrics["meso_scale"] * 0.4
            nt.links.new(px.outputs["UV Slice 1"], sock_by_id(s1.inputs, "Vector"))
            nt.links.new(px.outputs["UV Slice 3"], sock_by_id(s2.inputs, "Vector"))
            pmix = add_mix(nt, "RGBA", "MIX", factor=0.45, loc=(-260, 560), label="Parallax_Blend", parent=f_l1)
            fp, ap, bp, rp = mix_sockets(pmix)
            nt.links.new(sock_by_id(s2.outputs, "Fac"), fp)
            ap.default_value = to_rgba(tuple(max(0.025, c * 0.5) for c in base_rgb))
            bp.default_value = to_rgba(tuple(min(0.82, c * 1.25) for c in base_rgb))
            albedo_sock = rp
        elif "cream" in variant:
            ng_fl = get_or_create_nodegroup("NG_DualNormal_MetalFlakes")
            fl = add_node(nt, "ShaderNodeGroup", (-240, -760), "Cream_Glitter_CoatN", parent=f_l4)
            fl.node_tree = ng_fl
            fl.inputs["Flake Scale"].default_value = 3500.0
            fl.inputs["Flake Strength"].default_value = 0.08
            nt.links.new(obj_coord, fl.inputs["Vector"])
            coat_normal_sock = fl.outputs["Flake Normal"]

    elif family == "leather_fabric":
        if "leather" in variant:
            # Full-Grain Aniline Leather (Pore-Cavity Micro-AO + Roughness Inversion + Convex Waxy Pull-Up!)
            lp_sock, _ = _sample_scalar_texture_or_procedural(
                nt, "leather_pores", main_coord, coord_mode, part_size_m,
                explicit_path=tex_cfg.get("displacement") or tex_cfg.get("height") or imp_overrides.get("leather_pores"),
                custom_dir=custom_texture_dir, tile_size_m_override=user_tile_size_m,
                procedural_scale=metrics["meso_scale"] * 3.0,
                loc=(-620, -580), parent=f_l2, used_textures=used_textures,
            )
            # (a) Pore-Cavity Albedo Micro-AO (valleys darkened x0.72, raised pebble islands x1.0)
            l_ao = add_map_range(nt, 0.0, 1.0, 0.72, 1.0, "SMOOTHERSTEP", True, (-340, 660), "Leather_PoreCavity_AO", parent=f_l2)
            nt.links.new(lp_sock, sock_by_id(l_ao.inputs, "Value"))
            l_ao_m = add_mix(nt, "RGBA", "MULTIPLY", factor=float(fparams.get("leather_pore_ao", 0.30 if revised_leather else 0.90)), loc=(-120, 660), label="Leather_PoreAO_Darken", parent=f_l2)
            _, ala, bla, rla = mix_sockets(l_ao_m)
            nt.links.new(albedo_sock, ala)
            nt.links.new(sock_by_id(l_ao.outputs, "Result"), bla)
            albedo_sock = rla

            # (b) Roughness Inversion (pore valleys rougher 0.58-0.68, raised pebble islands smoother 0.30-0.40 -> ZERO vinyl!)
            l_r_inv = add_map_range(nt, 0.0, 1.0, 0.63, 0.34, "SMOOTHERSTEP", True, (-220, 260), "Leather_PoreRough_Invert", parent=f_l2)
            nt.links.new(lp_sock, sock_by_id(l_r_inv.inputs, "Value"))
            l_r_mix = add_mix(nt, "FLOAT", factor=float(fparams.get("leather_rough_mix", 0.30 if revised_leather else 0.80)), loc=(40, 260), label="Leather_Rough_Blend", parent=f_l2)
            _, alr, blr, rlr = mix_sockets(l_r_mix)
            nt.links.new(cur_rough_sock, alr)
            nt.links.new(sock_by_id(l_r_inv.outputs, "Result"), blr)
            cur_rough_sock = rlr

            # (c) Subtle warm waxy pull-up lighten along curved convex cushion bolsters/edges
            pu_f = add_map_range(nt, 0.15, 0.85, 0.0, 0.42, "SMOOTHERSTEP", True, (-80, 500), "Leather_ConvexPullUp_Fac", parent=f_l2)
            nt.links.new(curv.outputs["Combined Edge Mask"], sock_by_id(pu_f.inputs, "Value"))
            pu_mix = add_mix(nt, "RGBA", "MIX", factor=0.2, loc=(140, 660), label="Leather_ConvexPullUp_Color", parent=f_l2)
            fpu, apu, bpu, rpu = mix_sockets(pu_mix)
            nt.links.new(sock_by_id(pu_f.outputs, "Result"), fpu)
            nt.links.new(albedo_sock, apu)
            bpu.default_value = to_rgba((
                min(0.80, base_rgb[0] * 1.30 + 0.024),
                min(0.74, base_rgb[1] * 1.24 + 0.015),
                min(0.68, base_rgb[2] * 1.14 + 0.007),
            ))
            albedo_sock = rpu

            if not has_photogrammetry_normal:
                lb = add_bump(
                    nt, float(fparams.get("leather_bump_strength", 0.20 if revised_leather else 0.85)),
                    float(fparams.get("leather_bump_m", 0.00008 if revised_leather else max(0.00018, min(0.00045, bump_dist * 2.6)))),
                    bump_fw, False, (-180, -580), "Leather_Pore_Bump", parent=f_l2)
                nt.links.new(lp_sock, sock_by_id(lb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(lb.inputs, "Normal"))
                base_normal_sock = sock_by_id(lb.outputs, "Normal")
        elif "velvet" in variant or "suede" in variant:
            # Genuine Velvet Optical Flop + 0.20 mm Micro-Pile + Crushed-Nap Sweep (velvet optical flop!)
            # 1. LayerWeight.Facing -> Math(POWER, 1.8): darkens direct facing core (0.42x rich jewel core)
            #    while grazing edges brighten into soft tinted luster (1.38x + warm sheen lift)!
            vlw = add_node(nt, "ShaderNodeLayerWeight", (-760, 740), "Velvet_Facing_LW", parent=f_l1)
            sock_by_id(vlw.inputs, "Blend").default_value = float(fparams.get("velvet_facing_blend", 0.42))
            nt.links.new(base_normal_sock, sock_by_id(vlw.inputs, "Normal"))

            vpow = add_node(nt, "ShaderNodeMath", (-560, 740), "Velvet_Flop_Power", parent=f_l1)
            vpow.operation = "POWER"
            vpow.use_clamp = True
            nt.links.new(sock_by_id(vlw.outputs, "Facing"), sock_by_id(vpow.inputs, "Value"))
            sock_by_id(vpow.inputs, "Value_001").default_value = float(fparams.get("velvet_flop_power", 1.8))

            core_mult = max(0.35, min(0.55, float(fparams.get("velvet_core_darken", 0.42))))
            core_col_mix = add_mix(nt, "RGBA", "MULTIPLY", factor=0.92, loc=(-340, 820), label="Velvet_DeepCore_Tone", parent=f_l1)
            _, avc, bvc, rvc = mix_sockets(core_col_mix)
            nt.links.new(albedo_sock, avc)
            bvc.default_value = (core_mult, core_mult, core_mult, 1.0)

            graz_col_mix = add_mix(nt, "RGBA", "MIX", factor=0.22, loc=(-340, 640), label="Velvet_Grazing_Tint", parent=f_l1)
            _, avg, bvg, rvg = mix_sockets(graz_col_mix)
            nt.links.new(albedo_sock, avg)
            graz_lift = tuple(min(0.84, c * 1.45 + 0.14) for c in base_rgb)
            bvg.default_value = to_rgba(graz_lift)

            vflop = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(-100, 740), label="Velvet_Optical_Flop", parent=f_l1)
            fvf, avf, bvf, rvf = mix_sockets(vflop)
            nt.links.new(sock_by_id(vpow.outputs, "Value"), fvf)
            nt.links.new(rvc, avf)
            nt.links.new(rvg, bvf)
            albedo_sock = rvf

            # 2. Large-scale crushed-nap directional sweep (Roughness 0.72..0.94 & core-value sweep x0.84..1.16!)
            nap_map = add_node(nt, "ShaderNodeMapping", (-760, -560), "Velvet_Nap_Direction", parent=f_l2)
            sock_by_id(nap_map.inputs, "Scale").default_value = (1.0, 2.8, 1.4)
            nt.links.new(obj_coord, sock_by_id(nap_map.inputs, "Vector"))

            nap_n = add_node(nt, "ShaderNodeTexNoise", (-540, -560), "Velvet_CrushedNap_Sweep", parent=f_l2)
            nap_n.noise_type = "FBM"
            sock_by_id(nap_n.inputs, "Scale").default_value = float(fparams.get("velvet_nap_scale", 3.5))
            sock_by_id(nap_n.inputs, "Detail").default_value = 4.0
            sock_by_id(nap_n.inputs, "Distortion").default_value = 0.85
            nt.links.new(sock_by_id(nap_map.outputs, "Vector"), sock_by_id(nap_n.inputs, "Vector"))

            nap_val = add_map_range(nt, 0.20, 0.80, 0.84, 1.16, "SMOOTHERSTEP", True, (-300, -480), "Velvet_Nap_ValueSweep", parent=f_l2)
            nt.links.new(sock_by_id(nap_n.outputs, "Fac"), sock_by_id(nap_val.inputs, "Value"))
            nap_alb = add_mix(nt, "RGBA", "MULTIPLY", factor=0.72, loc=(120, 700), label="Velvet_Nap_AlbedoSweep", parent=f_l2)
            _, ana, bna, rna = mix_sockets(nap_alb)
            nt.links.new(albedo_sock, ana)
            nt.links.new(sock_by_id(nap_val.outputs, "Result"), bna)
            albedo_sock = rna

            nap_r = add_map_range(nt, 0.15, 0.85, max(0.66, base_rough - 0.12), min(0.96, base_rough + 0.10), "SMOOTHERSTEP", True, (-140, 260), "Velvet_Nap_Roughness", parent=f_l2)
            nt.links.new(sock_by_id(nap_n.outputs, "Fac"), sock_by_id(nap_r.inputs, "Value"))
            rmix_v = add_mix(nt, "FLOAT", factor=0.78, loc=(80, 260), label="Velvet_Rough_Blend", parent=f_l2)
            _, arv, brv, rrv = mix_sockets(rmix_v)
            nt.links.new(cur_rough_sock, arv)
            nt.links.new(sock_by_id(nap_r.outputs, "Result"), brv)
            cur_rough_sock = rrv

            # 3. Ultra-fine 0.20 mm micro-pile 3D Noise bump (Scale=5000, Distance=0.00018 m — NEVER coarse linen weave!)
            pile_n = add_node(nt, "ShaderNodeTexNoise", (-540, -820), "Velvet_MicroPile_020mm", parent=f_l2)
            pile_n.noise_type = "FBM"
            sock_by_id(pile_n.inputs, "Scale").default_value = float(fparams.get("velvet_pile_scale", 5000.0))
            sock_by_id(pile_n.inputs, "Detail").default_value = 8.0
            sock_by_id(pile_n.inputs, "Roughness").default_value = 0.65
            nt.links.new(obj_coord, sock_by_id(pile_n.inputs, "Vector"))

            vb_pile = add_bump(
                nt,
                strength=float(fparams.get("velvet_pile_strength", 0.65)),
                distance_m=float(fparams.get("velvet_pile_distance_m", 0.00018)),
                filter_width=0.08,
                invert=False,
                loc=(-180, -820),
                label="Velvet_MicroPile_Bump",
                parent=f_l2,
            )
            nt.links.new(sock_by_id(pile_n.outputs, "Fac"), sock_by_id(vb_pile.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(vb_pile.inputs, "Normal"))
            base_normal_sock = sock_by_id(vb_pile.outputs, "Normal")
            fabric_disp_sock = sock_by_id(pile_n.outputs, "Fac")
        else:
            # Woven Linen, Acoustic Mesh, Boucle, Canvas, Nylon (thread-crevice micro-AO + slub + ZERO Voronoi blocks!)
            fab_tile = float(user_tile_size_m or fparams.get("fabric_tile_m", cfg.get("fabric_tile_m", 0.032)))
            is_acoustic = any(k in variant for k in ("acoustic", "spacer", "mesh"))
            explicit_fab_h = tex_cfg.get("displacement") or tex_cfg.get("height") or imp_overrides.get("fabric_weave_height")
            fw_h_path, _ = resolve_imperfection_texture("fabric_weave_height", custom_dir=custom_texture_dir)
            if explicit_fab_h or (fw_h_path and fw_h_path.is_file()):
                fw_h_sock, _ = _sample_scalar_texture_or_procedural(
                    nt, "fabric_weave_height", main_coord, coord_mode, part_size_m,
                    explicit_path=explicit_fab_h,
                    custom_dir=custom_texture_dir, tile_size_m_override=fab_tile,
                    procedural_scale=1.0 / max(0.005, fab_tile),
                    loc=(-720, -560), parent=f_l2, used_textures=used_textures,
                )
            else:
                # 3D procedural crossed warp + weft Gabor fallback (never dull isotropic noise!)
                g_scale = max(60.0, 1.0 / max(0.003, fab_tile * 0.25))
                gab_u = add_node(nt, "ShaderNodeTexGabor", (-740, -520), "Fabric_Warp_Gabor", parent=f_l2)
                gab_u.gabor_type = "2D"
                sock_by_id(gab_u.inputs, "Scale").default_value = g_scale
                sock_by_id(gab_u.inputs, "Anisotropy").default_value = 0.88
                sock_by_id(gab_u.inputs, "Orientation 2D").default_value = 0.0
                nt.links.new(main_coord, sock_by_id(gab_u.inputs, "Vector"))

                gab_v = add_node(nt, "ShaderNodeTexGabor", (-740, -700), "Fabric_Weft_Gabor", parent=f_l2)
                gab_v.gabor_type = "2D"
                sock_by_id(gab_v.inputs, "Scale").default_value = g_scale
                sock_by_id(gab_v.inputs, "Anisotropy").default_value = 0.88
                sock_by_id(gab_v.inputs, "Orientation 2D").default_value = math.pi * 0.5
                nt.links.new(main_coord, sock_by_id(gab_v.inputs, "Vector"))

                g_max = add_node(nt, "ShaderNodeMath", (-500, -600), "Fabric_CrossWeave", parent=f_l2)
                g_max.operation = "MAXIMUM"
                nt.links.new(sock_by_id(gab_u.outputs, "Value"), sock_by_id(g_max.inputs, "Value"))
                nt.links.new(sock_by_id(gab_v.outputs, "Value"), sock_by_id(g_max.inputs, "Value_001"))
                fw_h_sock = sock_by_id(g_max.outputs, "Value")
                used_textures.append({"slot": "fabric_weave_height", "file": None, "mode": "procedural_crossed_gabor"})

            fabric_disp_sock = fw_h_sock

            # 1. Thread-Crevice Micro-AO Albedo Darkening (MapRange 0..1 -> 0.58..1.0 [0.44..1.0 acoustic] multiplied into Base Color!)
            crev_lo = float(fparams.get("thread_ao_floor", 0.44 if is_acoustic else 0.58))
            thread_ao = add_map_range(nt, 0.0, 1.0, crev_lo, 1.0, "SMOOTHERSTEP", True, (-340, 680), "Fabric_ThreadCrevice_AO", parent=f_l2)
            nt.links.new(fw_h_sock, sock_by_id(thread_ao.inputs, "Value"))

            ao_mul = add_mix(nt, "RGBA", "MULTIPLY", factor=0.92, loc=(-120, 680), label="Fabric_ThreadAO_Multiply", parent=f_l2)
            _, aao, bao, rao = mix_sockets(ao_mul)
            nt.links.new(albedo_sock, aao)
            nt.links.new(sock_by_id(thread_ao.outputs, "Result"), bao)
            albedo_sock = rao

            # 2. Subtle warp/weft melange slub tone variation (unbroken thread continuity, ZERO Voronoi blocks!)
            slub_map = add_node(nt, "ShaderNodeMapping", (-640, 820), "Fabric_Slub_Stretch", parent=f_l2)
            sock_by_id(slub_map.inputs, "Scale").default_value = (4.5, 42.0, 4.5)
            nt.links.new(main_coord, sock_by_id(slub_map.inputs, "Vector"))
            slub_n = add_node(nt, "ShaderNodeTexNoise", (-420, 820), "Fabric_WarpWeft_Slub", parent=f_l2)
            sock_by_id(slub_n.inputs, "Scale").default_value = 1.0 / max(0.015, fab_tile * 1.5)
            sock_by_id(slub_n.inputs, "Detail").default_value = 4.0
            nt.links.new(sock_by_id(slub_map.outputs, "Vector"), sock_by_id(slub_n.inputs, "Vector"))
            slub_r = add_map_range(nt, 0.20, 0.80, 0.90, 1.10, "SMOOTHERSTEP", True, (-180, 820), "Fabric_Slub_Tone", parent=f_l2)
            nt.links.new(sock_by_id(slub_n.outputs, "Fac"), sock_by_id(slub_r.inputs, "Value"))
            slub_m = add_mix(nt, "RGBA", "MULTIPLY", factor=0.22 if has_photogrammetry_albedo else 0.45, loc=(140, 680), label="Fabric_Melange_Slub", parent=f_l2)
            _, asl, bsl, rsl = mix_sockets(slub_m)
            nt.links.new(albedo_sock, asl)
            nt.links.new(sock_by_id(slub_r.outputs, "Result"), bsl)
            albedo_sock = rsl

            # 3. Normal relief: preserve real Poly Haven fabric normal if already loaded; else load bundled fabric_weave_normal!
            if not has_photogrammetry_normal:
                default_fab_n_str = 0.85 if is_acoustic else 0.78
                fw_norm = _sample_normal_slot(
                    nt, "fabric_weave_normal", obj_coord, uv_coord, coord_mode, part_size_m,
                    strength=float(fparams.get("fabric_normal_strength", default_fab_n_str)), convention="OPENGL",
                    explicit_path=imp_overrides.get("fabric_weave_normal"), custom_dir=custom_texture_dir,
                    tile_size_m_override=fab_tile, uv_layer_name=uv_layer_name,
                    loc=(-500, -820), parent=f_l2, used_textures=used_textures,
                )
                if fw_norm is not None:
                    base_normal_sock = _combine_world_normals(
                        nt, base_normal_sock, fw_norm, loc=(-120, -760), label="Fabric_Plus_Bevel", parent=f_l2
                    )
                else:
                    wb = add_bump(nt, 0.78, max(0.00018, bump_dist * 2.4), bump_fw, False, (-220, -600), "Fabric_Weave_Bump", parent=f_l2)
                    nt.links.new(fw_h_sock, sock_by_id(wb.inputs, "Height"))
                    nt.links.new(base_normal_sock, sock_by_id(wb.inputs, "Normal"))
                    base_normal_sock = sock_by_id(wb.outputs, "Normal")

            # Secondary tactile bouclé yarn loops
            if "boucle" in variant or "wool" in variant or "terry" in variant:
                bn = add_node(nt, "ShaderNodeTexVoronoi", (-340, -980), "Boucle_Yarn_Loops", parent=f_l2)
                bn.feature = "SMOOTH_F1"
                sock_by_id(bn.inputs, "Scale").default_value = float(fparams.get("loop_scale", max(140.0, 6.0 / max(0.01, fab_tile))))
                nt.links.new(obj_coord, sock_by_id(bn.inputs, "Vector"))
                bb_loop = add_bump(nt, 0.55, 0.00045, bump_fw, False, (60, -920), "Boucle_Loop_Bump", parent=f_l2)
                nt.links.new(sock_by_id(bn.outputs, "Distance"), sock_by_id(bb_loop.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(bb_loop.inputs, "Normal"))
                base_normal_sock = sock_by_id(bb_loop.outputs, "Normal")

    elif family == "rubber_road_water":
        if "water" in variant:
            # Stretched wind-ripple Noise + optional Geometry Proximity meniscus attribute
            wm = add_node(nt, "ShaderNodeMapping", (-660, -580), "Wind_Stretch", parent=f_l2)
            sock_by_id(wm.inputs, "Scale").default_value = (1.0, 6.0, 1.0)
            nt.links.new(obj_coord, sock_by_id(wm.inputs, "Vector"))
            wn = add_node(nt, "ShaderNodeTexNoise", (-420, -580), "Water_Ripples", parent=f_l2)
            sock_by_id(wn.inputs, "Scale").default_value = metrics["macro_scale"] * 4.0
            sock_by_id(wn.inputs, "Detail").default_value = 5.0
            nt.links.new(sock_by_id(wm.outputs, "Vector"), sock_by_id(wn.inputs, "Vector"))
            wb = add_bump(nt, 0.35, 0.00025, bump_fw, False, (-140, -580), "Water_Ripple_Bump", parent=f_l2)
            nt.links.new(sock_by_id(wn.outputs, "Fac"), sock_by_id(wb.inputs, "Height"))
            base_normal_sock = sock_by_id(wb.outputs, "Normal")
        else:
            # Micro-pebble rubber / asphalt aggregate
            rn = add_node(nt, "ShaderNodeTexNoise", (-460, -580), "Rubber_Aggregate_Noise", parent=f_l2)
            rn.noise_type = "FBM"
            sock_by_id(rn.inputs, "Scale").default_value = metrics["micro_scale"] * 1.4
            sock_by_id(rn.inputs, "Detail").default_value = 10.0
            nt.links.new(obj_coord, sock_by_id(rn.inputs, "Vector"))
            rb = add_bump(nt, 0.70, bump_dist * 2.0, bump_fw, False, (-160, -580), "Rubber_Micro_Bump", parent=f_l2)
            nt.links.new(sock_by_id(rn.outputs, "Fac"), sock_by_id(rb.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(rb.inputs, "Normal"))
            base_normal_sock = sock_by_id(rb.outputs, "Normal")

    elif family == "architecture_mineral_wood":
        if variant in {"mineral","ore","mineral_ore","mineral_vein","ore_veins"} or variant.startswith(("ore_", "mineral_vein_")):
            # High-octave FBM beats jagged noise for clean, non-muddy dark mineral micro-crystals!
            mn = add_node(nt, "ShaderNodeTexNoise", (-520, -580), "Mineral_FBM_HighOct", parent=f_l2)
            mn.noise_type = "FBM"
            sock_by_id(mn.inputs, "Scale").default_value = metrics["micro_scale"] * 1.2
            sock_by_id(mn.inputs, "Detail").default_value = 14.0
            sock_by_id(mn.inputs, "Lacunarity").default_value = 2.1
            sock_by_id(mn.inputs, "Roughness").default_value = 0.35
            nt.links.new(obj_coord, sock_by_id(mn.inputs, "Vector"))
            mb = add_bump(nt, 0.85, bump_dist * 3.0, bump_fw, False, (-180, -580), "Mineral_Crystal_Bump", parent=f_l2)
            nt.links.new(sock_by_id(mn.outputs, "Fac"), sock_by_id(mb.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(mb.inputs, "Normal"))
            base_normal_sock = sock_by_id(mb.outputs, "Normal")
        elif is_plywood_edge_primary:
            # Authentic laminated multi-ply birch/walnut veneer edge (alternating grain + razor phenolic glue!)
            albedo_sock, ply_r, ply_h = _build_plywood_edge_nodes(nt, obj_coord, base_rgb, fparams, f_l2, tag="PlyEdge")
            pr_mix = add_mix(nt, "FLOAT", factor=0.82, loc=(120, 260), label="PlyEdge_Rough_Blend", parent=f_l2)
            _, apr, bpr, rpr = mix_sockets(pr_mix)
            nt.links.new(cur_rough_sock, apr)
            nt.links.new(ply_r, bpr)
            cur_rough_sock = rpr
            pb_e = add_bump(nt, 0.72, 0.000055, 0.06, False, (240, -680), "PlyEdge_Fiber_Bump", parent=f_l2)
            nt.links.new(ply_h, sock_by_id(pb_e.inputs, "Height"))
            nt.links.new(base_normal_sock, sock_by_id(pb_e.inputs, "Normal"))
            base_normal_sock = sock_by_id(pb_e.outputs, "Normal")
        elif is_wood_hardwood:
            if not has_photogrammetry_albedo:
                # Procedural fallback ONLY when no Poly Haven wood texture is provided: cathedral rings + stretched Gabor pores!
                w_col, w_pore_h, w_coat_r = _build_hardwood_procedural_nodes(nt, main_coord, base_rgb, fparams, f_l2)
                albedo_sock = w_col
                coat_rough_override_sock = w_coat_r
                wb = add_bump(nt, 0.48, 0.000045, 0.07, True, (240, -680), "Wood_CathedralPore_Bump", parent=f_l2)
                nt.links.new(w_pore_h, sock_by_id(wb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(wb.inputs, "Normal"))
                base_normal_sock = sock_by_id(wb.outputs, "Normal")
            else:
                # Real Poly Haven wood photogrammetry: add gentle satin varnish coat roughness variation!
                wc_n = add_node(nt, "ShaderNodeTexNoise", (-360, -680), "Wood_CoatVar_Noise", parent=f_l4)
                sock_by_id(wc_n.inputs, "Scale").default_value = 3.5
                sock_by_id(wc_n.inputs, "Detail").default_value = 3.0
                nt.links.new(obj_coord, sock_by_id(wc_n.inputs, "Vector"))
                base_cr = float(cfg.get("coat_roughness", 0.12))
                wc_m = add_map_range(nt, 0.0, 1.0, max(0.04, base_cr - 0.04), min(0.28, base_cr + 0.05), "SMOOTHERSTEP", True, (-140, -680), "Wood_CoatVar_Rough", parent=f_l4)
                nt.links.new(sock_by_id(wc_n.outputs, "Fac"), sock_by_id(wc_m.inputs, "Value"))
                coat_rough_override_sock = sock_by_id(wc_m.outputs, "Result")
        elif is_wabi_stoneware:
            # Organic Wabi-Sabi Unglazed Stoneware (warped+clustered mineral flecks + throwing rings!)
            albedo_sock, cur_rough_sock, base_normal_sock = _build_wabi_sabi_stoneware_nodes(
                nt, obj_coord, albedo_sock, cur_rough_sock, base_normal_sock,
                base_rgb, metrics, fparams, has_photogrammetry_normal, f_l2,
            )

    # Tactile powder-coat pebble (0.4 mm / 15 um) OR SPI D1/D2 molded-ABS grain (0.8-1.2 mm / 8-18 um)
    pc_grain = float(fparams.get("powder_coat_grain", fparams.get("mold_grain", fparams.get("spi_grain", fparams.get("micro_grain", 0.0)))))
    if pc_grain > 0.0 and not is_transmissive_optic and not is_crinkle_enamel:
        is_abs_mold = (scratch_profile == "plastic_scuff") or any(k in fparams for k in ("mold_grain", "spi_grain"))
        is_powder_coat = ("powder_coat_grain" in fparams) or ("powder_coat" in variant) or ("painted" in variant)
        if is_abs_mold and not is_powder_coat:
            # SPI D1/D2 molded ABS micro-bead: 0.8-1.2 mm frequency (1/0.0010 = 1000) & 8-18 um bump!
            default_g_scale = 980.0
            default_g_dist = 0.000012
            g_dist_cap = 0.000018
            g_lbl = "ABS_SPI_MoldGrain_Bump"
        else:
            # Fine satin powder-coat pebble tooth: 0.4 mm scale (2500/m), 15 um bump (ZERO waxy toy plastic!)
            default_g_scale = 2500.0
            default_g_dist = 0.000015
            g_dist_cap = 0.000028
            g_lbl = "PowderCoat_Grain_Bump"

        pc_n = add_node(nt, "ShaderNodeTexNoise", (-60, -680), "PowderCoat_MicroGrain", parent=f_l2)
        pc_n.noise_type = "FBM"
        sock_by_id(pc_n.inputs, "Scale").default_value = float(fparams.get("micro_grain_scale", default_g_scale))
        sock_by_id(pc_n.inputs, "Detail").default_value = 5.0
        sock_by_id(pc_n.inputs, "Roughness").default_value = 0.52
        nt.links.new(obj_coord, sock_by_id(pc_n.inputs, "Vector"))
        g_dist = float(fparams.get("micro_grain_distance_m", min(g_dist_cap, default_g_dist)))
        if is_abs_mold and "micro_grain_distance_m" not in fparams:
            g_dist = max(0.000008, min(0.000018, g_dist))
        pc_b = add_bump(
            nt,
            strength=min(0.85, pc_grain),
            distance_m=g_dist,
            filter_width=0.06,
            invert=False,
            loc=(120, -680),
            label=g_lbl,
            parent=f_l2,
        )
        nt.links.new(sock_by_id(pc_n.outputs, "Fac"), sock_by_id(pc_b.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(pc_b.inputs, "Normal"))
        base_normal_sock = sock_by_id(pc_b.outputs, "Normal")

    # Chain Multi-Layer Imperfection Stack Bumps (wood pores, leather creases, fabric fuzz, concave pits+scuffs+scratches, coat swirls!)
    if wood_pore_bump_sock is not None:
        wpb = add_bump(nt, strength=0.42, distance_m=0.000045, filter_width=0.08, invert=True, loc=(60, -600), label="Wood_Pore_Bump", parent=f_l2)
        nt.links.new(wood_pore_bump_sock, sock_by_id(wpb.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(wpb.inputs, "Normal"))
        base_normal_sock = sock_by_id(wpb.outputs, "Normal")

    if leather_crease_bump_sock is not None:
        l_dist = float(cfg.get("scratch_distance_m") or fparams.get("scratch_distance_m") or (0.000012 + 0.000033 * min(1.2, max(0.2, scratch_strength))))
        lcb = add_bump(nt, strength=min(0.55, max(0.18, scratch_strength * 0.65)), distance_m=l_dist, filter_width=0.15, invert=False, loc=(100, -560), label="LeatherCrease_Bump", parent=f_l3)
        nt.links.new(leather_crease_bump_sock, sock_by_id(lcb.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(lcb.inputs, "Normal"))
        base_normal_sock = sock_by_id(lcb.outputs, "Normal")

    if fabric_fuzz_bump_sock is not None:
        ffb = add_bump(nt, strength=0.16, distance_m=0.00004, filter_width=0.14, invert=False, loc=(100, -560), label="Fabric_Pilling_Fuzz_Bump", parent=f_l3)
        nt.links.new(fabric_fuzz_bump_sock, sock_by_id(ffb.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(ffb.inputs, "Normal"))
        base_normal_sock = sock_by_id(ffb.outputs, "Normal")

    if scratch_bump_sock is not None:
        # Concave multi-layer height stack (pits + scuffs + scratches already individually weighted via Math(MAXIMUM)!)
        if scratch_profile == "glass_sleek":
            scratch_dist_m = float(cfg.get("scratch_distance_m") or fparams.get("scratch_distance_m") or (0.000002 + 0.000004 * min(1.0, max(0.2, scratch_strength))))
            scr_fw = 0.04
            scr_label = "GlassSleek_Inward_Bump"
        elif scratch_profile == "plastic_scuff":
            # Clamp molded-ABS scratches/dimples strictly to 8-18 um (NEVER concrete plaster!)
            raw_pl_dist = 0.000006 + 0.000012 * min(1.0, max(scratch_strength, pitting_strength))
            scratch_dist_m = float(cfg.get("scratch_distance_m") or fparams.get("scratch_distance_m") or min(0.000018, raw_pl_dist))
            scr_fw = 0.06
            scr_label = "PlasticScuff_Bump"
        else:  # metal_linear / stacked concave pits+dents+scratches
            eff_depth_drive = max(scratch_strength, pitting_strength)
            scratch_dist_m = float(
                cfg.get("scratch_distance_m")
                or fparams.get("scratch_distance_m")
                or (0.000005 + 0.000030 * min(1.5, max(0.0, eff_depth_drive)))
            )
            scr_fw = 0.05  # Tight filter width preserves razor-fine 0.6–2px scratch hairlines & pinpoint pits!
            scr_label = "Inward_Scratch_Bump"

        sb = add_bump(
            nt,
            strength=1.0,
            distance_m=scratch_dist_m,
            filter_width=scr_fw,
            invert=True,  # CRITICAL: Inward Concave Polarity Law (pits + scuffs + scratches indent INWARD)!
            loc=(160, -480),
            label=scr_label,
            parent=f_l3,
        )
        nt.links.new(scratch_bump_sock, sock_by_id(sb.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(sb.inputs, "Normal"))
        base_normal_sock = sock_by_id(sb.outputs, "Normal")

    # Apply swirl_marks_normal on Coat Normal if explicitly requested in custom imperfection_stack outside car/lacquer
    if stack_wants_swirls and family != "automotive_paint" and not (family == "electronics_backplate" and "lacquer" in variant):
        sw_gen = _sample_normal_slot(
            nt, "swirl_marks_normal", obj_coord, uv_coord, coord_mode, part_size_m,
            strength=float(fparams.get("swirl_strength", 0.065)), convention="OPENGL",
            explicit_path=imp_overrides.get("swirl_marks_normal"), custom_dir=custom_texture_dir,
            uv_layer_name=uv_layer_name,
            loc=(40, -900), parent=f_l4, used_textures=used_textures,
        )
        if sw_gen is not None:
            cb_sw_base = coat_normal_sock if coat_normal_sock is not None else curv.outputs["Bevel Normal"]
            coat_normal_sock = _combine_world_normals(
                nt, cb_sw_base, sw_gen, loc=(220, -900), label="Stack_Coat_Swirls", parent=f_l4
            )

    if scratch_coat_bump_sock is not None:
        cb_base_n = coat_normal_sock if coat_normal_sock is not None else curv.outputs["Bevel Normal"]
        if scratch_profile == "wood_varnish":
            c_dist = 0.000004 + 0.000014 * min(1.2, max(0.2, scratch_strength))
            c_lbl = "WoodVarnish_CoatScratch_Bump"
        else:  # glass_sleek / car_swirl subtle coat sleek
            c_dist = 0.000002 + 0.000004 * min(1.0, max(0.2, scratch_strength))
            c_lbl = "Coat_Sleek_Bump"
        csb = add_bump(nt, strength=1.0, distance_m=c_dist, filter_width=0.05, invert=True, loc=(320, -820), label=c_lbl, parent=f_l4)
        nt.links.new(scratch_coat_bump_sock, sock_by_id(csb.inputs, "Height"))
        nt.links.new(cb_base_n, sock_by_id(csb.inputs, "Normal"))
        coat_normal_sock = sock_by_id(csb.outputs, "Normal")

    explicit_underlayer = (
        (mat_spec.get("underlayer_metallic") is not None and float(mat_spec["underlayer_metallic"]) > 0.0)
        or (mat_spec.get("underlayer_color_linear") is not None)
    )
    allow_chip_substrate = bool(cfg.get("allow_auto_chip_underlayer", False) or explicit_underlayer)

    if wp["chip_bump_mult"] > 0.0 and allow_chip_substrate and not is_transmissive_optic:
        cb = add_bump(
            nt,
            strength=0.92 * wp["chip_bump_mult"],
            distance_m=float(fparams.get("chip_step_distance_m", 0.00015)),
            filter_width=0.04,
            invert=False,  # Wear Bump Height = 1.0 - Convex Wear Mask (intact paint HIGHER, exposed metal LOWER!)
            loc=(320, -480),
            label="EdgeChip_Step_Bump",
            parent=f_l3,
        )
        nt.links.new(curv.outputs["Wear Bump Height"], sock_by_id(cb.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(cb.inputs, "Normal"))
        base_normal_sock = sock_by_id(cb.outputs, "Normal")

    # -----------------------------------------------------------------------
    # L3.5: Structured Spatial Wear Zones (`wear_zones` — works on BOTH opaque AND optical glass!)
    # -----------------------------------------------------------------------
    contact_masks = {}
    wear_zones_union_sock = None
    contact_hotspot_mask = None
    zone_edge_chip_sock = None
    zone_chip_border_sock = None
    zone_dust_grime_sock = None
    zone_sheen_boost = 0.0
    applied_proximity_attrs: List[dict] = []

    if wear_zones_spec:
        # Collect target mesh objects for automatic Geometry Nodes proximity attribute installation
        zone_target_objs: List[bpy.types.Object] = []
        for oname in mat_spec.get("target_objects") or []:
            o = bpy.data.objects.get(str(oname))
            if o is not None and o.type == "MESH" and o not in zone_target_objs:
                zone_target_objs.append(o)
        for ta in mat_spec.get("target_assignments") or []:
            if isinstance(ta, dict) and ta.get("object"):
                o = bpy.data.objects.get(str(ta["object"]))
                if o is not None and o.type == "MESH" and o not in zone_target_objs:
                    zone_target_objs.append(o)

        valid_z_types = ("convex_edge", "concave_crevice", "proximity_part", "hotspot_sphere", "height_gradient", "height_band", "gravity_up")
        valid_z_effects = ("burnish_shine", "plastic_scuff_whiten", "edge_chip_metal", "linear_scratches", "crevice_dust_grime", "fabric_nap_pilling")

        if contact_mode:
            valid_z_types += ("contact_track", "contact_patch")
            valid_z_effects = ("contact_trace",)

        for z_idx, zcfg in enumerate(wear_zones_spec):
            if not isinstance(zcfg, dict):
                continue
            ztype = str(zcfg.get("zone_type", "convex_edge")).strip().lower()
            zeffect = str(zcfg.get("effect", "burnish_shine")).strip().lower()
            zstr = max(0.0, min(1.0, float(zcfg.get("strength", 0.75))))
            if ztype not in valid_z_types:
                raise ValueError(f"Unknown wear_zones[{z_idx}].zone_type '{ztype}'. Valid: {valid_z_types}")
            if zeffect not in valid_z_effects:
                raise ValueError(f"Unknown wear_zones[{z_idx}].effect '{zeffect}'. Valid: {valid_z_effects}")
            if zstr <= 0.0:
                continue

            zy = -1020 - z_idx * 260
            raw_z_sock = None

            if ztype in ("contact_track", "contact_patch"):
                raw_z_sock = pbr_contact.build_footprint(
                    nt, zcfg, z_idx, f_l3, bpy.context.scene.unit_settings.scale_length)

            elif ztype == "convex_edge":
                raw_z_sock = curv.outputs["Convex Wear Mask"] if wear_tier >= 2 else curv.outputs["Combined Edge Mask"]

            elif ztype == "concave_crevice":
                raw_z_sock = curv.outputs["Concave Crevice Mask"]

            elif ztype == "proximity_part":
                src_objs = zcfg.get("source_objects") or []
                max_d = float(zcfg.get("max_dist_m", 0.018))
                attr_name = str(zcfg.get("attr_name") or f"wear_prox_{z_idx}")
                if src_objs and zone_target_objs:
                    for tobj in zone_target_objs:
                        try:
                            pres = add_wear_proximity_attribute(tobj, src_objs, attr_name=attr_name, max_dist_m=max_d)
                            applied_proximity_attrs.append(pres)
                        except ValueError:
                            if contact_mode:
                                raise
                attr_n = add_node(nt, "ShaderNodeAttribute", (-420, zy), f"Zone_{z_idx}_ProxAttr", parent=f_l3)
                attr_n.attribute_name = attr_name
                # Break up smooth proximity falloff organically so button-ring wear never looks airbrushed
                pn = add_node(nt, "ShaderNodeTexNoise", (-420, zy - 120), f"Zone_{z_idx}_ProxBreakup", parent=f_l3)
                sock_by_id(pn.inputs, "Scale").default_value = float(zcfg.get("noise_scale", metrics["meso_scale"] * 1.4))
                sock_by_id(pn.inputs, "Detail").default_value = 4.0
                nt.links.new(obj_coord, sock_by_id(pn.inputs, "Vector"))
                pm = add_map_range(nt, 0.15, 0.85, 0.45, 1.0, "SMOOTHERSTEP", True, (-220, zy - 120), f"Zone_{z_idx}_ProxMap", parent=f_l3)
                nt.links.new(sock_by_id(pn.outputs, "Fac"), sock_by_id(pm.inputs, "Value"))
                pmul = add_node(nt, "ShaderNodeMath", (-40, zy), f"Zone_{z_idx}_ProxMask", parent=f_l3)
                pmul.operation = "MULTIPLY"
                pmul.use_clamp = True
                nt.links.new(sock_by_id(attr_n.outputs, "Fac"), sock_by_id(pmul.inputs, "Value"))
                nt.links.new(sock_by_id(pm.outputs, "Result"), sock_by_id(pmul.inputs, "Value_001"))
                raw_z_sock = sock_by_id(pmul.outputs, "Value")

            elif ztype == "hotspot_sphere":
                ng_hs = get_or_create_nodegroup("NG_Spatial_Hotspot_Mask")
                hs = add_node(nt, "ShaderNodeGroup", (-220, zy), f"Zone_{z_idx}_Hotspot", parent=f_l3)
                hs.node_tree = ng_hs
                ctr = zcfg.get("center") or (0.0, 0.0, 0.0)
                hs.inputs["Center"].default_value = tuple(float(v) for v in ctr[:3])
                rad_raw = zcfg.get("radius_xyz") if zcfg.get("radius_xyz") is not None else zcfg.get("radius", 0.05)
                if isinstance(rad_raw, (int, float)):
                    rad_vec = (float(rad_raw), float(rad_raw), float(rad_raw))
                else:
                    rad_vec = tuple(float(v) for v in rad_raw[:3])
                hs.inputs["Radius XYZ"].default_value = tuple(x / unit_m for x in rad_vec)
                hs.inputs["Use Object Space"].default_value = 1.0 if zcfg.get("use_object_space", False) else 0.0
                hs.inputs["Noise Scale"].default_value = float(zcfg.get("noise_scale", max(8.0, metrics["meso_scale"] * 0.5)))
                hs.inputs["Noise Warp"].default_value = float(zcfg.get("noise_warp", 0.35))
                hs.inputs["Sharpness"].default_value = float(zcfg.get("sharpness", 0.45))
                hs.inputs["Normal Z Bias"].default_value = float(zcfg.get("normal_z_bias", 0.0))
                hs.inputs["Z Min"].default_value = float(zcfg.get("z_min", -100.0))
                hs.inputs["Z Max"].default_value = float(zcfg.get("z_max", 100.0))
                raw_z_sock = hs.outputs["Hotspot Mask"]

            elif ztype == "height_band" or (ztype == "height_gradient" and zcfg.get("band", False)):
                # Narrow horizontal contact band/ring: 1 - smoothstep(0, half_width, abs(Z - z_center)) * organic breakup!
                z_geom = add_node(nt, "ShaderNodeNewGeometry", (-540, zy), f"Zone_{z_idx}_BandGeom", parent=f_l3)
                z_sep = add_node(nt, "ShaderNodeSeparateXYZ", (-380, zy), f"Zone_{z_idx}_BandPosZ", parent=f_l3)
                nt.links.new(sock_by_id(z_geom.outputs, "Position"), sock_by_id(z_sep.inputs, "Vector"))
                if zcfg.get("z_center") is not None:
                    z_ctr = float(zcfg["z_center"])
                    half_w = max(0.001, float(zcfg.get("half_width", 0.015)))
                else:
                    z_lo_b = float(zcfg.get("z_min", 0.0))
                    z_hi_b = float(zcfg.get("z_max", max(0.02, part_size_m * 0.2)))
                    z_ctr = (z_lo_b + z_hi_b) * 0.5
                    half_w = max(0.001, float(zcfg.get("half_width", abs(z_hi_b - z_lo_b) * 0.5)))

                z_diff = add_node(nt, "ShaderNodeMath", (-240, zy), f"Zone_{z_idx}_BandDiff", parent=f_l3)
                z_diff.operation = "SUBTRACT"
                nt.links.new(sock_by_id(z_sep.outputs, "Z"), sock_by_id(z_diff.inputs, "Value"))
                sock_by_id(z_diff.inputs, "Value_001").default_value = z_ctr

                z_abs = add_node(nt, "ShaderNodeMath", (-100, zy), f"Zone_{z_idx}_BandAbs", parent=f_l3)
                z_abs.operation = "ABSOLUTE"
                nt.links.new(sock_by_id(z_diff.outputs, "Value"), sock_by_id(z_abs.inputs, "Value"))

                z_bm = add_map_range(nt, 0.0, half_w, 1.0, 0.0, "SMOOTHERSTEP", True, (40, zy), f"Zone_{z_idx}_HeightBand", parent=f_l3)
                nt.links.new(sock_by_id(z_abs.outputs, "Value"), sock_by_id(z_bm.inputs, "Value"))

                # Subtle organic world breakup so bottle shoulder/heel scuff rings look authentically handled
                bn_z = add_node(nt, "ShaderNodeTexNoise", (-240, zy - 120), f"Zone_{z_idx}_BandNoise", parent=f_l3)
                sock_by_id(bn_z.inputs, "Scale").default_value = float(zcfg.get("noise_scale", metrics["meso_scale"] * 1.1))
                sock_by_id(bn_z.inputs, "Detail").default_value = 4.0
                nt.links.new(obj_coord, sock_by_id(bn_z.inputs, "Vector"))
                bm_z = add_map_range(nt, 0.15, 0.85, 0.50, 1.0, "SMOOTHERSTEP", True, (-40, zy - 120), f"Zone_{z_idx}_BandNoiseMap", parent=f_l3)
                nt.links.new(sock_by_id(bn_z.outputs, "Fac"), sock_by_id(bm_z.inputs, "Value"))
                b_mul = add_node(nt, "ShaderNodeMath", (160, zy - 40), f"Zone_{z_idx}_BandFinal", parent=f_l3)
                b_mul.operation = "MULTIPLY"
                b_mul.use_clamp = True
                nt.links.new(sock_by_id(z_bm.outputs, "Result"), sock_by_id(b_mul.inputs, "Value"))
                nt.links.new(sock_by_id(bm_z.outputs, "Result"), sock_by_id(b_mul.inputs, "Value_001"))
                raw_z_sock = sock_by_id(b_mul.outputs, "Value")

            elif ztype == "height_gradient":
                z_geom = add_node(nt, "ShaderNodeNewGeometry", (-540, zy), f"Zone_{z_idx}_Geom", parent=f_l3)
                z_sep = add_node(nt, "ShaderNodeSeparateXYZ", (-360, zy), f"Zone_{z_idx}_PosZ", parent=f_l3)
                nt.links.new(sock_by_id(z_geom.outputs, "Position"), sock_by_id(z_sep.inputs, "Vector"))
                z_lo = float(zcfg.get("z_min", 0.0))
                z_hi = float(zcfg.get("z_max", max(0.05, part_size_m * 0.5)))
                inv_grad = bool(zcfg.get("invert", False))
                z_mr = add_map_range(
                    nt, z_lo, z_hi, 0.0 if inv_grad else 1.0, 1.0 if inv_grad else 0.0,
                    "SMOOTHERSTEP", True, (-160, zy), f"Zone_{z_idx}_HeightGrad", parent=f_l3,
                )
                nt.links.new(sock_by_id(z_sep.outputs, "Z"), sock_by_id(z_mr.inputs, "Value"))
                raw_z_sock = sock_by_id(z_mr.outputs, "Result")

            elif ztype == "gravity_up":
                g_geom = add_node(nt, "ShaderNodeNewGeometry", (-540, zy), f"Zone_{z_idx}_GravGeom", parent=f_l3)
                g_sep = add_node(nt, "ShaderNodeSeparateXYZ", (-360, zy), f"Zone_{z_idx}_NormZ", parent=f_l3)
                nt.links.new(sock_by_id(g_geom.outputs, "Normal"), sock_by_id(g_sep.inputs, "Vector"))
                g_mr = add_map_range(nt, 0.35, 0.92, 0.0, 1.0, "SMOOTHERSTEP", True, (-160, zy), f"Zone_{z_idx}_GravityMask", parent=f_l3)
                nt.links.new(sock_by_id(g_sep.outputs, "Z"), sock_by_id(g_mr.inputs, "Value"))
                raw_z_sock = sock_by_id(g_mr.outputs, "Result")

            if raw_z_sock is None:
                continue

            # Scale zone mask by strength
            zw = add_node(nt, "ShaderNodeMath", (100, zy), f"Zone_{z_idx}_Weighted", parent=f_l3)
            zw.operation = "MULTIPLY"
            zw.use_clamp = True
            nt.links.new(raw_z_sock, sock_by_id(zw.inputs, "Value"))
            sock_by_id(zw.inputs, "Value_001").default_value = zstr
            z_sock = sock_by_id(zw.outputs, "Value")

            # Track localized contact hotspots (ports/buttons/grips) for plastic-scuff gating
            if ztype in ("proximity_part", "hotspot_sphere", "height_band"):
                if contact_hotspot_mask is None:
                    contact_hotspot_mask = z_sock
                else:
                    ch_un = add_node(nt, "ShaderNodeMath", (180, zy - 40), f"Zone_{z_idx}_ContactUnion", parent=f_l3)
                    ch_un.operation = "MAXIMUM"
                    ch_un.use_clamp = True
                    nt.links.new(contact_hotspot_mask, sock_by_id(ch_un.inputs, "Value"))
                    nt.links.new(z_sock, sock_by_id(ch_un.inputs, "Value_001"))
                    contact_hotspot_mask = sock_by_id(ch_un.outputs, "Value")

            # Skill v1.3: When proximity_part / hotspot_sphere has effect="edge_chip_metal",
            # ALWAYS modulate its raw zone mask by Raw Convex Edge + fine broken flake noise so paint chips
            # naturally along real ridges/bevels/collars — NEVER peeling a giant smooth slab off a flat wall!
            z_diag_sock = z_sock
            if zeffect == "edge_chip_metal" and ztype in ("proximity_part", "hotspot_sphere"):
                ce_sock = curv.outputs["Raw Convex Edge"] if "Raw Convex Edge" in curv.outputs else curv.outputs["Combined Edge Mask"]
                ce_145 = add_node(nt, "ShaderNodeMath", (140, zy + 80), f"Zone_{z_idx}_Convex145", parent=f_l3)
                ce_145.operation = "MULTIPLY"
                nt.links.new(ce_sock, sock_by_id(ce_145.inputs, "Value"))
                sock_by_id(ce_145.inputs, "Value_001").default_value = 1.45

                hf_n = add_node(nt, "ShaderNodeTexNoise", (-240, zy + 110), f"Zone_{z_idx}_HighFreqChipNoise", parent=f_l3)
                hf_n.noise_type = "FBM"
                sock_by_id(hf_n.inputs, "Scale").default_value = max(45.0, metrics["micro_scale"] * 0.85)
                sock_by_id(hf_n.inputs, "Detail").default_value = 8.0
                sock_by_id(hf_n.inputs, "Roughness").default_value = 0.65
                sock_by_id(hf_n.inputs, "Distortion").default_value = 0.40
                nt.links.new(obj_coord, sock_by_id(hf_n.inputs, "Vector"))

                hf_m = add_map_range(nt, 0.45, 0.82, 0.0, 1.0, "SMOOTHERSTEP", True, (-60, zy + 110), f"Zone_{z_idx}_HighFreqChipMap", parent=f_l3)
                nt.links.new(sock_by_id(hf_n.outputs, "Fac"), sock_by_id(hf_m.inputs, "Value"))

                hf_022 = add_node(nt, "ShaderNodeMath", (140, zy + 160), f"Zone_{z_idx}_ChipFlake022", parent=f_l3)
                hf_022.operation = "MULTIPLY"
                nt.links.new(sock_by_id(hf_m.outputs, "Result"), sock_by_id(hf_022.inputs, "Value"))
                sock_by_id(hf_022.inputs, "Value_001").default_value = 0.22

                edge_gate = add_node(nt, "ShaderNodeMath", (280, zy + 110), f"Zone_{z_idx}_ConvexChipGate", parent=f_l3)
                edge_gate.operation = "ADD"
                edge_gate.use_clamp = True
                nt.links.new(sock_by_id(ce_145.outputs, "Value"), sock_by_id(edge_gate.inputs, "Value"))
                nt.links.new(sock_by_id(hf_022.outputs, "Value"), sock_by_id(edge_gate.inputs, "Value_001"))

                z_edge_mod = add_node(nt, "ShaderNodeMath", (320, zy + 20), f"Zone_{z_idx}_EdgeModulatedChip", parent=f_l3)
                z_edge_mod.operation = "MULTIPLY"
                z_edge_mod.use_clamp = True
                nt.links.new(z_sock, sock_by_id(z_edge_mod.inputs, "Value"))
                nt.links.new(sock_by_id(edge_gate.outputs, "Value"), sock_by_id(z_edge_mod.inputs, "Value_001"))
                z_sock = sock_by_id(z_edge_mod.outputs, "Value")
                z_diag_sock = z_sock

            if wear_zones_union_sock is None:
                wear_zones_union_sock = z_diag_sock
            else:
                z_un = add_node(nt, "ShaderNodeMath", (240, zy), f"Zone_{z_idx}_Union", parent=f_l3)
                z_un.operation = "MAXIMUM"
                z_un.use_clamp = True
                nt.links.new(wear_zones_union_sock, sock_by_id(z_un.inputs, "Value"))
                nt.links.new(z_diag_sock, sock_by_id(z_un.inputs, "Value_001"))
                wear_zones_union_sock = sock_by_id(z_un.outputs, "Value")

            # Execute Physical Tribology Effect for this spatial zone!
            if zeffect == "contact_trace":
                channel = zcfg["channel"]
                # A repeated / overlapping stroke must not double the damage.
                contact_masks[channel] = _accum_concave(
                    contact_masks.get(channel), z_sock, 1.0, "Contact_Max_" + channel, zy)
            elif zeffect == "burnish_shine":
                # Sebum/finger-oil burnishing: LOWERS Roughness (-0.14..-0.28, >=0.08), darkens albedo (x0.89), smooths micro-grain!
                b_tex = smudge_sock
                if b_tex is None:
                    b_tex, _ = _sample_scalar_texture_or_procedural(
                        nt, "fingerprints_smudges", main_coord, coord_mode, part_size_m,
                        custom_dir=custom_texture_dir, procedural_scale=metrics["macro_scale"] * 2.0,
                        loc=(-620, zy - 80), parent=f_l3, used_textures=used_textures,
                    )
                b_var = add_map_range(nt, 0.15, 0.85, 0.45, 1.0, "SMOOTHERSTEP", True, (240, zy - 80), f"Zone_{z_idx}_BurnishBreakup", parent=f_l3)
                nt.links.new(b_tex, sock_by_id(b_var.inputs, "Value"))
                bm = add_node(nt, "ShaderNodeMath", (380, zy), f"Zone_{z_idx}_BurnishMask", parent=f_l3)
                bm.operation = "MULTIPLY"
                bm.use_clamp = True
                nt.links.new(z_sock, sock_by_id(bm.inputs, "Value"))
                nt.links.new(sock_by_id(b_var.outputs, "Result"), sock_by_id(bm.inputs, "Value_001"))
                bm_sock = sock_by_id(bm.outputs, "Value")

                r_drop = add_node(nt, "ShaderNodeMath", (520, zy + 40), f"Zone_{z_idx}_BurnishRoughDrop", parent=f_l3)
                r_drop.operation = "MULTIPLY"
                nt.links.new(bm_sock, sock_by_id(r_drop.inputs, "Value"))
                sock_by_id(r_drop.inputs, "Value_001").default_value = 0.14 + 0.14 * zstr

                r_sub = add_node(nt, "ShaderNodeMath", (660, zy + 40), f"Zone_{z_idx}_RoughMinusBurnish", parent=f_l3)
                r_sub.operation = "SUBTRACT"
                nt.links.new(cur_rough_sock, sock_by_id(r_sub.inputs, "Value"))
                nt.links.new(sock_by_id(r_drop.outputs, "Value"), sock_by_id(r_sub.inputs, "Value_001"))

                r_cl = add_node(nt, "ShaderNodeClamp", (800, zy + 40), f"Zone_{z_idx}_BurnishRoughClamp", parent=f_l3)
                sock_by_id(r_cl.inputs, "Min").default_value = 0.08
                sock_by_id(r_cl.inputs, "Max").default_value = 0.98
                nt.links.new(sock_by_id(r_sub.outputs, "Value"), sock_by_id(r_cl.inputs, "Value"))
                cur_rough_sock = sock_by_id(r_cl.outputs, "Result")

                # Slightly darken burnished albedo (x0.89..0.94 rich oil sheen — skipped on transmissive optical glass!)
                if not is_transmissive_optic:
                    alb_b = add_mix(nt, "RGBA", "MULTIPLY", factor=0.5, loc=(520, zy - 80), label=f"Zone_{z_idx}_BurnishDarken", parent=f_l3)
                    fab, aab, bab, rab = mix_sockets(alb_b)
                    nt.links.new(bm_sock, fab)
                    nt.links.new(albedo_sock, aab)
                    bab.default_value = (0.89, 0.89, 0.89, 1.0)
                    albedo_sock = rab

                # Attenuate micro-grain bump inside the finger-polished patch toward smooth Bevel Normal!
                n_att = add_node(nt, "ShaderNodeMath", (520, zy - 180), f"Zone_{z_idx}_BumpSmoothFac", parent=f_l3)
                n_att.operation = "MULTIPLY"
                n_att.use_clamp = True
                nt.links.new(bm_sock, sock_by_id(n_att.inputs, "Value"))
                sock_by_id(n_att.inputs, "Value_001").default_value = 0.65

                n_mix = add_mix(nt, "VECTOR", factor=0.0, loc=(680, zy - 180), label=f"Zone_{z_idx}_BurnishSmoothNormal", parent=f_l3)
                fnm, anm, bnm, rnm = mix_sockets(n_mix)
                nt.links.new(sock_by_id(n_att.outputs, "Value"), fnm)
                nt.links.new(base_normal_sock, anm)
                nt.links.new(curv.outputs["Bevel Normal"], bnm)

                n_nrm = add_node(nt, "ShaderNodeVectorMath", (840, zy - 180), f"Zone_{z_idx}_BurnishNorm", parent=f_l3)
                n_nrm.operation = "NORMALIZE"
                nt.links.new(rnm, sock_by_id(n_nrm.inputs, "Vector"))
                base_normal_sock = sock_by_id(n_nrm.outputs, "Vector")

            elif zeffect == "plastic_scuff_whiten":
                # Skill v1.3: Dual rotated sparse scales + sleek grazing roughness drop (-0.10..-0.16)
                # + ZERO bright-grey chalk diffuse whitening on dark ABS & Tier 0/1/2 + 8-20 um inward groove!
                z_sc1, _ = _sample_scalar_texture_or_procedural(
                    nt, "scratch_plastic_scuffs", obj_coord, "OBJECT_BOX", part_size_m,
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    rot_deg=53.0 + z_idx * 37.0, scale_mult=1.2, loc=(-620, zy - 60), parent=f_l3, used_textures=used_textures,
                )
                z_sc2, _ = _sample_scalar_texture_or_procedural(
                    nt, "scratch_plastic_scuffs", obj_coord, "OBJECT_BOX", part_size_m,
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    rot_deg=119.0 + z_idx * 43.0, scale_mult=1.95, offset_xyz=(0.37, 0.61, 0.29),
                    loc=(-620, zy - 140), parent=f_l3, used_textures=used_textures,
                )
                z_s1m = add_map_range(nt, 0.42, 0.94, 0.0, 1.0, "SMOOTHERSTEP", True, (-120, zy - 60), f"Zone_{z_idx}_ScuffSparse1", parent=f_l3)
                nt.links.new(z_sc1, sock_by_id(z_s1m.inputs, "Value"))
                z_s1p = add_node(nt, "ShaderNodeMath", (20, zy - 60), f"Zone_{z_idx}_ScuffPow1", parent=f_l3)
                z_s1p.operation = "POWER"
                z_s1p.use_clamp = True
                nt.links.new(sock_by_id(z_s1m.outputs, "Result"), sock_by_id(z_s1p.inputs, "Value"))
                sock_by_id(z_s1p.inputs, "Value_001").default_value = 1.65

                z_s2m = add_map_range(nt, 0.52, 0.95, 0.0, 0.65, "SMOOTHERSTEP", True, (-120, zy - 140), f"Zone_{z_idx}_ScuffSparse2", parent=f_l3)
                nt.links.new(z_sc2, sock_by_id(z_s2m.inputs, "Value"))

                z_sc_comb = add_node(nt, "ShaderNodeMath", (140, zy - 80), f"Zone_{z_idx}_ScuffDual", parent=f_l3)
                z_sc_comb.operation = "MAXIMUM"
                z_sc_comb.use_clamp = True
                nt.links.new(sock_by_id(z_s1p.outputs, "Value"), sock_by_id(z_sc_comb.inputs, "Value"))
                nt.links.new(sock_by_id(z_s2m.outputs, "Result"), sock_by_id(z_sc_comb.inputs, "Value_001"))

                z_pit, _ = _sample_scalar_texture_or_procedural(
                    nt, "pitting_micro_dents", obj_coord, "OBJECT_BOX", part_size_m,
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    rot_deg=127.0 + z_idx * 41.0, scale_mult=1.35, loc=(-620, zy - 220), parent=f_l3, used_textures=used_textures,
                )
                z_pit_s = add_node(nt, "ShaderNodeMath", (100, zy - 220), f"Zone_{z_idx}_PitRestrain", parent=f_l3)
                z_pit_s.operation = "MULTIPLY"
                z_pit_s.use_clamp = True
                nt.links.new(z_pit, sock_by_id(z_pit_s.inputs, "Value"))
                sock_by_id(z_pit_s.inputs, "Value_001").default_value = 0.22

                z_mx = add_node(nt, "ShaderNodeMath", (260, zy - 100), f"Zone_{z_idx}_ScuffPitMax", parent=f_l3)
                z_mx.operation = "MAXIMUM"
                nt.links.new(sock_by_id(z_sc_comb.outputs, "Value"), sock_by_id(z_mx.inputs, "Value"))
                nt.links.new(sock_by_id(z_pit_s.outputs, "Value"), sock_by_id(z_mx.inputs, "Value_001"))

                z_sm = add_node(nt, "ShaderNodeMath", (380, zy), f"Zone_{z_idx}_PlasticScuffMask", parent=f_l3)
                z_sm.operation = "MULTIPLY"
                z_sm.use_clamp = True
                nt.links.new(z_sock, sock_by_id(z_sm.inputs, "Value"))
                nt.links.new(sock_by_id(z_mx.outputs, "Value"), sock_by_id(z_sm.inputs, "Value_001"))
                z_sm_sock = sock_by_id(z_sm.outputs, "Value")

                if is_transmissive_optic:
                    r_up = add_map_range(nt, 0.0, 1.0, 0.0, 0.06 + 0.06 * zstr, "LINEAR", True, (520, zy + 40), f"Zone_{z_idx}_OpticScuffRoughAdd", parent=f_l3)
                    nt.links.new(z_sm_sock, sock_by_id(r_up.inputs, "Value"))
                    _accum_rough(sock_by_id(r_up.outputs, "Result"), f"Zone_{z_idx}_RoughPlusScuff", zy + 40)
                else:
                    # Sleek grazing specular trough on matte dark ABS: Roughness -0.10..-0.16 (clamped >= 0.10)
                    sleek_drop = min(0.16, 0.10 + 0.06 * zstr)
                    zr_drop = add_node(nt, "ShaderNodeMath", (520, zy + 40), f"Zone_{z_idx}_SleekRoughDrop", parent=f_l3)
                    zr_drop.operation = "MULTIPLY"
                    nt.links.new(z_sm_sock, sock_by_id(zr_drop.inputs, "Value"))
                    sock_by_id(zr_drop.inputs, "Value_001").default_value = sleek_drop

                    zr_sub = add_node(nt, "ShaderNodeMath", (660, zy + 40), f"Zone_{z_idx}_RoughMinusSleek", parent=f_l3)
                    zr_sub.operation = "SUBTRACT"
                    nt.links.new(cur_rough_sock, sock_by_id(zr_sub.inputs, "Value"))
                    nt.links.new(sock_by_id(zr_drop.outputs, "Value"), sock_by_id(zr_sub.inputs, "Value_001"))

                    zr_cl = add_node(nt, "ShaderNodeClamp", (800, zy + 40), f"Zone_{z_idx}_SleekRoughClamp", parent=f_l3)
                    sock_by_id(zr_cl.inputs, "Min").default_value = 0.10
                    sock_by_id(zr_cl.inputs, "Max").default_value = 0.98
                    nt.links.new(sock_by_id(zr_sub.outputs, "Value"), sock_by_id(zr_cl.inputs, "Value"))
                    cur_rough_sock = sock_by_id(zr_cl.outputs, "Result")

                    # ZERO chalky diffuse whitening on dark ABS & Tier 0/1/2 (only opt-in or heavy Tier 3 light polymer!)
                    allow_z_white = bool(zcfg.get("allow_whitening", False)) or (wear_tier >= 3 and max(base_rgb) > 0.12)
                    if allow_z_white:
                        w_peak = add_map_range(nt, 0.80, 0.98, 0.0, 0.75, "SMOOTHERSTEP", True, (520, zy - 60), f"Zone_{z_idx}_StressWhitePeak", parent=f_l3)
                        nt.links.new(z_sm_sock, sock_by_id(w_peak.inputs, "Value"))
                        w_mix = add_mix(nt, "RGBA", "MIX", factor=0.1, loc=(680, zy - 60), label=f"Zone_{z_idx}_PlasticStressWhiten", parent=f_l3)
                        fwm, awm, bwm, rwm = mix_sockets(w_mix)
                        nt.links.new(sock_by_id(w_peak.outputs, "Result"), fwm)
                        nt.links.new(albedo_sock, awm)
                        bwm.default_value = to_rgba(tuple(min(0.84, c + 0.008) for c in base_rgb))
                        albedo_sock = rwm

                z_sc_dist = 0.000006 if is_transmissive_optic else min(0.000020, max(0.000008, 0.000010 + 0.000008 * zstr))
                zb = add_bump(nt, strength=0.45 if is_transmissive_optic else 0.72, distance_m=z_sc_dist, filter_width=0.05, invert=True, loc=(680, zy - 180), label=f"Zone_{z_idx}_PlasticScuff_Bump", parent=f_l3)
                nt.links.new(z_sm_sock, sock_by_id(zb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(zb.inputs, "Normal"))
                base_normal_sock = sock_by_id(zb.outputs, "Normal")

            elif zeffect == "edge_chip_metal":
                if is_transmissive_optic:
                    continue  # Never expose chrome metal underlayer on transmissive optical glass!
                # Skill v1.3: edge_wear_grunge MUST ALWAYS sample in continuous 3D OBJECT_BOX (NEVER 2D UV!)
                z_gr, _ = _sample_scalar_texture_or_procedural(
                    nt, "edge_wear_grunge", obj_coord, "OBJECT_BOX", part_size_m,
                    custom_dir=custom_texture_dir, rot_deg=29.0 + z_idx * 47.0,
                    loc=(-620, zy - 80), parent=f_l3, used_textures=used_textures,
                )
                z_gr_clean = add_map_range(nt, 0.16, 0.80, 0.0, 1.0, "SMOOTHERSTEP", True, (-140, zy - 80), f"Zone_{z_idx}_GrungeClean", parent=f_l3)
                nt.links.new(z_gr, sock_by_id(z_gr_clean.inputs, "Value"))

                zc_raw = add_node(nt, "ShaderNodeMath", (380, zy), f"Zone_{z_idx}_ChipRaw", parent=f_l3)
                zc_raw.operation = "MULTIPLY"
                zc_raw.use_clamp = True
                nt.links.new(z_sock, sock_by_id(zc_raw.inputs, "Value"))
                nt.links.new(sock_by_id(z_gr_clean.outputs, "Result"), sock_by_id(zc_raw.inputs, "Value_001"))

                # Razor-crisp 0.03-wide LINEAR edge cliff (0.485..0.515) — ZERO blurry spray smudges!
                zc_cl = add_map_range(nt, 0.485, 0.515, 0.0, 1.0, "LINEAR", True, (520, zy), f"Zone_{z_idx}_ChipSharp", parent=f_l3)
                nt.links.new(sock_by_id(zc_raw.outputs, "Value"), sock_by_id(zc_cl.inputs, "Value"))
                zc_sock = sock_by_id(zc_cl.outputs, "Result")

                # Physical paint-thickness lip (1.0 - chip) + crisp 0.00015 m step bump
                zc_inv = add_node(nt, "ShaderNodeMath", (660, zy - 80), f"Zone_{z_idx}_ChipHeight", parent=f_l3)
                zc_inv.operation = "SUBTRACT"
                zc_inv.use_clamp = True
                sock_by_id(zc_inv.inputs, "Value").default_value = 1.0
                nt.links.new(zc_sock, sock_by_id(zc_inv.inputs, "Value_001"))
                zcb = add_bump(nt, strength=0.92, distance_m=0.00015, filter_width=0.04, invert=False, loc=(820, zy - 80), label=f"Zone_{z_idx}_EdgeChip_Bump", parent=f_l3)
                nt.links.new(sock_by_id(zc_inv.outputs, "Value"), sock_by_id(zcb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(zcb.inputs, "Normal"))
                base_normal_sock = sock_by_id(zcb.outputs, "Normal")

                # Skill v1.3: Razor-thin primer lip ONLY: (4 * m * (1 - m))^4 * 0.35 (ZERO wide black soot band!)
                zb_m1m = add_node(nt, "ShaderNodeMath", (660, zy - 200), f"Zone_{z_idx}_BorderM1M", parent=f_l3)
                zb_m1m.operation = "MULTIPLY"
                nt.links.new(zc_sock, sock_by_id(zb_m1m.inputs, "Value"))
                nt.links.new(sock_by_id(zc_inv.outputs, "Value"), sock_by_id(zb_m1m.inputs, "Value_001"))
                zb_4x = add_node(nt, "ShaderNodeMath", (780, zy - 200), f"Zone_{z_idx}_Border4x", parent=f_l3)
                zb_4x.operation = "MULTIPLY"
                zb_4x.use_clamp = True
                nt.links.new(sock_by_id(zb_m1m.outputs, "Value"), sock_by_id(zb_4x.inputs, "Value"))
                sock_by_id(zb_4x.inputs, "Value_001").default_value = 4.0

                zb_pow4 = add_node(nt, "ShaderNodeMath", (900, zy - 200), f"Zone_{z_idx}_BorderPow4", parent=f_l3)
                zb_pow4.operation = "POWER"
                zb_pow4.use_clamp = True
                nt.links.new(sock_by_id(zb_4x.outputs, "Value"), sock_by_id(zb_pow4.inputs, "Value"))
                sock_by_id(zb_pow4.inputs, "Value_001").default_value = 4.0

                zb_fin = add_node(nt, "ShaderNodeMath", (1020, zy - 200), f"Zone_{z_idx}_ChipBorder", parent=f_l3)
                zb_fin.operation = "MULTIPLY"
                zb_fin.use_clamp = True
                nt.links.new(sock_by_id(zb_pow4.outputs, "Value"), sock_by_id(zb_fin.inputs, "Value"))
                sock_by_id(zb_fin.inputs, "Value_001").default_value = 0.35

                if zone_chip_border_sock is None:
                    zone_chip_border_sock = sock_by_id(zb_fin.outputs, "Value")
                else:
                    zbu = add_node(nt, "ShaderNodeMath", (1140, zy - 200), f"Zone_{z_idx}_BorderUnion", parent=f_l3)
                    zbu.operation = "MAXIMUM"
                    zbu.use_clamp = True
                    nt.links.new(zone_chip_border_sock, sock_by_id(zbu.inputs, "Value"))
                    nt.links.new(sock_by_id(zb_fin.outputs, "Value"), sock_by_id(zbu.inputs, "Value_001"))
                    zone_chip_border_sock = sock_by_id(zbu.outputs, "Value")

                if zone_edge_chip_sock is None:
                    zone_edge_chip_sock = zc_sock
                else:
                    zm = add_node(nt, "ShaderNodeMath", (660, zy + 40), f"Zone_{z_idx}_ChipUnion", parent=f_l3)
                    zm.operation = "MAXIMUM"
                    zm.use_clamp = True
                    nt.links.new(zone_edge_chip_sock, sock_by_id(zm.inputs, "Value"))
                    nt.links.new(zc_sock, sock_by_id(zm.inputs, "Value_001"))
                    zone_edge_chip_sock = sock_by_id(zm.outputs, "Value")

            elif zeffect == "linear_scratches":
                z_sl = "heavy_wear_scratches" if wear_tier == 3 else "micro_scratches"
                z_stex, _ = _sample_scalar_texture_or_procedural(
                    nt, z_sl, main_coord, coord_mode, part_size_m,
                    custom_dir=custom_texture_dir, interpolation="Linear",
                    rot_deg=67.0 + z_idx * 43.0, scale_mult=1.25, loc=(-620, zy - 80), parent=f_l3, used_textures=used_textures,
                )
                z_sc_fl = add_map_range(nt, 0.08, 0.95, 0.0, 1.0, "SMOOTHERSTEP", True, (240, zy - 80), f"Zone_{z_idx}_ScrClean", parent=f_l3)
                nt.links.new(z_stex, sock_by_id(z_sc_fl.inputs, "Value"))
                z_sc_pw = add_node(nt, "ShaderNodeMath", (380, zy - 80), f"Zone_{z_idx}_ScrPow", parent=f_l3)
                z_sc_pw.operation = "POWER"
                z_sc_pw.use_clamp = True
                nt.links.new(sock_by_id(z_sc_fl.outputs, "Result"), sock_by_id(z_sc_pw.inputs, "Value"))
                sock_by_id(z_sc_pw.inputs, "Value_001").default_value = scratch_contrast

                z_gated = add_node(nt, "ShaderNodeMath", (520, zy), f"Zone_{z_idx}_LinearScratchesMask", parent=f_l3)
                z_gated.operation = "MULTIPLY"
                z_gated.use_clamp = True
                nt.links.new(z_sock, sock_by_id(z_gated.inputs, "Value"))
                nt.links.new(sock_by_id(z_sc_pw.outputs, "Value"), sock_by_id(z_gated.inputs, "Value_001"))
                zg_sock = sock_by_id(z_gated.outputs, "Value")

                zr = add_map_range(nt, 0.0, 1.0, 0.0, 0.10 + 0.12 * zstr, "LINEAR", True, (680, zy + 40), f"Zone_{z_idx}_ScrRoughAdd", parent=f_l3)
                nt.links.new(zg_sock, sock_by_id(zr.inputs, "Value"))
                _accum_rough(sock_by_id(zr.outputs, "Result"), f"Zone_{z_idx}_RoughPlusLinearScr", zy + 40)

                zsb = add_bump(nt, strength=min(1.0, 0.45 + 0.55 * zstr), distance_m=0.000008 + 0.000022 * zstr, filter_width=0.05, invert=True, loc=(680, zy - 100), label=f"Zone_{z_idx}_LinearScratches_Bump", parent=f_l3)
                nt.links.new(zg_sock, sock_by_id(zsb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(zsb.inputs, "Normal"))
                base_normal_sock = sock_by_id(zsb.outputs, "Normal")

            elif zeffect == "crevice_dust_grime":
                z_dt, _ = _sample_scalar_texture_or_procedural(
                    nt, "oil_grime_streaks", main_coord, coord_mode, part_size_m,
                    custom_dir=custom_texture_dir, rot_deg=19.0 + z_idx * 53.0,
                    loc=(-620, zy - 80), parent=f_l3, used_textures=used_textures,
                )
                z_dm = add_map_range(nt, 0.15, 0.85, 0.45, 1.0, "SMOOTHERSTEP", True, (240, zy - 80), f"Zone_{z_idx}_GrimeBreakup", parent=f_l3)
                nt.links.new(z_dt, sock_by_id(z_dm.inputs, "Value"))
                zd = add_node(nt, "ShaderNodeMath", (400, zy), f"Zone_{z_idx}_DustGrimeMask", parent=f_l3)
                zd.operation = "MULTIPLY"
                zd.use_clamp = True
                nt.links.new(z_sock, sock_by_id(zd.inputs, "Value"))
                nt.links.new(sock_by_id(z_dm.outputs, "Result"), sock_by_id(zd.inputs, "Value_001"))
                zd_sock = sock_by_id(zd.outputs, "Value")

                # Subtle dark contact grime on albedo (skipped on transmissive optical glass!) + union into zero-spec dust shader!
                if not is_transmissive_optic:
                    gm = add_mix(nt, "RGBA", "MULTIPLY", factor=0.12, loc=(560, zy - 80), label=f"Zone_{z_idx}_CreviceGrimeDark", parent=f_l3)
                    fgm, agm, bgm, rgm = mix_sockets(gm)
                    g_fac = add_node(nt, "ShaderNodeMath", (520, zy + 20), f"Zone_{z_idx}_GrimeFac", parent=f_l3)
                    g_fac.operation = "MULTIPLY"
                    g_fac.use_clamp = True
                    nt.links.new(zd_sock, sock_by_id(g_fac.inputs, "Value"))
                    sock_by_id(g_fac.inputs, "Value_001").default_value = 0.25
                    nt.links.new(sock_by_id(g_fac.outputs, "Value"), fgm)
                    nt.links.new(albedo_sock, agm)
                    bgm.default_value = (0.34, 0.32, 0.28, 1.0)
                    albedo_sock = rgm

                if zone_dust_grime_sock is None:
                    zone_dust_grime_sock = zd_sock
                else:
                    zm = add_node(nt, "ShaderNodeMath", (700, zy + 40), f"Zone_{z_idx}_DustUnion", parent=f_l3)
                    zm.operation = "MAXIMUM"
                    zm.use_clamp = True
                    nt.links.new(zone_dust_grime_sock, sock_by_id(zm.inputs, "Value"))
                    nt.links.new(zd_sock, sock_by_id(zm.inputs, "Value_001"))
                    zone_dust_grime_sock = sock_by_id(zm.outputs, "Value")

            elif zeffect == "fabric_nap_pilling":
                z_fp, _ = _sample_scalar_texture_or_procedural(
                    nt, "fabric_pilling_fuzz", main_coord, coord_mode, part_size_m,
                    custom_dir=custom_texture_dir, rot_deg=41.0 + z_idx * 31.0,
                    loc=(-620, zy - 80), parent=f_l3, used_textures=used_textures,
                )
                z_fm = add_node(nt, "ShaderNodeMath", (380, zy), f"Zone_{z_idx}_FabricPillingMask", parent=f_l3)
                z_fm.operation = "MULTIPLY"
                z_fm.use_clamp = True
                nt.links.new(z_sock, sock_by_id(z_fm.inputs, "Value"))
                nt.links.new(z_fp, sock_by_id(z_fm.inputs, "Value_001"))
                zfm_sock = sock_by_id(z_fm.outputs, "Value")

                zfr = add_map_range(nt, 0.0, 1.0, 0.0, 0.05 + 0.07 * zstr, "LINEAR", True, (540, zy + 40), f"Zone_{z_idx}_FabricRoughAdd", parent=f_l3)
                nt.links.new(zfm_sock, sock_by_id(zfr.inputs, "Value"))
                _accum_rough(sock_by_id(zfr.outputs, "Result"), f"Zone_{z_idx}_RoughPlusPilling", zy + 40)

                zfb = add_bump(nt, strength=0.18 + 0.12 * zstr, distance_m=0.000045, filter_width=0.14, invert=False, loc=(680, zy - 80), label=f"Zone_{z_idx}_FabricPilling_Bump", parent=f_l3)
                nt.links.new(zfm_sock, sock_by_id(zfb.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(zfb.inputs, "Normal"))
                base_normal_sock = sock_by_id(zfb.outputs, "Normal")
                zone_sheen_boost = max(zone_sheen_boost, 0.08 * zstr)

    if contact_mode:
        zero = add_node(nt, "ShaderNodeValue", (720, -1820), "No_Contact", parent=f_l3)
        zero.outputs[0].default_value = 0.0
        if wear_zones_union_sock is None:
            wear_zones_union_sock = zero.outputs[0]
        for ix, channel in enumerate(("track", "patch")):
            if channel not in contact_masks:
                continue
            mask = contact_masks[channel]
            y = -1530 - 280 * ix
            delta = pbr_contact.RESPONSE[kind][ix] * (0.0, 0.35, 0.70, 1.0)[wear_tier]
            if channel == "track" and fparams.get("scratch_roughness_delta") is not None:
                delta = min(delta, max(0.0, float(fparams["scratch_roughness_delta"])))
            name = f"Contact_{kind}_{channel}"
            amount = add_node(nt, "ShaderNodeMath", (500, y), name, parent=f_l3)
            amount.operation = "MULTIPLY"
            nt.links.new(mask, amount.inputs[0])
            amount.inputs[1].default_value = delta
            if kind == "coating" and coat_w_preview > 0.0 and not is_transmissive_optic:
                _accum_coat_rough(amount.outputs[0], name + "_Coat", y)
            else:
                _accum_rough(amount.outputs[0], name + "_Rough", y)
            if channel == "track" and kind == "metal" and wear_tier >= 2:
                groove = add_bump(nt, strength=0.22,
                                  distance_m=(0.000002 if wear_tier == 2 else 0.000004),
                                  filter_width=0.1, invert=True, loc=(690, y - 100),
                                  label=name + "_Groove", parent=f_l3)
                nt.links.new(mask, sock_by_id(groove.inputs, "Height"))
                nt.links.new(base_normal_sock, sock_by_id(groove.inputs, "Normal"))
                base_normal_sock = sock_by_id(groove.outputs, "Normal")
        aov_track = add_node(nt, "ShaderNodeOutputAOV", (1550, -580), "AOV_Scratch", parent=f_l5)
        aov_track.aov_name = "pbr_scratch_mask"
        nt.links.new(contact_masks.get("track", zero.outputs[0]), sock_by_id(aov_track.inputs, "Value"))

    # Skill v1.3: Contact/Edge-Gated Plastic Scratches (sleek -0.10..-0.16 trough + 8-20 um inward micro-groove, ZERO chalk lift!)
    if plastic_raw_scratch_sock is not None and not is_transmissive_optic:
        edge_ce = curv.outputs["Raw Convex Edge"] if "Raw Convex Edge" in curv.outputs else curv.outputs["Combined Edge Mask"]
        edge_cb = add_node(nt, "ShaderNodeMath", (-160, -860), "Plastic_Edge_Comb070", parent=f_l3)
        edge_cb.operation = "MULTIPLY"
        nt.links.new(curv.outputs["Combined Edge Mask"], sock_by_id(edge_cb.inputs, "Value"))
        sock_by_id(edge_cb.inputs, "Value_001").default_value = 0.70

        edge_mx = add_node(nt, "ShaderNodeMath", (0, -840), "Plastic_EdgeMask", parent=f_l3)
        edge_mx.operation = "MAXIMUM"
        edge_mx.use_clamp = True
        nt.links.new(edge_ce, sock_by_id(edge_mx.inputs, "Value"))
        nt.links.new(sock_by_id(edge_cb.outputs, "Value"), sock_by_id(edge_mx.inputs, "Value_001"))

        edge_085 = add_node(nt, "ShaderNodeMath", (160, -840), "Plastic_Edge085", parent=f_l3)
        edge_085.operation = "MULTIPLY"
        nt.links.new(sock_by_id(edge_mx.outputs, "Value"), sock_by_id(edge_085.inputs, "Value"))
        sock_by_id(edge_085.inputs, "Value_001").default_value = 0.85

        lf_n = add_node(nt, "ShaderNodeTexNoise", (-160, -980), "Plastic_LowFreqCluster", parent=f_l3)
        lf_n.noise_type = "FBM"
        sock_by_id(lf_n.inputs, "Scale").default_value = max(4.0, metrics["macro_scale"] * 1.6)
        sock_by_id(lf_n.inputs, "Detail").default_value = 3.0
        nt.links.new(obj_coord, sock_by_id(lf_n.inputs, "Vector"))
        lf_m = add_map_range(nt, 0.56, 0.85, 0.0, 1.0, "SMOOTHERSTEP", True, (0, -980), "Plastic_LowFreqMap", parent=f_l3)
        nt.links.new(sock_by_id(lf_n.outputs, "Fac"), sock_by_id(lf_m.inputs, "Value"))
        lf_012 = add_node(nt, "ShaderNodeMath", (160, -980), "Plastic_LowFreq012", parent=f_l3)
        lf_012.operation = "MULTIPLY"
        nt.links.new(sock_by_id(lf_m.outputs, "Result"), sock_by_id(lf_012.inputs, "Value"))
        sock_by_id(lf_012.inputs, "Value_001").default_value = 0.12

        p_gate = add_node(nt, "ShaderNodeMath", (320, -880), "Plastic_ContactEdgeGate", parent=f_l3)
        p_gate.operation = "ADD"
        p_gate.use_clamp = True
        nt.links.new(sock_by_id(edge_085.outputs, "Value"), sock_by_id(p_gate.inputs, "Value"))
        nt.links.new(sock_by_id(lf_012.outputs, "Value"), sock_by_id(p_gate.inputs, "Value_001"))
        p_gate_sock = sock_by_id(p_gate.outputs, "Value")

        if contact_hotspot_mask is not None:
            p_gate2 = add_node(nt, "ShaderNodeMath", (460, -880), "Plastic_ContactPlusHotspot", parent=f_l3)
            p_gate2.operation = "ADD"
            p_gate2.use_clamp = True
            nt.links.new(p_gate_sock, sock_by_id(p_gate2.inputs, "Value"))
            nt.links.new(contact_hotspot_mask, sock_by_id(p_gate2.inputs, "Value_001"))
            p_gate_sock = sock_by_id(p_gate2.outputs, "Value")

        p_gated = add_node(nt, "ShaderNodeMath", (600, -880), "Plastic_GatedScratches", parent=f_l3)
        p_gated.operation = "MULTIPLY"
        p_gated.use_clamp = True
        nt.links.new(plastic_raw_scratch_sock, sock_by_id(p_gated.inputs, "Value"))
        nt.links.new(p_gate_sock, sock_by_id(p_gated.inputs, "Value_001"))
        p_gated_sock = sock_by_id(p_gated.outputs, "Value")

        # Sleek grazing specular scratch trough: Roughness -0.10..-0.16 (clamped >= 0.10)
        sleek_drop_max = min(0.16, max(0.10, 0.10 + 0.03 * wear_tier))
        p_r_drop = add_node(nt, "ShaderNodeMath", (740, -780), "PlasticScuff_SleekRoughDrop", parent=f_l3)
        p_r_drop.operation = "MULTIPLY"
        nt.links.new(p_gated_sock, sock_by_id(p_r_drop.inputs, "Value"))
        sock_by_id(p_r_drop.inputs, "Value_001").default_value = sleek_drop_max

        p_r_sub = add_node(nt, "ShaderNodeMath", (880, -780), "Rough_Minus_PlasticScuff", parent=f_l3)
        p_r_sub.operation = "SUBTRACT"
        nt.links.new(cur_rough_sock, sock_by_id(p_r_sub.inputs, "Value"))
        nt.links.new(sock_by_id(p_r_drop.outputs, "Value"), sock_by_id(p_r_sub.inputs, "Value_001"))

        p_r_cl = add_node(nt, "ShaderNodeClamp", (1020, -780), "PlasticScuff_RoughClamp", parent=f_l3)
        sock_by_id(p_r_cl.inputs, "Min").default_value = 0.10
        sock_by_id(p_r_cl.inputs, "Max").default_value = 0.98
        nt.links.new(sock_by_id(p_r_sub.outputs, "Value"), sock_by_id(p_r_cl.inputs, "Value"))
        cur_rough_sock = sock_by_id(p_r_cl.outputs, "Result")

        # Razor-fine 8-20 um inward micro-groove bump
        eff_pl_str = scratch_strength if scratch_strength > 0.0 else 0.35
        pl_dist = float(
            cfg.get("scratch_distance_m")
            or fparams.get("scratch_distance_m")
            or min(0.000020, max(0.000008, 0.000008 + 0.000004 * wear_tier))
        )
        pl_b = add_bump(
            nt,
            strength=min(0.85, max(0.35, eff_pl_str * 0.85)),
            distance_m=pl_dist,
            filter_width=0.05,
            invert=True,
            loc=(780, -920),
            label="PlasticScuff_InwardGroove_Bump",
            parent=f_l3,
        )
        nt.links.new(p_gated_sock, sock_by_id(pl_b.inputs, "Height"))
        nt.links.new(base_normal_sock, sock_by_id(pl_b.inputs, "Normal"))
        base_normal_sock = sock_by_id(pl_b.outputs, "Normal")

    # Razor-thin primer lip strictly along the 0.485..0.515 paint-chip cliff (v1.3: 0.82 powder-coat / 0.72 crinkle, ZERO wide soot!)
    if not is_transmissive_optic and (
        (wp["chip_underlayer_mix"] > 0.0 and allow_chip_substrate) or zone_chip_border_sock is not None
    ):
        border_sock = None
        if wp["chip_underlayer_mix"] > 0.0 and allow_chip_substrate and "Chip Primer Border" in curv.outputs:
            border_sock = curv.outputs["Chip Primer Border"]
        if zone_chip_border_sock is not None:
            if border_sock is None:
                border_sock = zone_chip_border_sock
            else:
                bu = add_node(nt, "ShaderNodeMath", (340, 420), "Chip_Primer_Border_Union", parent=f_l3)
                bu.operation = "MAXIMUM"
                bu.use_clamp = True
                nt.links.new(border_sock, sock_by_id(bu.inputs, "Value"))
                nt.links.new(zone_chip_border_sock, sock_by_id(bu.inputs, "Value_001"))
                border_sock = sock_by_id(bu.outputs, "Value")
        if border_sock is not None:
            pb_dark = 0.72 if is_crinkle_enamel else 0.82
            pb_mix = add_mix(nt, "RGBA", "MULTIPLY", factor=0.5, loc=(360, 620), label="Chip_DarkPrimer_Border", parent=f_l3)
            fpb, apb, bpb, rpb = mix_sockets(pb_mix)
            nt.links.new(border_sock, fpb)
            nt.links.new(albedo_sock, apb)
            bpb.default_value = (pb_dark, pb_dark, pb_dark, 1.0)
            albedo_sock = rpb

    # -----------------------------------------------------------------------
    # L1: Primary BSDF (Principled BSDF or Dedicated 5.2.1 BsdfMetallic / Restrained Sapphire AR BsdfGlass)
    # -----------------------------------------------------------------------
    use_phys_cond = bool(cfg.get("use_physical_conductor", False))
    if is_sapphire_ar:
        # Restrained Sapphire / Optical AR Coating (102-118 nm @ IOR 1.38 blended smoothly -> whisper-subtle navy glint, ZERO neon purple!)
        glass_ior = float(cfg.get("ior", 1.77 if ("sapphire" in variant or "watch" in variant) else 1.55))
        tf_min_nm = max(96.0, min(118.0, float(fparams.get("thin_film_min_nm", 104.0))))
        tf_max_nm = max(tf_min_nm, min(122.0, float(fparams.get("thin_film_max_nm", 116.0))))
        ng_tf = get_or_create_nodegroup("NG_ThinFilm_Angle_NM")
        tf_ar = add_node(nt, "ShaderNodeGroup", (220, 40), "Sapphire_AR_Restrained_NM", parent=f_l4)
        tf_ar.node_tree = ng_tf
        tf_ar.inputs["Min Thickness nm"].default_value = tf_max_nm
        tf_ar.inputs["Max Thickness nm"].default_value = tf_min_nm
        tf_ar.inputs["Use Camera Z"].default_value = 1.0
        tf_ar.inputs["Noise Variation nm"].default_value = 0.0
        nt.links.new(base_normal_sock, tf_ar.inputs["Normal"])

        bsdf_ar = add_node(nt, "ShaderNodeBsdfGlass", (500, 260), "Sapphire_AR_Glass_BSDF", parent=f_l1)
        bsdf_ar.distribution = "MULTI_GGX"
        sock_by_id(bsdf_ar.inputs, "Color").default_value = to_rgba(base_rgb)
        nt.links.new(cur_rough_sock, sock_by_id(bsdf_ar.inputs, "Roughness"))
        sock_by_id(bsdf_ar.inputs, "IOR").default_value = glass_ior
        nt.links.new(tf_ar.outputs["Thickness nm"], sock_by_id(bsdf_ar.inputs, "Thin Film Thickness"))
        sock_by_id(bsdf_ar.inputs, "Thin Film IOR").default_value = float(cfg.get("thin_film_ior", 1.38))
        nt.links.new(base_normal_sock, sock_by_id(bsdf_ar.inputs, "Normal"))

        bsdf_clear = add_node(nt, "ShaderNodeBsdfGlass", (500, 20), "Sapphire_Clear_Glass_BSDF", parent=f_l1)
        bsdf_clear.distribution = "MULTI_GGX"
        sock_by_id(bsdf_clear.inputs, "Color").default_value = to_rgba(base_rgb)
        nt.links.new(cur_rough_sock, sock_by_id(bsdf_clear.inputs, "Roughness"))
        sock_by_id(bsdf_clear.inputs, "IOR").default_value = glass_ior
        sock_by_id(bsdf_clear.inputs, "Thin Film Thickness").default_value = 0.0
        nt.links.new(base_normal_sock, sock_by_id(bsdf_clear.inputs, "Normal"))

        default_ar_glint = 0.62 if "ar_camera" in variant else 0.38
        ar_glint = max(0.05, min(0.95, float(fparams.get("ar_glint_strength", default_ar_glint))))
        ar_mix = add_node(nt, "ShaderNodeMixShader", (720, 180), "Sapphire_AR_Restrain_Mix", parent=f_l1)
        sock_by_id(ar_mix.inputs, "Fac").default_value = ar_glint
        nt.links.new(sock_by_id(bsdf_clear.outputs, "BSDF"), sock_by_id(ar_mix.inputs, "Shader"))
        nt.links.new(sock_by_id(bsdf_ar.outputs, "BSDF"), sock_by_id(ar_mix.inputs, "Shader_001"))
        main_shader_sock = sock_by_id(ar_mix.outputs, "Shader")

    elif (
        is_conductor
        and metallic_override_sock is None
        and aniso_weight_override_sock is None
        and (use_phys_cond or (family == "precision_metal" and float(cfg.get("coat_weight", 0.0)) <= 0.01))
    ):
        # Dedicated Blender 5.2.1 ShaderNodeBsdfMetallic (F82 or PHYSICAL_CONDUCTOR n/k + native Thin Film!)
        bsdf = add_node(nt, "ShaderNodeBsdfMetallic", (520, 220), "Conductor_Metallic_BSDF", parent=f_l1)
        bsdf.distribution = "MULTI_GGX"
        if use_phys_cond and cfg.get("conductor_ior") and cfg.get("conductor_extinction"):
            bsdf.fresnel_type = "PHYSICAL_CONDUCTOR"
            sock_by_id(bsdf.inputs, "IOR").default_value = tuple(float(x) for x in cfg["conductor_ior"][:3])
            sock_by_id(bsdf.inputs, "Extinction").default_value = tuple(float(x) for x in cfg["conductor_extinction"][:3])
        else:
            bsdf.fresnel_type = "F82"
            nt.links.new(albedo_sock, sock_by_id(bsdf.inputs, "Base Color"))
            sock_by_id(bsdf.inputs, "Edge Tint").default_value = to_rgba(edge_tint_rgb)
        nt.links.new(cur_rough_sock, sock_by_id(bsdf.inputs, "Roughness"))
        sock_by_id(bsdf.inputs, "Anisotropy").default_value = float(cfg.get("anisotropy", 0.0))
        if aniso_rot_sock is not None:
            nt.links.new(aniso_rot_sock, sock_by_id(bsdf.inputs, "Rotation"))
        else:
            sock_by_id(bsdf.inputs, "Rotation").default_value = float(cfg.get("anisotropy_rotation", 0.0))
        nt.links.new(base_normal_sock, sock_by_id(bsdf.inputs, "Normal"))
        if aniso_tangent_sock is not None:
            nt.links.new(aniso_tangent_sock, sock_by_id(bsdf.inputs, "Tangent"))
        if thin_film_nm_sock is not None:
            nt.links.new(thin_film_nm_sock, sock_by_id(bsdf.inputs, "Thin Film Thickness"))
        else:
            sock_by_id(bsdf.inputs, "Thin Film Thickness").default_value = float(cfg.get("thin_film_thickness_nm", 0.0))
        sock_by_id(bsdf.inputs, "Thin Film IOR").default_value = float(cfg.get("thin_film_ior", 1.38))
        main_shader_sock = sock_by_id(bsdf.outputs, "BSDF")

    else:
        # Universal Blender 5.2.1 Principled BSDF (OpenPBR / MULTI_GGX / Thin Wall / Diffuse Roughness / Metallic Thin Film)
        bsdf = add_node(nt, "ShaderNodeBsdfPrincipled", (520, 220), "Base_Principled_BSDF", parent=f_l1)
        bsdf.distribution = "MULTI_GGX"
        sss_method = str(cfg.get("sss_method", "RANDOM_WALK")).upper()
        if sss_method in ("BURLEY", "RANDOM_WALK", "RANDOM_WALK_SKIN", "RANDOM_WALK_LEGACY"):
            bsdf.subsurface_method = sss_method

        nt.links.new(albedo_sock, sock_by_id(bsdf.inputs, "Base Color"))
        if metallic_override_sock is not None:
            nt.links.new(metallic_override_sock, sock_by_id(bsdf.inputs, "Metallic"))
        else:
            sock_by_id(bsdf.inputs, "Metallic").default_value = float(cfg.get("metallic", 1.0 if is_conductor else 0.0))
        nt.links.new(cur_rough_sock, sock_by_id(bsdf.inputs, "Roughness"))
        sock_by_id(bsdf.inputs, "IOR").default_value = float(cfg.get("ior", 1.5))
        sock_by_id(bsdf.inputs, "Thin Wall").default_value = bool(cfg.get("thin_wall", False))
        sock_by_id(bsdf.inputs, "Diffuse Roughness").default_value = float(cfg.get("diffuse_roughness", 0.0))

        # Specular Tint acts as F82 edge tint on conductors!
        if is_conductor:
            sock_by_id(bsdf.inputs, "Specular Tint").default_value = to_rgba(edge_tint_rgb)
        if cfg.get("specular_ior_level") is not None:
            sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = float(cfg["specular_ior_level"])
        elif family == "leather_fabric" and ("terry" in variant or "boucle" in variant):
            sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = 0.14

        # Anisotropy (supports center-pinch-free sunburst radial fade via aniso_weight_override_sock!)
        if aniso_weight_override_sock is not None:
            nt.links.new(aniso_weight_override_sock, sock_by_id(bsdf.inputs, "Anisotropic"))
        else:
            sock_by_id(bsdf.inputs, "Anisotropic").default_value = float(cfg.get("anisotropy", 0.0))
        if aniso_rot_sock is not None:
            nt.links.new(aniso_rot_sock, sock_by_id(bsdf.inputs, "Anisotropic Rotation"))
        else:
            sock_by_id(bsdf.inputs, "Anisotropic Rotation").default_value = float(cfg.get("anisotropy_rotation", 0.0))
        if aniso_tangent_sock is not None:
            nt.links.new(aniso_tangent_sock, sock_by_id(bsdf.inputs, "Tangent"))

        # Subsurface & Transmission
        if transmission_override_sock is not None:
            nt.links.new(transmission_override_sock, sock_by_id(bsdf.inputs, "Transmission Weight"))
        else:
            sock_by_id(bsdf.inputs, "Transmission Weight").default_value = float(cfg.get("transmission_weight", 0.0))
        sss_w = float(cfg.get("sss_weight", 0.0))
        sock_by_id(bsdf.inputs, "Subsurface Weight").default_value = sss_w
        if sss_w > 0.0:
            sock_by_id(bsdf.inputs, "Subsurface Radius").default_value = tuple(float(x) for x in cfg.get("sss_radius", (1.0, 0.35, 0.2))[:3])
            sock_by_id(bsdf.inputs, "Subsurface Scale").default_value = float(cfg.get("sss_scale_m", metrics["sss_scale_m"])) / unit_m
            sock_by_id(bsdf.inputs, "Subsurface Anisotropy").default_value = float(cfg.get("sss_anisotropy", 0.0))

        # Coat Layer (capped <= 0.3 on brushed/CNC metals to preserve crisp anisotropic highlights)
        coat_w = float(cfg.get("coat_weight", 0.0))
        if family in ("precision_metal", "electronics_backplate") and "cnc" in variant:
            coat_w = min(0.30, coat_w)
        sock_by_id(bsdf.inputs, "Coat Weight").default_value = coat_w
        coat_rough_base = float(cfg.get("coat_roughness", 0.025))
        coat_r_sock = coat_rough_override_sock
        if coat_w > 0.25 and wear_tier >= 1 and smudge_sock is not None:
            # Physically accurate grazing-angle smudges ON TOP OF the clearcoat surface (scaled by smudge_strength -> ZERO fog on Tier 0/1 AG glass!)
            coat_sm_add = min(0.045, wp["smudge_rough_add"] * 0.45 * max(0.0, smudge_strength))
            if coat_sm_add >= 0.002:
                csm_map = add_map_range(nt, 0.38, 0.85, 0.0, coat_sm_add, "SMOOTHERSTEP", True, (140, 60), "Smudge_Coat_Rough_Add", parent=f_l4)
                nt.links.new(smudge_sock, sock_by_id(csm_map.inputs, "Value"))
                csm_sum = add_node(nt, "ShaderNodeMath", (280, 60), "Coat_Rough_Plus_Smudge", parent=f_l4)
                csm_sum.operation = "ADD"
                csm_sum.use_clamp = True
                if coat_r_sock is not None:
                    nt.links.new(coat_r_sock, sock_by_id(csm_sum.inputs, "Value"))
                else:
                    sock_by_id(csm_sum.inputs, "Value").default_value = coat_rough_base
                nt.links.new(sock_by_id(csm_map.outputs, "Result"), sock_by_id(csm_sum.inputs, "Value_001"))
                coat_r_sock = sock_by_id(csm_sum.outputs, "Value")

        if scratch_coat_rough_sock is not None:
            csr_sum = add_node(nt, "ShaderNodeMath", (400, 60), "Coat_Rough_Plus_Scratch", parent=f_l4)
            csr_sum.operation = "ADD"
            csr_sum.use_clamp = True
            if coat_r_sock is not None:
                nt.links.new(coat_r_sock, sock_by_id(csr_sum.inputs, "Value"))
            else:
                sock_by_id(csr_sum.inputs, "Value").default_value = coat_rough_base
            nt.links.new(scratch_coat_rough_sock, sock_by_id(csr_sum.inputs, "Value_001"))
            coat_r_sock = sock_by_id(csr_sum.outputs, "Value")

        if coat_r_sock is not None:
            nt.links.new(coat_r_sock, sock_by_id(bsdf.inputs, "Coat Roughness"))
        else:
            sock_by_id(bsdf.inputs, "Coat Roughness").default_value = coat_rough_base
        sock_by_id(bsdf.inputs, "Coat IOR").default_value = float(cfg.get("coat_ior", 1.5))
        coat_tint = parse_linear_rgb(linear_val=cfg.get("coat_tint_linear"), default=(1.0, 1.0, 1.0))
        sock_by_id(bsdf.inputs, "Coat Tint").default_value = to_rgba(coat_tint)
        if coat_normal_sock is not None:
            nt.links.new(coat_normal_sock, sock_by_id(bsdf.inputs, "Coat Normal"))

        # Sheen (Blender 5.2 Microfiber — auto-lightened warm-desaturated grazing sheen on velvet/textiles!)
        sheen_w = min(1.0, float(cfg.get("sheen_weight", 0.0)) + zone_sheen_boost)
        sock_by_id(bsdf.inputs, "Sheen Weight").default_value = sheen_w
        sock_by_id(bsdf.inputs, "Sheen Roughness").default_value = float(cfg.get("sheen_roughness", 0.5))
        if cfg.get("sheen_tint_linear") is not None:
            sheen_tint = parse_linear_rgb(linear_val=cfg.get("sheen_tint_linear"), default=(1.0, 1.0, 1.0))
        elif family == "leather_fabric" and ("velvet" in variant or "suede" in variant):
            # Auto-lightened warm-desaturated velvet sheen tint (luminous silk-pile rim over deep jewel core!)
            lifted = tuple(min(0.95, 0.45 + 0.50 * (c ** 0.55)) for c in base_rgb)
            warm_neutral = (0.95, 0.93, 0.87)
            sheen_tint = tuple(min(1.0, 0.55 * lifted[i] + 0.45 * warm_neutral[i]) for i in range(3))
        elif family == "leather_fabric" and sheen_w > 0.2:
            # Lighter, slightly warm grazing microfiber rim tint derived from fabric base color
            sheen_tint = tuple(min(0.98, 0.58 + 0.40 * c) for c in base_rgb)
            sheen_tint = (min(1.0, sheen_tint[0] * 1.02), min(1.0, sheen_tint[1] * 1.01), sheen_tint[2])
        else:
            sheen_tint = (1.0, 1.0, 1.0)
        sock_by_id(bsdf.inputs, "Sheen Tint").default_value = to_rgba(sheen_tint)

        # Thin Film (raw nanometers!)
        if thin_film_nm_sock is not None:
            nt.links.new(thin_film_nm_sock, sock_by_id(bsdf.inputs, "Thin Film Thickness"))
        else:
            sock_by_id(bsdf.inputs, "Thin Film Thickness").default_value = float(cfg.get("thin_film_thickness_nm", 0.0))
        sock_by_id(bsdf.inputs, "Thin Film IOR").default_value = float(cfg.get("thin_film_ior", 1.38))

        # Emission (for OLED / soft internal glow — off-state black by default unless map or explicit strength!)
        has_em_map = bool(tex_cfg.get("emission") and Path(tex_cfg["emission"]).is_file())
        if mat_spec.get("emission_strength") is not None:
            em_str = float(mat_spec["emission_strength"])
        elif has_em_map and float(cfg.get("emission_strength", 0.0)) <= 0.0:
            em_str = 4.5
        else:
            em_str = float(cfg.get("emission_strength", 0.0))

        if em_str > 0.0:
            sock_by_id(bsdf.inputs, "Emission Strength").default_value = em_str
            if has_em_map:
                etex = add_node(nt, "ShaderNodeTexImage", (120, 420), "Emission_Map", parent=f_l1)
                etex.image = load_image_datablock(tex_cfg["emission"], colorspace="sRGB", pack=False)
                etex.extension = "CLIP"
                nt.links.new(main_coord, sock_by_id(etex.inputs, "Vector"))
                nt.links.new(sock_by_id(etex.outputs, "Color"), sock_by_id(bsdf.inputs, "Emission Color"))
            else:
                em_rgb = parse_linear_rgb(linear_val=cfg.get("emission_color_linear"), default=(0.95, 0.55, 0.15))
                sock_by_id(bsdf.inputs, "Emission Color").default_value = to_rgba(em_rgb)

        # Alpha / Opacity cutout (e.g., spacer mesh or decals)
        if tex_cfg.get("alpha") and Path(tex_cfg["alpha"]).is_file():
            atex = add_node(nt, "ShaderNodeTexImage", (120, -40), "Alpha_Map", parent=f_l1)
            atex.image = load_image_datablock(tex_cfg["alpha"], colorspace="Non-Color", pack=False)
            atex.extension = "CLIP" if family == "packaging_decal" else "REPEAT"
            nt.links.new(main_coord, sock_by_id(atex.inputs, "Vector"))
            nt.links.new(sock_by_id(atex.outputs, "Color"), sock_by_id(bsdf.inputs, "Alpha"))

        nt.links.new(base_normal_sock, sock_by_id(bsdf.inputs, "Normal"))
        main_shader_sock = sock_by_id(bsdf.outputs, "BSDF")

        # Agate now uses true Transmission + Volume Absorption + Random Walk SSS (no muddy Translucent surface hack!)

    # Optional Optical Glass Shadow Bypass (for non-caustics glass speed)
    if is_transmissive_optic and not fparams.get("enable_shadow_caustics", False):
        lp = add_node(nt, "ShaderNodeLightPath", (520, -340), "Glass_Shadow_LP", parent=f_l4)
        tr_sh = add_node(nt, "ShaderNodeBsdfTransparent", (520, -480), "Glass_Fast_Shadow", parent=f_l4)
        vol_col = parse_linear_rgb(linear_val=cfg.get("volume_absorption_linear"), default=(0.94, 0.96, 0.96))
        sock_by_id(tr_sh.inputs, "Color").default_value = to_rgba(vol_col)
        sh_mix = add_node(nt, "ShaderNodeMixShader", (820, 160), "Glass_Shadow_Bypass", parent=f_l4)
        nt.links.new(sock_by_id(lp.outputs, "Is Shadow Ray"), sock_by_id(sh_mix.inputs, "Fac"))
        nt.links.new(main_shader_sock, sock_by_id(sh_mix.inputs, "Shader"))
        nt.links.new(sock_by_id(tr_sh.outputs, "BSDF"), sock_by_id(sh_mix.inputs, "Shader_001"))
        main_shader_sock = sock_by_id(sh_mix.outputs, "Shader")

    # -----------------------------------------------------------------------
    # L3: 3-Tier Composite Stacking (Tier 2 Underlayer Edge Chipping + Tier 3 Zero-Spec Dust)
    # -----------------------------------------------------------------------
    wear_mask_out = curv.outputs["Convex Wear Mask"]
    dust_mask_out = None

    # Tier 2 — Exposed Underlayer (Edge Paint Chipping / Exposed Titanium Veins / Foil Stamping / Laminated Plywood)
    is_mineral_vein = family == "architecture_mineral_wood" and (variant in {"mineral","ore","mineral_ore","mineral_vein","ore_veins"} or variant.startswith(("ore_", "mineral_vein_")))
    is_foil_label = family == "packaging_decal" and "foil" in variant
    is_plywood = family == "architecture_mineral_wood" and ("plywood" in variant) and not is_plywood_edge_primary
    should_build_underlayer = (
        (wp["chip_underlayer_mix"] > 0.0 and allow_chip_substrate and not is_transmissive_optic)
        or (zone_edge_chip_sock is not None and not is_transmissive_optic)
        or is_mineral_vein
        or is_foil_label
        or is_plywood
    )
    if should_build_underlayer:
        under = add_node(nt, "ShaderNodeBsdfPrincipled", (820, -180), "Underlayer_Exposed_BSDF", parent=f_l3)
        under.distribution = "MULTI_GGX"
        if is_plywood:
            # Authentic laminated multi-ply birch/walnut edge exposed via ply_edge_mask (multi-ply veneer edge!)
            ply_c, ply_r, ply_h = _build_plywood_edge_nodes(nt, obj_coord, base_rgb, fparams, f_l3, tag="PlyUnder")
            pb_u = add_bump(nt, 0.72, 0.000055, 0.06, False, (620, -380), "Underlayer_PlyEdge_Bump", parent=f_l3)
            nt.links.new(ply_h, sock_by_id(pb_u.inputs, "Height"))
            nt.links.new(curv.outputs["Bevel Normal"], sock_by_id(pb_u.inputs, "Normal"))
            nt.links.new(ply_c, sock_by_id(under.inputs, "Base Color"))
            sock_by_id(under.inputs, "Metallic").default_value = 0.0
            nt.links.new(ply_r, sock_by_id(under.inputs, "Roughness"))
            sock_by_id(under.inputs, "Diffuse Roughness").default_value = 0.35
            nt.links.new(sock_by_id(pb_u.outputs, "Normal"), sock_by_id(under.inputs, "Normal"))
        else:
            u_col = parse_linear_rgb(linear_val=cfg.get("underlayer_color_linear"), default=(0.76, 0.77, 0.79))
            u_met = float(cfg.get("underlayer_metallic", 1.0))
            u_rough = float(cfg.get("underlayer_roughness", 0.16))
            u_base = u_col if u_met > 0.5 else clamp_dielectric_linear(u_col)

            # Clean bare-metal / underlayer micro-structure (NEVER inherits topcoat paint's bubbly base_normal_sock!)
            u_rough_n = add_node(nt, "ShaderNodeTexNoise", (420, -240), "Underlayer_Rough_Noise", parent=f_l3)
            sock_by_id(u_rough_n.inputs, "Scale").default_value = metrics["meso_scale"] * 2.0
            sock_by_id(u_rough_n.inputs, "Detail").default_value = 6.0
            nt.links.new(obj_coord, sock_by_id(u_rough_n.inputs, "Vector"))

            u_r_map = add_map_range(
                nt, 0.0, 1.0,
                max(0.08, u_rough - 0.03), min(0.65, u_rough + 0.03),
                "SMOOTHERSTEP", True, (600, -180), "Underlayer_Rough_Var", parent=f_l3,
            )
            nt.links.new(sock_by_id(u_rough_n.outputs, "Fac"), sock_by_id(u_r_map.inputs, "Value"))

            # Subtle directional brushed hairline bump strictly on Bevel Normal so exposed metal gleams smoothly!
            u_br_map = add_node(nt, "ShaderNodeMapping", (260, -400), "Underlayer_Brush_Stretch", parent=f_l3)
            sock_by_id(u_br_map.inputs, "Scale").default_value = (1.0, 18.0, 1.0)
            nt.links.new(obj_coord, sock_by_id(u_br_map.inputs, "Vector"))

            u_br_n = add_node(nt, "ShaderNodeTexNoise", (440, -400), "Underlayer_Brushed_Grain", parent=f_l3)
            sock_by_id(u_br_n.inputs, "Scale").default_value = metrics["micro_scale"] * 0.9
            sock_by_id(u_br_n.inputs, "Detail").default_value = 5.0
            nt.links.new(sock_by_id(u_br_map.outputs, "Vector"), sock_by_id(u_br_n.inputs, "Vector"))

            u_bump = add_bump(
                nt, strength=0.22, distance_m=min(0.000035, bump_dist * 0.45),
                filter_width=0.07, invert=False, loc=(600, -380), label="Underlayer_Brushed_Bump", parent=f_l3,
            )
            nt.links.new(sock_by_id(u_br_n.outputs, "Fac"), sock_by_id(u_bump.inputs, "Height"))
            nt.links.new(curv.outputs["Bevel Normal"], sock_by_id(u_bump.inputs, "Normal"))

            u_col_mix = add_mix(nt, "RGBA", "MIX", factor=0.5, loc=(600, -40), label="Underlayer_Tone_Var", parent=f_l3)
            _, auc, buc, ruc = mix_sockets(u_col_mix)
            nt.links.new(sock_by_id(u_rough_n.outputs, "Fac"), sock_by_id(u_col_mix.inputs, "Factor_Float"))
            auc.default_value = to_rgba(tuple(max(0.02 if u_met <= 0.5 else 0.0, c * 0.94) for c in u_base))
            buc.default_value = to_rgba(tuple(min(0.85 if u_met <= 0.5 else 1.0, c * 1.06) for c in u_base))

            nt.links.new(ruc, sock_by_id(under.inputs, "Base Color"))
            sock_by_id(under.inputs, "Metallic").default_value = u_met
            if u_met > 0.5:
                sock_by_id(under.inputs, "Specular Tint").default_value = to_rgba(tuple(min(1.0, c * 1.08 + 0.04) for c in u_base))
            nt.links.new(sock_by_id(u_r_map.outputs, "Result"), sock_by_id(under.inputs, "Roughness"))
            nt.links.new(sock_by_id(u_bump.outputs, "Normal"), sock_by_id(under.inputs, "Normal"))

        u_fac = add_node(nt, "ShaderNodeMath", (780, 320), "Underlayer_Mask_Scale", parent=f_l3)
        u_fac.operation = "MULTIPLY"
        u_fac.use_clamp = True
        if is_mineral_vein:
            vn = add_node(nt, "ShaderNodeTexNoise", (520, 420), "Titanium_Vein_Mask", parent=f_l3)
            vn.noise_type = "RIDGED_MULTIFRACTAL"
            sock_by_id(vn.inputs, "Scale").default_value = metrics["macro_scale"] * 2.2
            sock_by_id(vn.inputs, "Detail").default_value = 6.0
            nt.links.new(obj_coord, sock_by_id(vn.inputs, "Vector"))
            vm = add_map_range(nt, 0.58, 0.80, 0.0, 1.0, "SMOOTHERSTEP", True, (680, 420), "Vein_Clamp", parent=f_l3)
            nt.links.new(sock_by_id(vn.outputs, "Fac"), sock_by_id(vm.inputs, "Value"))
            nt.links.new(sock_by_id(vm.outputs, "Result"), sock_by_id(u_fac.inputs, "Value"))
            sock_by_id(u_fac.inputs, "Value_001").default_value = 1.0
            wear_mask_out = sock_by_id(vm.outputs, "Result")
        elif is_plywood:
            attr = add_node(nt, "ShaderNodeAttribute", (520, 420), "Plywood_Edge_Attr", parent=f_l3)
            attr.attribute_name = str(fparams.get("ply_attribute_name", "ply_edge_mask"))
            nt.links.new(sock_by_id(attr.outputs, "Fac"), sock_by_id(u_fac.inputs, "Value"))
            sock_by_id(u_fac.inputs, "Value_001").default_value = 1.0
            wear_mask_out = sock_by_id(attr.outputs, "Fac")
        elif is_foil_label and tex_cfg.get("alpha") and Path(tex_cfg["alpha"]).is_file():
            ftex = add_node(nt, "ShaderNodeTexImage", (520, 420), "Foil_Mask_Map", parent=f_l3)
            ftex.image = load_image_datablock(tex_cfg["alpha"], colorspace="Non-Color", pack=False)
            ftex.extension = "CLIP"
            nt.links.new(main_coord, sock_by_id(ftex.inputs, "Vector"))
            nt.links.new(sock_by_id(ftex.outputs, "Color"), sock_by_id(u_fac.inputs, "Value"))
            sock_by_id(u_fac.inputs, "Value_001").default_value = 1.0
            wear_mask_out = sock_by_id(ftex.outputs, "Color")
        else:
            if zone_edge_chip_sock is not None:
                if wp["chip_underlayer_mix"] > 0.0:
                    cu_max = add_node(nt, "ShaderNodeMath", (620, 320), "EdgeChip_Zone_Union", parent=f_l3)
                    cu_max.operation = "MAXIMUM"
                    cu_max.use_clamp = True
                    nt.links.new(curv.outputs["Convex Wear Mask"], sock_by_id(cu_max.inputs, "Value"))
                    nt.links.new(zone_edge_chip_sock, sock_by_id(cu_max.inputs, "Value_001"))
                    nt.links.new(sock_by_id(cu_max.outputs, "Value"), sock_by_id(u_fac.inputs, "Value"))
                    sock_by_id(u_fac.inputs, "Value_001").default_value = max(0.85, wp["chip_underlayer_mix"])
                else:
                    nt.links.new(zone_edge_chip_sock, sock_by_id(u_fac.inputs, "Value"))
                    sock_by_id(u_fac.inputs, "Value_001").default_value = 0.92
            else:
                nt.links.new(curv.outputs["Convex Wear Mask"], sock_by_id(u_fac.inputs, "Value"))
                sock_by_id(u_fac.inputs, "Value_001").default_value = max(0.35 if is_foil_label else 0.0, wp["chip_underlayer_mix"])

        mix_u = add_node(nt, "ShaderNodeMixShader", (1020, 160), "Composite_Tier2_Wear", parent=f_l3)
        nt.links.new(sock_by_id(u_fac.outputs, "Value"), sock_by_id(mix_u.inputs, "Fac"))
        nt.links.new(main_shader_sock, sock_by_id(mix_u.inputs, "Shader"))
        nt.links.new(sock_by_id(under.outputs, "BSDF"), sock_by_id(mix_u.inputs, "Shader_001"))
        main_shader_sock = sock_by_id(mix_u.outputs, "Shader")

    # Tier 3 — Zero-Specular Settled Dust Layer (NEVER auto-added in factory_micro/pristine unless explicitly requested!)
    if mode in ("factory_micro", "pristine") and fparams.get("dust_strength") is None:
        dust_str_val = 0.0
    else:
        dust_str_val = 0.0 if (contact_mode and wear_tier == 0 and fparams.get("dust_strength") is None) else float(fparams.get("dust_strength", wp["dust_strength"]))
    if (dust_str_val > 0.0 and not is_transmissive_optic) or (zone_dust_grime_sock is not None):
        ng_dust = get_or_create_nodegroup("NG_Surface_Dust_Layer")
        dust = add_node(nt, "ShaderNodeGroup", (1020, -180), "Tier3_ZeroSpec_Dust", parent=f_l3)
        dust.node_tree = ng_dust
        dust_rgb = clamp_dielectric_linear(
            parse_linear_rgb(linear_val=cfg.get("dust_color_linear"), default=(0.22, 0.21, 0.19)),
            floor=0.04,
            ceil=0.55,
        )
        dust.inputs["Dust Color"].default_value = to_rgba(dust_rgb)
        dust.inputs["Gravity Bias"].default_value = float(fparams.get("dust_gravity_bias", 0.65))
        default_crev_w = 0.80 if family == "rubber_road_water" else wp["dust_crevice_weight"]
        dust.inputs["Crevice Weight"].default_value = float(fparams.get("dust_crevice_weight", default_crev_w))
        dust.inputs["AO Distance"].default_value = concave_ao_dist
        dust.inputs["Dust Scale"].default_value = metrics["micro_scale"] * 1.5
        dust.inputs["Dust Strength"].default_value = dust_str_val if dust_str_val > 0.0 else 0.45
        dust.inputs["Dust Bump Distance"].default_value = min(0.0001, bump_dist)

        ds_sock, _ = _sample_scalar_texture_or_procedural(
            nt, "dust_speckle", obj_coord, "OBJECT_BOX", part_size_m,
            explicit_path=imp_overrides.get("dust_speckle"), custom_dir=custom_texture_dir,
            procedural_scale=metrics["micro_scale"] * 2.0, loc=(660, -480), parent=f_l3, used_textures=used_textures,
        )
        nt.links.new(ds_sock, dust.inputs["External Dust Map"])

        final_dust_mask_sock = dust.outputs["Dust Mask"]
        if zone_dust_grime_sock is not None:
            if dust_str_val > 0.0 and not is_transmissive_optic:
                dm_un = add_node(nt, "ShaderNodeMath", (1160, 20), "Dust_Plus_ZoneGrime", parent=f_l3)
                dm_un.operation = "MAXIMUM"
                dm_un.use_clamp = True
                nt.links.new(final_dust_mask_sock, sock_by_id(dm_un.inputs, "Value"))
                nt.links.new(zone_dust_grime_sock, sock_by_id(dm_un.inputs, "Value_001"))
                final_dust_mask_sock = sock_by_id(dm_un.outputs, "Value")
            else:
                final_dust_mask_sock = zone_dust_grime_sock

        mix_d = add_node(nt, "ShaderNodeMixShader", (1260, 140), "Composite_Tier3_Dust", parent=f_l3)
        nt.links.new(final_dust_mask_sock, sock_by_id(mix_d.inputs, "Fac"))
        nt.links.new(main_shader_sock, sock_by_id(mix_d.inputs, "Shader"))
        nt.links.new(dust.outputs["Dust Shader"], sock_by_id(mix_d.inputs, "Shader_001"))
        main_shader_sock = sock_by_id(mix_d.outputs, "Shader")
        dust_mask_out = final_dust_mask_sock

    # -----------------------------------------------------------------------
    # Volume Absorption (Beer-Lambert for Glass/Liquids) & Centered Displacement
    # -----------------------------------------------------------------------
    vol_density = float(cfg.get("volume_density", 0.0))
    if vol_density > 0.0 and cfg.get("volume_absorption_linear"):
        vabs = add_node(nt, "ShaderNodeVolumeAbsorption", (1260, -80), "BeerLambert_Volume", parent=f_l5)
        vcol = parse_linear_rgb(linear_val=cfg["volume_absorption_linear"], default=(0.9, 0.95, 0.92))
        sock_by_id(vabs.inputs, "Color").default_value = to_rgba(vcol)
        sock_by_id(vabs.inputs, "Density").default_value = vol_density * unit_m
        nt.links.new(sock_by_id(vabs.outputs, "Volume"), sock_by_id(out_node.inputs, "Volume"))

    disp_scale = float(cfg.get("displacement_scale_m", 0.0))
    if disp_scale <= 0.0 and fparams.get("enable_fabric_displacement", False) and fabric_disp_sock is not None:
        disp_scale = float(fparams.get("fabric_displacement_scale_m", 0.0008))

    disp_path = tex_cfg.get("displacement") or tex_cfg.get("height")
    has_disp_file = bool(disp_path and Path(str(disp_path)).is_file())
    if disp_scale > 0.0 and (has_disp_file or fabric_disp_sock is not None):
        if has_disp_file:
            h_sock, _ = _sample_scalar_texture_or_procedural(
                nt, "displacement_height", map_coord, coord_mode, part_size_m,
                explicit_path=str(disp_path), custom_dir=custom_texture_dir,
                tile_size_m_override=user_tile_size_m,
                loc=(920, -460), parent=f_l5, used_textures=used_textures,
            )
        else:
            h_sock = fabric_disp_sock
        disp_n = add_node(nt, "ShaderNodeDisplacement", (1260, -260), "Centered_Displacement", parent=f_l5)
        sock_by_id(disp_n.inputs, "Midlevel").default_value = 0.5  # Symmetric bidirectional displacement!
        sock_by_id(disp_n.inputs, "Scale").default_value = disp_scale / unit_m
        nt.links.new(h_sock, sock_by_id(disp_n.inputs, "Height"))
        nt.links.new(sock_by_id(disp_n.outputs, "Displacement"), sock_by_id(out_node.inputs, "Displacement"))
        if disp_method == "BUMP":
            mat.displacement_method = "BOTH"

    if mat_spec.get("scan_blend"):
        mat_spec["_scan_blend_channels"] = _blend_scan_offsets(nt,main_coord,f_l0,user_tile_size_m)

    # Connect final Surface + Diagnostic AOV outputs for Solo Mode debugging
    nt.links.new(main_shader_sock, sock_by_id(out_node.inputs, "Surface"))

    aov_wear = add_node(nt, "ShaderNodeOutputAOV", (1550, -140), "AOV_Wear_Mask", parent=f_l5)
    aov_wear.aov_name = "pbr_wear_mask"
    nt.links.new(wear_mask_out, sock_by_id(aov_wear.inputs, "Value"))

    aov_zones = add_node(nt, "ShaderNodeOutputAOV", (1550, -240), "AOV_Wear_Zones_Mask", parent=f_l5)
    aov_zones.aov_name = "Wear_Zones_Mask"
    nt.links.new(wear_zones_union_sock if wear_zones_union_sock is not None else wear_mask_out, sock_by_id(aov_zones.inputs, "Value"))

    aov_rough = add_node(nt, "ShaderNodeOutputAOV", (1550, -340), "AOV_Roughness", parent=f_l5)
    aov_rough.aov_name = "pbr_roughness"
    nt.links.new(cur_rough_sock, sock_by_id(aov_rough.inputs, "Value"))

    if dust_mask_out is not None:
        aov_dust = add_node(nt, "ShaderNodeOutputAOV", (1550, -460), "AOV_Dust_Mask", parent=f_l5)
        aov_dust.aov_name = "pbr_dust_mask"
        nt.links.new(dust_mask_out, sock_by_id(aov_dust.inputs, "Value"))

    res = _finalize_material(
        mat, mat_spec, family, variant, wear_tier, coord_mode, used_textures, assign_to_objects,
        scratch_profile=scratch_profile,
        imperfection_stack=active_stack,
    )
    meta = json.loads(mat["_pbr_spec_json"])
    res["wear_mode"] = meta["wear_mode"] = mode
    if contact_mode:
        res["contact_plan"] = meta["contact_plan"] = contact_plan
    mat["_pbr_spec_json"] = json.dumps(meta, ensure_ascii=False)
    if coord_mode == "AUTO_UV_METRIC":
        res["uv_layer_name"] = uv_layer_name
        res["auto_uv_applied"] = auto_uv_reports
    if ph_info:
        res["polyhaven_pbr_set"] = {
            "asset_id": ph_info.get("asset_id"),
            "tile_size_m": user_tile_size_m or ph_info.get("tile_size_m"),
            "tile_size_xy_m": mat_spec.get("_tile"),
            "license": ph_info.get("license", "CC0"),
            "actual_res": ph_info.get("actual_res"), "source_url": ph_info.get("source_url"),
        }
    if wear_zones_spec:
        res["wear_zones_count"] = len(wear_zones_spec)
    if applied_proximity_attrs:
        res["proximity_attributes"] = applied_proximity_attrs
    return res


def _finalize_material(
    mat: bpy.types.Material,
    mat_spec: dict,
    family: str,
    variant: str,
    wear_tier: int,
    coord_mode: str,
    used_textures: List[dict],
    assign_to_objects: bool,
    scratch_profile: str = "none",
    imperfection_stack: Optional[List[str]] = None,
) -> dict:
    # Store provenance metadata on material datablock
    meta_record = {
        "material_name": mat.name,
        "family": family,
        "variant": variant,
        "wear_tier": wear_tier,
        "wear_tier_name": WEAR_TIERS[wear_tier],
        "scratch_profile": scratch_profile,
        "imperfection_stack": list(imperfection_stack or []),
        "coord_mode": coord_mode,
        "research_sources": mat_spec.get("research_sources", []),
        "uv_layer_name": mat_spec.get("_mapped_uv"),
        "scan_blend_channels": mat_spec.get("_scan_blend_channels",[]),
        "domain": mat_spec.get("domain","auto"), "part_size_m": mat_spec.get("_span_m"),
        "tile_size_xy_m": mat_spec.get("_tile"), "research": mat_spec.get("research",{}),
        "evidence": mat_spec.get("_evidence",{}), "polyhaven_texture_id": mat_spec.get("polyhaven_texture_id"),
    }
    mat["_pbr_spec_json"] = json.dumps(meta_record, ensure_ascii=False)
    assigned = _assign_material(mat, mat_spec) if assign_to_objects else []
    return {
        "scan_blend_channels":meta_record["scan_blend_channels"],
        "evidence": meta_record["evidence"], "part_size_m": meta_record["part_size_m"],
        "tile_size_xy_m": meta_record["tile_size_xy_m"], "research": meta_record["research"], "domain": meta_record["domain"],
        "material_name": mat.name,
        "family": family,
        "variant": variant,
        "wear_tier": wear_tier,
        "wear_tier_name": WEAR_TIERS[wear_tier],
        "scratch_profile": scratch_profile,
        "imperfection_stack": list(imperfection_stack or []),
        "coord_mode": coord_mode,
        "node_count": len(mat.node_tree.nodes),
        "assigned_objects": assigned,
        "textures_resolved": used_textures,
    }


def build_materials_from_json(
    spec_path_or_dict: str | Path | dict,
    wear_tier_override: Optional[int] = None,
    custom_texture_dir: Optional[str] = None,
) -> dict:
    """Build and assign all materials defined in a `material_spec.json` file or dict."""
    if isinstance(spec_path_or_dict, (str, Path)):
        with open(spec_path_or_dict, "r", encoding="utf-8") as f:
            spec_doc = json.load(f)
    else:
        spec_doc = dict(spec_path_or_dict)

    default_tier = int(wear_tier_override) if wear_tier_override is not None else int(spec_doc.get("default_wear_tier", 0))
    cm = spec_doc.get("color_management") or {}

    # Determine highest required optical bounce tier across the spec
    families_present = {m.get("family") for m in spec_doc.get("materials", [])}
    optical_tier = "standard"
    if "diamond_gemstone" in families_present:
        optical_tier = "diamond_caustics"
    elif "optical_glass_liquid" in families_present or any(
            m.get("process") in ("glass", "liquid", "pane", "filter_lens", "translucent")
            for m in spec_doc.get("materials", [])):
        optical_tier = "optics_glass"

    scene = bpy.context.scene
    vs = scene.view_settings
    if spec_doc.get("configure_scene", False):
        engine_info = configure_cycles_engine(
            scene=scene,samples=scene.cycles.samples or 64,device=spec_doc.get("device","GPU"),
            view_transform=cm.get("view_transform",vs.view_transform),look=cm.get("look",vs.look),
            exposure=float(cm.get("exposure",vs.exposure)),optical_tier=optical_tier)
    else:
        # Editing a material must not reset the user's scene, device, look or sample budget.
        for field in ("view_transform","look","exposure","gamma"):
            if field in cm:
                setattr(vs, field, cm[field])
        engine_info=dict(engine=scene.render.engine,device=scene.cycles.device,samples=scene.cycles.samples,
                         view_transform=vs.view_transform,look=vs.look,exposure=vs.exposure,gamma=vs.gamma)

    built = []
    for mspec in spec_doc.get("materials", []):
        ms = dict(mspec)
        ms.setdefault("domain", spec_doc.get("domain","auto"))
        if spec_doc.get("offline"):
            ms["offline"]=True
        if "wear_mode" not in (ms.get("family_params") or {}):
            ms.setdefault("wear_mode", spec_doc.get("wear_mode", "contact"))
        if wear_tier_override is not None:
            ms["wear_tier"] = int(wear_tier_override)
        built.append(
            build_material_from_spec(
                ms,
                default_wear_tier=default_tier,
                custom_texture_dir=custom_texture_dir,
                assign_to_objects=True,
            )
        )

    return {
        "status": "ok",
        "project_name": spec_doc.get("project_name", "Untitled"),
        "default_wear_tier": default_tier,
        "optical_tier": optical_tier,
        "engine": engine_info,
        "color_management": {k: getattr(vs,k) for k in ("view_transform","look","exposure","gamma")},
        "built_count": len(built),
        "material_count": len(built),
        "materials": built,
        "skill_origin": _get_origin_meta_safe(),
    }


def _get_origin_meta_safe() -> dict:
    try:
        from .pbr_core import get_official_origin_meta
    except ImportError:
        from pbr_core import get_official_origin_meta
    return get_official_origin_meta()


def _cli_main() -> None:
    try:
        from .pbr_core import print_official_banner
    except ImportError:
        from pbr_core import print_official_banner
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Blender 5.2.1 Cycles Multi-Layer PBR materials from material_spec.json")
    parser.add_argument("--spec", required=True, help="Path to material_spec.json")
    parser.add_argument("--wear-tier", type=int, default=None, choices=[0, 1, 2, 3], help="Optional global wear tier override")
    parser.add_argument("--custom-textures", default=None, help="Optional extra custom texture folder")
    parser.add_argument("--save-blend", default=None, help="Optional path to save updated .blend")
    args = parser.parse_args(argv)

    print_official_banner()
    if args.save_blend and Path(args.save_blend).exists():
        raise FileExistsError("Choose a fresh output .blend path")
    res = build_materials_from_json(args.spec, wear_tier_override=args.wear_tier, custom_texture_dir=args.custom_textures)
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save_blend).resolve()))
        res["saved_blend"] = str(Path(args.save_blend).resolve())
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()
