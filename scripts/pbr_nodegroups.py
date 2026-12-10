"""11 Reusable Blender 5.2.1 LTS Cycles ShaderNodeGroup Factories (Skill v1.3).

Node Groups Provided:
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


NODEGROUP_VERSION = "1.3"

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
}


_REQUIRED_INPUTS: Dict[str, tuple[str, ...]] = {
    "NG_CAD_Curvature_AO_Mask": ("Convex AO Distance", "Concave AO Distance", "Chip Sharpness"),
    "NG_Aniso_Radial_Brushed": ("Radial Axis",),
}

_REQUIRED_OUTPUTS: Dict[str, tuple[str, ...]] = {
    "NG_CAD_Curvature_AO_Mask": ("Chip Primer Border", "Raw Convex Edge"),
}


def get_or_create_nodegroup(name: str, force_rebuild: bool = False) -> bpy.types.ShaderNodeTree:
    """Get or build one of the standardized Cycles 5.2.1 ShaderNodeGroups.

    Automatically rebuilds if an older `.blend` contains a pre-v1.3 version or socket interface.
    """
    if name not in NODEGROUP_BUILDERS:
        raise KeyError(f"Unknown node group '{name}'. Valid: {list(NODEGROUP_BUILDERS.keys())}")
    existing = bpy.data.node_groups.get(name)
    if existing is not None and not force_rebuild:
        if existing.get("_pbr_ng_version") != NODEGROUP_VERSION:
            force_rebuild = True
        if not force_rebuild and name in _REQUIRED_INPUTS:
            have_inputs = {i.name for i in existing.interface.items_tree if getattr(i, "in_out", None) == "INPUT"}
            if any(req not in have_inputs for req in _REQUIRED_INPUTS[name]):
                force_rebuild = True
        if not force_rebuild and name in _REQUIRED_OUTPUTS:
            have_outputs = {i.name for i in existing.interface.items_tree if getattr(i, "in_out", None) == "OUTPUT"}
            if any(req not in have_outputs for req in _REQUIRED_OUTPUTS[name]):
                force_rebuild = True
    ng, needs_build = _new_group(name, force_rebuild=force_rebuild)
    if needs_build:
        NODEGROUP_BUILDERS[name](ng)
        ng["_pbr_ng_version"] = NODEGROUP_VERSION
    return ng


def ensure_all_nodegroups(force_rebuild: bool = False) -> dict:
    """Instantiate all 11 Cycles 5.2.1 ShaderNodeGroups in the active `.blend`."""
    created = []
    for name in NODEGROUP_BUILDERS:
        ng = get_or_create_nodegroup(name, force_rebuild=force_rebuild)
        created.append({
            "name": ng.name,
            "node_count": len(ng.nodes),
            "inputs": [i.name for i in ng.interface.items_tree if getattr(i, "in_out", None) == "INPUT"],
            "outputs": [i.name for i in ng.interface.items_tree if getattr(i, "in_out", None) == "OUTPUT"],
        })
    return {"status": "ok", "count": len(created), "nodegroups": created}


if __name__ == "__main__":
    import json
    print(json.dumps(ensure_all_nodegroups(force_rebuild=True), indent=2))
