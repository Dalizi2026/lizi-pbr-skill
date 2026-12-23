"""23 Reusable Blender 5.2.1 LTS Cycles ShaderNodeGroup Factories (v2.1.0).

Node Groups Provided (23 canonical + `NG_CarbonWeave` alias):
1.  `NG_CAD_Curvature_AO_Mask`      — Shared Bevel dot-product curvature + Convex/Concave AO + Noise breakup + Razor-thin Chip Primer Border + Raw Convex Edge
2.  `NG_AntiTile_NoiseBlend`        — 3-layer high-contrast procedural noise opacity anti-tiling
3.  `NG_AntiTile_VoronoiUV`         — Stochastic Voronoi UV offset/rotation + noise edge-warp anti-tiling
4.  `NG_Triplanar_Normal_Reorient`  — True 3-axis whiteout tangent-normal reorientation (ZERO Box->NormalMap bug!)
5.  `NG_DualNormal_MetalFlakes`     — 3D Voronoi micro-flake base-normal perturbation + Normalize + sparkle mask
6.  `NG_ThinFilm_Angle_NM`          — Camera-Z / Facing angle remapped safely into raw nanometers (150..550 nm)
7.  `NG_Dispersion_Glass_RGB`       — Energy-conserving 6-band Cauchy spectral ShaderNodeBsdfGlass prism (per-wavelength Fresnel + TIR!)
8.  `NG_Parallax_Depth`             — 3-slice camera-incoming UV parallax depth offsets for amber/jade/malachite
9.  `NG_Aniso_Radial_Brushed`       — Blender 5.2.1 native TexGabor + RadialTiling + Radial Tangent brushed generator
10. `NG_Surface_Dust_Layer`         — Gravity Normal.Z + 5.2.1 Raycast (+0.001 bias) + Crevice AO + zero-spec Diffuse dust
11. `NG_Spatial_Hotspot_Mask`       — Organic 3D domain-warped ellipsoid + Normal.Z + Z-band spatial wear hotspot mask
12. `NG_CarbonWeave_Clearcoat`      — 2x2 diagonal twill carbon weave UNDER strictly glass-flat unconnected Coat Normal (alias: `NG_CarbonWeave`)
13. `NG_OpticalLens_AR`             — Obsidian light-trap pupil (0.002) + clean emerald/sapphire optical AR glass (zero 607nm pink trap!)
14. `NG_TranslucentAgate`           — Domain-warped chalcedony cabochon surface + VolumeScatter/VolumeAbsorption silica depth
15. `NG_AcousticMesh`               — Exact mathematical orthogonal interlaced speaker mesh (zero wavy organic linen!)
16. `NG_BeadBlastedMetal`           — Uniform 0.20mm isotropic bead-blasted F82 metal sparkle (zero low-freq cloudy noise!)
17. `NG_LeatherGrain_Soft`          — Soft full-grain leather with continuous warped interlocking skin creases & decoupled macro color/roughness (`0.14 mm`)
18. `NG_VulcanizedRubber`           — Carbon-black (`0.012`) micro-stipple tire/grip rubber with crevice AO (`Spec 0.22`)
19. `NG_NaturalMarble_Stratified`   — 2-stage domain-warped stratified mineral marble flow (zero Voronoi polygons!)
20. `NG_KilnCeramic_Speckled`       — Multi-scale discrete circular iron speckles + soft vertical kiln glaze transition
21. `NG_CrushedVelvet`              — Macro/meso brushed-nap crushed velvet with AO-gated deep folds, controlled grazing flop & microfiber pile
22. `NG_LeatherGrain_Embossed`      — Industrial embossed leatherette (camera vulcanite/audio/steering) with scale-coupled warp + rounded DISTANCE_TO_EDGE (`0.11 mm`)
23. `NG_LeatherGrain_Smooth`        — Straps, watch bands, belts & bridle/vegetable-tanned/nappa leather with fine micro-grain/pores, waxy pull-up & `0.075 mm` relief
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import bpy

try:
    from .pbr_core import (
        add_bump,
        add_map_range,
        add_mix,
        add_node,
        mix_sockets,
        sock_by_id,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pbr_core import (
        add_bump,
        add_map_range,
        add_mix,
        add_node,
        mix_sockets,
        sock_by_id,
    )


NODEGROUP_VERSION = "2.1.0"

# Exact energy-conserving 6-band physical Cauchy dispersion spectrum:
#   sum_R = 0.50 + 0.35 + 0.00 + 0.00 + 0.00 + 0.15 = 1.00
#   sum_G = 0.00 + 0.35 + 0.45 + 0.20 + 0.00 + 0.00 = 1.00
#   sum_B = 0.00 + 0.00 + 0.00 + 0.25 + 0.55 + 0.20 = 1.00
CAUCHY_6BAND_SPEC: tuple[tuple[str, int, float, tuple[float, float, float]], ...] = (
    ("656nm_Red", 656, -0.30, (0.50, 0.00, 0.00)),
    ("588nm_Yellow", 588, 0.00, (0.35, 0.35, 0.00)),
    ("532nm_Green", 532, 0.33, (0.00, 0.45, 0.00)),
    ("486nm_Cyan", 486, 0.70, (0.00, 0.20, 0.25)),
    ("450nm_Blue", 450, 1.06, (0.00, 0.00, 0.55)),
    ("420nm_Violet", 420, 1.43, (0.15, 0.00, 0.20)),
)


def _new_group(name: str, force_rebuild: bool = False) -> tuple[bpy.types.ShaderNodeTree, bool]:
    existing = bpy.data.node_groups.get(name)
    if existing is not None:
        if not force_rebuild:
            return existing, False
        existing.nodes.clear()
        for item in list(existing.interface.items_tree):
            existing.interface.remove(item)
        ng = existing
    else:
        ng = bpy.data.node_groups.new(name=name, type="ShaderNodeTree")
    ng.use_fake_user = True
    return ng, True


def _add_socket(
    ng: bpy.types.ShaderNodeTree,
    name: str,
    in_out: str,
    socket_type: str,
    default: Any = None,
    min_val: Optional[float] = None,
    max_val: Optional[float] = None,
) -> Any:
    sock = ng.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    if default is not None and hasattr(sock, "default_value"):
        sock.default_value = default
    if min_val is not None and hasattr(sock, "min_value"):
        sock.min_value = float(min_val)
    if max_val is not None and hasattr(sock, "max_value"):
        sock.max_value = float(max_val)
    return sock


def _resolve_normal_or_geom(
    ng: bpy.types.ShaderNodeTree,
    normal_in_sock: Any,
    geom_normal_sock: Any,
    loc: tuple[float, float] = (-760, 220),
    prefix: str = "NrmGuard",
) -> Any:
    """Guard against unlinked NodeGroupInput Normal=(0,0,0) corrupting Bevel/Fresnel/LayerWeight.

    Returns `normal_in_sock` (normalized) if LENGTH > 0.001, else `geom_normal_sock`.
    """
    n_len = add_node(ng, "ShaderNodeVectorMath", (loc[0], loc[1] - 40), f"{prefix}_Len")
    n_len.operation = "LENGTH"
    ng.links.new(normal_in_sock, sock_by_id(n_len.inputs, "Vector"))

    has_n = add_node(ng, "ShaderNodeMath", (loc[0] + 150, loc[1] - 40), f"{prefix}_Valid")
    has_n.operation = "GREATER_THAN"
    sock_by_id(has_n.inputs, "Value_001").default_value = 0.001
    ng.links.new(sock_by_id(n_len.outputs, "Value"), sock_by_id(has_n.inputs, "Value"))

    pick = add_mix(ng, "VECTOR", factor=0.0, loc=(loc[0] + 300, loc[1]), label=f"{prefix}_Pick")
    fn, an, bn, rn = mix_sockets(pick)
    ng.links.new(sock_by_id(has_n.outputs, "Value"), fn)
    ng.links.new(geom_normal_sock, an)
    ng.links.new(normal_in_sock, bn)

    norm = add_node(ng, "ShaderNodeVectorMath", (loc[0] + 460, loc[1]), f"{prefix}_Norm")
    norm.operation = "NORMALIZE"
    ng.links.new(rn, sock_by_id(norm.inputs, "Vector"))
    return sock_by_id(norm.outputs, "Vector")


# ---------------------------------------------------------------------------
# 1. NG_CAD_Curvature_AO_Mask
# ---------------------------------------------------------------------------

def _build_cad_curvature_ao_mask(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Bevel Radius", "INPUT", "NodeSocketFloat", 0.0008, 0.0, 0.1)
    _add_socket(ng, "Convex AO Distance", "INPUT", "NodeSocketFloat", 0.003, 0.0001, 0.05)
    _add_socket(ng, "Concave AO Distance", "INPUT", "NodeSocketFloat", 0.015, 0.0001, 2.0)
    _add_socket(ng, "Breakup Scale", "INPUT", "NodeSocketFloat", 12.0, 0.01, 5000.0)
    _add_socket(ng, "Breakup Strength", "INPUT", "NodeSocketFloat", 0.68, 0.0, 1.0)
    _add_socket(ng, "External Grunge", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)
    _add_socket(ng, "Edge Threshold", "INPUT", "NodeSocketFloat", 0.975, 0.0, 0.9999)
    _add_socket(ng, "Chip Sharpness", "INPUT", "NodeSocketFloat", 0.80, 0.0, 1.0)
    _add_socket(ng, "Wear Strength", "INPUT", "NodeSocketFloat", 1.0, 0.0, 2.0)
    _add_socket(ng, "Base Normal", "INPUT", "NodeSocketVector")

    _add_socket(ng, "Bevel Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Convex Wear Mask", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Concave Crevice Mask", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Combined Edge Mask", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Wear Bump Height", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Chip Primer Border", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Raw Convex Edge", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1280, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (1120, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-1080, 340), "Geometry")
    tc = add_node(ng, "ShaderNodeTexCoord", (-1080, -340), "TexCoord")

    # CRITICAL FIX #1: Never feed unlinked GroupInput (0,0,0) into ShaderNodeBevel.Normal!
    resolved_n = _resolve_normal_or_geom(
        ng, gin.outputs["Base Normal"], sock_by_id(geom.outputs, "Normal"),
        loc=(-980, 180), prefix="BevelNrm",
    )

    # Shared single Bevel node (serves both rounded normal & CAD-safe curvature dot product)
    bevel = add_node(ng, "ShaderNodeBevel", (-440, 180), "Shared_Bevel")
    bevel.samples = 4
    ng.links.new(gin.outputs["Bevel Radius"], sock_by_id(bevel.inputs, "Radius"))
    ng.links.new(resolved_n, sock_by_id(bevel.inputs, "Normal"))

    dot = add_node(ng, "ShaderNodeVectorMath", (-240, 280), "Curvature_Dot")
    dot.operation = "DOT_PRODUCT"
    ng.links.new(resolved_n, sock_by_id(dot.inputs, "Vector"))
    ng.links.new(sock_by_id(bevel.outputs, "Normal"), sock_by_id(dot.inputs, "Vector_001"))

    edge_map = add_map_range(ng, 0.975, 1.0, 1.0, 0.0, "SMOOTHERSTEP", True, (-40, 280), "Edge_Threshold_Map")
    ng.links.new(sock_by_id(dot.outputs, "Value"), sock_by_id(edge_map.inputs, "Value"))
    ng.links.new(gin.outputs["Edge Threshold"], sock_by_id(edge_map.inputs, "From Min"))

    # Independent Convex AO (tight edge-only reach — prevents thin-wall punch-through!)
    ao_in = add_node(ng, "ShaderNodeAmbientOcclusion", (-640, -20), "AO_Convex_Inside")
    ao_in.samples = 8
    ao_in.inside = True
    ao_in.only_local = True
    ng.links.new(gin.outputs["Convex AO Distance"], sock_by_id(ao_in.inputs, "Distance"))
    ng.links.new(resolved_n, sock_by_id(ao_in.inputs, "Normal"))

    # Strict upper cutoff 0.94 guarantees flat faces stay pure 0.0 black while isolating convex corners
    ao_in_inv = add_map_range(ng, 0.50, 0.94, 1.0, 0.0, "SMOOTHERSTEP", True, (-380, -20), "AO_Convex_Inv")
    ng.links.new(sock_by_id(ao_in.outputs, "AO"), sock_by_id(ao_in_inv.inputs, "Value"))

    # Independent Concave AO (wide structural crevice reach for recessed vents, panel gaps & bolt bases!)
    ao_out = add_node(ng, "ShaderNodeAmbientOcclusion", (-640, -180), "AO_Concave_Outside")
    ao_out.samples = 8
    ao_out.inside = False
    ao_out.only_local = False
    ng.links.new(gin.outputs["Concave AO Distance"], sock_by_id(ao_out.inputs, "Distance"))
    ng.links.new(resolved_n, sock_by_id(ao_out.inputs, "Normal"))

    ao_out_inv = add_map_range(ng, 0.25, 0.96, 1.0, 0.0, "SMOOTHERSTEP", True, (-380, -180), "AO_Concave_Inv")
    ng.links.new(sock_by_id(ao_out.outputs, "AO"), sock_by_id(ao_out_inv.inputs, "Value"))

    # Medium-scale coherent organic fracture blobs (kills bubbly high-frequency salt-and-pepper static!)
    noise = add_node(ng, "ShaderNodeTexNoise", (-780, -380), "Breakup_Noise")
    noise.noise_type = "FBM"
    sock_by_id(noise.inputs, "Detail").default_value = 4.5
    sock_by_id(noise.inputs, "Roughness").default_value = 0.45
    sock_by_id(noise.inputs, "Distortion").default_value = 0.45
    ng.links.new(sock_by_id(tc.outputs, "Object"), sock_by_id(noise.inputs, "Vector"))
    ng.links.new(gin.outputs["Breakup Scale"], sock_by_id(noise.inputs, "Scale"))

    noise_clamp = add_map_range(ng, 0.24, 0.72, 0.0, 1.0, "SMOOTHERSTEP", True, (-540, -380), "Breakup_Clamp")
    ng.links.new(sock_by_id(noise.outputs, "Fac"), sock_by_id(noise_clamp.inputs, "Value"))

    mul_grunge = add_node(ng, "ShaderNodeMath", (-320, -380), "Breakup_x_Grunge")
    mul_grunge.operation = "MULTIPLY"
    mul_grunge.use_clamp = True
    ng.links.new(sock_by_id(noise_clamp.outputs, "Result"), sock_by_id(mul_grunge.inputs, "Value"))
    ng.links.new(gin.outputs["External Grunge"], sock_by_id(mul_grunge.inputs, "Value_001"))

    breakup_mix = add_mix(ng, "FLOAT", factor=0.68, loc=(-100, -360), label="Breakup_Mix")
    fac_s, a_s, b_s, r_s = mix_sockets(breakup_mix)
    a_s.default_value = 1.0
    ng.links.new(gin.outputs["Breakup Strength"], fac_s)
    ng.links.new(sock_by_id(mul_grunge.outputs, "Value"), b_s)

    # Combine Convex Edge via MAXIMUM(Convex_Only_Edge, AO_Convex_Inv * 0.85) so chamfered CAD bevels pop cleanly
    # while deep concave crevices stay suppressed and smooth flat/cylindrical walls stay pure 0.0!
    conc_supp = add_map_range(ng, 0.25, 0.85, 1.0, 0.15, "SMOOTHERSTEP", True, (-140, 180), "Convex_Suppress_Concave")
    ng.links.new(sock_by_id(ao_out_inv.outputs, "Result"), sock_by_id(conc_supp.inputs, "Value"))

    edge_convex = add_node(ng, "ShaderNodeMath", (10, 240), "Edge_Convex_Only")
    edge_convex.operation = "MULTIPLY"
    edge_convex.use_clamp = True
    ng.links.new(sock_by_id(edge_map.outputs, "Result"), sock_by_id(edge_convex.inputs, "Value"))
    ng.links.new(sock_by_id(conc_supp.outputs, "Result"), sock_by_id(edge_convex.inputs, "Value_001"))

    ao_scaled = add_node(ng, "ShaderNodeMath", (-140, 20), "AO_Convex_085")
    ao_scaled.operation = "MULTIPLY"
    sock_by_id(ao_scaled.inputs, "Value_001").default_value = 0.85
    ng.links.new(sock_by_id(ao_in_inv.outputs, "Result"), sock_by_id(ao_scaled.inputs, "Value"))

    conv_geo = add_node(ng, "ShaderNodeMath", (160, 160), "Edge_Max_ConvexAO")
    conv_geo.operation = "MAXIMUM"
    conv_geo.use_clamp = True
    ng.links.new(sock_by_id(edge_convex.outputs, "Value"), sock_by_id(conv_geo.inputs, "Value"))
    ng.links.new(sock_by_id(ao_scaled.outputs, "Value"), sock_by_id(conv_geo.inputs, "Value_001"))

    conv_brk = add_node(ng, "ShaderNodeMath", (300, 160), "Convex_x_Breakup")
    conv_brk.operation = "MULTIPLY"
    ng.links.new(sock_by_id(conv_geo.outputs, "Value"), sock_by_id(conv_brk.inputs, "Value"))
    ng.links.new(r_s, sock_by_id(conv_brk.inputs, "Value_001"))

    conv_str = add_node(ng, "ShaderNodeMath", (480, 160), "Convex_x_Strength")
    conv_str.operation = "MULTIPLY"
    conv_str.use_clamp = True
    ng.links.new(sock_by_id(conv_brk.outputs, "Value"), sock_by_id(conv_str.inputs, "Value"))
    ng.links.new(gin.outputs["Wear Strength"], sock_by_id(conv_str.inputs, "Value_001"))

    # Razor-crisp binary-edged paint-chipping cliff (v1.3):
    # At Chip Sharpness >= 0.70 -> exact 0.03-wide LINEAR cliff (0.485..0.515), ZERO airbrushed silver smudges!
    chip_hw = add_map_range(ng, 0.0, 0.70, 0.22, 0.015, "LINEAR", True, (300, 380), "Chip_HalfWidth")
    ng.links.new(gin.outputs["Chip Sharpness"], sock_by_id(chip_hw.inputs, "Value"))

    chip_lo = add_node(ng, "ShaderNodeMath", (500, 420), "Chip_FromMin")
    chip_lo.operation = "SUBTRACT"
    chip_lo.use_clamp = True
    sock_by_id(chip_lo.inputs, "Value").default_value = 0.50
    ng.links.new(sock_by_id(chip_hw.outputs, "Result"), sock_by_id(chip_lo.inputs, "Value_001"))

    chip_hi = add_node(ng, "ShaderNodeMath", (500, 300), "Chip_FromMax")
    chip_hi.operation = "ADD"
    chip_hi.use_clamp = True
    sock_by_id(chip_hi.inputs, "Value").default_value = 0.50
    ng.links.new(sock_by_id(chip_hw.outputs, "Result"), sock_by_id(chip_hi.inputs, "Value_001"))

    conv_clean = add_map_range(ng, 0.485, 0.515, 0.0, 1.0, "LINEAR", True, (720, 160), "Convex_Clean_Mask")
    ng.links.new(sock_by_id(conv_str.outputs, "Value"), sock_by_id(conv_clean.inputs, "Value"))
    ng.links.new(sock_by_id(chip_lo.outputs, "Value"), sock_by_id(conv_clean.inputs, "From Min"))
    ng.links.new(sock_by_id(chip_hi.outputs, "Value"), sock_by_id(conv_clean.inputs, "From Max"))

    # Concave crevice mask = AO_Concave * Breakup * Wear Strength
    conc_brk = add_node(ng, "ShaderNodeMath", (260, -180), "Concave_x_Breakup")
    conc_brk.operation = "MULTIPLY"
    ng.links.new(sock_by_id(ao_out_inv.outputs, "Result"), sock_by_id(conc_brk.inputs, "Value"))
    ng.links.new(r_s, sock_by_id(conc_brk.inputs, "Value_001"))

    conc_str = add_node(ng, "ShaderNodeMath", (480, -180), "Concave_x_Strength")
    conc_str.operation = "MULTIPLY"
    conc_str.use_clamp = True
    ng.links.new(sock_by_id(conc_brk.outputs, "Value"), sock_by_id(conc_str.inputs, "Value"))
    ng.links.new(gin.outputs["Wear Strength"], sock_by_id(conc_str.inputs, "Value_001"))

    # Physical paint-thickness bump height: 1.0 - Convex Wear Mask (intact paint HIGHER, exposed metal LOWER!)
    bump_h = add_node(ng, "ShaderNodeMath", (860, -40), "Inward_Chip_Height")
    bump_h.operation = "SUBTRACT"
    bump_h.use_clamp = True
    sock_by_id(bump_h.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(conv_clean.outputs, "Result"), sock_by_id(bump_h.inputs, "Value_001"))

    # v1.3: Razor-thin crisp primer lip ONLY along the 0.485..0.515 cliff:
    # (4 * m * (1 - m))^4 clamped <= 0.35 — ZERO wide outer soot band across unchipped bevels!
    b_m1m = add_node(ng, "ShaderNodeMath", (840, 260), "Chip_Border_M1M")
    b_m1m.operation = "MULTIPLY"
    ng.links.new(sock_by_id(conv_clean.outputs, "Result"), sock_by_id(b_m1m.inputs, "Value"))
    ng.links.new(sock_by_id(bump_h.outputs, "Value"), sock_by_id(b_m1m.inputs, "Value_001"))

    b_4x = add_node(ng, "ShaderNodeMath", (940, 260), "Chip_Border_4x")
    b_4x.operation = "MULTIPLY"
    b_4x.use_clamp = True
    ng.links.new(sock_by_id(b_m1m.outputs, "Value"), sock_by_id(b_4x.inputs, "Value"))
    sock_by_id(b_4x.inputs, "Value_001").default_value = 4.0

    b_pow4 = add_node(ng, "ShaderNodeMath", (1020, 260), "Chip_Border_Pow4")
    b_pow4.operation = "POWER"
    b_pow4.use_clamp = True
    ng.links.new(sock_by_id(b_4x.outputs, "Value"), sock_by_id(b_pow4.inputs, "Value"))
    sock_by_id(b_pow4.inputs, "Value_001").default_value = 4.0

    chip_border = add_node(ng, "ShaderNodeMath", (1040, 120), "Chip_Primer_Border")
    chip_border.operation = "MULTIPLY"
    chip_border.use_clamp = True
    ng.links.new(sock_by_id(b_pow4.outputs, "Value"), sock_by_id(chip_border.inputs, "Value"))
    sock_by_id(chip_border.inputs, "Value_001").default_value = 0.35

    ng.links.new(sock_by_id(bevel.outputs, "Normal"), gout.inputs["Bevel Normal"])
    ng.links.new(sock_by_id(conv_clean.outputs, "Result"), gout.inputs["Convex Wear Mask"])
    ng.links.new(sock_by_id(conc_str.outputs, "Value"), gout.inputs["Concave Crevice Mask"])
    ng.links.new(sock_by_id(edge_map.outputs, "Result"), gout.inputs["Combined Edge Mask"])
    ng.links.new(sock_by_id(bump_h.outputs, "Value"), gout.inputs["Wear Bump Height"])
    ng.links.new(sock_by_id(chip_border.outputs, "Value"), gout.inputs["Chip Primer Border"])
    ng.links.new(sock_by_id(conv_geo.outputs, "Value"), gout.inputs["Raw Convex Edge"])


# ---------------------------------------------------------------------------
# 2. NG_AntiTile_NoiseBlend
# ---------------------------------------------------------------------------

def _build_antitile_noise_blend(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Color A", "INPUT", "NodeSocketColor", (0.5, 0.5, 0.5, 1.0))
    _add_socket(ng, "Color B", "INPUT", "NodeSocketColor", (0.5, 0.5, 0.5, 1.0))
    _add_socket(ng, "Color C", "INPUT", "NodeSocketColor", (0.5, 0.5, 0.5, 1.0))
    _add_socket(ng, "Mask Scale", "INPUT", "NodeSocketFloat", 3.5, 0.01, 1000.0)
    _add_socket(ng, "Contrast", "INPUT", "NodeSocketFloat", 4.0, 0.1, 30.0)
    _add_socket(ng, "Use Third Layer", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)

    _add_socket(ng, "Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Value", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Mask AB", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-880, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (740, 0), "Group_Out")

    # Compute half-window = 0.5 / Contrast around 0.5
    inv_c = add_node(ng, "ShaderNodeMath", (-620, 260), "Half_Window")
    inv_c.operation = "DIVIDE"
    sock_by_id(inv_c.inputs, "Value").default_value = 0.5
    ng.links.new(gin.outputs["Contrast"], sock_by_id(inv_c.inputs, "Value_001"))

    lo = add_node(ng, "ShaderNodeMath", (-420, 320), "From_Min")
    lo.operation = "SUBTRACT"
    lo.use_clamp = True
    sock_by_id(lo.inputs, "Value").default_value = 0.5
    ng.links.new(sock_by_id(inv_c.outputs, "Value"), sock_by_id(lo.inputs, "Value_001"))

    hi = add_node(ng, "ShaderNodeMath", (-420, 180), "From_Max")
    hi.operation = "ADD"
    hi.use_clamp = True
    sock_by_id(hi.inputs, "Value").default_value = 0.5
    ng.links.new(sock_by_id(inv_c.outputs, "Value"), sock_by_id(hi.inputs, "Value_001"))

    # Noise 1 (A <-> B)
    n1 = add_node(ng, "ShaderNodeTexNoise", (-600, 0), "Mask_Noise_1")
    sock_by_id(n1.inputs, "Detail").default_value = 5.0
    sock_by_id(n1.inputs, "Roughness").default_value = 0.55
    ng.links.new(gin.outputs["Vector"], sock_by_id(n1.inputs, "Vector"))
    ng.links.new(gin.outputs["Mask Scale"], sock_by_id(n1.inputs, "Scale"))

    m1 = add_map_range(ng, 0.35, 0.65, 0.0, 1.0, "SMOOTHERSTEP", True, (-200, 80), "Mask_1_Clamp")
    ng.links.new(sock_by_id(n1.outputs, "Fac"), sock_by_id(m1.inputs, "Value"))
    ng.links.new(sock_by_id(lo.outputs, "Value"), sock_by_id(m1.inputs, "From Min"))
    ng.links.new(sock_by_id(hi.outputs, "Value"), sock_by_id(m1.inputs, "From Max"))

    # Noise 2 (AB <-> C, shifted vector)
    shift = add_node(ng, "ShaderNodeVectorMath", (-660, -240), "Shift_Vec")
    shift.operation = "ADD"
    sock_by_id(shift.inputs, "Vector_001").default_value = (13.7, 29.3, 7.1)
    ng.links.new(gin.outputs["Vector"], sock_by_id(shift.inputs, "Vector"))

    n2 = add_node(ng, "ShaderNodeTexNoise", (-440, -240), "Mask_Noise_2")
    sock_by_id(n2.inputs, "Detail").default_value = 5.0
    sock_by_id(n2.inputs, "Roughness").default_value = 0.55
    ng.links.new(sock_by_id(shift.outputs, "Vector"), sock_by_id(n2.inputs, "Vector"))
    ng.links.new(gin.outputs["Mask Scale"], sock_by_id(n2.inputs, "Scale"))

    m2 = add_map_range(ng, 0.35, 0.65, 0.0, 1.0, "SMOOTHERSTEP", True, (-200, -200), "Mask_2_Clamp")
    ng.links.new(sock_by_id(n2.outputs, "Fac"), sock_by_id(m2.inputs, "Value"))
    ng.links.new(sock_by_id(lo.outputs, "Value"), sock_by_id(m2.inputs, "From Min"))
    ng.links.new(sock_by_id(hi.outputs, "Value"), sock_by_id(m2.inputs, "From Max"))

    m2_use = add_node(ng, "ShaderNodeMath", (20, -200), "Mask_2_Gate")
    m2_use.operation = "MULTIPLY"
    m2_use.use_clamp = True
    ng.links.new(sock_by_id(m2.outputs, "Result"), sock_by_id(m2_use.inputs, "Value"))
    ng.links.new(gin.outputs["Use Third Layer"], sock_by_id(m2_use.inputs, "Value_001"))

    mix_ab = add_mix(ng, "RGBA", "MIX", 0.5, True, False, (100, 120), "Mix_AB")
    f_ab, a_ab, b_ab, r_ab = mix_sockets(mix_ab)
    ng.links.new(sock_by_id(m1.outputs, "Result"), f_ab)
    ng.links.new(gin.outputs["Color A"], a_ab)
    ng.links.new(gin.outputs["Color B"], b_ab)

    mix_abc = add_mix(ng, "RGBA", "MIX", 0.5, True, False, (340, 40), "Mix_ABC")
    f_abc, a_abc, b_abc, r_abc = mix_sockets(mix_abc)
    ng.links.new(sock_by_id(m2_use.outputs, "Value"), f_abc)
    ng.links.new(r_ab, a_abc)
    ng.links.new(gin.outputs["Color C"], b_abc)

    bw = add_node(ng, "ShaderNodeRGBToBW", (540, -100), "To_Scalar")
    ng.links.new(r_abc, sock_by_id(bw.inputs, "Color"))

    ng.links.new(r_abc, gout.inputs["Color"])
    ng.links.new(sock_by_id(bw.outputs, "Val"), gout.inputs["Value"])
    ng.links.new(sock_by_id(m1.outputs, "Result"), gout.inputs["Mask AB"])


# ---------------------------------------------------------------------------
# 3. NG_AntiTile_VoronoiUV
# ---------------------------------------------------------------------------

def _build_antitile_voronoi_uv(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Cell Scale", "INPUT", "NodeSocketFloat", 4.0, 0.01, 500.0)
    _add_socket(ng, "Noise Warp", "INPUT", "NodeSocketFloat", 0.35, 0.0, 2.0)
    _add_socket(ng, "Random Rotate", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)
    _add_socket(ng, "Random Offset", "INPUT", "NodeSocketFloat", 1.0, 0.0, 5.0)

    _add_socket(ng, "Randomized UV", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Cell ID", "OUTPUT", "NodeSocketColor")

    gin = add_node(ng, "NodeGroupInput", (-960, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (760, 0), "Group_Out")

    # Organic edge-warp noise (breaks uniform procedural curvature outlines)
    warp_n = add_node(ng, "ShaderNodeTexNoise", (-700, -180), "Edge_Warp_Noise")
    sock_by_id(warp_n.inputs, "Detail").default_value = 3.0
    ng.links.new(gin.outputs["Vector"], sock_by_id(warp_n.inputs, "Vector"))
    ng.links.new(gin.outputs["Cell Scale"], sock_by_id(warp_n.inputs, "Scale"))

    warp_center = add_node(ng, "ShaderNodeVectorMath", (-480, -180), "Warp_Center")
    warp_center.operation = "SUBTRACT"
    sock_by_id(warp_center.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)
    ng.links.new(sock_by_id(warp_n.outputs, "Color"), sock_by_id(warp_center.inputs, "Vector"))

    warp_scale = add_node(ng, "ShaderNodeVectorMath", (-280, -180), "Warp_Scale")
    warp_scale.operation = "SCALE"
    ng.links.new(sock_by_id(warp_center.outputs, "Vector"), sock_by_id(warp_scale.inputs, "Vector"))
    ng.links.new(gin.outputs["Noise Warp"], sock_by_id(warp_scale.inputs, "Scale"))

    warped_vec = add_node(ng, "ShaderNodeVectorMath", (-80, -120), "Warped_Coords")
    warped_vec.operation = "ADD"
    ng.links.new(gin.outputs["Vector"], sock_by_id(warped_vec.inputs, "Vector"))
    ng.links.new(sock_by_id(warp_scale.outputs, "Vector"), sock_by_id(warped_vec.inputs, "Vector_001"))

    vor = add_node(ng, "ShaderNodeTexVoronoi", (120, -120), "Stochastic_Cells")
    vor.voronoi_dimensions = "2D"
    vor.feature = "F1"
    sock_by_id(vor.inputs, "Randomness").default_value = 0.85
    ng.links.new(sock_by_id(warped_vec.outputs, "Vector"), sock_by_id(vor.inputs, "Vector"))
    ng.links.new(gin.outputs["Cell Scale"], sock_by_id(vor.inputs, "Scale"))

    sep = add_node(ng, "ShaderNodeSeparateColor", (320, -160), "Cell_RGB")
    ng.links.new(sock_by_id(vor.outputs, "Color"), sock_by_id(sep.inputs, "Color"))

    # Per-cell Z rotation angle = Red * 2*pi * Random Rotate
    ang1 = add_node(ng, "ShaderNodeMath", (320, 40), "Angle_Rad")
    ang1.operation = "MULTIPLY"
    sock_by_id(ang1.inputs, "Value_001").default_value = 2.0 * math.pi
    ng.links.new(sock_by_id(sep.outputs, "Red"), sock_by_id(ang1.inputs, "Value"))

    ang2 = add_node(ng, "ShaderNodeMath", (480, 40), "Angle_Scaled")
    ang2.operation = "MULTIPLY"
    ng.links.new(sock_by_id(ang1.outputs, "Value"), sock_by_id(ang2.inputs, "Value"))
    ng.links.new(gin.outputs["Random Rotate"], sock_by_id(ang2.inputs, "Value_001"))

    rot = add_node(ng, "ShaderNodeVectorRotate", (480, 220), "Cell_Rotate_Z")
    rot.rotation_type = "Z_AXIS"
    ng.links.new(gin.outputs["Vector"], sock_by_id(rot.inputs, "Vector"))
    ng.links.new(sock_by_id(ang2.outputs, "Value"), sock_by_id(rot.inputs, "Angle"))

    # Per-cell XY offset = (Green, Blue, 0) * Random Offset
    comb_off = add_node(ng, "ShaderNodeCombineXYZ", (480, -180), "Cell_Offset_XY")
    ng.links.new(sock_by_id(sep.outputs, "Green"), sock_by_id(comb_off.inputs, "X"))
    ng.links.new(sock_by_id(sep.outputs, "Blue"), sock_by_id(comb_off.inputs, "Y"))

    scale_off = add_node(ng, "ShaderNodeVectorMath", (560, -40), "Offset_Scaled")
    scale_off.operation = "SCALE"
    ng.links.new(sock_by_id(comb_off.outputs, "Vector"), sock_by_id(scale_off.inputs, "Vector"))
    ng.links.new(gin.outputs["Random Offset"], sock_by_id(scale_off.inputs, "Scale"))

    final_uv = add_node(ng, "ShaderNodeVectorMath", (640, 140), "Final_Rand_UV")
    final_uv.operation = "ADD"
    ng.links.new(sock_by_id(rot.outputs, "Vector"), sock_by_id(final_uv.inputs, "Vector"))
    ng.links.new(sock_by_id(scale_off.outputs, "Vector"), sock_by_id(final_uv.inputs, "Vector_001"))

    ng.links.new(sock_by_id(final_uv.outputs, "Vector"), gout.inputs["Randomized UV"])
    ng.links.new(sock_by_id(vor.outputs, "Color"), gout.inputs["Cell ID"])


# ---------------------------------------------------------------------------
# 4. NG_Triplanar_Normal_Reorient (Critical Verifier Fix #1!)
# ---------------------------------------------------------------------------

def _build_triplanar_normal_reorient(ng: bpy.types.ShaderNodeTree) -> None:
    """True 3-axis whiteout normal reorientation for UV-less CAD geometry.
    Eliminates `TexImage(BOX) -> NormalMap(TANGENT)` Z-collapse corruption!
    """
    _add_socket(ng, "Normal X (YZ)", "INPUT", "NodeSocketColor", (0.5, 0.5, 1.0, 1.0))
    _add_socket(ng, "Normal Y (XZ)", "INPUT", "NodeSocketColor", (0.5, 0.5, 1.0, 1.0))
    _add_socket(ng, "Normal Z (XY)", "INPUT", "NodeSocketColor", (0.5, 0.5, 1.0, 1.0))
    _add_socket(ng, "Strength", "INPUT", "NodeSocketFloat", 1.0, 0.0, 5.0)
    _add_socket(ng, "Blend Sharpness", "INPUT", "NodeSocketFloat", 4.0, 1.0, 16.0)
    _add_socket(ng, "DirectX Flip Y", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)

    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1300, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (1100, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-1120, 420), "Geometry")
    n_sep = add_node(ng, "ShaderNodeSeparateXYZ", (-900, 420), "World_N_XYZ")
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(n_sep.inputs, "Vector"))

    # Compute normalized triplanar blend weights: pow(abs(N), Sharpness)
    n_abs = add_node(ng, "ShaderNodeVectorMath", (-900, 220), "Abs_Normal")
    n_abs.operation = "ABSOLUTE"
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(n_abs.inputs, "Vector"))

    abs_sep = add_node(ng, "ShaderNodeSeparateXYZ", (-700, 220), "Abs_N_XYZ")
    ng.links.new(sock_by_id(n_abs.outputs, "Vector"), sock_by_id(abs_sep.inputs, "Vector"))

    w_pows = []
    for i, ax in enumerate(("X", "Y", "Z")):
        pw = add_node(ng, "ShaderNodeMath", (-480, 320 - i * 100), f"Weight_Pow_{ax}")
        pw.operation = "POWER"
        ng.links.new(sock_by_id(abs_sep.outputs, ax), sock_by_id(pw.inputs, "Value"))
        ng.links.new(gin.outputs["Blend Sharpness"], sock_by_id(pw.inputs, "Value_001"))
        w_pows.append(pw)

    w_sum1 = add_node(ng, "ShaderNodeMath", (-280, 260), "Weight_Sum_XY")
    w_sum1.operation = "ADD"
    ng.links.new(sock_by_id(w_pows[0].outputs, "Value"), sock_by_id(w_sum1.inputs, "Value"))
    ng.links.new(sock_by_id(w_pows[1].outputs, "Value"), sock_by_id(w_sum1.inputs, "Value_001"))

    w_sum = add_node(ng, "ShaderNodeMath", (-100, 220), "Weight_Sum_XYZ")
    w_sum.operation = "ADD"
    ng.links.new(sock_by_id(w_sum1.outputs, "Value"), sock_by_id(w_sum.inputs, "Value"))
    ng.links.new(sock_by_id(w_pows[2].outputs, "Value"), sock_by_id(w_sum.inputs, "Value_001"))

    w_norm = []
    for i, ax in enumerate(("X", "Y", "Z")):
        dv = add_node(ng, "ShaderNodeMath", (100, 320 - i * 100), f"Weight_Norm_{ax}")
        dv.operation = "DIVIDE"
        ng.links.new(sock_by_id(w_pows[i].outputs, "Value"), sock_by_id(dv.inputs, "Value"))
        ng.links.new(sock_by_id(w_sum.outputs, "Value"), sock_by_id(dv.inputs, "Value_001"))
        w_norm.append(dv)

    # Y flip factor = 1 - 2 * DirectX_Flip_Y
    y_flip_2 = add_node(ng, "ShaderNodeMath", (-1020, -480), "DX_2x")
    y_flip_2.operation = "MULTIPLY"
    sock_by_id(y_flip_2.inputs, "Value_001").default_value = 2.0
    ng.links.new(gin.outputs["DirectX Flip Y"], sock_by_id(y_flip_2.inputs, "Value"))

    y_sign = add_node(ng, "ShaderNodeMath", (-820, -480), "Green_Sign")
    y_sign.operation = "SUBTRACT"
    sock_by_id(y_sign.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(y_flip_2.outputs, "Value"), sock_by_id(y_sign.inputs, "Value_001"))

    def decode_tangent_delta(col_sock: Any, tag: str, y_off: float):
        """Decode [0..1] RGB normal -> scaled tangent perturbation (dx, dy)."""
        sep = add_node(ng, "ShaderNodeSeparateColor", (-1020, y_off), f"Sep_{tag}")
        ng.links.new(col_sock, sock_by_id(sep.inputs, "Color"))

        # dx = (R * 2 - 1) * Strength
        dx_m = add_map_range(ng, 0.0, 1.0, -1.0, 1.0, "LINEAR", False, (-820, y_off + 40), f"Dec_X_{tag}")
        ng.links.new(sock_by_id(sep.outputs, "Red"), sock_by_id(dx_m.inputs, "Value"))
        dx_s = add_node(ng, "ShaderNodeMath", (-620, y_off + 40), f"Str_X_{tag}")
        dx_s.operation = "MULTIPLY"
        ng.links.new(sock_by_id(dx_m.outputs, "Result"), sock_by_id(dx_s.inputs, "Value"))
        ng.links.new(gin.outputs["Strength"], sock_by_id(dx_s.inputs, "Value_001"))

        # dy = (G * 2 - 1) * Green_Sign * Strength
        dy_m = add_map_range(ng, 0.0, 1.0, -1.0, 1.0, "LINEAR", False, (-820, y_off - 60), f"Dec_Y_{tag}")
        ng.links.new(sock_by_id(sep.outputs, "Green"), sock_by_id(dy_m.inputs, "Value"))
        dy_f = add_node(ng, "ShaderNodeMath", (-620, y_off - 60), f"Flip_Y_{tag}")
        dy_f.operation = "MULTIPLY"
        ng.links.new(sock_by_id(dy_m.outputs, "Result"), sock_by_id(dy_f.inputs, "Value"))
        ng.links.new(sock_by_id(y_sign.outputs, "Value"), sock_by_id(dy_f.inputs, "Value_001"))
        dy_s = add_node(ng, "ShaderNodeMath", (-420, y_off - 60), f"Str_Y_{tag}")
        dy_s.operation = "MULTIPLY"
        ng.links.new(sock_by_id(dy_f.outputs, "Value"), sock_by_id(dy_s.inputs, "Value"))
        ng.links.new(gin.outputs["Strength"], sock_by_id(dy_s.inputs, "Value_001"))
        return sock_by_id(dx_s.outputs, "Value"), sock_by_id(dy_s.outputs, "Value")

    dx_x, dy_x = decode_tangent_delta(gin.outputs["Normal X (YZ)"], "X", -40)
    dx_y, dy_y = decode_tangent_delta(gin.outputs["Normal Y (XZ)"], "Y", -220)
    dx_z, dy_z = decode_tangent_delta(gin.outputs["Normal Z (XY)"], "Z", -400)

    # Whiteout reorientation per axis:
    # X-axis (YZ plane): (Nx, Ny + dx_x, Nz + dy_x)
    # Y-axis (XZ plane): (Nx + dx_y, Ny, Nz + dy_y)
    # Z-axis (XY plane): (Nx + dx_z, Ny + dy_z, Nz)
    def reorient_vec(ax: str, d1: Any, d2: Any, y_off: float, weight_sock: Any):
        c1 = add_node(ng, "ShaderNodeMath", (-160, y_off + 30), f"Add1_{ax}")
        c1.operation = "ADD"
        c2 = add_node(ng, "ShaderNodeMath", (-160, y_off - 50), f"Add2_{ax}")
        c2.operation = "ADD"
        comb = add_node(ng, "ShaderNodeCombineXYZ", (60, y_off), f"Reor_{ax}")
        if ax == "X":
            ng.links.new(sock_by_id(n_sep.outputs, "Y"), sock_by_id(c1.inputs, "Value"))
            ng.links.new(d1, sock_by_id(c1.inputs, "Value_001"))
            ng.links.new(sock_by_id(n_sep.outputs, "Z"), sock_by_id(c2.inputs, "Value"))
            ng.links.new(d2, sock_by_id(c2.inputs, "Value_001"))
            ng.links.new(sock_by_id(n_sep.outputs, "X"), sock_by_id(comb.inputs, "X"))
            ng.links.new(sock_by_id(c1.outputs, "Value"), sock_by_id(comb.inputs, "Y"))
            ng.links.new(sock_by_id(c2.outputs, "Value"), sock_by_id(comb.inputs, "Z"))
        elif ax == "Y":
            ng.links.new(sock_by_id(n_sep.outputs, "X"), sock_by_id(c1.inputs, "Value"))
            ng.links.new(d1, sock_by_id(c1.inputs, "Value_001"))
            ng.links.new(sock_by_id(n_sep.outputs, "Z"), sock_by_id(c2.inputs, "Value"))
            ng.links.new(d2, sock_by_id(c2.inputs, "Value_001"))
            ng.links.new(sock_by_id(c1.outputs, "Value"), sock_by_id(comb.inputs, "X"))
            ng.links.new(sock_by_id(n_sep.outputs, "Y"), sock_by_id(comb.inputs, "Y"))
            ng.links.new(sock_by_id(c2.outputs, "Value"), sock_by_id(comb.inputs, "Z"))
        else:
            ng.links.new(sock_by_id(n_sep.outputs, "X"), sock_by_id(c1.inputs, "Value"))
            ng.links.new(d1, sock_by_id(c1.inputs, "Value_001"))
            ng.links.new(sock_by_id(n_sep.outputs, "Y"), sock_by_id(c2.inputs, "Value"))
            ng.links.new(d2, sock_by_id(c2.inputs, "Value_001"))
            ng.links.new(sock_by_id(c1.outputs, "Value"), sock_by_id(comb.inputs, "X"))
            ng.links.new(sock_by_id(c2.outputs, "Value"), sock_by_id(comb.inputs, "Y"))
            ng.links.new(sock_by_id(n_sep.outputs, "Z"), sock_by_id(comb.inputs, "Z"))

        sc = add_node(ng, "ShaderNodeVectorMath", (280, y_off), f"Weighted_{ax}")
        sc.operation = "SCALE"
        ng.links.new(sock_by_id(comb.outputs, "Vector"), sock_by_id(sc.inputs, "Vector"))
        ng.links.new(weight_sock, sock_by_id(sc.inputs, "Scale"))
        return sock_by_id(sc.outputs, "Vector")

    vx = reorient_vec("X", dx_x, dy_x, -40, sock_by_id(w_norm[0].outputs, "Value"))
    vy = reorient_vec("Y", dx_y, dy_y, -220, sock_by_id(w_norm[1].outputs, "Value"))
    vz = reorient_vec("Z", dx_z, dy_z, -400, sock_by_id(w_norm[2].outputs, "Value"))

    sum_xy = add_node(ng, "ShaderNodeVectorMath", (520, -120), "Sum_XY")
    sum_xy.operation = "ADD"
    ng.links.new(vx, sock_by_id(sum_xy.inputs, "Vector"))
    ng.links.new(vy, sock_by_id(sum_xy.inputs, "Vector_001"))

    sum_xyz = add_node(ng, "ShaderNodeVectorMath", (700, -160), "Sum_XYZ")
    sum_xyz.operation = "ADD"
    ng.links.new(sock_by_id(sum_xy.outputs, "Vector"), sock_by_id(sum_xyz.inputs, "Vector"))
    ng.links.new(vz, sock_by_id(sum_xyz.inputs, "Vector_001"))

    norm_out = add_node(ng, "ShaderNodeVectorMath", (880, -160), "Normalize_Final")
    norm_out.operation = "NORMALIZE"
    ng.links.new(sock_by_id(sum_xyz.outputs, "Vector"), sock_by_id(norm_out.inputs, "Vector"))

    ng.links.new(sock_by_id(norm_out.outputs, "Vector"), gout.inputs["Normal"])


def wire_triplanar_normal_map(
    nt: Any,
    image: bpy.types.Image,
    object_coord_socket: Any,
    scale: float = 10.0,
    strength: float = 0.5,
    convention: str = "OPENGL",
    sharpness: float = 4.0,
    loc: tuple[float, float] = (0.0, 0.0),
    parent: Any = None,
) -> Any:
    """Helper wiring 3 FLAT axis-projected `ShaderNodeTexImage` nodes into `NG_Triplanar_Normal_Reorient`.

    100% immune to the `TexImage(BOX) -> NormalMap(TANGENT)` normal-corruption bug on UV-less CAD meshes!
    """
    ng = get_or_create_nodegroup("NG_Triplanar_Normal_Reorient")
    sep = add_node(nt, "ShaderNodeSeparateXYZ", (loc[0] - 520, loc[1]), "TriN_SepXYZ", parent=parent)
    nt.links.new(object_coord_socket, sock_by_id(sep.inputs, "Vector"))

    reor = add_node(nt, "ShaderNodeGroup", (loc[0] + 180, loc[1]), "Triplanar_Normal_Reorient", parent=parent)
    reor.node_tree = ng
    reor.inputs["Strength"].default_value = float(strength)
    reor.inputs["Blend Sharpness"].default_value = float(sharpness)
    reor.inputs["DirectX Flip Y"].default_value = 1.0 if convention.upper() == "DIRECTX" else 0.0

    projections = [
        ("X", "Y", "Z", "Normal X (YZ)", 180),
        ("Y", "X", "Z", "Normal Y (XZ)", 0),
        ("Z", "X", "Y", "Normal Z (XY)", -180),
    ]
    for tag, u_ax, v_ax, target_sock, dy in projections:
        comb = add_node(nt, "ShaderNodeCombineXYZ", (loc[0] - 320, loc[1] + dy), f"TriN_UV_{tag}", parent=parent)
        nt.links.new(sock_by_id(sep.outputs, u_ax), sock_by_id(comb.inputs, "X"))
        nt.links.new(sock_by_id(sep.outputs, v_ax), sock_by_id(comb.inputs, "Y"))

        sc = add_node(nt, "ShaderNodeVectorMath", (loc[0] - 160, loc[1] + dy), f"TriN_Scale_{tag}", parent=parent)
        sc.operation = "SCALE"
        sock_by_id(sc.inputs, "Scale").default_value = float(scale)
        nt.links.new(sock_by_id(comb.outputs, "Vector"), sock_by_id(sc.inputs, "Vector"))

        tex = add_node(nt, "ShaderNodeTexImage", (loc[0] - 10, loc[1] + dy), f"TriN_Img_{tag}", parent=parent)
        tex.image = image
        tex.projection = "FLAT"
        tex.interpolation = "Linear"
        nt.links.new(sock_by_id(sc.outputs, "Vector"), sock_by_id(tex.inputs, "Vector"))
        nt.links.new(sock_by_id(tex.outputs, "Color"), reor.inputs[target_sock])

    return reor.outputs["Normal"]


# ---------------------------------------------------------------------------
# 5. NG_DualNormal_MetalFlakes
# ---------------------------------------------------------------------------

def _build_dual_normal_metal_flakes(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Base Normal", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Flake Scale", "INPUT", "NodeSocketFloat", 6000.0, 10.0, 200000.0)
    _add_socket(ng, "Flake Strength", "INPUT", "NodeSocketFloat", 0.10, 0.0, 0.5)
    _add_socket(ng, "Sparkle Threshold", "INPUT", "NodeSocketFloat", 0.72, 0.0, 0.99)

    _add_socket(ng, "Flake Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Sparkle Mask", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Flake Color", "OUTPUT", "NodeSocketColor")

    gin = add_node(ng, "NodeGroupInput", (-840, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (620, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-620, 220), "Geometry")
    # Default Base Normal fallback: if input length is 0, use Geometry.Normal
    n_len = add_node(ng, "ShaderNodeVectorMath", (-420, 140), "Check_Base_Normal")
    n_len.operation = "LENGTH"
    ng.links.new(gin.outputs["Base Normal"], sock_by_id(n_len.inputs, "Vector"))

    has_n = add_node(ng, "ShaderNodeMath", (-240, 140), "Has_Base_Normal")
    has_n.operation = "GREATER_THAN"
    sock_by_id(has_n.inputs, "Value_001").default_value = 0.001
    ng.links.new(sock_by_id(n_len.outputs, "Value"), sock_by_id(has_n.inputs, "Value"))

    pick_n = add_mix(ng, "VECTOR", factor=0.0, loc=(-40, 180), label="Resolved_Base_Normal")
    fn, an, bn, rn = mix_sockets(pick_n)
    ng.links.new(sock_by_id(has_n.outputs, "Value"), fn)
    ng.links.new(sock_by_id(geom.outputs, "Normal"), an)
    ng.links.new(gin.outputs["Base Normal"], bn)

    vor = add_node(ng, "ShaderNodeTexVoronoi", (-540, -100), "Flake_Voronoi")
    vor.voronoi_dimensions = "3D"
    vor.feature = "F1"
    sock_by_id(vor.inputs, "Randomness").default_value = 1.0
    ng.links.new(gin.outputs["Vector"], sock_by_id(vor.inputs, "Vector"))
    ng.links.new(gin.outputs["Flake Scale"], sock_by_id(vor.inputs, "Scale"))

    # Remap Voronoi Color [0..1] -> [-1..1]
    mul2 = add_node(ng, "ShaderNodeVectorMath", (-320, -40), "Flake_2x")
    mul2.operation = "SCALE"
    sock_by_id(mul2.inputs, "Scale").default_value = 2.0
    ng.links.new(sock_by_id(vor.outputs, "Color"), sock_by_id(mul2.inputs, "Vector"))

    sub1 = add_node(ng, "ShaderNodeVectorMath", (-140, -40), "Flake_Centered")
    sub1.operation = "SUBTRACT"
    sock_by_id(sub1.inputs, "Vector_001").default_value = (1.0, 1.0, 1.0)
    ng.links.new(sock_by_id(mul2.outputs, "Vector"), sock_by_id(sub1.inputs, "Vector"))

    blend = add_mix(ng, "VECTOR", factor=0.10, loc=(160, 80), label="Flake_Normal_Mix")
    fb, ab, bb, rb = mix_sockets(blend)
    ng.links.new(gin.outputs["Flake Strength"], fb)
    ng.links.new(rn, ab)
    ng.links.new(sock_by_id(sub1.outputs, "Vector"), bb)

    # Mandatory VectorMath(NORMALIZE) for clean Cycles shading!
    norm = add_node(ng, "ShaderNodeVectorMath", (380, 80), "Normalize_Flake_N")
    norm.operation = "NORMALIZE"
    ng.links.new(rb, sock_by_id(norm.inputs, "Vector"))

    # Sparkle mask from Voronoi Color Red channel
    sep = add_node(ng, "ShaderNodeSeparateColor", (-140, -240), "Flake_Sep")
    ng.links.new(sock_by_id(vor.outputs, "Color"), sock_by_id(sep.inputs, "Color"))
    sp_map = add_map_range(ng, 0.72, 1.0, 0.0, 1.0, "SMOOTHERSTEP", True, (160, -220), "Sparkle_Mask_Map")
    ng.links.new(sock_by_id(sep.outputs, "Red"), sock_by_id(sp_map.inputs, "Value"))
    ng.links.new(gin.outputs["Sparkle Threshold"], sock_by_id(sp_map.inputs, "From Min"))

    ng.links.new(sock_by_id(norm.outputs, "Vector"), gout.inputs["Flake Normal"])
    ng.links.new(sock_by_id(sp_map.outputs, "Result"), gout.inputs["Sparkle Mask"])
    ng.links.new(sock_by_id(vor.outputs, "Color"), gout.inputs["Flake Color"])


# ---------------------------------------------------------------------------
# 6. NG_ThinFilm_Angle_NM (Critical Verifier Fix #2!)
# ---------------------------------------------------------------------------

def _build_thinfilm_angle_nm(ng: bpy.types.ShaderNodeTree) -> None:
    """Safely maps viewing angle into physical nanometers (e.g., 180–520 nm) for Blender 5.2.1 Thin Film."""
    _add_socket(ng, "Min Thickness nm", "INPUT", "NodeSocketFloat", 180.0, 0.0, 5000.0)
    _add_socket(ng, "Max Thickness nm", "INPUT", "NodeSocketFloat", 520.0, 0.0, 5000.0)
    _add_socket(ng, "Use Camera Z", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)
    _add_socket(ng, "Noise Variation nm", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1000.0)
    _add_socket(ng, "Noise Scale", "INPUT", "NodeSocketFloat", 4.0, 0.01, 500.0)
    _add_socket(ng, "Normal", "INPUT", "NodeSocketVector")

    _add_socket(ng, "Thickness nm", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Angle Factor", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-920, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (680, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-1040, 280), "Geometry")
    tc = add_node(ng, "ShaderNodeTexCoord", (-720, -260), "TexCoord")

    # CRITICAL FIX #1: Guard unlinked GroupInput Normal=(0,0,0) for BOTH Camera-Z & LayerWeight!
    resolved_n = _resolve_normal_or_geom(
        ng, gin.outputs["Normal"], sock_by_id(geom.outputs, "Normal"),
        loc=(-980, 160), prefix="ThinFilmNrm",
    )

    # Branch A: VectorTransform(NORMAL, WORLD->CAMERA) -> SeparateXYZ.Z -> abs -> invert (0 facing, 1 grazing)
    vt = add_node(ng, "ShaderNodeVectorTransform", (-460, 260), "Normal_World_To_Cam")
    vt.vector_type = "NORMAL"
    vt.convert_from = "WORLD"
    vt.convert_to = "CAMERA"
    ng.links.new(resolved_n, sock_by_id(vt.inputs, "Vector"))

    sep_cam = add_node(ng, "ShaderNodeSeparateXYZ", (-280, 260), "Cam_Normal_XYZ")
    ng.links.new(sock_by_id(vt.outputs, "Vector"), sock_by_id(sep_cam.inputs, "Vector"))

    abs_z = add_node(ng, "ShaderNodeMath", (-100, 260), "Abs_Cam_Z")
    abs_z.operation = "ABSOLUTE"
    ng.links.new(sock_by_id(sep_cam.outputs, "Z"), sock_by_id(abs_z.inputs, "Value"))

    cam_grazing = add_map_range(ng, 0.0, 1.0, 1.0, 0.0, "SMOOTHERSTEP", True, (60, 260), "Cam_Z_Grazing")
    ng.links.new(sock_by_id(abs_z.outputs, "Value"), sock_by_id(cam_grazing.inputs, "Value"))

    # Branch B: LayerWeight.Facing
    lw = add_node(ng, "ShaderNodeLayerWeight", (-320, 40), "LayerWeight")
    sock_by_id(lw.inputs, "Blend").default_value = 0.45
    ng.links.new(resolved_n, sock_by_id(lw.inputs, "Normal"))

    angle_mix = add_mix(ng, "FLOAT", factor=1.0, loc=(220, 140), label="Angle_Mode_Mix")
    fa, aa, ba, ra = mix_sockets(angle_mix)
    ng.links.new(gin.outputs["Use Camera Z"], fa)
    ng.links.new(sock_by_id(lw.outputs, "Facing"), aa)
    ng.links.new(sock_by_id(cam_grazing.outputs, "Result"), ba)

    # Map [0..1] directly into physical nanometers [Min_nm .. Max_nm]
    nm_map = add_map_range(ng, 0.0, 1.0, 180.0, 520.0, "SMOOTHERSTEP", True, (400, 140), "Angle_To_NM")
    ng.links.new(ra, sock_by_id(nm_map.inputs, "Value"))
    ng.links.new(gin.outputs["Min Thickness nm"], sock_by_id(nm_map.inputs, "To Min"))
    ng.links.new(gin.outputs["Max Thickness nm"], sock_by_id(nm_map.inputs, "To Max"))

    # Optional nanometer noise variation (e.g. heat-tempered titanium or oil slick)
    noise = add_node(ng, "ShaderNodeTexNoise", (-460, -240), "Film_Noise")
    sock_by_id(noise.inputs, "Detail").default_value = 4.0
    ng.links.new(sock_by_id(tc.outputs, "Object"), sock_by_id(noise.inputs, "Vector"))
    ng.links.new(gin.outputs["Noise Scale"], sock_by_id(noise.inputs, "Scale"))

    n_center = add_map_range(ng, 0.0, 1.0, -0.5, 0.5, "LINEAR", True, (-220, -240), "Noise_Signed")
    ng.links.new(sock_by_id(noise.outputs, "Fac"), sock_by_id(n_center.inputs, "Value"))

    n_nm = add_node(ng, "ShaderNodeMath", (60, -240), "Noise_Delta_NM")
    n_nm.operation = "MULTIPLY"
    ng.links.new(sock_by_id(n_center.outputs, "Result"), sock_by_id(n_nm.inputs, "Value"))
    ng.links.new(gin.outputs["Noise Variation nm"], sock_by_id(n_nm.inputs, "Value_001"))

    final_nm = add_node(ng, "ShaderNodeMath", (520, 40), "Final_Thickness_NM")
    final_nm.operation = "ADD"
    ng.links.new(sock_by_id(nm_map.outputs, "Result"), sock_by_id(final_nm.inputs, "Value"))
    ng.links.new(sock_by_id(n_nm.outputs, "Value"), sock_by_id(final_nm.inputs, "Value_001"))

    clamp_nm = add_node(ng, "ShaderNodeClamp", (520, -140), "Clamp_Positive_NM")
    sock_by_id(clamp_nm.inputs, "Min").default_value = 0.0
    sock_by_id(clamp_nm.inputs, "Max").default_value = 10000.0
    ng.links.new(sock_by_id(final_nm.outputs, "Value"), sock_by_id(clamp_nm.inputs, "Value"))

    ng.links.new(sock_by_id(clamp_nm.outputs, "Result"), gout.inputs["Thickness nm"])
    ng.links.new(ra, gout.inputs["Angle Factor"])


# ---------------------------------------------------------------------------
# 7. NG_Dispersion_Glass_RGB (Exact Energy-Conserving 6-Band Physical Cauchy Prism)
# ---------------------------------------------------------------------------

def _build_dispersion_glass_rgb(ng: bpy.types.ShaderNodeTree) -> None:
    """Exact energy-conserving 6-band physical Cauchy spectral `ShaderNodeBsdfGlass` prism (Skill v1.3).

    Every wavelength band (656/588/532/486/450/420 nm) uses its own `ShaderNodeBsdfGlass` (`MULTI_GGX`)
    so each wavelength gets its OWN physical Fresnel reflection & Total Internal Reflection (TIR)
    critical angle (`arcsin(1/n_lambda)`), summed with unity-conserving RGB weights (`sum_R=sum_G=sum_B=1.0`).
    Default diamond optics: `n_d=2.4175`, `V_d=55.3`, `Dispersion Boost=1.0` (`n_F - n_C = 0.0256`).
    NOTE: Use pure Path Tracing (`caustics_refractive=True`, `blur_glossy=0.05`, `sample_clamp_indirect=0.0`)!
    """
    _add_socket(ng, "Base IOR", "INPUT", "NodeSocketFloat", 2.4175, 1.01, 4.0)
    _add_socket(ng, "Abbe Number", "INPUT", "NodeSocketFloat", 55.3, 1.0, 200.0)
    _add_socket(ng, "Dispersion Boost", "INPUT", "NodeSocketFloat", 1.0, 0.0, 8.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(ng, "Tint", "INPUT", "NodeSocketColor", (1.0, 1.0, 1.0, 1.0))
    _add_socket(ng, "Fast Shadow Bypass", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(ng, "Normal", "INPUT", "NodeSocketVector")

    _add_socket(ng, "Shader", "OUTPUT", "NodeSocketShader")

    gin = add_node(ng, "NodeGroupInput", (-1480, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (1280, 0), "Group_Out")

    # CRITICAL FIX #1: Guard unlinked GroupInput Normal=(0,0,0) so Glass Fresnel/TIR never locks!
    geom = add_node(ng, "ShaderNodeNewGeometry", (-1280, -680), "Geometry")
    resolved_n = _resolve_normal_or_geom(
        ng, gin.outputs["Normal"], sock_by_id(geom.outputs, "Normal"),
        loc=(-1080, -700), prefix="DispNrm",
    )

    # Real Abbe dispersion delta_fc = ((Base_IOR - 1.0) / max(1.0, Abbe_Number)) * Dispersion_Boost
    ior_m1 = add_node(ng, "ShaderNodeMath", (-1080, 380), "IOR_Minus_1")
    ior_m1.operation = "SUBTRACT"
    sock_by_id(ior_m1.inputs, "Value_001").default_value = 1.0
    ng.links.new(gin.outputs["Base IOR"], sock_by_id(ior_m1.inputs, "Value"))

    abbe_safe = add_node(ng, "ShaderNodeMath", (-1080, 220), "Abbe_Safe")
    abbe_safe.operation = "MAXIMUM"
    sock_by_id(abbe_safe.inputs, "Value_001").default_value = 1.0
    ng.links.new(gin.outputs["Abbe Number"], sock_by_id(abbe_safe.inputs, "Value"))

    dfc_raw = add_node(ng, "ShaderNodeMath", (-880, 300), "Delta_FC_Raw")
    dfc_raw.operation = "DIVIDE"
    ng.links.new(sock_by_id(ior_m1.outputs, "Value"), sock_by_id(dfc_raw.inputs, "Value"))
    ng.links.new(sock_by_id(abbe_safe.outputs, "Value"), sock_by_id(dfc_raw.inputs, "Value_001"))

    delta_fc = add_node(ng, "ShaderNodeMath", (-680, 300), "Delta_FC")
    delta_fc.operation = "MULTIPLY"
    ng.links.new(sock_by_id(dfc_raw.outputs, "Value"), sock_by_id(delta_fc.inputs, "Value"))
    ng.links.new(gin.outputs["Dispersion Boost"], sock_by_id(delta_fc.inputs, "Value_001"))
    dfc_sock = sock_by_id(delta_fc.outputs, "Value")

    sep_t = add_node(ng, "ShaderNodeSeparateColor", (-1080, -180), "Tint_RGB")
    ng.links.new(gin.outputs["Tint"], sock_by_id(sep_t.inputs, "Color"))

    # Build 6 Cauchy-spaced spectral ShaderNodeBsdfGlass bands with exact unity-sum weights
    band_bsdfs = []
    for idx, (tag, _wl_nm, coeff, (wr, wg, wb)) in enumerate(CAUCHY_6BAND_SPEC):
        y_pos = 540 - idx * 220

        # Per-band physical IOR = clamp(Base_IOR + coeff * delta_fc, 1.01, 4.5)
        if abs(coeff) < 1e-9:
            ior_sock = gin.outputs["Base IOR"]
        else:
            sc_c = add_node(ng, "ShaderNodeMath", (-460, y_pos + 60), f"Shift_{tag}")
            sc_c.operation = "MULTIPLY"
            ng.links.new(dfc_sock, sock_by_id(sc_c.inputs, "Value"))
            sock_by_id(sc_c.inputs, "Value_001").default_value = float(coeff)

            ior_add = add_node(ng, "ShaderNodeMath", (-280, y_pos + 60), f"IOR_Raw_{tag}")
            ior_add.operation = "ADD"
            ng.links.new(gin.outputs["Base IOR"], sock_by_id(ior_add.inputs, "Value"))
            ng.links.new(sock_by_id(sc_c.outputs, "Value"), sock_by_id(ior_add.inputs, "Value_001"))

            ior_cl = add_node(ng, "ShaderNodeClamp", (-100, y_pos + 60), f"IOR_{tag}")
            sock_by_id(ior_cl.inputs, "Min").default_value = 1.01
            sock_by_id(ior_cl.inputs, "Max").default_value = 4.5
            ng.links.new(sock_by_id(ior_add.outputs, "Value"), sock_by_id(ior_cl.inputs, "Value"))
            ior_sock = sock_by_id(ior_cl.outputs, "Result")

        # Per-band unity-conserving Tint-multiplied color (ZERO ShaderNodeMix Factor=1 warnings!)
        comb = add_node(ng, "ShaderNodeCombineColor", (-100, y_pos - 60), f"Color_{tag}")
        for ch_idx, (ch_name, w_val) in enumerate((("Red", wr), ("Green", wg), ("Blue", wb))):
            if w_val > 0.0:
                cmul = add_node(ng, "ShaderNodeMath", (-320 - ch_idx * 40, y_pos - 60 - ch_idx * 35), f"W_{ch_name[0]}_{tag}")
                cmul.operation = "MULTIPLY"
                ng.links.new(sock_by_id(sep_t.outputs, ch_name), sock_by_id(cmul.inputs, "Value"))
                sock_by_id(cmul.inputs, "Value_001").default_value = float(w_val)
                ng.links.new(sock_by_id(cmul.outputs, "Value"), sock_by_id(comb.inputs, ch_name))
            else:
                sock_by_id(comb.inputs, ch_name).default_value = 0.0

        glass = add_node(ng, "ShaderNodeBsdfGlass", (140, y_pos), f"Glass_{tag}")
        glass.distribution = "MULTI_GGX"
        ng.links.new(sock_by_id(comb.outputs, "Color"), sock_by_id(glass.inputs, "Color"))
        ng.links.new(gin.outputs["Roughness"], sock_by_id(glass.inputs, "Roughness"))
        ng.links.new(ior_sock, sock_by_id(glass.inputs, "IOR"))
        ng.links.new(resolved_n, sock_by_id(glass.inputs, "Normal"))
        band_bsdfs.append(sock_by_id(glass.outputs, "BSDF"))

    # Balanced binary tree of AddShader nodes summing all 6 spectral Glass bands
    add_12 = add_node(ng, "ShaderNodeAddShader", (420, 420), "Add_Band_12")
    ng.links.new(band_bsdfs[0], sock_by_id(add_12.inputs, "Shader"))
    ng.links.new(band_bsdfs[1], sock_by_id(add_12.inputs, "Shader_001"))

    add_34 = add_node(ng, "ShaderNodeAddShader", (420, 40), "Add_Band_34")
    ng.links.new(band_bsdfs[2], sock_by_id(add_34.inputs, "Shader"))
    ng.links.new(band_bsdfs[3], sock_by_id(add_34.inputs, "Shader_001"))

    add_56 = add_node(ng, "ShaderNodeAddShader", (420, -340), "Add_Band_56")
    ng.links.new(band_bsdfs[4], sock_by_id(add_56.inputs, "Shader"))
    ng.links.new(band_bsdfs[5], sock_by_id(add_56.inputs, "Shader_001"))

    add_1234 = add_node(ng, "ShaderNodeAddShader", (620, 220), "Add_Band_1234")
    ng.links.new(sock_by_id(add_12.outputs, "Shader"), sock_by_id(add_1234.inputs, "Shader"))
    ng.links.new(sock_by_id(add_34.outputs, "Shader"), sock_by_id(add_1234.inputs, "Shader_001"))

    add_all6 = add_node(ng, "ShaderNodeAddShader", (800, 40), "Add_Spectral_6Band")
    ng.links.new(sock_by_id(add_1234.outputs, "Shader"), sock_by_id(add_all6.inputs, "Shader"))
    ng.links.new(sock_by_id(add_56.outputs, "Shader"), sock_by_id(add_all6.inputs, "Shader_001"))

    # Optional fast shadow bypass (OFF by default so real Path-Traced spectral caustics project onto the table!)
    lp = add_node(ng, "ShaderNodeLightPath", (620, -420), "LightPath")
    sh_fac = add_node(ng, "ShaderNodeMath", (820, -320), "Shadow_Bypass_Fac")
    sh_fac.operation = "MULTIPLY"
    sh_fac.use_clamp = True
    ng.links.new(sock_by_id(lp.outputs, "Is Shadow Ray"), sock_by_id(sh_fac.inputs, "Value"))
    ng.links.new(gin.outputs["Fast Shadow Bypass"], sock_by_id(sh_fac.inputs, "Value_001"))

    transp = add_node(ng, "ShaderNodeBsdfTransparent", (820, -480), "Shadow_Transparent")
    ng.links.new(gin.outputs["Tint"], sock_by_id(transp.inputs, "Color"))

    final_mix = add_node(ng, "ShaderNodeMixShader", (1040, 20), "Optional_Shadow_Bypass")
    ng.links.new(sock_by_id(sh_fac.outputs, "Value"), sock_by_id(final_mix.inputs, "Fac"))
    ng.links.new(sock_by_id(add_all6.outputs, "Shader"), sock_by_id(final_mix.inputs, "Shader"))
    ng.links.new(sock_by_id(transp.outputs, "BSDF"), sock_by_id(final_mix.inputs, "Shader_001"))

    ng.links.new(sock_by_id(final_mix.outputs, "Shader"), gout.inputs["Shader"])


# ---------------------------------------------------------------------------
# 8. NG_Parallax_Depth (3-Slice Camera-Vector Parallax Illusion)
# ---------------------------------------------------------------------------

def _build_parallax_depth(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "UV", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Depth", "INPUT", "NodeSocketFloat", 0.02, 0.0, 0.5)
    _add_socket(ng, "Slice 1 Ratio", "INPUT", "NodeSocketFloat", 0.33, 0.0, 2.0)
    _add_socket(ng, "Slice 2 Ratio", "INPUT", "NodeSocketFloat", 0.66, 0.0, 2.0)
    _add_socket(ng, "Slice 3 Ratio", "INPUT", "NodeSocketFloat", 1.0, 0.0, 2.0)

    _add_socket(ng, "UV Slice 1", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "UV Slice 2", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "UV Slice 3", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-840, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (620, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-640, 220), "Geometry")
    # Project Incoming view vector onto surface plane: V_tan = Incoming - Normal * dot(Incoming, Normal)
    dot_vn = add_node(ng, "ShaderNodeVectorMath", (-420, 260), "Dot_Inc_N")
    dot_vn.operation = "DOT_PRODUCT"
    ng.links.new(sock_by_id(geom.outputs, "Incoming"), sock_by_id(dot_vn.inputs, "Vector"))
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(dot_vn.inputs, "Vector_001"))

    n_proj = add_node(ng, "ShaderNodeVectorMath", (-220, 260), "Normal_Component")
    n_proj.operation = "SCALE"
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(n_proj.inputs, "Vector"))
    ng.links.new(sock_by_id(dot_vn.outputs, "Value"), sock_by_id(n_proj.inputs, "Scale"))

    v_tan = add_node(ng, "ShaderNodeVectorMath", (-20, 220), "Tangent_View_World")
    v_tan.operation = "SUBTRACT"
    ng.links.new(sock_by_id(geom.outputs, "Incoming"), sock_by_id(v_tan.inputs, "Vector"))
    ng.links.new(sock_by_id(n_proj.outputs, "Vector"), sock_by_id(v_tan.inputs, "Vector_001"))

    vt = add_node(ng, "ShaderNodeVectorTransform", (160, 220), "Tangent_View_Obj")
    vt.vector_type = "VECTOR"
    vt.convert_from = "WORLD"
    vt.convert_to = "OBJECT"
    ng.links.new(sock_by_id(v_tan.outputs, "Vector"), sock_by_id(vt.inputs, "Vector"))

    base_off = add_node(ng, "ShaderNodeVectorMath", (220, 40), "Scaled_Base_Offset")
    base_off.operation = "SCALE"
    ng.links.new(sock_by_id(vt.outputs, "Vector"), sock_by_id(base_off.inputs, "Vector"))
    ng.links.new(gin.outputs["Depth"], sock_by_id(base_off.inputs, "Scale"))

    for idx, (ratio_name, out_name, y_off) in enumerate((
        ("Slice 1 Ratio", "UV Slice 1", 160),
        ("Slice 2 Ratio", "UV Slice 2", 0),
        ("Slice 3 Ratio", "UV Slice 3", -160),
    )):
        sc = add_node(ng, "ShaderNodeVectorMath", (340, y_off), f"Slice_{idx+1}_Offset")
        sc.operation = "SCALE"
        ng.links.new(sock_by_id(base_off.outputs, "Vector"), sock_by_id(sc.inputs, "Vector"))
        ng.links.new(gin.outputs[ratio_name], sock_by_id(sc.inputs, "Scale"))

        ad = add_node(ng, "ShaderNodeVectorMath", (480, y_off), f"Slice_{idx+1}_UV")
        ad.operation = "ADD"
        ng.links.new(gin.outputs["UV"], sock_by_id(ad.inputs, "Vector"))
        ng.links.new(sock_by_id(sc.outputs, "Vector"), sock_by_id(ad.inputs, "Vector_001"))
        ng.links.new(sock_by_id(ad.outputs, "Vector"), gout.inputs[out_name])


# ---------------------------------------------------------------------------
# 9. NG_Aniso_Radial_Brushed (Native Blender 5.2.1 TexGabor + RadialTiling)
# ---------------------------------------------------------------------------

def _build_aniso_radial_brushed(ng: bpy.types.ShaderNodeTree) -> None:
    """Native Blender 5.2.1 TexGabor + RadialTiling generator supporting RADIAL_Z (0), RADIAL_X (1), RADIAL_Y (2)."""
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Mode Radial", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(ng, "Radial Axis", "INPUT", "NodeSocketFloat", 0.0, 0.0, 2.0)  # 0=Z, 1=X, 2=Y
    _add_socket(ng, "Scale", "INPUT", "NodeSocketFloat", 60.0, 0.5, 10000.0)
    _add_socket(ng, "Frequency", "INPUT", "NodeSocketFloat", 3.0, 0.1, 30.0)
    _add_socket(ng, "Gabor Anisotropy", "INPUT", "NodeSocketFloat", 0.92, 0.0, 1.0)
    _add_socket(ng, "Orientation Rad", "INPUT", "NodeSocketFloat", 0.0, -6.2832, 6.2832)
    _add_socket(ng, "Base Roughness", "INPUT", "NodeSocketFloat", 0.24, 0.01, 0.95)
    _add_socket(ng, "Roughness Delta", "INPUT", "NodeSocketFloat", 0.05, 0.0, 0.4)

    _add_socket(ng, "Grain Factor", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Bump Height", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Radial Tangent", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1120, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (860, 0), "Group_Out")

    # Axis selection booleans: 0->Z, 1->X, 2->Y
    is_gt_05 = add_node(ng, "ShaderNodeMath", (-880, -460), "Axis_Is_XY")
    is_gt_05.operation = "GREATER_THAN"
    sock_by_id(is_gt_05.inputs, "Value_001").default_value = 0.5
    ng.links.new(gin.outputs["Radial Axis"], sock_by_id(is_gt_05.inputs, "Value"))

    is_gt_15 = add_node(ng, "ShaderNodeMath", (-880, -600), "Axis_Is_Y")
    is_gt_15.operation = "GREATER_THAN"
    sock_by_id(is_gt_15.inputs, "Value_001").default_value = 1.5
    ng.links.new(gin.outputs["Radial Axis"], sock_by_id(is_gt_15.inputs, "Value"))

    # Branch 1: Linear Brushed via native Blender 5.2.1 ShaderNodeTexGabor
    gabor = add_node(ng, "ShaderNodeTexGabor", (-520, 260), "Linear_Gabor_Brushed")
    gabor.gabor_type = "2D"
    ng.links.new(gin.outputs["Vector"], sock_by_id(gabor.inputs, "Vector"))
    ng.links.new(gin.outputs["Scale"], sock_by_id(gabor.inputs, "Scale"))
    ng.links.new(gin.outputs["Frequency"], sock_by_id(gabor.inputs, "Frequency"))
    ng.links.new(gin.outputs["Gabor Anisotropy"], sock_by_id(gabor.inputs, "Anisotropy"))
    # Strict identifier access (`Orientation 2D` vs `Orientation 3D` duplicate name trap!)
    ng.links.new(gin.outputs["Orientation Rad"], sock_by_id(gabor.inputs, "Orientation 2D"))

    # Branch 2: Seam-free Radial Concentric Lathe Rings along Z (XY), X (YZ), or Y (XZ)
    sep = add_node(ng, "ShaderNodeSeparateXYZ", (-880, -140), "Radial_XYZ")
    ng.links.new(gin.outputs["Vector"], sock_by_id(sep.inputs, "Vector"))

    plane_z = add_node(ng, "ShaderNodeCombineXYZ", (-680, -40), "Plane_XY_For_Z")
    ng.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(plane_z.inputs, "X"))
    ng.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(plane_z.inputs, "Y"))

    plane_x = add_node(ng, "ShaderNodeCombineXYZ", (-680, -160), "Plane_YZ_For_X")
    ng.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(plane_x.inputs, "X"))
    ng.links.new(sock_by_id(sep.outputs, "Z"), sock_by_id(plane_x.inputs, "Y"))

    plane_y = add_node(ng, "ShaderNodeCombineXYZ", (-680, -280), "Plane_XZ_For_Y")
    ng.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(plane_y.inputs, "X"))
    ng.links.new(sock_by_id(sep.outputs, "Z"), sock_by_id(plane_y.inputs, "Y"))

    p_zx = add_mix(ng, "VECTOR", factor=0.0, loc=(-500, -100), label="Plane_Pick_ZX")
    fp1, ap1, bp1, rp1 = mix_sockets(p_zx)
    ng.links.new(sock_by_id(is_gt_05.outputs, "Value"), fp1)
    ng.links.new(sock_by_id(plane_z.outputs, "Vector"), ap1)
    ng.links.new(sock_by_id(plane_x.outputs, "Vector"), bp1)

    p_zxy = add_mix(ng, "VECTOR", factor=0.0, loc=(-340, -160), label="Plane_Pick_ZXY")
    fp2, ap2, bp2, rp2 = mix_sockets(p_zxy)
    ng.links.new(sock_by_id(is_gt_15.outputs, "Value"), fp2)
    ng.links.new(rp1, ap2)
    ng.links.new(sock_by_id(plane_y.outputs, "Vector"), bp2)

    rad_len = add_node(ng, "ShaderNodeVectorMath", (-180, -80), "Radial_Distance")
    rad_len.operation = "LENGTH"
    ng.links.new(rp2, sock_by_id(rad_len.inputs, "Vector"))

    # 1D Noise evaluated along radial distance = 100% seamless concentric machined grooves!
    rad_noise = add_node(ng, "ShaderNodeTexNoise", (20, -80), "Concentric_Rings_1D")
    rad_noise.noise_dimensions = "1D"
    sock_by_id(rad_noise.inputs, "Detail").default_value = 6.0
    sock_by_id(rad_noise.inputs, "Roughness").default_value = 0.55
    ng.links.new(sock_by_id(rad_len.outputs, "Value"), sock_by_id(rad_noise.inputs, "W"))
    ng.links.new(gin.outputs["Scale"], sock_by_id(rad_noise.inputs, "Scale"))

    # Native 5.2.1 ShaderNodeRadialTiling subtle circular modulation
    rad_tile = add_node(ng, "ShaderNodeRadialTiling", (-180, -280), "Radial_Tiling_52")
    sock_by_id(rad_tile.inputs, "Sides").default_value = 16.0
    sock_by_id(rad_tile.inputs, "Roundness").default_value = 0.85
    ng.links.new(rp2, sock_by_id(rad_tile.inputs, "Vector"))

    rad_mod = add_mix(ng, "FLOAT", factor=0.12, loc=(220, -140), label="Radial_Combine")
    fm, am, bm, rm = mix_sockets(rad_mod)
    ng.links.new(sock_by_id(rad_noise.outputs, "Fac"), am)
    ng.links.new(sock_by_id(rad_tile.outputs, "Segment Width"), bm)

    # Blend Linear vs Radial mode
    mode_mix = add_mix(ng, "FLOAT", factor=0.0, loc=(380, 100), label="Linear_vs_Radial")
    f_md, a_md, b_md, r_md = mix_sockets(mode_mix)
    ng.links.new(gin.outputs["Mode Radial"], f_md)
    ng.links.new(sock_by_id(gabor.outputs, "Value"), a_md)
    ng.links.new(rm, b_md)

    # Remap grain [0..1] -> [Base Roughness - Delta .. Base Roughness + Delta]
    r_min = add_node(ng, "ShaderNodeMath", (380, -100), "Rough_Min")
    r_min.operation = "SUBTRACT"
    r_min.use_clamp = True
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_min.inputs, "Value"))
    ng.links.new(gin.outputs["Roughness Delta"], sock_by_id(r_min.inputs, "Value_001"))

    r_max = add_node(ng, "ShaderNodeMath", (380, -240), "Rough_Max")
    r_max.operation = "ADD"
    r_max.use_clamp = True
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_max.inputs, "Value"))
    ng.links.new(gin.outputs["Roughness Delta"], sock_by_id(r_max.inputs, "Value_001"))

    rough_map = add_map_range(ng, 0.0, 1.0, 0.18, 0.30, "LINEAR", True, (600, -60), "Roughness_Map")
    ng.links.new(r_md, sock_by_id(rough_map.inputs, "Value"))
    ng.links.new(sock_by_id(r_min.outputs, "Value"), sock_by_id(rough_map.inputs, "To Min"))
    ng.links.new(sock_by_id(r_max.outputs, "Value"), sock_by_id(rough_map.inputs, "To Max"))

    # 3-axis radial Tangent selector (Z=0, X=1, Y=2)
    tan_z = add_node(ng, "ShaderNodeTangent", (180, -400), "Radial_Z_Tangent")
    tan_z.direction_type = "RADIAL"
    tan_z.axis = "Z"

    tan_x = add_node(ng, "ShaderNodeTangent", (180, -520), "Radial_X_Tangent")
    tan_x.direction_type = "RADIAL"
    tan_x.axis = "X"

    tan_y = add_node(ng, "ShaderNodeTangent", (180, -640), "Radial_Y_Tangent")
    tan_y.direction_type = "RADIAL"
    tan_y.axis = "Y"

    t_zx = add_mix(ng, "VECTOR", factor=0.0, loc=(400, -440), label="Tangent_Pick_ZX")
    ft1, at1, bt1, rt1 = mix_sockets(t_zx)
    ng.links.new(sock_by_id(is_gt_05.outputs, "Value"), ft1)
    ng.links.new(sock_by_id(tan_z.outputs, "Tangent"), at1)
    ng.links.new(sock_by_id(tan_x.outputs, "Tangent"), bt1)

    t_zxy = add_mix(ng, "VECTOR", factor=0.0, loc=(600, -480), label="Tangent_Pick_ZXY")
    ft2, at2, bt2, rt2 = mix_sockets(t_zxy)
    ng.links.new(sock_by_id(is_gt_15.outputs, "Value"), ft2)
    ng.links.new(rt1, at2)
    ng.links.new(sock_by_id(tan_y.outputs, "Tangent"), bt2)

    ng.links.new(r_md, gout.inputs["Grain Factor"])
    ng.links.new(sock_by_id(rough_map.outputs, "Result"), gout.inputs["Roughness"])
    ng.links.new(r_md, gout.inputs["Bump Height"])
    ng.links.new(rt2, gout.inputs["Radial Tangent"])


# ---------------------------------------------------------------------------
# 10. NG_Surface_Dust_Layer (Zero-Specular Diffuse + Gravity + 5.2.1 Raycast)
# ---------------------------------------------------------------------------

def _build_surface_dust_layer(ng: bpy.types.ShaderNodeTree) -> None:
    """Zero-specular dry dust layer driven by World Normal.Z, 5.2.1 Raycast sky visibility
    (with mandatory +0.001 Z self-hit offset!), and concave AO crevices.
    """
    _add_socket(ng, "Dust Color", "INPUT", "NodeSocketColor", (0.22, 0.21, 0.19, 1.0))
    _add_socket(ng, "Dust Roughness", "INPUT", "NodeSocketFloat", 0.95, 0.5, 1.0)
    _add_socket(ng, "Gravity Bias", "INPUT", "NodeSocketFloat", 0.65, 0.0, 1.0)
    _add_socket(ng, "Crevice Weight", "INPUT", "NodeSocketFloat", 0.60, 0.0, 1.0)
    _add_socket(ng, "AO Distance", "INPUT", "NodeSocketFloat", 0.015, 0.001, 2.0)
    _add_socket(ng, "Dust Scale", "INPUT", "NodeSocketFloat", 180.0, 1.0, 10000.0)
    _add_socket(ng, "External Dust Map", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)
    _add_socket(ng, "Dust Strength", "INPUT", "NodeSocketFloat", 0.45, 0.0, 1.0)
    _add_socket(ng, "Dust Bump Distance", "INPUT", "NodeSocketFloat", 0.00004, 0.0, 0.005)

    _add_socket(ng, "Dust Shader", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Dust Mask", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1120, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (860, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-900, 320), "Geometry")
    tc = add_node(ng, "ShaderNodeTexCoord", (-900, -340), "TexCoord")

    # 1. Upward Normal.Z mask
    sep_n = add_node(ng, "ShaderNodeSeparateXYZ", (-680, 380), "World_Normal_Z")
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(sep_n.inputs, "Vector"))
    up_map = add_map_range(ng, 0.35, 0.95, 0.0, 1.0, "SMOOTHERSTEP", True, (-460, 380), "Upward_Normal_Mask")
    ng.links.new(sock_by_id(sep_n.outputs, "Z"), sock_by_id(up_map.inputs, "Value"))

    # 2. Blender 5.2.1 ShaderNodeRaycast upward sky visibility (MANDATORY +0.001 Z self-hit offset!)
    pos_bias = add_node(ng, "ShaderNodeVectorMath", (-680, 180), "Raycast_Pos_Offset")
    pos_bias.operation = "ADD"
    sock_by_id(pos_bias.inputs, "Vector_001").default_value = (0.0, 0.0, 0.001)
    ng.links.new(sock_by_id(geom.outputs, "Position"), sock_by_id(pos_bias.inputs, "Vector"))

    rc = add_node(ng, "ShaderNodeRaycast", (-460, 180), "Raycast_Sky_Check")
    sock_by_id(rc.inputs, "Direction").default_value = (0.0, 0.0, 1.0)
    sock_by_id(rc.inputs, "Length").default_value = 0.5
    ng.links.new(sock_by_id(pos_bias.outputs, "Vector"), sock_by_id(rc.inputs, "Position"))

    sky_open = add_node(ng, "ShaderNodeMath", (-240, 180), "Sky_Exposed")
    sky_open.operation = "SUBTRACT"
    sky_open.use_clamp = True
    sock_by_id(sky_open.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(rc.outputs, "Is Hit"), sock_by_id(sky_open.inputs, "Value_001"))

    grav_raw = add_node(ng, "ShaderNodeMath", (-40, 280), "Gravity_x_Sky")
    grav_raw.operation = "MULTIPLY"
    ng.links.new(sock_by_id(up_map.outputs, "Result"), sock_by_id(grav_raw.inputs, "Value"))
    ng.links.new(sock_by_id(sky_open.outputs, "Value"), sock_by_id(grav_raw.inputs, "Value_001"))

    grav_w = add_node(ng, "ShaderNodeMath", (140, 280), "Gravity_Weighted")
    grav_w.operation = "MULTIPLY"
    ng.links.new(sock_by_id(grav_raw.outputs, "Value"), sock_by_id(grav_w.inputs, "Value"))
    ng.links.new(gin.outputs["Gravity Bias"], sock_by_id(grav_w.inputs, "Value_001"))

    # 3. Concave AO crevice dust
    ao = add_node(ng, "ShaderNodeAmbientOcclusion", (-680, -40), "AO_Crevice_Dust")
    ao.samples = 8
    ao.inside = False
    ao.only_local = False
    ng.links.new(gin.outputs["AO Distance"], sock_by_id(ao.inputs, "Distance"))

    ao_inv = add_map_range(ng, 0.25, 0.98, 1.0, 0.0, "SMOOTHERSTEP", True, (-420, -40), "Crevice_Inv")
    ng.links.new(sock_by_id(ao.outputs, "AO"), sock_by_id(ao_inv.inputs, "Value"))

    crev_w = add_node(ng, "ShaderNodeMath", (-40, -40), "Crevice_Weighted")
    crev_w.operation = "MULTIPLY"
    ng.links.new(sock_by_id(ao_inv.outputs, "Result"), sock_by_id(crev_w.inputs, "Value"))
    ng.links.new(gin.outputs["Crevice Weight"], sock_by_id(crev_w.inputs, "Value_001"))

    # Union gravity + crevice dust via MAXIMUM (clean non-inflating white union)
    geo_dust = add_node(ng, "ShaderNodeMath", (260, 120), "Dust_Geo_Union")
    geo_dust.operation = "MAXIMUM"
    geo_dust.use_clamp = True
    ng.links.new(sock_by_id(grav_w.outputs, "Value"), sock_by_id(geo_dust.inputs, "Value"))
    ng.links.new(sock_by_id(crev_w.outputs, "Value"), sock_by_id(geo_dust.inputs, "Value_001"))

    # 4. Microscopic dust speckle noise + external dust map
    d_noise = add_node(ng, "ShaderNodeTexNoise", (-640, -320), "Micro_Dust_Grain")
    sock_by_id(d_noise.inputs, "Detail").default_value = 10.0
    sock_by_id(d_noise.inputs, "Roughness").default_value = 0.72
    ng.links.new(sock_by_id(tc.outputs, "Object"), sock_by_id(d_noise.inputs, "Vector"))
    ng.links.new(gin.outputs["Dust Scale"], sock_by_id(d_noise.inputs, "Scale"))

    d_clamp = add_map_range(ng, 0.25, 0.76, 0.35, 1.0, "SMOOTHERSTEP", True, (-360, -320), "Dust_Grain_Clamp")
    ng.links.new(sock_by_id(d_noise.outputs, "Fac"), sock_by_id(d_clamp.inputs, "Value"))

    ext_boost = add_map_range(ng, 0.10, 0.75, 0.30, 1.0, "SMOOTHERSTEP", True, (-360, -480), "ExtDust_Range")
    ng.links.new(gin.outputs["External Dust Map"], sock_by_id(ext_boost.inputs, "Value"))

    d_ext_mix = add_mix(ng, "FLOAT", factor=0.55, loc=(-100, -340), label="Dust_Grain_Mix")
    _, ad_m, bd_m, rd_m = mix_sockets(d_ext_mix)
    ng.links.new(sock_by_id(d_clamp.outputs, "Result"), ad_m)
    ng.links.new(sock_by_id(ext_boost.outputs, "Result"), bd_m)

    d_mask1 = add_node(ng, "ShaderNodeMath", (440, 100), "Dust_Geo_x_Grain")
    d_mask1.operation = "MULTIPLY"
    ng.links.new(sock_by_id(geo_dust.outputs, "Value"), sock_by_id(d_mask1.inputs, "Value"))
    ng.links.new(rd_m, sock_by_id(d_mask1.inputs, "Value_001"))

    d_mask = add_node(ng, "ShaderNodeMath", (620, 100), "Final_Dust_Mask")
    d_mask.operation = "MULTIPLY"
    d_mask.use_clamp = True
    ng.links.new(sock_by_id(d_mask1.outputs, "Value"), sock_by_id(d_mask.inputs, "Value"))
    ng.links.new(gin.outputs["Dust Strength"], sock_by_id(d_mask.inputs, "Value_001"))

    # 5. Pure zero-specular Diffuse BSDF for dry powdery dust (eliminates plastic sheen on dust)
    d_bump = add_bump(ng, strength=0.65, distance_m=0.00004, filter_width=0.1, loc=(320, -260), label="Dust_Micro_Bump")
    ng.links.new(gin.outputs["Dust Bump Distance"], sock_by_id(d_bump.inputs, "Distance"))
    ng.links.new(sock_by_id(d_noise.outputs, "Fac"), sock_by_id(d_bump.inputs, "Height"))

    diff = add_node(ng, "ShaderNodeBsdfDiffuse", (600, -160), "ZeroSpec_Diffuse_Dust")
    ng.links.new(gin.outputs["Dust Color"], sock_by_id(diff.inputs, "Color"))
    ng.links.new(gin.outputs["Dust Roughness"], sock_by_id(diff.inputs, "Roughness"))
    ng.links.new(sock_by_id(d_bump.outputs, "Normal"), sock_by_id(diff.inputs, "Normal"))

    ng.links.new(sock_by_id(diff.outputs, "BSDF"), gout.inputs["Dust Shader"])
    ng.links.new(sock_by_id(d_mask.outputs, "Value"), gout.inputs["Dust Mask"])


# ---------------------------------------------------------------------------
# 11. NG_Spatial_Hotspot_Mask (Organic 3D Ellipsoid + Normal Z + Z Band Mask)
# ---------------------------------------------------------------------------

def _build_spatial_hotspot_mask(ng: bpy.types.ShaderNodeTree) -> None:
    """Organic 3D spatial wear-zone hotspot mask (domain-warped ellipsoid + Normal.Z + Z-band gate).
    Never looks like a sterile geometric sphere!
    """
    _add_socket(ng, "Center", "INPUT", "NodeSocketVector", (0.0, 0.0, 0.0))
    _add_socket(ng, "Radius XYZ", "INPUT", "NodeSocketVector", (0.05, 0.05, 0.05))
    _add_socket(ng, "Use Object Space", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(ng, "Noise Scale", "INPUT", "NodeSocketFloat", 18.0, 0.01, 5000.0)
    _add_socket(ng, "Noise Warp", "INPUT", "NodeSocketFloat", 0.35, 0.0, 2.0)
    _add_socket(ng, "Sharpness", "INPUT", "NodeSocketFloat", 0.45, 0.0, 1.0)
    _add_socket(ng, "Normal Z Bias", "INPUT", "NodeSocketFloat", 0.0, -1.0, 1.0)
    _add_socket(ng, "Z Min", "INPUT", "NodeSocketFloat", -100.0, -10000.0, 10000.0)
    _add_socket(ng, "Z Max", "INPUT", "NodeSocketFloat", 100.0, -10000.0, 10000.0)

    _add_socket(ng, "Hotspot Mask", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1450, 0), "Group_In")
    gout = add_node(ng, "NodeGroupOutput", (1180, 0), "Group_Out")

    geom = add_node(ng, "ShaderNodeNewGeometry", (-1220, 360), "Geometry")
    tc = add_node(ng, "ShaderNodeTexCoord", (-1220, 180), "TexCoord")

    # 1. Pick World Position (0) or Object Coords (1)
    p_pick = add_mix(ng, "VECTOR", factor=0.0, loc=(-980, 240), label="Pos_Space_Pick")
    fp, ap, bp, rp = mix_sockets(p_pick)
    ng.links.new(gin.outputs["Use Object Space"], fp)
    ng.links.new(sock_by_id(geom.outputs, "Position"), ap)
    ng.links.new(sock_by_id(tc.outputs, "Object"), bp)

    # Guard Radius XYZ >= (0.0005, 0.0005, 0.0005) to prevent divide-by-zero
    r_safe = add_node(ng, "ShaderNodeVectorMath", (-980, -40), "Radius_Safe")
    r_safe.operation = "MAXIMUM"
    ng.links.new(gin.outputs["Radius XYZ"], sock_by_id(r_safe.inputs, "Vector"))
    sock_by_id(r_safe.inputs, "Vector_001").default_value = (0.0005, 0.0005, 0.0005)

    # 2. Organic 3D domain warp scaled proportionally by Radius XYZ * Noise Warp
    n_warp = add_node(ng, "ShaderNodeTexNoise", (-980, -240), "Warp_Noise")
    n_warp.noise_type = "FBM"
    sock_by_id(n_warp.inputs, "Detail").default_value = 4.0
    sock_by_id(n_warp.inputs, "Roughness").default_value = 0.55
    ng.links.new(rp, sock_by_id(n_warp.inputs, "Vector"))
    ng.links.new(gin.outputs["Noise Scale"], sock_by_id(n_warp.inputs, "Scale"))

    n_center = add_node(ng, "ShaderNodeVectorMath", (-760, -240), "Warp_Center")
    n_center.operation = "SUBTRACT"
    ng.links.new(sock_by_id(n_warp.outputs, "Color"), sock_by_id(n_center.inputs, "Vector"))
    sock_by_id(n_center.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)

    n_rad = add_node(ng, "ShaderNodeVectorMath", (-560, -180), "Warp_x_Radius")
    n_rad.operation = "MULTIPLY"
    ng.links.new(sock_by_id(n_center.outputs, "Vector"), sock_by_id(n_rad.inputs, "Vector"))
    ng.links.new(sock_by_id(r_safe.outputs, "Vector"), sock_by_id(n_rad.inputs, "Vector_001"))

    n_amp = add_node(ng, "ShaderNodeVectorMath", (-360, -180), "Warp_Amplitude")
    n_amp.operation = "SCALE"
    ng.links.new(sock_by_id(n_rad.outputs, "Vector"), sock_by_id(n_amp.inputs, "Vector"))
    ng.links.new(gin.outputs["Noise Warp"], sock_by_id(n_amp.inputs, "Scale"))

    p_warped = add_node(ng, "ShaderNodeVectorMath", (-160, 160), "P_Warped")
    p_warped.operation = "ADD"
    ng.links.new(rp, sock_by_id(p_warped.inputs, "Vector"))
    ng.links.new(sock_by_id(n_amp.outputs, "Vector"), sock_by_id(p_warped.inputs, "Vector_001"))

    # 3. Ellipsoid normalized distance = LENGTH((P_warped - Center) / Radius_Safe)
    p_rel = add_node(ng, "ShaderNodeVectorMath", (20, 160), "P_Rel_Center")
    p_rel.operation = "SUBTRACT"
    ng.links.new(sock_by_id(p_warped.outputs, "Vector"), sock_by_id(p_rel.inputs, "Vector"))
    ng.links.new(gin.outputs["Center"], sock_by_id(p_rel.inputs, "Vector_001"))

    p_norm = add_node(ng, "ShaderNodeVectorMath", (200, 160), "P_Div_Radius")
    p_norm.operation = "DIVIDE"
    ng.links.new(sock_by_id(p_rel.outputs, "Vector"), sock_by_id(p_norm.inputs, "Vector"))
    ng.links.new(sock_by_id(r_safe.outputs, "Vector"), sock_by_id(p_norm.inputs, "Vector_001"))

    d_len = add_node(ng, "ShaderNodeVectorMath", (380, 160), "Ellipsoid_Dist")
    d_len.operation = "LENGTH"
    ng.links.new(sock_by_id(p_norm.outputs, "Vector"), sock_by_id(d_len.inputs, "Vector"))

    # Feathered falloff controlled by Sharpness (0 -> soft from 0.05..1.0; 1 -> crisp from 0.68..1.0)
    sh_min = add_map_range(ng, 0.0, 1.0, 0.05, 0.68, "LINEAR", True, (380, 340), "Falloff_Start")
    ng.links.new(gin.outputs["Sharpness"], sock_by_id(sh_min.inputs, "Value"))

    ellip_m = add_map_range(ng, 0.35, 1.0, 1.0, 0.0, "SMOOTHERSTEP", True, (580, 200), "Ellipsoid_Mask")
    ng.links.new(sock_by_id(d_len.outputs, "Value"), sock_by_id(ellip_m.inputs, "Value"))
    ng.links.new(sock_by_id(sh_min.outputs, "Result"), sock_by_id(ellip_m.inputs, "From Min"))

    # Internal organic mottling so interior never looks uniformly airbrushed
    in_break = add_map_range(ng, 0.18, 0.82, 0.60, 1.0, "SMOOTHERSTEP", True, (580, -40), "Interior_Cloud")
    ng.links.new(sock_by_id(n_warp.outputs, "Fac"), sock_by_id(in_break.inputs, "Value"))

    m1 = add_node(ng, "ShaderNodeMath", (760, 140), "Mask_x_Cloud")
    m1.operation = "MULTIPLY"
    m1.use_clamp = True
    ng.links.new(sock_by_id(ellip_m.outputs, "Result"), sock_by_id(m1.inputs, "Value"))
    ng.links.new(sock_by_id(in_break.outputs, "Result"), sock_by_id(m1.inputs, "Value_001"))

    # 4. Z Min .. Z Max vertical band gate (smooth 1 cm edge roll-off)
    sep_p = add_node(ng, "ShaderNodeSeparateXYZ", (-160, -400), "Pos_XYZ")
    ng.links.new(rp, sock_by_id(sep_p.inputs, "Vector"))

    z_lo_a = add_node(ng, "ShaderNodeMath", (60, -340), "ZMin_Lo")
    z_lo_a.operation = "SUBTRACT"
    ng.links.new(gin.outputs["Z Min"], sock_by_id(z_lo_a.inputs, "Value"))
    sock_by_id(z_lo_a.inputs, "Value_001").default_value = 0.005

    z_lo_b = add_node(ng, "ShaderNodeMath", (60, -440), "ZMin_Hi")
    z_lo_b.operation = "ADD"
    ng.links.new(gin.outputs["Z Min"], sock_by_id(z_lo_b.inputs, "Value"))
    sock_by_id(z_lo_b.inputs, "Value_001").default_value = 0.005

    z_gate_lo = add_map_range(ng, -100.0, -99.99, 0.0, 1.0, "SMOOTHERSTEP", True, (280, -380), "Z_Gate_Lo")
    ng.links.new(sock_by_id(sep_p.outputs, "Z"), sock_by_id(z_gate_lo.inputs, "Value"))
    ng.links.new(sock_by_id(z_lo_a.outputs, "Value"), sock_by_id(z_gate_lo.inputs, "From Min"))
    ng.links.new(sock_by_id(z_lo_b.outputs, "Value"), sock_by_id(z_gate_lo.inputs, "From Max"))

    z_hi_a = add_node(ng, "ShaderNodeMath", (60, -560), "ZMax_Lo")
    z_hi_a.operation = "SUBTRACT"
    ng.links.new(gin.outputs["Z Max"], sock_by_id(z_hi_a.inputs, "Value"))
    sock_by_id(z_hi_a.inputs, "Value_001").default_value = 0.005

    z_hi_b = add_node(ng, "ShaderNodeMath", (60, -660), "ZMax_Hi")
    z_hi_b.operation = "ADD"
    ng.links.new(gin.outputs["Z Max"], sock_by_id(z_hi_b.inputs, "Value"))
    sock_by_id(z_hi_b.inputs, "Value_001").default_value = 0.005

    z_gate_hi = add_map_range(ng, 99.99, 100.0, 1.0, 0.0, "SMOOTHERSTEP", True, (280, -600), "Z_Gate_Hi")
    ng.links.new(sock_by_id(sep_p.outputs, "Z"), sock_by_id(z_gate_hi.inputs, "Value"))
    ng.links.new(sock_by_id(z_hi_a.outputs, "Value"), sock_by_id(z_gate_hi.inputs, "From Min"))
    ng.links.new(sock_by_id(z_hi_b.outputs, "Value"), sock_by_id(z_gate_hi.inputs, "From Max"))

    z_band = add_node(ng, "ShaderNodeMath", (520, -480), "Z_Band_Gate")
    z_band.operation = "MULTIPLY"
    z_band.use_clamp = True
    ng.links.new(sock_by_id(z_gate_lo.outputs, "Result"), sock_by_id(z_band.inputs, "Value"))
    ng.links.new(sock_by_id(z_gate_hi.outputs, "Result"), sock_by_id(z_band.inputs, "Value_001"))

    # 5. Normal Z Bias (-1 downward .. 0 omni .. +1 upward)
    sep_n = add_node(ng, "ShaderNodeSeparateXYZ", (-160, 520), "Norm_XYZ")
    ng.links.new(sock_by_id(geom.outputs, "Normal"), sock_by_id(sep_n.inputs, "Vector"))

    nz_up = add_map_range(ng, -0.10, 0.85, 0.0, 1.0, "SMOOTHERSTEP", True, (80, 560), "Norm_Up")
    ng.links.new(sock_by_id(sep_n.outputs, "Z"), sock_by_id(nz_up.inputs, "Value"))

    nz_dn = add_map_range(ng, 0.10, -0.85, 0.0, 1.0, "SMOOTHERSTEP", True, (80, 420), "Norm_Down")
    ng.links.new(sock_by_id(sep_n.outputs, "Z"), sock_by_id(nz_dn.inputs, "Value"))

    is_pos = add_node(ng, "ShaderNodeMath", (280, 620), "Bias_Is_Pos")
    is_pos.operation = "GREATER_THAN"
    ng.links.new(gin.outputs["Normal Z Bias"], sock_by_id(is_pos.inputs, "Value"))
    sock_by_id(is_pos.inputs, "Value_001").default_value = 0.0

    nz_dir = add_mix(ng, "FLOAT", factor=0.0, loc=(460, 520), label="Norm_Dir_Pick")
    fd, ad, bd, rd = mix_sockets(nz_dir)
    ng.links.new(sock_by_id(is_pos.outputs, "Value"), fd)
    ng.links.new(sock_by_id(nz_dn.outputs, "Result"), ad)
    ng.links.new(sock_by_id(nz_up.outputs, "Result"), bd)

    bias_abs = add_node(ng, "ShaderNodeMath", (460, 380), "Bias_Abs")
    bias_abs.operation = "ABSOLUTE"
    bias_abs.use_clamp = True
    ng.links.new(gin.outputs["Normal Z Bias"], sock_by_id(bias_abs.inputs, "Value"))

    nz_gate = add_mix(ng, "FLOAT", factor=0.0, loc=(680, 460), label="Norm_Z_Gate")
    fng, ang, bng, rng = mix_sockets(nz_gate)
    ang.default_value = 1.0
    ng.links.new(sock_by_id(bias_abs.outputs, "Value"), fng)
    ng.links.new(rd, bng)

    # Combine Mask * Z_Band * Normal_Z_Gate
    m2 = add_node(ng, "ShaderNodeMath", (880, 40), "Mask_x_ZBand")
    m2.operation = "MULTIPLY"
    m2.use_clamp = True
    ng.links.new(sock_by_id(m1.outputs, "Value"), sock_by_id(m2.inputs, "Value"))
    ng.links.new(sock_by_id(z_band.outputs, "Value"), sock_by_id(m2.inputs, "Value_001"))

    m3 = add_node(ng, "ShaderNodeMath", (1020, 40), "Final_Hotspot_Mask")
    m3.operation = "MULTIPLY"
    m3.use_clamp = True
    ng.links.new(sock_by_id(m2.outputs, "Value"), sock_by_id(m3.inputs, "Value"))
    ng.links.new(rng, sock_by_id(m3.inputs, "Value_001"))

    ng.links.new(sock_by_id(m3.outputs, "Value"), gout.inputs["Hotspot Mask"])


def _resolve_vector_or_object(
    ng: bpy.types.ShaderNodeTree,
    vec_in_sock: Any,
    fallback_output: str = "Object",
    loc: tuple[float, float] = (-1180, 120),
    prefix: str = "VecGuard",
) -> Any:
    """Guard against unlinked NodeGroupInput Vector=(0,0,0): fallback to TexCoord.`fallback_output`."""
    tc = add_node(ng, "ShaderNodeTexCoord", (loc[0], loc[1] - 140), f"{prefix}_TexCoord")
    vlen = add_node(ng, "ShaderNodeVectorMath", (loc[0], loc[1] + 20), f"{prefix}_Len")
    vlen.operation = "LENGTH"
    ng.links.new(vec_in_sock, sock_by_id(vlen.inputs, "Vector"))

    has_v = add_node(ng, "ShaderNodeMath", (loc[0] + 160, loc[1] + 20), f"{prefix}_HasVec")
    has_v.operation = "GREATER_THAN"
    sock_by_id(has_v.inputs, "Value_001").default_value = 1e-6
    ng.links.new(sock_by_id(vlen.outputs, "Value"), sock_by_id(has_v.inputs, "Value"))

    pick = add_mix(ng, "VECTOR", factor=0.0, loc=(loc[0] + 320, loc[1]), label=f"{prefix}_Pick")
    fp, ap, bp, rp = mix_sockets(pick)
    ng.links.new(sock_by_id(has_v.outputs, "Value"), fp)
    ng.links.new(sock_by_id(tc.outputs, fallback_output), ap)
    ng.links.new(vec_in_sock, bp)
    return rp


# ---------------------------------------------------------------------------
# 12. NG_CarbonWeave_Clearcoat (+ alias NG_CarbonWeave)
# ---------------------------------------------------------------------------

def _build_carbon_weave_clearcoat(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Weave Scale", "INPUT", "NodeSocketFloat", 500.0, 1.0, 5000.0)
    _add_socket(ng, "Fiber Dark Color", "INPUT", "NodeSocketColor", (0.008, 0.0085, 0.0095, 1.0))
    _add_socket(ng, "Fiber Sheen Color", "INPUT", "NodeSocketColor", (0.032, 0.034, 0.038, 1.0))
    _add_socket(ng, "Base Roughness", "INPUT", "NodeSocketFloat", 0.26, 0.05, 0.85)
    _add_socket(ng, "Coat Weight", "INPUT", "NodeSocketFloat", 1.0, 0.0, 1.0)
    _add_socket(ng, "Coat Roughness", "INPUT", "NodeSocketFloat", 0.03, 0.005, 0.35)
    _add_socket(ng, "Base Weave Bump", "INPUT", "NodeSocketFloat", 0.05, 0.0, 0.15)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Base Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Twill Mask", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1480, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (960, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1220, 180), prefix="CFVec")

    vsc = add_node(ng, "ShaderNodeVectorMath", (-820, 180), "Scale_UV")
    vsc.operation = "SCALE"
    ng.links.new(vec, sock_by_id(vsc.inputs, "Vector"))
    ng.links.new(gin.outputs["Weave Scale"], sock_by_id(vsc.inputs, "Scale"))

    sep = add_node(ng, "ShaderNodeSeparateXYZ", (-640, 180), "Sep_UV")
    ng.links.new(sock_by_id(vsc.outputs, "Vector"), sock_by_id(sep.inputs, "Vector"))

    # 2x2 Diagonal Twill: floor(u) + floor(v) mod 4 < 2
    fl_u = add_node(ng, "ShaderNodeMath", (-440, 340), "Floor_U")
    fl_u.operation = "FLOOR"
    ng.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(fl_u.inputs, "Value"))

    fl_v = add_node(ng, "ShaderNodeMath", (-440, 200), "Floor_V")
    fl_v.operation = "FLOOR"
    ng.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(fl_v.inputs, "Value"))

    sum_ij = add_node(ng, "ShaderNodeMath", (-260, 280), "Diag_Index")
    sum_ij.operation = "ADD"
    ng.links.new(sock_by_id(fl_u.outputs, "Value"), sock_by_id(sum_ij.inputs, "Value"))
    ng.links.new(sock_by_id(fl_v.outputs, "Value"), sock_by_id(sum_ij.inputs, "Value_001"))

    mod4 = add_node(ng, "ShaderNodeMath", (-100, 280), "Twill_Mod4")
    mod4.operation = "FLOORED_MODULO"
    ng.links.new(sock_by_id(sum_ij.outputs, "Value"), sock_by_id(mod4.inputs, "Value"))
    sock_by_id(mod4.inputs, "Value_001").default_value = 4.0

    warp_sel = add_node(ng, "ShaderNodeMath", (80, 280), "Warp_Select")
    warp_sel.operation = "LESS_THAN"
    ng.links.new(sock_by_id(mod4.outputs, "Value"), sock_by_id(warp_sel.inputs, "Value"))
    sock_by_id(warp_sel.inputs, "Value_001").default_value = 2.0

    # Smooth tow arch crown profile across each cell
    fr_u = add_node(ng, "ShaderNodeMath", (-440, 20), "Fract_U")
    fr_u.operation = "FRACT"
    ng.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(fr_u.inputs, "Value"))

    fr_v = add_node(ng, "ShaderNodeMath", (-440, -120), "Fract_V")
    fr_v.operation = "FRACT"
    ng.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(fr_v.inputs, "Value"))

    pi_u = add_node(ng, "ShaderNodeMath", (-260, 20), "Pi_U")
    pi_u.operation = "MULTIPLY"
    sock_by_id(pi_u.inputs, "Value_001").default_value = math.pi
    ng.links.new(sock_by_id(fr_u.outputs, "Value"), sock_by_id(pi_u.inputs, "Value"))

    sin_u = add_node(ng, "ShaderNodeMath", (-100, 20), "Crown_U")
    sin_u.operation = "SINE"
    ng.links.new(sock_by_id(pi_u.outputs, "Value"), sock_by_id(sin_u.inputs, "Value"))

    pi_v = add_node(ng, "ShaderNodeMath", (-260, -120), "Pi_V")
    pi_v.operation = "MULTIPLY"
    sock_by_id(pi_v.inputs, "Value_001").default_value = math.pi
    ng.links.new(sock_by_id(fr_v.outputs, "Value"), sock_by_id(pi_v.inputs, "Value"))

    sin_v = add_node(ng, "ShaderNodeMath", (-100, -120), "Crown_V")
    sin_v.operation = "SINE"
    ng.links.new(sock_by_id(pi_v.outputs, "Value"), sock_by_id(sin_v.inputs, "Value"))

    # Select crown along active tow orientation
    crown_pick = add_mix(ng, "FLOAT", factor=0.0, loc=(100, -40), label="Tow_Crown_Height")
    fcp, acp, bcp, rcp = mix_sockets(crown_pick)
    ng.links.new(sock_by_id(warp_sel.outputs, "Value"), fcp)
    ng.links.new(sock_by_id(sin_v.outputs, "Value"), acp)
    ng.links.new(sock_by_id(sin_u.outputs, "Value"), bcp)

    # Combine warp/weft alternating luminance with crown shading
    twill_lum = add_mix(ng, "FLOAT", factor=0.0, loc=(280, 200), label="Twill_Luminance")
    ftl, atl, btl, rtl = mix_sockets(twill_lum)
    ng.links.new(sock_by_id(warp_sel.outputs, "Value"), ftl)
    atl.default_value = 0.25
    btl.default_value = 1.0

    twill_mask = add_node(ng, "ShaderNodeMath", (440, 180), "Twill_Mask_Final")
    twill_mask.operation = "MULTIPLY"
    twill_mask.use_clamp = True
    ng.links.new(rtl, sock_by_id(twill_mask.inputs, "Value"))
    ng.links.new(rcp, sock_by_id(twill_mask.inputs, "Value_001"))

    col_mix = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(460, 380), label="Carbon_Fiber_Color")
    fc, ac, bc, rc = mix_sockets(col_mix)
    ng.links.new(sock_by_id(twill_mask.outputs, "Value"), fc)
    ng.links.new(gin.outputs["Fiber Dark Color"], ac)
    ng.links.new(gin.outputs["Fiber Sheen Color"], bc)

    # Subtle warp/weft roughness variation around Base Roughness
    r_lo = add_node(ng, "ShaderNodeMath", (220, -200), "Rough_Lo")
    r_lo.operation = "SUBTRACT"
    sock_by_id(r_lo.inputs, "Value_001").default_value = 0.04
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_lo.inputs, "Value"))

    r_hi = add_node(ng, "ShaderNodeMath", (220, -320), "Rough_Hi")
    r_hi.operation = "ADD"
    sock_by_id(r_hi.inputs, "Value_001").default_value = 0.04
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_hi.inputs, "Value"))

    r_mix = add_mix(ng, "FLOAT", factor=0.5, loc=(420, -240), label="Carbon_Base_Rough")
    frm, arm, brm, rrm = mix_sockets(r_mix)
    ng.links.new(sock_by_id(warp_sel.outputs, "Value"), frm)
    ng.links.new(sock_by_id(r_hi.outputs, "Value"), arm)
    ng.links.new(sock_by_id(r_lo.outputs, "Value"), brm)

    aniso_rot = add_node(ng, "ShaderNodeMath", (420, -400), "Carbon_Aniso_Rot")
    aniso_rot.operation = "MULTIPLY"
    sock_by_id(aniso_rot.inputs, "Value_001").default_value = 0.25
    ng.links.new(sock_by_id(warp_sel.outputs, "Value"), sock_by_id(aniso_rot.inputs, "Value"))

    # Subtle Base Normal STRICTLY on Base layer under clearcoat; Coat Normal stays 100% UNCONNECTED (glass-flat!)
    base_bmp = add_bump(ng, 0.05, 0.00008, 0.08, False, (460, -40), "Carbon_Base_Bump")
    ng.links.new(gin.outputs["Base Weave Bump"], sock_by_id(base_bmp.inputs, "Strength"))
    ng.links.new(rcp, sock_by_id(base_bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (680, 120), "Carbon_Clearcoat_BSDF")
    ng.links.new(rc, sock_by_id(bsdf.inputs, "Base Color"))
    sock_by_id(bsdf.inputs, "Metallic").default_value = 0.12
    ng.links.new(rrm, sock_by_id(bsdf.inputs, "Roughness"))
    sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = 0.50
    sock_by_id(bsdf.inputs, "Anisotropic").default_value = 0.62
    ng.links.new(sock_by_id(aniso_rot.outputs, "Value"), sock_by_id(bsdf.inputs, "Anisotropic Rotation"))
    ng.links.new(sock_by_id(base_bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))
    ng.links.new(gin.outputs["Coat Weight"], sock_by_id(bsdf.inputs, "Coat Weight"))
    ng.links.new(gin.outputs["Coat Roughness"], sock_by_id(bsdf.inputs, "Coat Roughness"))
    sock_by_id(bsdf.inputs, "Coat IOR").default_value = 1.54
    # CRITICAL: Coat Normal intentionally NEVER linked!

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rc, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(base_bmp.outputs, "Normal"), gout.inputs["Base Normal"])
    ng.links.new(sock_by_id(twill_mask.outputs, "Value"), gout.inputs["Twill Mask"])


# ---------------------------------------------------------------------------
# 13. NG_OpticalLens_AR
# ---------------------------------------------------------------------------

def _build_optical_lens_ar(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "AR Hue", "INPUT", "NodeSocketFloat", 0.0, 0.0, 1.0)
    _add_socket(ng, "AR Intensity", "INPUT", "NodeSocketFloat", 0.14, 0.0, 0.50)
    _add_socket(ng, "Glass Roughness", "INPUT", "NodeSocketFloat", 0.006, 0.0, 0.05)
    _add_socket(ng, "Glass IOR", "INPUT", "NodeSocketFloat", 1.52, 1.30, 2.00)
    _add_socket(ng, "Glass Tint", "INPUT", "NodeSocketColor", (0.99, 0.995, 0.992, 1.0))

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Pupil Obsidian BSDF", "OUTPUT", "NodeSocketShader")

    gin = add_node(ng, "NodeGroupInput", (-720, 80), "Input")
    gout = add_node(ng, "NodeGroupOutput", (560, 80), "Output")

    # 1. Clean optical glass (NO magenta 607nm thin-film trap!)
    glass = add_node(ng, "ShaderNodeBsdfGlass", (-120, 220), "Optical_Glass")
    ng.links.new(gin.outputs["Glass Tint"], sock_by_id(glass.inputs, "Color"))
    ng.links.new(gin.outputs["Glass Roughness"], sock_by_id(glass.inputs, "Roughness"))
    ng.links.new(gin.outputs["Glass IOR"], sock_by_id(glass.inputs, "IOR"))

    # 2. Subtle emerald (0.0) -> cool sapphire (1.0) grazing AR specular reflection
    ar_col = add_mix(ng, "RGBA", "MIX", factor=0.0, loc=(-360, 0), label="AR_Tint_Mix")
    fa, aa, ba, ra = mix_sockets(ar_col)
    ng.links.new(gin.outputs["AR Hue"], fa)
    aa.default_value = (0.18, 0.78, 0.48, 1.0)
    ba.default_value = (0.22, 0.48, 0.95, 1.0)

    ar_spec = add_node(ng, "ShaderNodeBsdfAnisotropic", (-120, -20), "AR_Coating_Spec")
    ng.links.new(ra, sock_by_id(ar_spec.inputs, "Color"))
    sock_by_id(ar_spec.inputs, "Roughness").default_value = 0.008
    sock_by_id(ar_spec.inputs, "Anisotropy").default_value = 0.0

    fres = add_node(ng, "ShaderNodeFresnel", (-360, 220), "AR_Fresnel")
    sock_by_id(fres.inputs, "IOR").default_value = 1.38

    ar_fac = add_node(ng, "ShaderNodeMath", (-120, 380), "AR_Weight")
    ar_fac.operation = "MULTIPLY"
    ar_fac.use_clamp = True
    ng.links.new(sock_by_id(fres.outputs, "Fac"), sock_by_id(ar_fac.inputs, "Value"))
    ng.links.new(gin.outputs["AR Intensity"], sock_by_id(ar_fac.inputs, "Value_001"))

    mix_sh = add_node(ng, "ShaderNodeMixShader", (240, 140), "Optical_Lens_Mix")
    ng.links.new(sock_by_id(ar_fac.outputs, "Value"), sock_by_id(mix_sh.inputs, "Fac"))
    ng.links.new(sock_by_id(glass.outputs, "BSDF"), sock_by_id(mix_sh.inputs, "Shader"))
    ng.links.new(sock_by_id(ar_spec.outputs, "BSDF"), sock_by_id(mix_sh.inputs, "Shader_001"))

    # 3. Deep obsidian light-trap inner chamber / pupil shader
    pupil = add_node(ng, "ShaderNodeBsdfPrincipled", (160, -220), "Pupil_Obsidian_BSDF")
    sock_by_id(pupil.inputs, "Base Color").default_value = (0.002, 0.002, 0.003, 1.0)
    sock_by_id(pupil.inputs, "Metallic").default_value = 0.0
    sock_by_id(pupil.inputs, "Roughness").default_value = 0.92
    sock_by_id(pupil.inputs, "Specular IOR Level").default_value = 0.04

    ng.links.new(sock_by_id(mix_sh.outputs, "Shader"), gout.inputs["BSDF"])
    ng.links.new(sock_by_id(pupil.outputs, "BSDF"), gout.inputs["Pupil Obsidian BSDF"])


# ---------------------------------------------------------------------------
# 14. NG_TranslucentAgate
# ---------------------------------------------------------------------------

def _build_translucent_agate(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Band Scale", "INPUT", "NodeSocketFloat", 12.0, 0.5, 200.0)
    _add_socket(ng, "Outer Color", "INPUT", "NodeSocketColor", (0.18, 0.08, 0.04, 1.0))
    _add_socket(ng, "Mid Band Color", "INPUT", "NodeSocketColor", (0.55, 0.36, 0.20, 1.0))
    _add_socket(ng, "Inner Silica Color", "INPUT", "NodeSocketColor", (0.78, 0.72, 0.64, 1.0))
    _add_socket(ng, "Transmission", "INPUT", "NodeSocketFloat", 0.58, 0.0, 1.0)
    _add_socket(ng, "Coat Roughness", "INPUT", "NodeSocketFloat", 0.025, 0.005, 0.25)
    _add_socket(ng, "Scatter Density", "INPUT", "NodeSocketFloat", 18.0, 0.0, 200.0)
    _add_socket(ng, "Absorption Density", "INPUT", "NodeSocketFloat", 160.0, 0.0, 800.0)

    _add_socket(ng, "Surface BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Volume", "OUTPUT", "NodeSocketShader")

    gin = add_node(ng, "NodeGroupInput", (-1280, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (860, 60), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1020, 160), prefix="AgVec")

    # Domain-warped organic chalcedony concentric bands (ZERO Voronoi!)
    warp_n = add_node(ng, "ShaderNodeTexNoise", (-640, 280), "Agate_Warp_Noise")
    sock_by_id(warp_n.inputs, "Scale").default_value = 3.2
    sock_by_id(warp_n.inputs, "Detail").default_value = 5.0
    sock_by_id(warp_n.inputs, "Roughness").default_value = 0.58
    ng.links.new(vec, sock_by_id(warp_n.inputs, "Vector"))

    warp_mix = add_mix(ng, "VECTOR", factor=0.18, loc=(-420, 200), label="Agate_Domain_Warp")
    fw, aw, bw, rw = mix_sockets(warp_mix)
    ng.links.new(vec, aw)
    ng.links.new(sock_by_id(warp_n.outputs, "Color"), bw)

    wave = add_node(ng, "ShaderNodeTexWave", (-200, 220), "Agate_Chalcedony_Bands")
    wave.wave_type = "RINGS"
    wave.rings_direction = "SPHERICAL"
    wave.wave_profile = "SIN"
    sock_by_id(wave.inputs, "Distortion").default_value = 5.5
    sock_by_id(wave.inputs, "Detail").default_value = 6.0
    sock_by_id(wave.inputs, "Detail Scale").default_value = 2.0
    sock_by_id(wave.inputs, "Detail Roughness").default_value = 0.55
    ng.links.new(rw, sock_by_id(wave.inputs, "Vector"))
    ng.links.new(gin.outputs["Band Scale"], sock_by_id(wave.inputs, "Scale"))

    # 3-stop mineral color gradient (Outer -> Mid -> Inner Silica)
    m_low = add_map_range(ng, 0.0, 0.55, 0.0, 1.0, "SMOOTHERSTEP", True, (20, 320), "Band_Low")
    ng.links.new(sock_by_id(wave.outputs, "Fac"), sock_by_id(m_low.inputs, "Value"))
    m_hi = add_map_range(ng, 0.48, 0.92, 0.0, 1.0, "SMOOTHERSTEP", True, (20, 140), "Band_High")
    ng.links.new(sock_by_id(wave.outputs, "Fac"), sock_by_id(m_hi.inputs, "Value"))

    c_mid = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(220, 300), label="Outer_To_Mid")
    f1, a1, b1, r1 = mix_sockets(c_mid)
    ng.links.new(sock_by_id(m_low.outputs, "Result"), f1)
    ng.links.new(gin.outputs["Outer Color"], a1)
    ng.links.new(gin.outputs["Mid Band Color"], b1)

    c_fin = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(400, 240), label="Mid_To_Silica")
    f2, a2, b2, r2 = mix_sockets(c_fin)
    ng.links.new(sock_by_id(m_hi.outputs, "Result"), f2)
    ng.links.new(r1, a2)
    ng.links.new(gin.outputs["Inner Silica Color"], b2)

    # Glossy cabochon surface with transmission + subtle SSS
    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (600, 220), "Agate_Cabochon_BSDF")
    ng.links.new(r2, sock_by_id(bsdf.inputs, "Base Color"))
    sock_by_id(bsdf.inputs, "Roughness").default_value = 0.06
    sock_by_id(bsdf.inputs, "IOR").default_value = 1.54
    ng.links.new(gin.outputs["Transmission"], sock_by_id(bsdf.inputs, "Transmission Weight"))
    sock_by_id(bsdf.inputs, "Subsurface Weight").default_value = 0.25
    sock_by_id(bsdf.inputs, "Subsurface Scale").default_value = 0.004
    sock_by_id(bsdf.inputs, "Coat Weight").default_value = 1.0
    ng.links.new(gin.outputs["Coat Roughness"], sock_by_id(bsdf.inputs, "Coat Roughness"))
    sock_by_id(bsdf.inputs, "Coat IOR").default_value = 1.54

    # Translucent silica volume depth (VolumeScatter + VolumeAbsorption)
    v_scat = add_node(ng, "ShaderNodeVolumeScatter", (340, -160), "Agate_Silica_Scatter")
    ng.links.new(gin.outputs["Inner Silica Color"], sock_by_id(v_scat.inputs, "Color"))
    ng.links.new(gin.outputs["Scatter Density"], sock_by_id(v_scat.inputs, "Density"))
    sock_by_id(v_scat.inputs, "Anisotropy").default_value = 0.55

    v_abs = add_node(ng, "ShaderNodeVolumeAbsorption", (340, -340), "Agate_Mineral_Absorption")
    ng.links.new(gin.outputs["Mid Band Color"], sock_by_id(v_abs.inputs, "Color"))
    ng.links.new(gin.outputs["Absorption Density"], sock_by_id(v_abs.inputs, "Density"))

    v_add = add_node(ng, "ShaderNodeAddShader", (600, -240), "Agate_Volume_Add")
    ng.links.new(sock_by_id(v_scat.outputs, "Volume"), sock_by_id(v_add.inputs, "Shader"))
    ng.links.new(sock_by_id(v_abs.outputs, "Volume"), sock_by_id(v_add.inputs, "Shader_001"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["Surface BSDF"])
    ng.links.new(sock_by_id(v_add.outputs, "Shader"), gout.inputs["Volume"])


# ---------------------------------------------------------------------------
# 15. NG_AcousticMesh
# ---------------------------------------------------------------------------

def _build_acoustic_mesh(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Pitch mm", "INPUT", "NodeSocketFloat", 1.4, 0.2, 20.0)
    _add_socket(ng, "Thread Color A", "INPUT", "NodeSocketColor", (0.06, 0.062, 0.066, 1.0))
    _add_socket(ng, "Thread Color B", "INPUT", "NodeSocketColor", (0.11, 0.114, 0.12, 1.0))
    _add_socket(ng, "Gap Color", "INPUT", "NodeSocketColor", (0.008, 0.009, 0.010, 1.0))
    _add_socket(ng, "Bump Strength", "INPUT", "NodeSocketFloat", 0.82, 0.0, 1.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.68, 0.15, 0.95)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Gap AO Mask", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1500, 80), "Input")
    gout = add_node(ng, "NodeGroupOutput", (1020, 80), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "UV", loc=(-1260, 160), prefix="MeshVec")

    # Convert Pitch mm -> cycles per meter (assuming 1.0 UV = 1.0 m)
    safe_p = add_node(ng, "ShaderNodeMath", (-1020, -60), "Safe_Pitch")
    safe_p.operation = "MAXIMUM"
    sock_by_id(safe_p.inputs, "Value_001").default_value = 0.1
    ng.links.new(gin.outputs["Pitch mm"], sock_by_id(safe_p.inputs, "Value"))

    freq = add_node(ng, "ShaderNodeMath", (-860, -60), "Cycles_Per_M")
    freq.operation = "DIVIDE"
    sock_by_id(freq.inputs, "Value").default_value = 1000.0
    ng.links.new(sock_by_id(safe_p.outputs, "Value"), sock_by_id(freq.inputs, "Value_001"))

    vsc = add_node(ng, "ShaderNodeVectorMath", (-680, 140), "Scale_Pitch")
    vsc.operation = "SCALE"
    ng.links.new(vec, sock_by_id(vsc.inputs, "Vector"))
    ng.links.new(sock_by_id(freq.outputs, "Value"), sock_by_id(vsc.inputs, "Scale"))

    sep = add_node(ng, "ShaderNodeSeparateXYZ", (-500, 140), "Sep_MeshUV")
    ng.links.new(sock_by_id(vsc.outputs, "Vector"), sock_by_id(sep.inputs, "Vector"))

    # Exact orthogonal interlaced warp & weft: wx = 0.5+0.5*cos(2pi*u), wy = 0.5+0.5*cos(2pi*v)
    def _cos01(src_sock: Any, mult: float, phase: float, x: float, y: float, lbl: str) -> Any:
        m = add_node(ng, "ShaderNodeMath", (x, y), f"{lbl}_Mul")
        m.operation = "MULTIPLY"
        sock_by_id(m.inputs, "Value_001").default_value = mult
        ng.links.new(src_sock, sock_by_id(m.inputs, "Value"))
        if abs(phase) > 1e-6:
            p_add = add_node(ng, "ShaderNodeMath", (x + 120, y), f"{lbl}_Ph")
            p_add.operation = "ADD"
            sock_by_id(p_add.inputs, "Value_001").default_value = phase
            ng.links.new(sock_by_id(m.outputs, "Value"), sock_by_id(p_add.inputs, "Value"))
            c_in = sock_by_id(p_add.outputs, "Value")
        else:
            c_in = sock_by_id(m.outputs, "Value")
        c = add_node(ng, "ShaderNodeMath", (x + 240, y), f"{lbl}_Cos")
        c.operation = "COSINE"
        ng.links.new(c_in, sock_by_id(c.inputs, "Value"))
        mr = add_map_range(ng, -1.0, 1.0, 0.0, 1.0, "LINEAR", True, (x + 380, y), f"{lbl}_01")
        ng.links.new(sock_by_id(c.outputs, "Value"), sock_by_id(mr.inputs, "Value"))
        return sock_by_id(mr.outputs, "Result")

    wx = _cos01(sock_by_id(sep.outputs, "X"), 2.0 * math.pi, 0.0, -320, 340, "WarpX")
    wy = _cos01(sock_by_id(sep.outputs, "Y"), 2.0 * math.pi, 0.0, -320, 140, "WeftY")
    ou_u = _cos01(sock_by_id(sep.outputs, "Y"), math.pi, 0.0, -320, -60, "OverUnderU")
    ou_v = _cos01(sock_by_id(sep.outputs, "X"), math.pi, math.pi, -320, -260, "OverUnderV")

    # Modulate warp/weft heights for crisp over-under relief
    ou_u_m = add_map_range(ng, 0.0, 1.0, 0.55, 1.0, "LINEAR", True, (180, -40), "ModU")
    ng.links.new(ou_u, sock_by_id(ou_u_m.inputs, "Value"))
    ou_v_m = add_map_range(ng, 0.0, 1.0, 0.55, 1.0, "LINEAR", True, (180, -240), "ModV")
    ng.links.new(ou_v, sock_by_id(ou_v_m.inputs, "Value"))

    hw = add_node(ng, "ShaderNodeMath", (360, 260), "Warp_Height")
    hw.operation = "MULTIPLY"
    ng.links.new(wx, sock_by_id(hw.inputs, "Value"))
    ng.links.new(sock_by_id(ou_u_m.outputs, "Result"), sock_by_id(hw.inputs, "Value_001"))

    hf = add_node(ng, "ShaderNodeMath", (360, 80), "Weft_Height")
    hf.operation = "MULTIPLY"
    ng.links.new(wy, sock_by_id(hf.inputs, "Value"))
    ng.links.new(sock_by_id(ou_v_m.outputs, "Result"), sock_by_id(hf.inputs, "Value_001"))

    hmax = add_node(ng, "ShaderNodeMath", (520, 160), "Weave_Height")
    hmax.operation = "MAXIMUM"
    ng.links.new(sock_by_id(hw.outputs, "Value"), sock_by_id(hmax.inputs, "Value"))
    ng.links.new(sock_by_id(hf.outputs, "Value"), sock_by_id(hmax.inputs, "Value_001"))

    is_warp = add_node(ng, "ShaderNodeMath", (520, 340), "Thread_AB_Sel")
    is_warp.operation = "GREATER_THAN"
    ng.links.new(sock_by_id(hw.outputs, "Value"), sock_by_id(is_warp.inputs, "Value"))
    ng.links.new(sock_by_id(hf.outputs, "Value"), sock_by_id(is_warp.inputs, "Value_001"))

    gap_ao = add_map_range(ng, 0.10, 0.45, 0.0, 1.0, "SMOOTHERSTEP", True, (520, -20), "Gap_AO_Mask")
    ng.links.new(sock_by_id(hmax.outputs, "Value"), sock_by_id(gap_ao.inputs, "Value"))

    th_col = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(680, 340), label="Thread_Color")
    ft, at, bt, rt = mix_sockets(th_col)
    ng.links.new(sock_by_id(is_warp.outputs, "Value"), ft)
    ng.links.new(gin.outputs["Thread Color A"], at)
    ng.links.new(gin.outputs["Thread Color B"], bt)

    final_col = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(820, 260), label="Mesh_Final_Color")
    ff, af, bf, rf = mix_sockets(final_col)
    ng.links.new(sock_by_id(gap_ao.outputs, "Result"), ff)
    ng.links.new(gin.outputs["Gap Color"], af)
    ng.links.new(rt, bf)

    bmp = add_bump(ng, 0.82, 0.00035, 0.06, False, (680, -80), "Acoustic_Mesh_Bump")
    ng.links.new(gin.outputs["Bump Strength"], sock_by_id(bmp.inputs, "Strength"))
    ng.links.new(sock_by_id(hmax.outputs, "Value"), sock_by_id(bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (820, 0), "Acoustic_Mesh_BSDF")
    ng.links.new(rf, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(gin.outputs["Roughness"], sock_by_id(bsdf.inputs, "Roughness"))
    sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = 0.26
    sock_by_id(bsdf.inputs, "Sheen Weight").default_value = 0.22
    sock_by_id(bsdf.inputs, "Sheen Roughness").default_value = 0.55
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rf, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])
    ng.links.new(sock_by_id(gap_ao.outputs, "Result"), gout.inputs["Gap AO Mask"])


# ---------------------------------------------------------------------------
# 16. NG_BeadBlastedMetal
# ---------------------------------------------------------------------------

def _build_bead_blasted_metal(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Metal Color", "INPUT", "NodeSocketColor", (0.62, 0.63, 0.65, 1.0))
    _add_socket(ng, "Edge Tint", "INPUT", "NodeSocketColor", (0.84, 0.85, 0.86, 1.0))
    _add_socket(ng, "Grain Size mm", "INPUT", "NodeSocketFloat", 0.20, 0.05, 2.0)
    _add_socket(ng, "Base Roughness", "INPUT", "NodeSocketFloat", 0.33, 0.08, 0.75)
    _add_socket(ng, "Roughness Variance", "INPUT", "NodeSocketFloat", 0.055, 0.0, 0.18)
    _add_socket(ng, "Bump Distance um", "INPUT", "NodeSocketFloat", 45.0, 1.0, 120.0)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1280, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (860, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1020, 160), prefix="BeadVec")

    safe_g = add_node(ng, "ShaderNodeMath", (-760, -40), "Safe_Grain_mm")
    safe_g.operation = "MAXIMUM"
    sock_by_id(safe_g.inputs, "Value_001").default_value = 0.05
    ng.links.new(gin.outputs["Grain Size mm"], sock_by_id(safe_g.inputs, "Value"))

    g_scale = add_node(ng, "ShaderNodeMath", (-580, -40), "Bead_Freq_Per_M")
    g_scale.operation = "DIVIDE"
    sock_by_id(g_scale.inputs, "Value").default_value = 1000.0
    ng.links.new(sock_by_id(safe_g.outputs, "Value"), sock_by_id(g_scale.inputs, "Value_001"))

    # Primary fine isotropic bead media (0.20mm scale, ZERO low-freq cloudy smudges!)
    n_bead = add_node(ng, "ShaderNodeTexNoise", (-360, 180), "Bead_MicroNoise")
    sock_by_id(n_bead.inputs, "Detail").default_value = 4.5
    sock_by_id(n_bead.inputs, "Roughness").default_value = 0.58
    ng.links.new(vec, sock_by_id(n_bead.inputs, "Vector"))
    ng.links.new(sock_by_id(g_scale.outputs, "Value"), sock_by_id(n_bead.inputs, "Scale"))

    v_scale = add_node(ng, "ShaderNodeMath", (-400, -40), "MicroSparkle_Scale")
    v_scale.operation = "MULTIPLY"
    sock_by_id(v_scale.inputs, "Value_001").default_value = 1.6
    ng.links.new(sock_by_id(g_scale.outputs, "Value"), sock_by_id(v_scale.inputs, "Value"))

    v_glint = add_node(ng, "ShaderNodeTexVoronoi", (-200, -40), "Bead_MicroGlint")
    v_glint.feature = "F1"
    sock_by_id(v_glint.inputs, "Randomness").default_value = 0.85
    ng.links.new(vec, sock_by_id(v_glint.inputs, "Vector"))
    ng.links.new(sock_by_id(v_scale.outputs, "Value"), sock_by_id(v_glint.inputs, "Scale"))

    bead_h = add_mix(ng, "FLOAT", factor=0.42, loc=(20, 80), label="Bead_Height")
    fbh, abh, bbh, rbh = mix_sockets(bead_h)
    ng.links.new(sock_by_id(n_bead.outputs, "Fac"), abh)
    ng.links.new(sock_by_id(v_glint.outputs, "Distance"), bbh)

    # Secondary subtle cast micro-pebble (~0.8mm scale = 0.25x bead_freq) for tactile 200%-zoom sand-cast metal
    cast_sc = add_node(ng, "ShaderNodeMath", (-400, -240), "CastPebble_Scale")
    cast_sc.operation = "MULTIPLY"
    sock_by_id(cast_sc.inputs, "Value_001").default_value = 0.25
    ng.links.new(sock_by_id(g_scale.outputs, "Value"), sock_by_id(cast_sc.inputs, "Value"))

    n_cast = add_node(ng, "ShaderNodeTexNoise", (-200, -240), "Cast_MicroPebble")
    sock_by_id(n_cast.inputs, "Detail").default_value = 3.5
    sock_by_id(n_cast.inputs, "Roughness").default_value = 0.52
    ng.links.new(vec, sock_by_id(n_cast.inputs, "Vector"))
    ng.links.new(sock_by_id(cast_sc.outputs, "Value"), sock_by_id(n_cast.inputs, "Scale"))

    # Tight micro-roughness sparkle modulation (+/- 0.055 around Base Roughness)
    r_cent = add_node(ng, "ShaderNodeMath", (180, 240), "Rough_Centered")
    r_cent.operation = "SUBTRACT"
    sock_by_id(r_cent.inputs, "Value_001").default_value = 0.5
    ng.links.new(rbh, sock_by_id(r_cent.inputs, "Value"))

    r_var2 = add_node(ng, "ShaderNodeMath", (180, 380), "Rough_Var2")
    r_var2.operation = "MULTIPLY"
    sock_by_id(r_var2.inputs, "Value_001").default_value = 2.0
    ng.links.new(gin.outputs["Roughness Variance"], sock_by_id(r_var2.inputs, "Value"))

    r_delta = add_node(ng, "ShaderNodeMath", (340, 280), "Rough_Delta")
    r_delta.operation = "MULTIPLY"
    ng.links.new(sock_by_id(r_cent.outputs, "Value"), sock_by_id(r_delta.inputs, "Value"))
    ng.links.new(sock_by_id(r_var2.outputs, "Value"), sock_by_id(r_delta.inputs, "Value_001"))

    r_out = add_node(ng, "ShaderNodeMath", (500, 280), "Rough_Final")
    r_out.operation = "ADD"
    r_out.use_clamp = True
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_out.inputs, "Value"))
    ng.links.new(sock_by_id(r_delta.outputs, "Value"), sock_by_id(r_out.inputs, "Value_001"))

    # Chained dual-scale bump: subtle 0.8mm cast micro-pebble (35 um, str=0.22) -> fine 0.20mm bead sparkle (45 um, str=0.48)
    bmp_cast = add_bump(ng, 0.22, 0.000035, 0.06, False, (100, -240), "Cast_Pebble_Bump")
    ng.links.new(sock_by_id(n_cast.outputs, "Fac"), sock_by_id(bmp_cast.inputs, "Height"))

    b_dist = add_node(ng, "ShaderNodeMath", (100, -80), "Bump_Dist_M")
    b_dist.operation = "MULTIPLY"
    sock_by_id(b_dist.inputs, "Value_001").default_value = 1e-6
    ng.links.new(gin.outputs["Bump Distance um"], sock_by_id(b_dist.inputs, "Value"))

    bmp = add_bump(ng, 0.48, 0.000045, 0.05, False, (340, -120), "Bead_MicroBump")
    ng.links.new(sock_by_id(b_dist.outputs, "Value"), sock_by_id(bmp.inputs, "Distance"))
    ng.links.new(rbh, sock_by_id(bmp.inputs, "Height"))
    ng.links.new(sock_by_id(bmp_cast.outputs, "Normal"), sock_by_id(bmp.inputs, "Normal"))

    mb = add_node(ng, "ShaderNodeBsdfMetallic", (620, 60), "BeadBlasted_Metal_BSDF")
    mb.fresnel_type = "F82"
    ng.links.new(gin.outputs["Metal Color"], sock_by_id(mb.inputs, "Base Color"))
    ng.links.new(gin.outputs["Edge Tint"], sock_by_id(mb.inputs, "Edge Tint"))
    ng.links.new(sock_by_id(r_out.outputs, "Value"), sock_by_id(mb.inputs, "Roughness"))
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(mb.inputs, "Normal"))

    ng.links.new(sock_by_id(mb.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])
    ng.links.new(sock_by_id(r_out.outputs, "Value"), gout.inputs["Roughness"])


# ---------------------------------------------------------------------------
# 17. NG_LeatherGrain_Soft
# ---------------------------------------------------------------------------

def _apply_scale_coupled_warp(
    ng: bpy.types.ShaderNodeTree,
    vec_sock: Any,
    grain_scale_sock: Any,
    *,
    warp_freq_ratio: float,
    warp_strength: Any,
    loc: tuple[float, float] = (-900, 260),
    prefix: str = "ScaleWarp",
) -> Any:
    """Scale-invariant zero-mean inverse-scale coordinate warp:
    `Warped_Vec = Vec + (Noise(Scale = Grain_Scale * ratio) - 0.5) * (Warp_Strength / max(1.0, Grain_Scale))`
    Guarantees consistent cell-relative wobble at ANY Grain Scale (250..2000) without clumping into foam worms!
    """
    x0, y0 = loc

    w_freq = add_node(ng, "ShaderNodeMath", (x0, y0 + 120), f"{prefix}_NoiseScale")
    w_freq.operation = "MULTIPLY"
    sock_by_id(w_freq.inputs, "Value_001").default_value = float(warp_freq_ratio)
    ng.links.new(grain_scale_sock, sock_by_id(w_freq.inputs, "Value"))

    wn = add_node(ng, "ShaderNodeTexNoise", (x0 + 180, y0 + 120), f"{prefix}_Noise")
    wn.noise_type = "FBM"
    sock_by_id(wn.inputs, "Detail").default_value = 4.0
    sock_by_id(wn.inputs, "Roughness").default_value = 0.55
    ng.links.new(vec_sock, sock_by_id(wn.inputs, "Vector"))
    ng.links.new(sock_by_id(w_freq.outputs, "Value"), sock_by_id(wn.inputs, "Scale"))

    zmean = add_node(ng, "ShaderNodeVectorMath", (x0 + 360, y0 + 120), f"{prefix}_ZeroMean")
    zmean.operation = "SUBTRACT"
    sock_by_id(zmean.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)
    ng.links.new(sock_by_id(wn.outputs, "Color"), sock_by_id(zmean.inputs, "Vector"))

    gs_safe = add_node(ng, "ShaderNodeMath", (x0, y0 - 80), f"{prefix}_ScaleSafe")
    gs_safe.operation = "MAXIMUM"
    sock_by_id(gs_safe.inputs, "Value_001").default_value = 1.0
    ng.links.new(grain_scale_sock, sock_by_id(gs_safe.inputs, "Value"))

    w_amp = add_node(ng, "ShaderNodeMath", (x0 + 180, y0 - 80), f"{prefix}_InvAmp")
    w_amp.operation = "DIVIDE"
    if isinstance(warp_strength, (int, float)):
        sock_by_id(w_amp.inputs, "Value").default_value = float(warp_strength)
    else:
        ng.links.new(warp_strength, sock_by_id(w_amp.inputs, "Value"))
    ng.links.new(sock_by_id(gs_safe.outputs, "Value"), sock_by_id(w_amp.inputs, "Value_001"))

    w_off = add_node(ng, "ShaderNodeVectorMath", (x0 + 540, y0 + 40), f"{prefix}_Offset")
    w_off.operation = "SCALE"
    ng.links.new(sock_by_id(zmean.outputs, "Vector"), sock_by_id(w_off.inputs, "Vector"))
    ng.links.new(sock_by_id(w_amp.outputs, "Value"), sock_by_id(w_off.inputs, "Scale"))

    w_add = add_node(ng, "ShaderNodeVectorMath", (x0 + 700, y0 + 20), f"{prefix}_WarpedVec")
    w_add.operation = "ADD"
    ng.links.new(vec_sock, sock_by_id(w_add.inputs, "Vector"))
    ng.links.new(sock_by_id(w_off.outputs, "Vector"), sock_by_id(w_add.inputs, "Vector_001"))
    return sock_by_id(w_add.outputs, "Vector")


def _build_leather_grain_soft(ng: bpy.types.ShaderNodeTree) -> None:
    """Soft full-grain calfskin / Togo bags / shoes / leather sofas (v2.1.0 overhaul).

    Uses scale-coupled warped continuous `DISTANCE_TO_EDGE` interlocking skin creases
    (ZERO isolated `SMOOTH_F1` polka-dot warts!), broad soft-pillow rounding (`POWER 0.48`),
    and DECOUPLED macro hide tonal/oil mottling & burnish roughness with narrow crease-only depth.
    """
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Base Color", "INPUT", "NodeSocketColor", (0.18, 0.075, 0.032, 1.0))
    _add_socket(ng, "Valley Darkening", "INPUT", "NodeSocketFloat", 0.90, 0.60, 1.0)
    _add_socket(ng, "Grain Scale", "INPUT", "NodeSocketFloat", 680.0, 60.0, 3000.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.48, 0.20, 0.85)
    _add_socket(ng, "Specular", "INPUT", "NodeSocketFloat", 0.34, 0.15, 0.55)
    _add_socket(ng, "Bump Strength", "INPUT", "NodeSocketFloat", 0.44, 0.0, 0.85)
    _add_socket(ng, "Bump Distance mm", "INPUT", "NodeSocketFloat", 0.14, 0.03, 0.80)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1640, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (1020, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1380, 160), prefix="LthVec")

    # 1. Scale-coupled zero-mean inverse-scale warp (ratio=0.14, warp=0.38)
    rw = _apply_scale_coupled_warp(
        ng,
        vec,
        gin.outputs["Grain Scale"],
        warp_freq_ratio=0.14,
        warp_strength=0.38,
        loc=(-1020, 240),
        prefix="LeatherSoftWarp",
    )

    # 2. Continuous interlocking skin creases via warped DISTANCE_TO_EDGE + broad soft-pillow rounding (ZERO isolated warts!)
    vor = add_node(ng, "ShaderNodeTexVoronoi", (-260, 220), "Leather_Interlock_Creases")
    vor.feature = "DISTANCE_TO_EDGE"
    sock_by_id(vor.inputs, "Randomness").default_value = 0.88
    ng.links.new(rw, sock_by_id(vor.inputs, "Vector"))
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(vor.inputs, "Scale"))

    peb_map = add_map_range(ng, 0.0, 0.44, 0.0, 1.0, "SMOOTHERSTEP", True, (-60, 220), "Soft_Crease_Smooth")
    ng.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(peb_map.inputs, "Value"))

    peb_pillow = add_node(ng, "ShaderNodeMath", (120, 220), "Soft_Pillow_Round")
    peb_pillow.operation = "POWER"
    peb_pillow.use_clamp = True
    sock_by_id(peb_pillow.inputs, "Value_001").default_value = 0.48
    ng.links.new(sock_by_id(peb_map.outputs, "Result"), sock_by_id(peb_pillow.inputs, "Value"))

    # Narrow crease-only mask (0 inside thin crease grooves, 1 across broad pillow tops — prevents polka-dot rings!)
    crease_line = add_map_range(ng, 0.0, 0.28, 0.0, 1.0, "SMOOTHERSTEP", True, (-60, 440), "Narrow_Crease_Line")
    ng.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(crease_line.inputs, "Value"))

    # 3. Organic hide-suppleness undulation (0.18) + fine hair-follicle micro-pores (0.14)
    undul_sc = add_node(ng, "ShaderNodeMath", (-520, -20), "Undul_Scale")
    undul_sc.operation = "MULTIPLY"
    sock_by_id(undul_sc.inputs, "Value_001").default_value = 0.08
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(undul_sc.inputs, "Value"))

    undul_n = add_node(ng, "ShaderNodeTexNoise", (-300, -20), "Leather_Hide_Suppleness")
    undul_n.noise_type = "FBM"
    sock_by_id(undul_n.inputs, "Detail").default_value = 3.0
    sock_by_id(undul_n.inputs, "Roughness").default_value = 0.52
    ng.links.new(vec, sock_by_id(undul_n.inputs, "Vector"))
    ng.links.new(sock_by_id(undul_sc.outputs, "Value"), sock_by_id(undul_n.inputs, "Scale"))

    pore_sc = add_node(ng, "ShaderNodeMath", (-520, -200), "Pore_Scale")
    pore_sc.operation = "MULTIPLY"
    sock_by_id(pore_sc.inputs, "Value_001").default_value = 6.5
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(pore_sc.inputs, "Value"))

    pore_n = add_node(ng, "ShaderNodeTexNoise", (-300, -200), "Leather_Follicle_Pores")
    pore_n.noise_type = "FBM"
    sock_by_id(pore_n.inputs, "Detail").default_value = 5.0
    sock_by_id(pore_n.inputs, "Roughness").default_value = 0.65
    ng.links.new(vec, sock_by_id(pore_n.inputs, "Vector"))
    ng.links.new(sock_by_id(pore_sc.outputs, "Value"), sock_by_id(pore_n.inputs, "Scale"))

    h1 = add_mix(ng, "FLOAT", factor=0.18, clamp_factor=True, loc=(260, 80), label="Height_Pillow_Undul")
    _, ah1, bh1, rh1 = mix_sockets(h1)
    ng.links.new(sock_by_id(peb_pillow.outputs, "Value"), ah1)
    ng.links.new(sock_by_id(undul_n.outputs, "Fac"), bh1)

    h_blend = add_mix(ng, "FLOAT", factor=0.14, clamp_factor=True, loc=(420, 40), label="Leather_Height")
    _, ahb, bhb, rhb = mix_sockets(h_blend)
    ng.links.new(rh1, ahb)
    ng.links.new(sock_by_id(pore_n.outputs, "Fac"), bhb)

    # 4. DECOUPLED Base Color: independent macro hide tonal/oil mottling (0.90..1.08) + subtle narrow crease depth ONLY
    cm_sc = add_node(ng, "ShaderNodeMath", (-520, 620), "Color_Mottle_Scale")
    cm_sc.operation = "MULTIPLY"
    sock_by_id(cm_sc.inputs, "Value_001").default_value = 0.06
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(cm_sc.inputs, "Value"))

    cm_n = add_node(ng, "ShaderNodeTexNoise", (-300, 620), "Hide_Macro_ColorMottle")
    cm_n.noise_type = "FBM"
    sock_by_id(cm_n.inputs, "Detail").default_value = 4.0
    sock_by_id(cm_n.inputs, "Roughness").default_value = 0.55
    ng.links.new(vec, sock_by_id(cm_n.inputs, "Vector"))
    ng.links.new(sock_by_id(cm_sc.outputs, "Value"), sock_by_id(cm_n.inputs, "Scale"))

    cm_val = add_map_range(ng, 0.22, 0.78, 0.90, 1.08, "SMOOTHERSTEP", True, (-60, 620), "Hide_Tone_090_108")
    ng.links.new(sock_by_id(cm_n.outputs, "Fac"), sock_by_id(cm_val.inputs, "Value"))

    mottled_base = add_node(ng, "ShaderNodeVectorMath", (160, 580), "Mottled_Hide_Base")
    mottled_base.operation = "SCALE"
    ng.links.new(gin.outputs["Base Color"], sock_by_id(mottled_base.inputs, "Vector"))
    ng.links.new(sock_by_id(cm_val.outputs, "Result"), sock_by_id(mottled_base.inputs, "Scale"))

    val_col = add_node(ng, "ShaderNodeVectorMath", (340, 480), "Valley_Color")
    val_col.operation = "SCALE"
    ng.links.new(sock_by_id(mottled_base.outputs, "Vector"), sock_by_id(val_col.inputs, "Vector"))
    ng.links.new(gin.outputs["Valley Darkening"], sock_by_id(val_col.inputs, "Scale"))

    col_out = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(560, 480), label="Leather_Final_Color")
    fc, ac, bc, rc = mix_sockets(col_out)
    ng.links.new(sock_by_id(crease_line.outputs, "Result"), fc)
    ng.links.new(sock_by_id(val_col.outputs, "Vector"), ac)
    ng.links.new(sock_by_id(mottled_base.outputs, "Vector"), bc)

    # 5. DECOUPLED Roughness: independent macro oil/burnish sheen (±0.05) + tiny crease delta (±0.035, 0.07 span)
    rm_sc = add_node(ng, "ShaderNodeMath", (-520, -400), "Rough_Mottle_Scale")
    rm_sc.operation = "MULTIPLY"
    sock_by_id(rm_sc.inputs, "Value_001").default_value = 0.09
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(rm_sc.inputs, "Value"))

    rm_n = add_node(ng, "ShaderNodeTexNoise", (-300, -400), "Hide_Macro_BurnishRough")
    rm_n.noise_type = "FBM"
    sock_by_id(rm_n.inputs, "Detail").default_value = 3.5
    sock_by_id(rm_n.inputs, "Roughness").default_value = 0.52
    ng.links.new(vec, sock_by_id(rm_n.inputs, "Vector"))
    ng.links.new(sock_by_id(rm_sc.outputs, "Value"), sock_by_id(rm_n.inputs, "Scale"))

    rm_delta = add_map_range(ng, 0.22, 0.78, -0.05, 0.05, "SMOOTHERSTEP", True, (-60, -400), "Macro_Rough_Delta")
    ng.links.new(sock_by_id(rm_n.outputs, "Fac"), sock_by_id(rm_delta.inputs, "Value"))

    cr_delta = add_map_range(ng, 0.0, 1.0, 0.035, -0.035, "LINEAR", True, (140, -260), "Crease_Rough_Delta")
    ng.links.new(sock_by_id(crease_line.outputs, "Result"), sock_by_id(cr_delta.inputs, "Value"))

    r_add1 = add_node(ng, "ShaderNodeMath", (180, -420), "Rough_Plus_Macro")
    r_add1.operation = "ADD"
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_add1.inputs, "Value"))
    ng.links.new(sock_by_id(rm_delta.outputs, "Result"), sock_by_id(r_add1.inputs, "Value_001"))

    r_add2 = add_node(ng, "ShaderNodeMath", (360, -380), "Rough_Plus_Crease")
    r_add2.operation = "ADD"
    ng.links.new(sock_by_id(r_add1.outputs, "Value"), sock_by_id(r_add2.inputs, "Value"))
    ng.links.new(sock_by_id(cr_delta.outputs, "Result"), sock_by_id(r_add2.inputs, "Value_001"))

    r_clamp = add_node(ng, "ShaderNodeClamp", (540, -380), "Leather_Final_Rough")
    sock_by_id(r_clamp.inputs, "Min").default_value = 0.10
    sock_by_id(r_clamp.inputs, "Max").default_value = 0.92
    ng.links.new(sock_by_id(r_add2.outputs, "Value"), sock_by_id(r_clamp.inputs, "Value"))

    # 6. Metric Bump (default 0.14 mm)
    b_dist = add_node(ng, "ShaderNodeMath", (340, -560), "Bump_Dist_M")
    b_dist.operation = "MULTIPLY"
    sock_by_id(b_dist.inputs, "Value_001").default_value = 0.001
    ng.links.new(gin.outputs["Bump Distance mm"], sock_by_id(b_dist.inputs, "Value"))

    bmp = add_bump(ng, 0.44, 0.00014, 0.08, False, (560, -540), "Leather_Soft_Bump")
    ng.links.new(gin.outputs["Bump Strength"], sock_by_id(bmp.inputs, "Strength"))
    ng.links.new(sock_by_id(b_dist.outputs, "Value"), sock_by_id(bmp.inputs, "Distance"))
    ng.links.new(rhb, sock_by_id(bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (780, 120), "Leather_Soft_BSDF")
    ng.links.new(rc, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), sock_by_id(bsdf.inputs, "Roughness"))
    ng.links.new(gin.outputs["Specular"], sock_by_id(bsdf.inputs, "Specular IOR Level"))
    sock_by_id(bsdf.inputs, "Sheen Weight").default_value = 0.05
    sock_by_id(bsdf.inputs, "Sheen Roughness").default_value = 0.65
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rc, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# 18. NG_VulcanizedRubber
# ---------------------------------------------------------------------------

def _build_vulcanized_rubber(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Base Color", "INPUT", "NodeSocketColor", (0.012, 0.0125, 0.0135, 1.0))
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.64, 0.35, 0.90)
    _add_socket(ng, "Specular", "INPUT", "NodeSocketFloat", 0.22, 0.12, 0.50)
    _add_socket(ng, "Stipple Scale", "INPUT", "NodeSocketFloat", 1800.0, 100.0, 8000.0)
    _add_socket(ng, "AO Darkening", "INPUT", "NodeSocketFloat", 0.35, 0.0, 0.85)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1180, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (780, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-920, 140), prefix="RubVec")

    # Crevice AO darkening for tire tread grooves & molded ribs
    ao = add_node(ng, "ShaderNodeAmbientOcclusion", (-460, 320), "Rubber_Crevice_AO")
    ao.samples = 8
    sock_by_id(ao.inputs, "Distance").default_value = 0.04

    ao_inv = add_node(ng, "ShaderNodeMath", (-240, 320), "AO_Cavity")
    ao_inv.operation = "SUBTRACT"
    sock_by_id(ao_inv.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(ao.outputs, "AO"), sock_by_id(ao_inv.inputs, "Value_001"))

    ao_mul = add_node(ng, "ShaderNodeMath", (-60, 320), "AO_Strength")
    ao_mul.operation = "MULTIPLY"
    ao_mul.use_clamp = True
    ng.links.new(sock_by_id(ao_inv.outputs, "Value"), sock_by_id(ao_mul.inputs, "Value"))
    ng.links.new(gin.outputs["AO Darkening"], sock_by_id(ao_mul.inputs, "Value_001"))

    ao_gain = add_node(ng, "ShaderNodeMath", (120, 320), "AO_Gain")
    ao_gain.operation = "SUBTRACT"
    ao_gain.use_clamp = True
    sock_by_id(ao_gain.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(ao_mul.outputs, "Value"), sock_by_id(ao_gain.inputs, "Value_001"))

    col_dark = add_node(ng, "ShaderNodeVectorMath", (300, 300), "Rubber_AO_Color")
    col_dark.operation = "SCALE"
    ng.links.new(gin.outputs["Base Color"], sock_by_id(col_dark.inputs, "Vector"))
    ng.links.new(sock_by_id(ao_gain.outputs, "Value"), sock_by_id(col_dark.inputs, "Scale"))

    # Crisp vulcanized micro-stipple (180 um, str=0.35) + tightened Spec=0.22 preventing floor bounce washout
    stip = add_node(ng, "ShaderNodeTexNoise", (-460, 20), "Rubber_MicroStipple")
    sock_by_id(stip.inputs, "Detail").default_value = 6.0
    sock_by_id(stip.inputs, "Roughness").default_value = 0.62
    ng.links.new(vec, sock_by_id(stip.inputs, "Vector"))
    ng.links.new(gin.outputs["Stipple Scale"], sock_by_id(stip.inputs, "Scale"))

    r_mod = add_map_range(ng, 0.2, 0.8, -0.04, 0.04, "LINEAR", True, (-140, 80), "Rubber_Rough_Mod")
    ng.links.new(sock_by_id(stip.outputs, "Fac"), sock_by_id(r_mod.inputs, "Value"))

    r_out = add_node(ng, "ShaderNodeMath", (160, 80), "Rubber_Rough_Final")
    r_out.operation = "ADD"
    r_out.use_clamp = True
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_out.inputs, "Value"))
    ng.links.new(sock_by_id(r_mod.outputs, "Result"), sock_by_id(r_out.inputs, "Value_001"))

    bmp = add_bump(ng, 0.35, 0.00018, 0.08, False, (200, -140), "Rubber_Stipple_Bump")
    ng.links.new(sock_by_id(stip.outputs, "Fac"), sock_by_id(bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (520, 120), "Vulcanized_Rubber_BSDF")
    ng.links.new(sock_by_id(col_dark.outputs, "Vector"), sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(sock_by_id(r_out.outputs, "Value"), sock_by_id(bsdf.inputs, "Roughness"))
    ng.links.new(gin.outputs["Specular"], sock_by_id(bsdf.inputs, "Specular IOR Level"))
    sock_by_id(bsdf.inputs, "Diffuse Roughness").default_value = 0.45
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(sock_by_id(col_dark.outputs, "Vector"), gout.inputs["Base Color"])
    ng.links.new(sock_by_id(r_out.outputs, "Value"), gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# 19. NG_NaturalMarble_Stratified
# ---------------------------------------------------------------------------

def _build_natural_marble_stratified(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Stone Color", "INPUT", "NodeSocketColor", (0.76, 0.74, 0.70, 1.0))
    _add_socket(ng, "Undertone Color", "INPUT", "NodeSocketColor", (0.60, 0.57, 0.52, 1.0))
    _add_socket(ng, "Vein Color", "INPUT", "NodeSocketColor", (0.20, 0.19, 0.18, 1.0))
    _add_socket(ng, "Strata Scale", "INPUT", "NodeSocketFloat", 2.4, 0.2, 30.0)
    _add_socket(ng, "Warp Strength", "INPUT", "NodeSocketFloat", 1.65, 0.0, 6.0)
    _add_socket(ng, "Vein Contrast", "INPUT", "NodeSocketFloat", 0.82, 0.0, 1.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.22, 0.04, 0.75)
    _add_socket(ng, "Coat Weight", "INPUT", "NodeSocketFloat", 0.25, 0.0, 1.0)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1480, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (960, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1220, 180), prefix="MblVec")

    # 2-stage domain warp (ZERO Voronoi anywhere!)
    sc1 = add_node(ng, "ShaderNodeMath", (-920, 340), "Warp1_Scale")
    sc1.operation = "MULTIPLY"
    sock_by_id(sc1.inputs, "Value_001").default_value = 0.65
    ng.links.new(gin.outputs["Strata Scale"], sock_by_id(sc1.inputs, "Value"))

    n1 = add_node(ng, "ShaderNodeTexNoise", (-720, 340), "Marble_MacroFold")
    sock_by_id(n1.inputs, "Detail").default_value = 4.0
    sock_by_id(n1.inputs, "Roughness").default_value = 0.56
    ng.links.new(vec, sock_by_id(n1.inputs, "Vector"))
    ng.links.new(sock_by_id(sc1.outputs, "Value"), sock_by_id(n1.inputs, "Scale"))

    n1_c = add_node(ng, "ShaderNodeVectorMath", (-540, 340), "Warp1_Center")
    n1_c.operation = "SUBTRACT"
    sock_by_id(n1_c.inputs, "Vector_001").default_value = (0.5, 0.5, 0.5)
    ng.links.new(sock_by_id(n1.outputs, "Color"), sock_by_id(n1_c.inputs, "Vector"))

    w1_amp = add_node(ng, "ShaderNodeMath", (-540, 180), "Warp1_Amp")
    w1_amp.operation = "MULTIPLY"
    sock_by_id(w1_amp.inputs, "Value_001").default_value = 0.35
    ng.links.new(gin.outputs["Warp Strength"], sock_by_id(w1_amp.inputs, "Value"))

    w1_vec = add_node(ng, "ShaderNodeVectorMath", (-360, 280), "Warp1_Offset")
    w1_vec.operation = "SCALE"
    ng.links.new(sock_by_id(n1_c.outputs, "Vector"), sock_by_id(w1_vec.inputs, "Vector"))
    ng.links.new(sock_by_id(w1_amp.outputs, "Value"), sock_by_id(w1_vec.inputs, "Scale"))

    p1 = add_node(ng, "ShaderNodeVectorMath", (-180, 240), "Warped_P1")
    p1.operation = "ADD"
    ng.links.new(vec, sock_by_id(p1.inputs, "Vector"))
    ng.links.new(sock_by_id(w1_vec.outputs, "Vector"), sock_by_id(p1.inputs, "Vector_001"))

    # Stage 2 stratified mineral flow
    w_dist = add_node(ng, "ShaderNodeMath", (-180, 40), "Wave_Distort")
    w_dist.operation = "MULTIPLY"
    sock_by_id(w_dist.inputs, "Value_001").default_value = 2.6
    ng.links.new(gin.outputs["Warp Strength"], sock_by_id(w_dist.inputs, "Value"))

    wave = add_node(ng, "ShaderNodeTexWave", (20, 220), "Marble_Strata_Wave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "DIAGONAL"
    wave.wave_profile = "SIN"
    sock_by_id(wave.inputs, "Detail").default_value = 8.0
    sock_by_id(wave.inputs, "Detail Scale").default_value = 2.2
    sock_by_id(wave.inputs, "Detail Roughness").default_value = 0.62
    ng.links.new(sock_by_id(p1.outputs, "Vector"), sock_by_id(wave.inputs, "Vector"))
    ng.links.new(gin.outputs["Strata Scale"], sock_by_id(wave.inputs, "Scale"))
    ng.links.new(sock_by_id(w_dist.outputs, "Value"), sock_by_id(wave.inputs, "Distortion"))

    # Sharp mineral ridge extraction: (1 - |2*wave - 1|)^6
    w2 = add_node(ng, "ShaderNodeMath", (200, 240), "Wave_x2")
    w2.operation = "MULTIPLY"
    sock_by_id(w2.inputs, "Value_001").default_value = 2.0
    ng.links.new(sock_by_id(wave.outputs, "Fac"), sock_by_id(w2.inputs, "Value"))

    wm1 = add_node(ng, "ShaderNodeMath", (340, 240), "Wave_Signed")
    wm1.operation = "SUBTRACT"
    sock_by_id(wm1.inputs, "Value_001").default_value = 1.0
    ng.links.new(sock_by_id(w2.outputs, "Value"), sock_by_id(wm1.inputs, "Value"))

    wabs = add_node(ng, "ShaderNodeMath", (480, 240), "Wave_Abs")
    wabs.operation = "ABSOLUTE"
    ng.links.new(sock_by_id(wm1.outputs, "Value"), sock_by_id(wabs.inputs, "Value"))

    wridge = add_node(ng, "ShaderNodeMath", (480, 100), "Vein_Ridge")
    wridge.operation = "SUBTRACT"
    wridge.use_clamp = True
    sock_by_id(wridge.inputs, "Value").default_value = 1.0
    ng.links.new(sock_by_id(wabs.outputs, "Value"), sock_by_id(wridge.inputs, "Value_001"))

    v_pow = add_node(ng, "ShaderNodeMath", (620, 180), "Vein_Sharpen")
    v_pow.operation = "POWER"
    sock_by_id(v_pow.inputs, "Value_001").default_value = 6.0
    ng.links.new(sock_by_id(wridge.outputs, "Value"), sock_by_id(v_pow.inputs, "Value"))

    # Modulate veins by broad mineral cluster cloud so veins break up naturally
    v_cluster = add_map_range(ng, 0.30, 0.72, 0.15, 1.0, "SMOOTHERSTEP", True, (220, -40), "Vein_Cluster")
    ng.links.new(sock_by_id(n1.outputs, "Fac"), sock_by_id(v_cluster.inputs, "Value"))

    v_mask_raw = add_node(ng, "ShaderNodeMath", (620, 20), "Vein_Clustered")
    v_mask_raw.operation = "MULTIPLY"
    ng.links.new(sock_by_id(v_pow.outputs, "Value"), sock_by_id(v_mask_raw.inputs, "Value"))
    ng.links.new(sock_by_id(v_cluster.outputs, "Result"), sock_by_id(v_mask_raw.inputs, "Value_001"))

    v_mask = add_node(ng, "ShaderNodeMath", (740, 20), "Vein_Final_Mask")
    v_mask.operation = "MULTIPLY"
    v_mask.use_clamp = True
    ng.links.new(sock_by_id(v_mask_raw.outputs, "Value"), sock_by_id(v_mask.inputs, "Value"))
    ng.links.new(gin.outputs["Vein Contrast"], sock_by_id(v_mask.inputs, "Value_001"))

    # Undertone clouds + primary stratified veins
    u_mix = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(460, 420), label="Stone_Undertone")
    fu, au, bu, ru = mix_sockets(u_mix)
    ng.links.new(sock_by_id(n1.outputs, "Fac"), fu)
    ng.links.new(gin.outputs["Stone Color"], au)
    ng.links.new(gin.outputs["Undertone Color"], bu)

    m_col = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(660, 380), label="Marble_Final_Color")
    fm, am, bm, rm = mix_sockets(m_col)
    ng.links.new(sock_by_id(v_mask.outputs, "Value"), fm)
    ng.links.new(ru, am)
    ng.links.new(gin.outputs["Vein Color"], bm)

    # Mineral veins are slightly rougher than calcite stone matrix
    r_add_v = add_node(ng, "ShaderNodeMath", (520, -160), "Vein_Rough_Delta")
    r_add_v.operation = "MULTIPLY"
    sock_by_id(r_add_v.inputs, "Value_001").default_value = 0.07
    ng.links.new(sock_by_id(v_mask.outputs, "Value"), sock_by_id(r_add_v.inputs, "Value"))

    r_fin = add_node(ng, "ShaderNodeMath", (680, -160), "Marble_Final_Rough")
    r_fin.operation = "ADD"
    r_fin.use_clamp = True
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_fin.inputs, "Value"))
    ng.links.new(sock_by_id(r_add_v.outputs, "Value"), sock_by_id(r_fin.inputs, "Value_001"))

    bmp = add_bump(ng, 0.10, 0.000018, 0.08, False, (680, -320), "Marble_Polish_MicroBump")
    ng.links.new(sock_by_id(v_mask.outputs, "Value"), sock_by_id(bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (800, 140), "Natural_Marble_BSDF")
    ng.links.new(rm, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(sock_by_id(r_fin.outputs, "Value"), sock_by_id(bsdf.inputs, "Roughness"))
    sock_by_id(bsdf.inputs, "IOR").default_value = 1.56
    ng.links.new(gin.outputs["Coat Weight"], sock_by_id(bsdf.inputs, "Coat Weight"))
    sock_by_id(bsdf.inputs, "Coat Roughness").default_value = 0.04
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rm, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(r_fin.outputs, "Value"), gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# 20. NG_KilnCeramic_Speckled
# ---------------------------------------------------------------------------

def _build_kiln_ceramic_speckled(ng: bpy.types.ShaderNodeTree) -> None:
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Body Color", "INPUT", "NodeSocketColor", (0.32, 0.26, 0.21, 1.0))
    _add_socket(ng, "Upper Glaze Color", "INPUT", "NodeSocketColor", (0.20, 0.17, 0.14, 1.0))
    _add_socket(ng, "Speckle Color", "INPUT", "NodeSocketColor", (0.045, 0.032, 0.024, 1.0))
    _add_socket(ng, "Glaze Split Z", "INPUT", "NodeSocketFloat", 0.08, -5.0, 5.0)
    _add_socket(ng, "Glaze Roughness", "INPUT", "NodeSocketFloat", 0.14, 0.03, 0.60)
    _add_socket(ng, "Raw Roughness", "INPUT", "NodeSocketFloat", 0.78, 0.30, 0.95)
    _add_socket(ng, "Speckle Density", "INPUT", "NodeSocketFloat", 0.35, 0.0, 1.0)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1440, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (960, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1180, 160), prefix="CerVec")

    # Subtle 3D isotropic domain warp for natural organic speckle placement (ZERO diagonal smears!)
    w_n = add_node(ng, "ShaderNodeTexNoise", (-820, 260), "Ceramic_CoordWarp")
    sock_by_id(w_n.inputs, "Scale").default_value = 18.0
    sock_by_id(w_n.inputs, "Detail").default_value = 4.0
    ng.links.new(vec, sock_by_id(w_n.inputs, "Vector"))

    w_mix = add_mix(ng, "VECTOR", factor=0.025, loc=(-600, 180), label="Ceramic_WarpedCoord")
    fw, aw, bw, rw = mix_sockets(w_mix)
    ng.links.new(vec, aw)
    ng.links.new(sock_by_id(w_n.outputs, "Color"), bw)

    # Multi-scale discrete circular mineral iron speckles (MapRange thresholded + cluster mask gated!)
    sp_fine = add_node(ng, "ShaderNodeTexVoronoi", (-380, 320), "Iron_Speckle_Fine")
    sp_fine.feature = "F1"
    sock_by_id(sp_fine.inputs, "Scale").default_value = 260.0
    sock_by_id(sp_fine.inputs, "Randomness").default_value = 0.95
    ng.links.new(rw, sock_by_id(sp_fine.inputs, "Vector"))

    dot_fine = add_map_range(ng, 0.06, 0.22, 1.0, 0.0, "SMOOTHERSTEP", True, (-160, 320), "Dot_Fine_Mask")
    ng.links.new(sock_by_id(sp_fine.outputs, "Distance"), sock_by_id(dot_fine.inputs, "Value"))

    sp_big = add_node(ng, "ShaderNodeTexVoronoi", (-380, 120), "Iron_Speckle_Coarse")
    sp_big.feature = "F1"
    sock_by_id(sp_big.inputs, "Scale").default_value = 85.0
    sock_by_id(sp_big.inputs, "Randomness").default_value = 0.95
    ng.links.new(rw, sock_by_id(sp_big.inputs, "Vector"))

    dot_big = add_map_range(ng, 0.04, 0.16, 1.0, 0.0, "SMOOTHERSTEP", True, (-160, 120), "Dot_Coarse_Mask")
    ng.links.new(sock_by_id(sp_big.outputs, "Distance"), sock_by_id(dot_big.inputs, "Value"))

    dot_comb = add_node(ng, "ShaderNodeMath", (40, 240), "Speckles_Combined")
    dot_comb.operation = "MAXIMUM"
    ng.links.new(sock_by_id(dot_fine.outputs, "Result"), sock_by_id(dot_comb.inputs, "Value"))
    ng.links.new(sock_by_id(dot_big.outputs, "Result"), sock_by_id(dot_comb.inputs, "Value_001"))

    # Organic mineral cluster gate so speckles cluster naturally rather than evenly
    clust_n = add_node(ng, "ShaderNodeTexNoise", (-380, -80), "Speckle_Cluster_Noise")
    sock_by_id(clust_n.inputs, "Scale").default_value = 12.0
    sock_by_id(clust_n.inputs, "Detail").default_value = 4.0
    ng.links.new(vec, sock_by_id(clust_n.inputs, "Vector"))

    clust_g = add_map_range(ng, 0.32, 0.72, 0.15, 1.0, "SMOOTHERSTEP", True, (-140, -80), "Speckle_Cluster_Gate")
    ng.links.new(sock_by_id(clust_n.outputs, "Fac"), sock_by_id(clust_g.inputs, "Value"))

    sp_gate1 = add_node(ng, "ShaderNodeMath", (200, 180), "Speckle_Gated")
    sp_gate1.operation = "MULTIPLY"
    ng.links.new(sock_by_id(dot_comb.outputs, "Value"), sock_by_id(sp_gate1.inputs, "Value"))
    ng.links.new(sock_by_id(clust_g.outputs, "Result"), sock_by_id(sp_gate1.inputs, "Value_001"))

    sp_final = add_node(ng, "ShaderNodeMath", (360, 180), "Speckle_Final")
    sp_final.operation = "MULTIPLY"
    sp_final.use_clamp = True
    ng.links.new(sock_by_id(sp_gate1.outputs, "Value"), sock_by_id(sp_final.inputs, "Value"))
    ng.links.new(gin.outputs["Speckle Density"], sock_by_id(sp_final.inputs, "Value_001"))

    # Soft vertical kiln glaze transition around Glaze Split Z
    sep_z = add_node(ng, "ShaderNodeSeparateXYZ", (-600, -320), "Ceramic_Z")
    ng.links.new(vec, sock_by_id(sep_z.inputs, "Vector"))

    drip_off = add_map_range(ng, 0.0, 1.0, -0.018, 0.018, "LINEAR", True, (-380, -280), "Glaze_Drip_Noise")
    ng.links.new(sock_by_id(clust_n.outputs, "Fac"), sock_by_id(drip_off.inputs, "Value"))

    z_pert = add_node(ng, "ShaderNodeMath", (-180, -320), "Z_Perturbed")
    z_pert.operation = "ADD"
    ng.links.new(sock_by_id(sep_z.outputs, "Z"), sock_by_id(z_pert.inputs, "Value"))
    ng.links.new(sock_by_id(drip_off.outputs, "Result"), sock_by_id(z_pert.inputs, "Value_001"))

    z_rel = add_node(ng, "ShaderNodeMath", (0, -320), "Z_Minus_Split")
    z_rel.operation = "SUBTRACT"
    ng.links.new(sock_by_id(z_pert.outputs, "Value"), sock_by_id(z_rel.inputs, "Value"))
    ng.links.new(gin.outputs["Glaze Split Z"], sock_by_id(z_rel.inputs, "Value_001"))

    glaze_mask = add_map_range(ng, -0.020, 0.025, 0.0, 1.0, "SMOOTHERSTEP", True, (180, -320), "Glaze_Height_Mask")
    ng.links.new(sock_by_id(z_rel.outputs, "Value"), sock_by_id(glaze_mask.inputs, "Value"))

    # Color: Body -> Upper Glaze -> Iron Speckles
    body_glaze = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(440, 380), label="Body_To_Glaze")
    fbg, abg, bbg, rbg = mix_sockets(body_glaze)
    ng.links.new(sock_by_id(glaze_mask.outputs, "Result"), fbg)
    ng.links.new(gin.outputs["Body Color"], abg)
    ng.links.new(gin.outputs["Upper Glaze Color"], bbg)

    cer_col = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(600, 340), label="Ceramic_Final_Color")
    fcc, acc, bcc, rcc = mix_sockets(cer_col)
    ng.links.new(sock_by_id(sp_final.outputs, "Value"), fcc)
    ng.links.new(rbg, acc)
    ng.links.new(gin.outputs["Speckle Color"], bcc)

    # Roughness & Glaze Coat Weight
    cer_r = add_mix(ng, "FLOAT", factor=0.5, loc=(440, -140), label="Ceramic_Final_Rough")
    fcr, acr, bcr, rcr = mix_sockets(cer_r)
    ng.links.new(sock_by_id(glaze_mask.outputs, "Result"), fcr)
    ng.links.new(gin.outputs["Raw Roughness"], acr)
    ng.links.new(gin.outputs["Glaze Roughness"], bcr)

    coat_w = add_node(ng, "ShaderNodeMath", (440, -320), "Glaze_Coat_Weight")
    coat_w.operation = "MULTIPLY"
    coat_w.use_clamp = True
    sock_by_id(coat_w.inputs, "Value_001").default_value = 0.72
    ng.links.new(sock_by_id(glaze_mask.outputs, "Result"), sock_by_id(coat_w.inputs, "Value"))

    # Stoneware micro-grit bump (stronger on raw foot, softened under kiln glaze)
    grit_n = add_node(ng, "ShaderNodeTexNoise", (40, -480), "Stoneware_Grit")
    sock_by_id(grit_n.inputs, "Scale").default_value = 480.0
    sock_by_id(grit_n.inputs, "Detail").default_value = 6.0
    sock_by_id(grit_n.inputs, "Roughness").default_value = 0.68
    ng.links.new(vec, sock_by_id(grit_n.inputs, "Vector"))

    b_str = add_map_range(ng, 0.0, 1.0, 0.34, 0.08, "LINEAR", True, (340, -480), "Grit_Bump_Strength")
    ng.links.new(sock_by_id(glaze_mask.outputs, "Result"), sock_by_id(b_str.inputs, "Value"))

    bmp = add_bump(ng, 0.25, 0.00014, 0.08, False, (560, -440), "Ceramic_Grit_Bump")
    ng.links.new(sock_by_id(b_str.outputs, "Result"), sock_by_id(bmp.inputs, "Strength"))
    ng.links.new(sock_by_id(grit_n.outputs, "Fac"), sock_by_id(bmp.inputs, "Height"))

    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (760, 120), "Kiln_Ceramic_BSDF")
    ng.links.new(rcc, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(rcr, sock_by_id(bsdf.inputs, "Roughness"))
    sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = 0.44
    ng.links.new(sock_by_id(coat_w.outputs, "Value"), sock_by_id(bsdf.inputs, "Coat Weight"))
    sock_by_id(bsdf.inputs, "Coat Roughness").default_value = 0.05
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rcc, gout.inputs["Base Color"])
    ng.links.new(rcr, gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# 21. NG_CrushedVelvet (Brushed-Nap Crushed Velvet + AO-Gated Microfiber Sheen)
# ---------------------------------------------------------------------------

def _build_crushed_velvet(ng: bpy.types.ShaderNodeTree) -> None:
    """Photorealistic crushed velvet with dual-scale brushed-nap clouds, AO-gated deep folds,
    controlled LayerWeight grazing flop (never chalky pastel white on cushion tops!),
    near-zero plastic specular (0.05), and ultra-fine microfiber pile relief.
    """
    _add_socket(ng, "Base Color", "INPUT", "NodeSocketColor", (0.22, 0.018, 0.032, 1.0))
    _add_socket(ng, "Sheen Color", "INPUT", "NodeSocketColor", (0.94, 0.56, 0.64, 1.0))
    _add_socket(ng, "Nap Scale", "INPUT", "NodeSocketFloat", 3.0, 0.1, 200.0)
    _add_socket(ng, "Pile Scale", "INPUT", "NodeSocketFloat", 3200.0, 100.0, 30000.0)
    _add_socket(ng, "Grazing Strength", "INPUT", "NodeSocketFloat", 0.72, 0.0, 1.0)
    _add_socket(ng, "Bump Strength", "INPUT", "NodeSocketFloat", 0.42, 0.0, 1.0)
    _add_socket(ng, "Base Roughness", "INPUT", "NodeSocketFloat", 0.78, 0.35, 0.98)
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "Nap Mask", "OUTPUT", "NodeSocketFloat")

    gin = add_node(ng, "NodeGroupInput", (-1560, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (1120, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1300, 140), prefix="VelVec")

    # 1. Dual-scale brushed-nap cloud: Macro (Nap Scale, Detail=5.0, Distortion=0.55) + Meso (Nap Scale * 4.2)
    nap_map = add_node(ng, "ShaderNodeMapping", (-940, 260), "Velvet_Nap_BrushDir")
    sock_by_id(nap_map.inputs, "Scale").default_value = (1.0, 1.75, 1.2)
    ng.links.new(vec, sock_by_id(nap_map.inputs, "Vector"))

    nap_macro = add_node(ng, "ShaderNodeTexNoise", (-720, 340), "Velvet_Nap_Macro")
    nap_macro.noise_type = "FBM"
    sock_by_id(nap_macro.inputs, "Detail").default_value = 5.0
    sock_by_id(nap_macro.inputs, "Roughness").default_value = 0.56
    sock_by_id(nap_macro.inputs, "Distortion").default_value = 0.55
    ng.links.new(sock_by_id(nap_map.outputs, "Vector"), sock_by_id(nap_macro.inputs, "Vector"))
    ng.links.new(gin.outputs["Nap Scale"], sock_by_id(nap_macro.inputs, "Scale"))

    meso_sc = add_node(ng, "ShaderNodeMath", (-940, 20), "Velvet_Meso_Scale")
    meso_sc.operation = "MULTIPLY"
    sock_by_id(meso_sc.inputs, "Value_001").default_value = 4.2
    ng.links.new(gin.outputs["Nap Scale"], sock_by_id(meso_sc.inputs, "Value"))

    nap_meso = add_node(ng, "ShaderNodeTexNoise", (-720, 80), "Velvet_Nap_Meso")
    nap_meso.noise_type = "FBM"
    sock_by_id(nap_meso.inputs, "Detail").default_value = 5.0
    sock_by_id(nap_meso.inputs, "Roughness").default_value = 0.60
    sock_by_id(nap_meso.inputs, "Distortion").default_value = 0.35
    ng.links.new(sock_by_id(nap_map.outputs, "Vector"), sock_by_id(nap_meso.inputs, "Vector"))
    ng.links.new(sock_by_id(meso_sc.outputs, "Value"), sock_by_id(nap_meso.inputs, "Scale"))

    nap_mix = add_mix(ng, "FLOAT", factor=0.32, clamp_factor=True, loc=(-480, 220), label="Velvet_Nap_Blend")
    _, anm, bnm, nap_fac = mix_sockets(nap_mix)
    ng.links.new(sock_by_id(nap_macro.outputs, "Fac"), anm)
    ng.links.new(sock_by_id(nap_meso.outputs, "Fac"), bnm)

    # 2. AO fold gating so deep tufted creases stay rich dark velvety shadows (no glowing grey folds!)
    ao = add_node(ng, "ShaderNodeAmbientOcclusion", (-720, -180), "Velvet_Fold_AO")
    ao.samples = 8
    sock_by_id(ao.inputs, "Distance").default_value = 0.065

    ao_col_gate = add_map_range(ng, 0.20, 0.92, 0.52, 1.0, "SMOOTHERSTEP", True, (-480, -120), "AO_Fold_ColorGate")
    ng.links.new(sock_by_id(ao.outputs, "AO"), sock_by_id(ao_col_gate.inputs, "Value"))

    ao_sheen_gate = add_map_range(ng, 0.25, 0.95, 0.14, 1.0, "SMOOTHERSTEP", True, (-480, -320), "AO_Fold_SheenGate")
    ng.links.new(sock_by_id(ao.outputs, "AO"), sock_by_id(ao_sheen_gate.inputs, "Value"))

    # 3. Hand-stroked crushed-nap value modulation (0.76..1.16) * AO fold gate
    nap_val = add_map_range(ng, 0.22, 0.78, 0.76, 1.16, "SMOOTHERSTEP", True, (-220, 380), "Nap_Value_076_116")
    ng.links.new(nap_fac, sock_by_id(nap_val.inputs, "Value"))

    nap_val_ao = add_node(ng, "ShaderNodeMath", (-20, 380), "Nap_Value_x_AO")
    nap_val_ao.operation = "MULTIPLY"
    ng.links.new(sock_by_id(nap_val.outputs, "Result"), sock_by_id(nap_val_ao.inputs, "Value"))
    ng.links.new(sock_by_id(ao_col_gate.outputs, "Result"), sock_by_id(nap_val_ao.inputs, "Value_001"))

    core_col = add_node(ng, "ShaderNodeVectorMath", (180, 400), "Velvet_Core_StrokedColor")
    core_col.operation = "SCALE"
    ng.links.new(gin.outputs["Base Color"], sock_by_id(core_col.inputs, "Vector"))
    ng.links.new(sock_by_id(nap_val_ao.outputs, "Value"), sock_by_id(core_col.inputs, "Scale"))

    # 4. 2-Stage Normal Bump: gentle nap undulation (0.40mm, str=0.18) -> ultra-fine microfiber pile (0.25mm, str=Bump Strength)
    nap_bump = add_bump(ng, 0.18, 0.00040, 0.08, False, (-220, -560), "Velvet_Nap_Undulation")
    ng.links.new(nap_fac, sock_by_id(nap_bump.inputs, "Height"))

    pile_n = add_node(ng, "ShaderNodeTexNoise", (-480, -760), "Velvet_Microfiber_Pile")
    pile_n.noise_type = "FBM"
    sock_by_id(pile_n.inputs, "Detail").default_value = 6.0
    sock_by_id(pile_n.inputs, "Roughness").default_value = 0.65
    ng.links.new(vec, sock_by_id(pile_n.inputs, "Vector"))
    ng.links.new(gin.outputs["Pile Scale"], sock_by_id(pile_n.inputs, "Scale"))

    pile_bump = add_bump(ng, 0.42, 0.00025, 0.08, False, (80, -680), "Velvet_MicroPile_Bump")
    ng.links.new(gin.outputs["Bump Strength"], sock_by_id(pile_bump.inputs, "Strength"))
    ng.links.new(sock_by_id(pile_n.outputs, "Fac"), sock_by_id(pile_bump.inputs, "Height"))
    ng.links.new(sock_by_id(nap_bump.outputs, "Normal"), sock_by_id(pile_bump.inputs, "Normal"))

    # 5. LayerWeight(Blend=0.33) Facing curve tilted by nap_bump -> controlled luminous grazing flop (zero chalky cushion tops!)
    lw = add_node(ng, "ShaderNodeLayerWeight", (-20, 140), "Velvet_Facing_LW")
    sock_by_id(lw.inputs, "Blend").default_value = 0.33
    ng.links.new(sock_by_id(nap_bump.outputs, "Normal"), sock_by_id(lw.inputs, "Normal"))

    f_pow = add_node(ng, "ShaderNodeMath", (160, 140), "Velvet_Facing_Curve")
    f_pow.operation = "POWER"
    f_pow.use_clamp = True
    sock_by_id(f_pow.inputs, "Value_001").default_value = 1.75
    ng.links.new(sock_by_id(lw.outputs, "Facing"), sock_by_id(f_pow.inputs, "Value"))

    nap_flop_bias = add_map_range(ng, 0.20, 0.80, 0.72, 1.18, "SMOOTHERSTEP", True, (-20, -40), "Nap_Flop_Mod")
    ng.links.new(nap_fac, sock_by_id(nap_flop_bias.inputs, "Value"))

    g_m1 = add_node(ng, "ShaderNodeMath", (320, 140), "Grazing_x_Strength")
    g_m1.operation = "MULTIPLY"
    ng.links.new(sock_by_id(f_pow.outputs, "Value"), sock_by_id(g_m1.inputs, "Value"))
    ng.links.new(gin.outputs["Grazing Strength"], sock_by_id(g_m1.inputs, "Value_001"))

    g_m2 = add_node(ng, "ShaderNodeMath", (460, 140), "Grazing_x_NapBias")
    g_m2.operation = "MULTIPLY"
    ng.links.new(sock_by_id(g_m1.outputs, "Value"), sock_by_id(g_m2.inputs, "Value"))
    ng.links.new(sock_by_id(nap_flop_bias.outputs, "Result"), sock_by_id(g_m2.inputs, "Value_001"))

    g_m3 = add_node(ng, "ShaderNodeMath", (460, 0), "Grazing_x_AO")
    g_m3.operation = "MULTIPLY"
    ng.links.new(sock_by_id(g_m2.outputs, "Value"), sock_by_id(g_m3.inputs, "Value"))
    ng.links.new(sock_by_id(ao_sheen_gate.outputs, "Result"), sock_by_id(g_m3.inputs, "Value_001"))

    g_cap = add_map_range(ng, 0.0, 1.0, 0.0, 0.56, "LINEAR", True, (600, 140), "Grazing_Flop_Cap")
    ng.links.new(sock_by_id(g_m3.outputs, "Value"), sock_by_id(g_cap.inputs, "Value"))

    final_col = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(660, 340), label="Velvet_Final_Color")
    ffc, afc, bfc, rfc = mix_sockets(final_col)
    ng.links.new(sock_by_id(g_cap.outputs, "Result"), ffc)
    ng.links.new(sock_by_id(core_col.outputs, "Vector"), afc)
    ng.links.new(gin.outputs["Sheen Color"], bfc)

    # 6. Nap-modulated Sheen Weight (0.60..1.00 * AO gate), Sheen Roughness (0.26..0.52), and Base Roughness (±0.07)
    sheen_w_nap = add_map_range(ng, 0.20, 0.80, 0.60, 1.00, "SMOOTHERSTEP", True, (180, -240), "Nap_SheenWeight")
    ng.links.new(nap_fac, sock_by_id(sheen_w_nap.inputs, "Value"))

    sheen_w_ao = add_node(ng, "ShaderNodeMath", (420, -240), "SheenWeight_AO_Gated")
    sheen_w_ao.operation = "MULTIPLY"
    sheen_w_ao.use_clamp = True
    ng.links.new(sock_by_id(sheen_w_nap.outputs, "Result"), sock_by_id(sheen_w_ao.inputs, "Value"))
    ng.links.new(sock_by_id(ao_sheen_gate.outputs, "Result"), sock_by_id(sheen_w_ao.inputs, "Value_001"))

    sheen_r_nap = add_map_range(ng, 0.20, 0.80, 0.52, 0.26, "SMOOTHERSTEP", True, (420, -400), "Nap_SheenRoughness")
    ng.links.new(nap_fac, sock_by_id(sheen_r_nap.inputs, "Value"))

    r_delta = add_map_range(ng, 0.20, 0.80, 0.07, -0.08, "SMOOTHERSTEP", True, (180, -480), "Nap_Rough_Delta")
    ng.links.new(nap_fac, sock_by_id(r_delta.inputs, "Value"))

    r_add = add_node(ng, "ShaderNodeMath", (420, -540), "Velvet_Rough_Apply")
    r_add.operation = "ADD"
    ng.links.new(gin.outputs["Base Roughness"], sock_by_id(r_add.inputs, "Value"))
    ng.links.new(sock_by_id(r_delta.outputs, "Result"), sock_by_id(r_add.inputs, "Value_001"))

    r_clamp = add_node(ng, "ShaderNodeClamp", (600, -540), "Velvet_Rough_Clamp")
    sock_by_id(r_clamp.inputs, "Min").default_value = 0.45
    sock_by_id(r_clamp.inputs, "Max").default_value = 0.96
    ng.links.new(sock_by_id(r_add.outputs, "Value"), sock_by_id(r_clamp.inputs, "Value"))

    # 7. Principled BSDF (Specular IOR Level=0.05 — real velvet relies on microfiber Sheen, not plastic specular!)
    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (860, 120), "Crushed_Velvet_BSDF")
    ng.links.new(rfc, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), sock_by_id(bsdf.inputs, "Roughness"))
    sock_by_id(bsdf.inputs, "Diffuse Roughness").default_value = 0.85
    sock_by_id(bsdf.inputs, "Specular IOR Level").default_value = 0.05
    ng.links.new(sock_by_id(sheen_w_ao.outputs, "Value"), sock_by_id(bsdf.inputs, "Sheen Weight"))
    ng.links.new(sock_by_id(sheen_r_nap.outputs, "Result"), sock_by_id(bsdf.inputs, "Sheen Roughness"))
    ng.links.new(gin.outputs["Sheen Color"], sock_by_id(bsdf.inputs, "Sheen Tint"))
    ng.links.new(sock_by_id(pile_bump.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rfc, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), gout.inputs["Roughness"])
    ng.links.new(sock_by_id(pile_bump.outputs, "Normal"), gout.inputs["Normal"])
    ng.links.new(nap_fac, gout.inputs["Nap Mask"])


# ---------------------------------------------------------------------------
# 22. NG_LeatherGrain_Embossed (Industrial Pressed/Embossed Camera Vulcanite)
# ---------------------------------------------------------------------------

def _build_leather_grain_embossed(ng: bpy.types.ShaderNodeTree) -> None:
    """Dedicated industrial embossed/pressed leatherette (SLR vulcanite, audio wraps, steering wheels, dashboards).

    Uses scale-invariant zero-mean inverse-scale coordinate warp + `Voronoi(DISTANCE_TO_EDGE)`
    rounded via `MapRange(SMOOTHERSTEP, 0..0.36)` + `POWER(0.65)` for broad plump pebbles separated
    by crisp continuous interlocking micro-grooves at shallow `0.08–0.14 mm` relief (`0.11 mm` default).
    """
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Base Color", "INPUT", "NodeSocketColor", (0.014, 0.0145, 0.015, 1.0))
    _add_socket(ng, "Valley Darkening", "INPUT", "NodeSocketFloat", 0.78, 0.45, 1.0)
    _add_socket(ng, "Grain Scale", "INPUT", "NodeSocketFloat", 920.0, 250.0, 2000.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.44, 0.20, 0.85)
    _add_socket(ng, "Specular", "INPUT", "NodeSocketFloat", 0.36, 0.15, 0.55)
    _add_socket(ng, "Bump Strength", "INPUT", "NodeSocketFloat", 0.72, 0.0, 1.0)
    _add_socket(ng, "Bump Distance mm", "INPUT", "NodeSocketFloat", 0.11, 0.04, 0.35)
    _add_socket(ng, "Warp Strength", "INPUT", "NodeSocketFloat", 0.35, 0.0, 0.80)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1620, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (960, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1360, 160), prefix="EmbVec")

    # 1. Scale-invariant zero-mean inverse-scale warp (Warp_Noise_Scale = Grain_Scale * 0.12, Amp = Warp_Strength / max(1, Grain_Scale))
    warped_vec = _apply_scale_coupled_warp(
        ng,
        vec,
        gin.outputs["Grain Scale"],
        warp_freq_ratio=0.12,
        warp_strength=gin.outputs["Warp Strength"],
        loc=(-1000, 240),
        prefix="EmbWarp",
    )

    # 2. Continuous interlocking grooves + plump rounded pebble crowns (DISTANCE_TO_EDGE -> SMOOTHERSTEP(0..0.36) -> POWER(0.65))
    vor = add_node(ng, "ShaderNodeTexVoronoi", (-240, 200), "Embossed_Interlock_Voronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    sock_by_id(vor.inputs, "Randomness").default_value = 0.86
    ng.links.new(warped_vec, sock_by_id(vor.inputs, "Vector"))
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(vor.inputs, "Scale"))

    peb_map = add_map_range(ng, 0.0, 0.36, 0.0, 1.0, "SMOOTHERSTEP", True, (-40, 200), "Embossed_Groove_Smooth")
    ng.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(peb_map.inputs, "Value"))

    peb_round = add_node(ng, "ShaderNodeMath", (140, 200), "Embossed_Crown_Round")
    peb_round.operation = "POWER"
    peb_round.use_clamp = True
    sock_by_id(peb_round.inputs, "Value_001").default_value = 0.65
    ng.links.new(sock_by_id(peb_map.outputs, "Result"), sock_by_id(peb_round.inputs, "Value"))

    # 3. Fine micro-pore overlay (Scale = Grain_Scale * 7.5, blended at 0.10 into height)
    pore_sc = add_node(ng, "ShaderNodeMath", (-460, -100), "Embossed_Pore_Scale")
    pore_sc.operation = "MULTIPLY"
    sock_by_id(pore_sc.inputs, "Value_001").default_value = 7.5
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(pore_sc.inputs, "Value"))

    pore_n = add_node(ng, "ShaderNodeTexNoise", (-240, -100), "Embossed_MicroPores")
    pore_n.noise_type = "FBM"
    sock_by_id(pore_n.inputs, "Detail").default_value = 5.0
    sock_by_id(pore_n.inputs, "Roughness").default_value = 0.65
    ng.links.new(vec, sock_by_id(pore_n.inputs, "Vector"))
    ng.links.new(sock_by_id(pore_sc.outputs, "Value"), sock_by_id(pore_n.inputs, "Scale"))

    h_blend = add_mix(ng, "FLOAT", factor=0.10, clamp_factor=True, loc=(320, 60), label="Embossed_Height")
    _, ahb, bhb, rhb = mix_sockets(h_blend)
    ng.links.new(sock_by_id(peb_round.outputs, "Value"), ahb)
    ng.links.new(sock_by_id(pore_n.outputs, "Fac"), bhb)

    # 4. Color valley darkening (Valley_Color = Base_Color * Valley_Darkening -> mix to Base_Color by rounded crown)
    val_col = add_node(ng, "ShaderNodeVectorMath", (220, 420), "Embossed_Valley_Color")
    val_col.operation = "SCALE"
    ng.links.new(gin.outputs["Base Color"], sock_by_id(val_col.inputs, "Vector"))
    ng.links.new(gin.outputs["Valley Darkening"], sock_by_id(val_col.inputs, "Scale"))

    col_out = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(460, 360), label="Embossed_Final_Color")
    fc, ac, bc, rc = mix_sockets(col_out)
    ng.links.new(sock_by_id(peb_round.outputs, "Value"), fc)
    ng.links.new(sock_by_id(val_col.outputs, "Vector"), ac)
    ng.links.new(gin.outputs["Base Color"], bc)

    # 5. Subtle tactile crown/valley roughness split: crown clamp(R - 0.06, 0.05..0.95), valley clamp(R + 0.10, 0.05..0.95)
    r_crown_raw = add_node(ng, "ShaderNodeMath", (100, -180), "Embossed_Rough_Crown_Raw")
    r_crown_raw.operation = "SUBTRACT"
    sock_by_id(r_crown_raw.inputs, "Value_001").default_value = 0.06
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_crown_raw.inputs, "Value"))

    r_crown = add_node(ng, "ShaderNodeClamp", (260, -180), "Embossed_Rough_Crown")
    sock_by_id(r_crown.inputs, "Min").default_value = 0.05
    sock_by_id(r_crown.inputs, "Max").default_value = 0.95
    ng.links.new(sock_by_id(r_crown_raw.outputs, "Value"), sock_by_id(r_crown.inputs, "Value"))

    r_val_raw = add_node(ng, "ShaderNodeMath", (100, -340), "Embossed_Rough_Valley_Raw")
    r_val_raw.operation = "ADD"
    sock_by_id(r_val_raw.inputs, "Value_001").default_value = 0.10
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_val_raw.inputs, "Value"))

    r_val = add_node(ng, "ShaderNodeClamp", (260, -340), "Embossed_Rough_Valley")
    sock_by_id(r_val.inputs, "Min").default_value = 0.05
    sock_by_id(r_val.inputs, "Max").default_value = 0.95
    ng.links.new(sock_by_id(r_val_raw.outputs, "Value"), sock_by_id(r_val.inputs, "Value"))

    r_out = add_mix(ng, "FLOAT", factor=0.5, loc=(460, -240), label="Embossed_Final_Rough")
    fr, ar, br, rr = mix_sockets(r_out)
    ng.links.new(sock_by_id(peb_round.outputs, "Value"), fr)
    ng.links.new(sock_by_id(r_val.outputs, "Result"), ar)
    ng.links.new(sock_by_id(r_crown.outputs, "Result"), br)

    # 6. Metric shallow embossed bump (default 0.11 mm inside 0.08–0.14 mm camera vulcanite sweet spot!)
    b_dist = add_node(ng, "ShaderNodeMath", (260, -500), "Embossed_Bump_Dist_M")
    b_dist.operation = "MULTIPLY"
    sock_by_id(b_dist.inputs, "Value_001").default_value = 0.001
    ng.links.new(gin.outputs["Bump Distance mm"], sock_by_id(b_dist.inputs, "Value"))

    bmp = add_bump(ng, 0.72, 0.00011, 0.08, False, (480, -440), "Leather_Embossed_Bump")
    ng.links.new(gin.outputs["Bump Strength"], sock_by_id(bmp.inputs, "Strength"))
    ng.links.new(sock_by_id(b_dist.outputs, "Value"), sock_by_id(bmp.inputs, "Distance"))
    ng.links.new(rhb, sock_by_id(bmp.inputs, "Height"))

    # 7. Principled BSDF
    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (700, 120), "Leather_Embossed_BSDF")
    ng.links.new(rc, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(rr, sock_by_id(bsdf.inputs, "Roughness"))
    ng.links.new(gin.outputs["Specular"], sock_by_id(bsdf.inputs, "Specular IOR Level"))
    sock_by_id(bsdf.inputs, "Sheen Weight").default_value = 0.04
    sock_by_id(bsdf.inputs, "Sheen Roughness").default_value = 0.68
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rc, gout.inputs["Base Color"])
    ng.links.new(rr, gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# 23. NG_LeatherGrain_Smooth (Straps, Watch Bands, Belts, Bridle & Nappa Leather)
# ---------------------------------------------------------------------------

def _build_leather_grain_smooth(ng: bpy.types.ShaderNodeTree) -> None:
    """Fine smooth vegetable-tanned bridle / oiled harness / nappa leather for straps, watch bands & belts.

    Blends scale-coupled fine interlocking micro-grain (`0.55`, Scale=1350 -> 0.74mm pitch crisp above Nyquist)
    + follicle micro-pores (`0.28`, 3.5x = 4725) + subtle anisotropic-stretched hide flex undulation (`0.17`)
    into `0.075 mm` relief (`Strength=0.48`), with decoupled waxy pull-up tonal/roughness variation and subtle waxy Coat (0.10 / R=0.34).
    """
    _add_socket(ng, "Vector", "INPUT", "NodeSocketVector")
    _add_socket(ng, "Base Color", "INPUT", "NodeSocketColor", (0.11, 0.042, 0.016, 1.0))
    _add_socket(ng, "Valley Darkening", "INPUT", "NodeSocketFloat", 0.92, 0.65, 1.0)
    _add_socket(ng, "Grain Scale", "INPUT", "NodeSocketFloat", 1350.0, 600.0, 4000.0)
    _add_socket(ng, "Roughness", "INPUT", "NodeSocketFloat", 0.43, 0.18, 0.80)
    _add_socket(ng, "Specular", "INPUT", "NodeSocketFloat", 0.38, 0.15, 0.55)
    _add_socket(ng, "Bump Strength", "INPUT", "NodeSocketFloat", 0.48, 0.0, 0.85)
    _add_socket(ng, "Bump Distance mm", "INPUT", "NodeSocketFloat", 0.075, 0.015, 0.20)

    _add_socket(ng, "BSDF", "OUTPUT", "NodeSocketShader")
    _add_socket(ng, "Base Color", "OUTPUT", "NodeSocketColor")
    _add_socket(ng, "Roughness", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "Normal", "OUTPUT", "NodeSocketVector")

    gin = add_node(ng, "NodeGroupInput", (-1680, 100), "Input")
    gout = add_node(ng, "NodeGroupOutput", (1060, 100), "Output")

    vec = _resolve_vector_or_object(ng, gin.outputs["Vector"], "Object", loc=(-1400, 160), prefix="SmtVec")

    # 1. Scale-coupled fine interlocking micro-grain (0.55 weight): DISTANCE_TO_EDGE -> SMOOTHERSTEP(0..0.42) -> POWER(0.45)
    rw = _apply_scale_coupled_warp(
        ng,
        vec,
        gin.outputs["Grain Scale"],
        warp_freq_ratio=0.14,
        warp_strength=0.36,
        loc=(-1040, 240),
        prefix="SmoothWarp",
    )

    vor = add_node(ng, "ShaderNodeTexVoronoi", (-280, 220), "Smooth_FineMicroGrain")
    vor.feature = "DISTANCE_TO_EDGE"
    sock_by_id(vor.inputs, "Randomness").default_value = 0.88
    ng.links.new(rw, sock_by_id(vor.inputs, "Vector"))
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(vor.inputs, "Scale"))

    gr_map = add_map_range(ng, 0.0, 0.42, 0.0, 1.0, "SMOOTHERSTEP", True, (-80, 220), "Smooth_Grain_Map")
    ng.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(gr_map.inputs, "Value"))

    gr_soft = add_node(ng, "ShaderNodeMath", (100, 220), "Smooth_Grain_Power")
    gr_soft.operation = "POWER"
    gr_soft.use_clamp = True
    sock_by_id(gr_soft.inputs, "Value_001").default_value = 0.45
    ng.links.new(sock_by_id(gr_map.outputs, "Result"), sock_by_id(gr_soft.inputs, "Value"))

    crease_line = add_map_range(ng, 0.0, 0.26, 0.0, 1.0, "SMOOTHERSTEP", True, (-80, 440), "Smooth_Crease_Line")
    ng.links.new(sock_by_id(vor.outputs, "Distance"), sock_by_id(crease_line.inputs, "Value"))

    # 2. Follicle micro-pores (0.28 weight, Scale = Grain_Scale * 3.5 = 4725)
    pore_sc = add_node(ng, "ShaderNodeMath", (-520, -20), "Smooth_Pore_Scale")
    pore_sc.operation = "MULTIPLY"
    sock_by_id(pore_sc.inputs, "Value_001").default_value = 3.5
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(pore_sc.inputs, "Value"))

    pore_n = add_node(ng, "ShaderNodeTexNoise", (-300, -20), "Smooth_Follicle_Pores")
    pore_n.noise_type = "FBM"
    sock_by_id(pore_n.inputs, "Detail").default_value = 6.0
    sock_by_id(pore_n.inputs, "Roughness").default_value = 0.65
    ng.links.new(vec, sock_by_id(pore_n.inputs, "Vector"))
    ng.links.new(sock_by_id(pore_sc.outputs, "Value"), sock_by_id(pore_n.inputs, "Scale"))

    # 3. Subtle organic leather flex / pull-up grain undulation (0.17 weight, Scale = Grain_Scale * 0.035, stretched (1.0, 2.5, 1.0))
    flex_map = add_node(ng, "ShaderNodeMapping", (-720, -220), "Smooth_Flex_Stretch")
    sock_by_id(flex_map.inputs, "Scale").default_value = (1.0, 2.5, 1.0)
    ng.links.new(vec, sock_by_id(flex_map.inputs, "Vector"))

    flex_sc = add_node(ng, "ShaderNodeMath", (-520, -240), "Smooth_Flex_Scale")
    flex_sc.operation = "MULTIPLY"
    sock_by_id(flex_sc.inputs, "Value_001").default_value = 0.035
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(flex_sc.inputs, "Value"))

    flex_n = add_node(ng, "ShaderNodeTexNoise", (-300, -220), "Smooth_Flex_Undulation")
    flex_n.noise_type = "FBM"
    sock_by_id(flex_n.inputs, "Detail").default_value = 4.0
    sock_by_id(flex_n.inputs, "Roughness").default_value = 0.55
    ng.links.new(sock_by_id(flex_map.outputs, "Vector"), sock_by_id(flex_n.inputs, "Vector"))
    ng.links.new(sock_by_id(flex_sc.outputs, "Value"), sock_by_id(flex_n.inputs, "Scale"))

    # Exact weighted height blend: 0.55 micro-grain + 0.28 micro-pores + 0.17 flex undulation
    h_gp = add_mix(ng, "FLOAT", factor=0.3373, clamp_factor=True, loc=(260, 80), label="Smooth_Height_GrainPore")
    _, ah1, bh1, rh1 = mix_sockets(h_gp)
    ng.links.new(sock_by_id(gr_soft.outputs, "Value"), ah1)
    ng.links.new(sock_by_id(pore_n.outputs, "Fac"), bh1)

    h_fin = add_mix(ng, "FLOAT", factor=0.17, clamp_factor=True, loc=(440, 40), label="Smooth_Height_Final")
    _, ah2, bh2, rh_fin = mix_sockets(h_fin)
    ng.links.new(rh1, ah2)
    ng.links.new(sock_by_id(flex_n.outputs, "Fac"), bh2)

    # 4. Decoupled waxy pull-up / oil patina color & roughness (Scale = Grain_Scale * 0.025)
    pu_sc = add_node(ng, "ShaderNodeMath", (-520, 620), "Smooth_Pullup_Scale")
    pu_sc.operation = "MULTIPLY"
    sock_by_id(pu_sc.inputs, "Value_001").default_value = 0.025
    ng.links.new(gin.outputs["Grain Scale"], sock_by_id(pu_sc.inputs, "Value"))

    pu_n = add_node(ng, "ShaderNodeTexNoise", (-300, 620), "Smooth_Waxy_Pullup")
    pu_n.noise_type = "FBM"
    sock_by_id(pu_n.inputs, "Detail").default_value = 4.0
    sock_by_id(pu_n.inputs, "Roughness").default_value = 0.55
    ng.links.new(vec, sock_by_id(pu_n.inputs, "Vector"))
    ng.links.new(sock_by_id(pu_sc.outputs, "Value"), sock_by_id(pu_n.inputs, "Scale"))

    pu_val = add_map_range(ng, 0.20, 0.80, 0.86, 1.12, "SMOOTHERSTEP", True, (-60, 620), "Pullup_Tone_086_112")
    ng.links.new(sock_by_id(pu_n.outputs, "Fac"), sock_by_id(pu_val.inputs, "Value"))

    pu_col = add_node(ng, "ShaderNodeVectorMath", (160, 580), "Pullup_BaseColor")
    pu_col.operation = "SCALE"
    ng.links.new(gin.outputs["Base Color"], sock_by_id(pu_col.inputs, "Vector"))
    ng.links.new(sock_by_id(pu_val.outputs, "Result"), sock_by_id(pu_col.inputs, "Scale"))

    val_col = add_node(ng, "ShaderNodeVectorMath", (340, 480), "Smooth_Valley_Color")
    val_col.operation = "SCALE"
    ng.links.new(sock_by_id(pu_col.outputs, "Vector"), sock_by_id(val_col.inputs, "Vector"))
    ng.links.new(gin.outputs["Valley Darkening"], sock_by_id(val_col.inputs, "Scale"))

    col_out = add_mix(ng, "RGBA", "MIX", factor=0.5, loc=(560, 480), label="Smooth_Final_Color")
    fc, ac, bc, rc = mix_sockets(col_out)
    ng.links.new(sock_by_id(crease_line.outputs, "Result"), fc)
    ng.links.new(sock_by_id(val_col.outputs, "Vector"), ac)
    ng.links.new(sock_by_id(pu_col.outputs, "Vector"), bc)

    # Pull-up oil roughness (±0.055) + tiny narrow crease roughness delta (±0.03, total 0.06 span)
    r_pu_d = add_map_range(ng, 0.20, 0.80, 0.055, -0.055, "SMOOTHERSTEP", True, (-60, -400), "Pullup_Rough_Delta")
    ng.links.new(sock_by_id(pu_n.outputs, "Fac"), sock_by_id(r_pu_d.inputs, "Value"))

    r_cr_d = add_map_range(ng, 0.0, 1.0, 0.03, -0.03, "LINEAR", True, (140, -280), "Smooth_Crease_RoughDelta")
    ng.links.new(sock_by_id(crease_line.outputs, "Result"), sock_by_id(r_cr_d.inputs, "Value"))

    r_add1 = add_node(ng, "ShaderNodeMath", (180, -420), "Smooth_Rough_PlusPullup")
    r_add1.operation = "ADD"
    ng.links.new(gin.outputs["Roughness"], sock_by_id(r_add1.inputs, "Value"))
    ng.links.new(sock_by_id(r_pu_d.outputs, "Result"), sock_by_id(r_add1.inputs, "Value_001"))

    r_add2 = add_node(ng, "ShaderNodeMath", (360, -380), "Smooth_Rough_PlusCrease")
    r_add2.operation = "ADD"
    ng.links.new(sock_by_id(r_add1.outputs, "Value"), sock_by_id(r_add2.inputs, "Value"))
    ng.links.new(sock_by_id(r_cr_d.outputs, "Result"), sock_by_id(r_add2.inputs, "Value_001"))

    r_clamp = add_node(ng, "ShaderNodeClamp", (540, -380), "Smooth_Final_Rough")
    sock_by_id(r_clamp.inputs, "Min").default_value = 0.12
    sock_by_id(r_clamp.inputs, "Max").default_value = 0.90
    ng.links.new(sock_by_id(r_add2.outputs, "Value"), sock_by_id(r_clamp.inputs, "Value"))

    # 5. Crisp 0.075 mm metric bump (above pixel Nyquist at 1280x720, aspect=0.101 <= 0.16)
    b_dist = add_node(ng, "ShaderNodeMath", (340, -560), "Smooth_Bump_Dist_M")
    b_dist.operation = "MULTIPLY"
    sock_by_id(b_dist.inputs, "Value_001").default_value = 0.001
    ng.links.new(gin.outputs["Bump Distance mm"], sock_by_id(b_dist.inputs, "Value"))

    bmp = add_bump(ng, 0.48, 0.000075, 0.08, False, (560, -540), "Leather_Smooth_Bump")
    ng.links.new(gin.outputs["Bump Strength"], sock_by_id(bmp.inputs, "Strength"))
    ng.links.new(sock_by_id(b_dist.outputs, "Value"), sock_by_id(bmp.inputs, "Distance"))
    ng.links.new(rh_fin, sock_by_id(bmp.inputs, "Height"))

    # 6. Principled BSDF (subtle waxy vegetable-tanned leather lustre: Coat=0.10, Coat R=0.34, Coat Normal unconnected!)
    bsdf = add_node(ng, "ShaderNodeBsdfPrincipled", (800, 120), "Leather_Smooth_BSDF")
    ng.links.new(rc, sock_by_id(bsdf.inputs, "Base Color"))
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), sock_by_id(bsdf.inputs, "Roughness"))
    ng.links.new(gin.outputs["Specular"], sock_by_id(bsdf.inputs, "Specular IOR Level"))
    sock_by_id(bsdf.inputs, "Sheen Weight").default_value = 0.04
    sock_by_id(bsdf.inputs, "Sheen Roughness").default_value = 0.60
    sock_by_id(bsdf.inputs, "Coat Weight").default_value = 0.10
    sock_by_id(bsdf.inputs, "Coat Roughness").default_value = 0.34
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(bsdf.inputs, "Normal"))

    ng.links.new(sock_by_id(bsdf.outputs, "BSDF"), gout.inputs["BSDF"])
    ng.links.new(rc, gout.inputs["Base Color"])
    ng.links.new(sock_by_id(r_clamp.outputs, "Result"), gout.inputs["Roughness"])
    ng.links.new(sock_by_id(bmp.outputs, "Normal"), gout.inputs["Normal"])


# ---------------------------------------------------------------------------
# Public Registry & Entry Points
# ---------------------------------------------------------------------------

NODEGROUP_BUILDERS: Dict[str, Callable[[bpy.types.ShaderNodeTree], None]] = {
    "NG_CAD_Curvature_AO_Mask": _build_cad_curvature_ao_mask,
    "NG_AntiTile_NoiseBlend": _build_antitile_noise_blend,
    "NG_AntiTile_VoronoiUV": _build_antitile_voronoi_uv,
    "NG_Triplanar_Normal_Reorient": _build_triplanar_normal_reorient,
    "NG_DualNormal_MetalFlakes": _build_dual_normal_metal_flakes,
    "NG_ThinFilm_Angle_NM": _build_thinfilm_angle_nm,
    "NG_Dispersion_Glass_RGB": _build_dispersion_glass_rgb,
    "NG_Parallax_Depth": _build_parallax_depth,
    "NG_Aniso_Radial_Brushed": _build_aniso_radial_brushed,
    "NG_Surface_Dust_Layer": _build_surface_dust_layer,
    "NG_Spatial_Hotspot_Mask": _build_spatial_hotspot_mask,
    "NG_CarbonWeave_Clearcoat": _build_carbon_weave_clearcoat,
    "NG_OpticalLens_AR": _build_optical_lens_ar,
    "NG_TranslucentAgate": _build_translucent_agate,
    "NG_AcousticMesh": _build_acoustic_mesh,
    "NG_BeadBlastedMetal": _build_bead_blasted_metal,
    "NG_LeatherGrain_Soft": _build_leather_grain_soft,
    "NG_VulcanizedRubber": _build_vulcanized_rubber,
    "NG_NaturalMarble_Stratified": _build_natural_marble_stratified,
    "NG_KilnCeramic_Speckled": _build_kiln_ceramic_speckled,
    "NG_CrushedVelvet": _build_crushed_velvet,
    "NG_LeatherGrain_Embossed": _build_leather_grain_embossed,
    "NG_LeatherGrain_Smooth": _build_leather_grain_smooth,
}

NODEGROUP_ALIASES: Dict[str, str] = {
    "NG_CarbonWeave": "NG_CarbonWeave_Clearcoat",
}


_REQUIRED_INPUTS: Dict[str, tuple[str, ...]] = {
    "NG_CAD_Curvature_AO_Mask": ("Convex AO Distance", "Concave AO Distance", "Chip Sharpness"),
    "NG_Aniso_Radial_Brushed": ("Radial Axis",),
    "NG_CarbonWeave_Clearcoat": ("Weave Scale", "Coat Weight", "Coat Roughness", "Base Weave Bump"),
    "NG_OpticalLens_AR": ("AR Hue", "AR Intensity", "Glass IOR"),
    "NG_TranslucentAgate": ("Scatter Density", "Absorption Density"),
    "NG_AcousticMesh": ("Pitch mm", "Bump Strength"),
    "NG_BeadBlastedMetal": ("Grain Size mm", "Roughness Variance"),
    "NG_LeatherGrain_Soft": ("Grain Scale", "Valley Darkening"),
    "NG_VulcanizedRubber": ("Stipple Scale", "AO Darkening"),
    "NG_NaturalMarble_Stratified": ("Strata Scale", "Warp Strength", "Vein Contrast"),
    "NG_KilnCeramic_Speckled": ("Glaze Split Z", "Speckle Density"),
    "NG_CrushedVelvet": ("Base Color", "Sheen Color", "Nap Scale", "Pile Scale", "Grazing Strength", "Bump Strength", "Base Roughness", "Vector"),
    "NG_LeatherGrain_Embossed": ("Vector", "Base Color", "Valley Darkening", "Grain Scale", "Roughness", "Specular", "Bump Strength", "Bump Distance mm", "Warp Strength"),
    "NG_LeatherGrain_Smooth": ("Vector", "Base Color", "Valley Darkening", "Grain Scale", "Roughness", "Specular", "Bump Strength", "Bump Distance mm"),
}

_REQUIRED_OUTPUTS: Dict[str, tuple[str, ...]] = {
    "NG_CAD_Curvature_AO_Mask": ("Chip Primer Border", "Raw Convex Edge"),
    "NG_CarbonWeave_Clearcoat": ("BSDF", "Base Color", "Base Normal", "Twill Mask"),
    "NG_OpticalLens_AR": ("BSDF", "Pupil Obsidian BSDF"),
    "NG_TranslucentAgate": ("Surface BSDF", "Volume"),
    "NG_AcousticMesh": ("BSDF", "Gap AO Mask"),
    "NG_CrushedVelvet": ("BSDF", "Base Color", "Roughness", "Normal", "Nap Mask"),
    "NG_LeatherGrain_Embossed": ("BSDF", "Base Color", "Roughness", "Normal"),
    "NG_LeatherGrain_Smooth": ("BSDF", "Base Color", "Roughness", "Normal"),
}


def get_or_create_nodegroup(name: str, force_rebuild: bool = False) -> bpy.types.ShaderNodeTree:
    """Get or build one of the 23 standardized Cycles 5.2.1 ShaderNodeGroups (plus aliases).

    Automatically rebuilds if an older `.blend` contains a pre-v2.1.0 version or socket interface.
    """
    canonical = NODEGROUP_ALIASES.get(name, name)
    if canonical not in NODEGROUP_BUILDERS:
        raise KeyError(
            f"Unknown node group '{name}'. Valid: {list(NODEGROUP_BUILDERS.keys())} "
            f"(aliases: {list(NODEGROUP_ALIASES.keys())})"
        )
    existing = bpy.data.node_groups.get(canonical)
    if existing is not None and not force_rebuild:
        if existing.get("_pbr_ng_version") != NODEGROUP_VERSION:
            force_rebuild = True
        if not force_rebuild and canonical in _REQUIRED_INPUTS:
            have_inputs = {i.name for i in existing.interface.items_tree if getattr(i, "in_out", None) == "INPUT"}
            if any(req not in have_inputs for req in _REQUIRED_INPUTS[canonical]):
                force_rebuild = True
        if not force_rebuild and canonical in _REQUIRED_OUTPUTS:
            have_outputs = {i.name for i in existing.interface.items_tree if getattr(i, "in_out", None) == "OUTPUT"}
            if any(req not in have_outputs for req in _REQUIRED_OUTPUTS[canonical]):
                force_rebuild = True
    ng, needs_build = _new_group(canonical, force_rebuild=force_rebuild)
    if needs_build:
        NODEGROUP_BUILDERS[canonical](ng)
        ng["_pbr_ng_version"] = NODEGROUP_VERSION
    return ng


def ensure_all_nodegroups(force_rebuild: bool = False) -> dict:
    """Instantiate all 23 Cycles 5.2.1 ShaderNodeGroups in the active `.blend`."""
    created = []
    for name in NODEGROUP_BUILDERS:
        ng = get_or_create_nodegroup(name, force_rebuild=force_rebuild)
        created.append({
            "name": ng.name,
            "node_count": len(ng.nodes),
            "inputs": [i.name for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT"],
            "outputs": [i.name for i in ng.interface.items_tree if getattr(i, "in_out", None) == "OUTPUT"],
        })
    return {"status": "ok", "count": len(created), "aliases": dict(NODEGROUP_ALIASES), "nodegroups": created}


if __name__ == "__main__":
    import json
    print(json.dumps(ensure_all_nodegroups(force_rebuild=True), indent=2))
