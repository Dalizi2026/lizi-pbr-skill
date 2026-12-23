"""Unified High-Leverage Facade for 栗子老师的材质 Skill (`lizi-pbr-skill`).

One clean import (`import pbr_skill as pf`) works in BOTH:
- Plain Python (zero bpy required): `pf.photo()`, `pf.pitch()`, `pf.conductor()`, `pf.list_conductors()`
- Blender 5.2.1 LTS Cycles (headless CLI or interactive): `pf.inspect()`, `pf.fix_uv()`,
  `pf.studio()`, `pf.restore_studio()`, `pf.switch_camera()`, `pf.nodegroup()`,
  `pf.ensure_nodegroups()`, `pf.apply_factory_micro()`, `pf.quick_material()`,
  `pf.build_material()`, `pf.fork_slot()`, `pf.add_contact_wear()`, `pf.lint()`,
  `pf.solo_mask()`, `pf.pack()`, `pf.render_preview()`.

Design Philosophy ("Guardrails + Leverage, Zero Handcuffs"):
- Never locks frontier models into JSON forms or rigid templates — native Cycles shaders
  and `pbr_skill` helpers mix freely.
- Provides single-call lighting
  rigs, verified 5.2.1 nodegroups, safe `factory_micro` realism, and Anti-CG lint.
- Default wear is ZERO random scratches / ZERO auto edge-chipping / ZERO unrequested dust.

Official Free Open-Source Repo: https://github.com/Dalizi2026/lizi-pbr-skill | Douyin: 是栗子老师呀
License: CC BY-NC-SA 4.0 (Strictly Non-Commercial / No Resale).
"""

from __future__ import annotations

__version__ = "2.1.0"

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None  # type: ignore


def _imp(name: str) -> Any:
    from importlib import import_module

    if __package__:
        return import_module("." + name, __package__)
    return import_module(name)


def _require_bpy(func_name: str) -> Any:
    if bpy is None:
        raise RuntimeError(f"pbr_skill.{func_name}() requires Blender 5.2+ (bpy not available in plain Python).")
    return bpy


def _resolve_mesh_objects(objects: Optional[Any] = None) -> List[Any]:
    b = _require_bpy("_resolve_mesh_objects")
    sc = b.context.scene
    studio_col = "LOOKDEV_CALIB_STUDIO"
    if objects is None:
        return [
            o for o in sc.objects
            if o.type == "MESH"
            and not o.hide_render
            and not any(c.name == studio_col for c in o.users_collection)
        ]
    if isinstance(objects, (str, b.types.Object)):
        items = [objects]
    else:
        items = list(objects)
    resolved = []
    for item in items:
        obj = b.data.objects.get(item) if isinstance(item, str) else item
        if obj is None or obj.type != "MESH":
            raise ValueError(f"Expected a valid scene MESH object, got: {item!r}")
        resolved.append(obj)
    return resolved


def _resolve_material(mat: Any) -> Any:
    b = _require_bpy("_resolve_material")
    if isinstance(mat, str):
        m = b.data.materials.get(mat)
        if m is None:
            raise KeyError(f"Material '{mat}' not found in bpy.data.materials.")
        return m
    if isinstance(mat, b.types.Material):
        return mat
    raise ValueError(f"Expected Material or material name, got: {mat!r}")


# ---------------------------------------------------------------------------
# 1. Pure-Python + Blender Photo, Pitch & Optical Conductor Helpers
# ---------------------------------------------------------------------------

_CONDUCTOR_ALIASES: Dict[str, str] = {
    "cu": "Cu", "copper": "Cu",
    "ag": "Ag", "silver": "Ag",
    "au": "Au", "gold": "Au", "24k": "Au", "18k": "Au",
    "ni": "Ni", "nickel": "Ni",
    "cr": "Cr", "chrome": "Cr", "chromium": "Cr",
    "ti": "Ti", "titanium": "Ti",
    "fe": "Fe", "iron": "Fe", "steel": "Fe", "stainless": "Fe", "stainless_steel": "Fe",
    "al": "Al", "aluminum": "Al", "aluminium": "Al",
    "zn": "Zn", "zinc": "Zn",
    "pt": "Pt", "platinum": "Pt",
    "cu70zn30": "Cu70Zn30", "brass": "Cu70Zn30", "yellow_brass": "Cu70Zn30",
    "cu90zn10": "Cu90Zn10", "bronze": "Cu90Zn10", "gilding_metal": "Cu90Zn10",
}


def _fresnel_conductor_r(eta: float, k: float, cos_theta: float) -> float:
    """Exact unpolarized air-to-conductor Fresnel reflectance at angle theta."""
    c = max(1e-5, min(1.0, float(cos_theta)))
    c2 = c * c
    n2_k2 = eta * eta + k * k
    two_nc = 2.0 * eta * c
    rs = (n2_k2 - two_nc + c2) / max(1e-9, (n2_k2 + two_nc + c2))
    rp = (n2_k2 * c2 - two_nc + 1.0) / max(1e-9, (n2_k2 * c2 + two_nc + 1.0))
    return max(0.0, min(1.0, 0.5 * (rs + rp)))


def list_conductors() -> List[str]:
    """Return sorted measured conductor symbols available in `assets/optical/conductors.json`."""
    return list(_imp("pbr_optics").metals())


def conductor(metal_name: str) -> dict:
    """Lookup measured optical `(eta, k, linear_f0, edge_tint)` for 12 real metals/alloys.

    Accepts chemical symbols (`'Ti'`, `'Au'`, `'Al'`, `'Cu70Zn30'`) or common names
    (`'titanium'`, `'gold'`, `'steel'`, `'brass'`, `'bronze'`, `'chrome'`, `'aluminum'`).
    """
    optics = _imp("pbr_optics")
    key_raw = str(metal_name).strip()
    symbol = _CONDUCTOR_ALIASES.get(key_raw.lower(), key_raw)
    table = optics._table("conductors")["materials"]
    if symbol not in table:
        # Case-insensitive fallback over exact symbols
        for k_sym in table:
            if k_sym.lower() == key_raw.lower():
                symbol = k_sym
                break
    if symbol not in table:
        raise KeyError(
            f"Unknown conductor '{metal_name}'. Available symbols: {sorted(table.keys())} "
            f"(common aliases: titanium, steel, aluminum, gold, copper, brass, bronze, chrome, silver, nickel, platinum, zinc)."
        )
    rec = table[symbol]
    eta = [round(float(x), 6) for x in rec["eta"]]
    k_val = [round(float(x), 6) for x in rec["k"]]
    f0 = [round(max(0.0, min(1.0, float(x))), 4) for x in rec["linear_f0"]]
    cos82 = math.cos(math.radians(82.0))
    edge_tint = [round(_fresnel_conductor_r(eta[i], k_val[i], cos82), 4) for i in range(3)]
    return {
        "symbol": symbol,
        "query": key_raw,
        "eta": eta,
        "k": k_val,
        "linear_f0": f0,
        "edge_tint": edge_tint,
        "blender_metallic_hint": (
            "Use ShaderNodeBsdfMetallic(fresnel_type='PHYSICAL_CONDUCTOR') with IOR=eta, Extinction=k; "
            "or fresnel_type='F82' with Base Color=linear_f0, Edge Tint=edge_tint."
        ),
        "reference": rec.get("reference"),
    }


def _rgb_saturation_hsv(r: float, g: float, b: float) -> float:
    mx = max(r, g, b)
    mn = min(r, g, b)
    return 0.0 if mx <= 1e-6 else (mx - mn) / mx


def _compute_color_clusters(crop: Any, k: int = 3) -> Tuple[List[dict], float, str]:
    """Deterministic NumPy k-means (k=3) on non-clipped, non-crushed pixels for Mode A palette fidelity."""
    import numpy as np
    core = _imp("pbr_core")

    rgb = crop[:, :, :3].astype(np.float32)
    flat = rgb.reshape(-1, 3)
    valid = (flat.max(axis=1) < 248.0) & (flat.max(axis=1) >= 8.0)
    pts = flat[valid] if int(valid.sum()) >= 16 else flat
    if len(pts) == 0:
        return [], 0.0, "neutral_low_chroma_do_not_hallucinate_vivid_veins"

    # Subsample deterministically to <= 4096 pixels for instant speed
    if len(pts) > 4096:
        step = max(1, len(pts) // 4096)
        pts = pts[::step][:4096]

    luma = pts @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    order = np.argsort(luma)
    n_pts = len(order)
    k_eff = min(max(1, int(k)), n_pts)
    if k_eff == 1:
        centers = np.mean(pts, axis=0, keepdims=True)
        labels = np.zeros(n_pts, dtype=np.int32)
    else:
        q_idx = [int(round((i + 0.5) / k_eff * (n_pts - 1))) for i in range(k_eff)]
        centers = pts[order[q_idx]].copy()
        labels = np.zeros(n_pts, dtype=np.int32)
        for _ in range(12):
            dists = ((pts[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
            new_labels = np.argmin(dists, axis=1)
            if np.array_equal(new_labels, labels):
                break
            labels = new_labels
            for ci in range(k_eff):
                mask = labels == ci
                if np.any(mask):
                    centers[ci] = pts[mask].mean(axis=0)

    total = float(max(1, len(pts)))
    raw_clusters = []
    for ci in range(k_eff):
        cnt = int((labels == ci).sum())
        if cnt == 0:
            continue
        c_rgb = [max(0, min(255, int(round(float(v))))) for v in centers[ci]]
        sat = _rgb_saturation_hsv(c_rgb[0] / 255.0, c_rgb[1] / 255.0, c_rgb[2] / 255.0)
        raw_clusters.append({
            "area_pct": round(cnt / total * 100.0, 2),
            "srgb": c_rgb,
            "hex": f"#{c_rgb[0]:02x}{c_rgb[1]:02x}{c_rgb[2]:02x}",
            "approx_linear_rgb": [round(core.srgb_to_linear(v / 255.0), 4) for v in c_rgb],
            "saturation": round(sat, 4),
        })

    raw_clusters.sort(key=lambda d: -d["area_pct"])
    roles = ("base", "secondary", "sparse_accent")
    for idx, cl in enumerate(raw_clusters):
        cl["role"] = roles[min(idx, len(roles) - 1)]

    max_sat = max((c["saturation"] for c in raw_clusters), default=0.0)
    if max_sat < 0.25:
        guard = "neutral_low_chroma_do_not_hallucinate_vivid_veins"
    elif max_sat < 0.55:
        guard = "moderate_chroma_stay_within_clusters"
    else:
        guard = "high_chroma_match_cluster_ratio"
    return raw_clusters, round(max_sat, 4), guard


def _classify_surface_finish(crop: Any, rec: dict) -> str:
    """Distinguish glass-flat clearcoat over textured weave from glossy, satin, and matte finishes."""
    import numpy as np

    rgb = crop[:, :, :3].astype(np.float32)
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    if luma.size == 0:
        return "matte_diffuse"
    p50 = float(np.percentile(luma, 50))
    p90 = float(np.percentile(luma, 90))
    p95 = float(np.percentile(luma, 95))
    p995 = float(np.percentile(luma, 99.5))
    spike = p995 - p90
    span_hi = p995 - p50
    g75 = float(rec.get("gradient_p75") or 0.0)
    ls = rec.get("local_signal") or {}
    above16 = float(ls.get("above16") or 0.0) if ls.get("usable") else 0.0
    is_patterned = (g75 >= 6.0) or (above16 >= 0.08)

    if spike >= 34.0 and span_hi >= 65.0:
        return "clearcoat_smooth_over_pattern" if is_patterned else "glossy_specular"
    if (p95 - p50) >= 24.0:
        return "satin_sheen"
    return "matte_diffuse"


def _classify_scene_mood(im: Any) -> dict:
    """Classify overall reference photo backdrop brightness, swatch status, color temperature, and matching studio rig."""
    import numpy as np

    rgb = im[:, :, :3].astype(np.float32)
    h, w = rgb.shape[:2]
    luma_weights = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

    # Sample outer border ring (12% margin) AND central 50% core to distinguish full-bleed material swatches
    if h >= 32 and w >= 32:
        bh = max(2, int(h * 0.12))
        bw = max(2, int(w * 0.12))
        border = np.concatenate([
            rgb[:bh, :, :].reshape(-1, 3),
            rgb[-bh:, :, :].reshape(-1, 3),
            rgb[bh:-bh, :bw, :].reshape(-1, 3),
            rgb[bh:-bh, -bw:, :].reshape(-1, 3),
        ], axis=0)
        y0, y1 = int(h * 0.25), max(int(h * 0.25) + 1, int(h * 0.75))
        x0, x1 = int(w * 0.25), max(int(w * 0.25) + 1, int(w * 0.75))
        center_px = rgb[y0:y1, x0:x1, :].reshape(-1, 3)
    else:
        border = rgb.reshape(-1, 3)
        center_px = border

    border_luma = float((border @ luma_weights).mean()) if border.size else 128.0
    center_luma = float((center_px @ luma_weights).mean()) if center_px.size else 128.0
    border_rgb_mean = border.mean(axis=0) if border.size else np.array([128.0, 128.0, 128.0])
    center_rgb_mean = center_px.mean(axis=0) if center_px.size else np.array([128.0, 128.0, 128.0])
    rgb_delta = float(np.max(np.abs(border_rgb_mean - center_rgb_mean)))

    is_material_swatch = (abs(border_luma - center_luma) < 18.0) and (rgb_delta < 22.0)

    all_rgb = rgb.reshape(-1, 3)
    all_luma = float((all_rgb @ luma_weights).mean()) if all_rgb.size else border_luma
    mean_r = float(all_rgb[:, 0].mean()) if all_rgb.size else 128.0
    mean_b = float(all_rgb[:, 2].mean()) if all_rgb.size else 128.0

    if border_luma >= 155.0:
        backdrop_tone = "bright"
    elif border_luma >= 75.0:
        backdrop_tone = "mid"
    else:
        backdrop_tone = "dark"

    rb_diff = mean_r - mean_b
    if rb_diff >= 8.0:
        color_temp = "warm"
    elif rb_diff <= -8.0:
        color_temp = "cool"
    else:
        color_temp = "neutral"

    suggested_surface: Optional[str] = None
    if is_material_swatch:
        # Full-bleed texture/material swatch (e.g. pale natural oak, light ceramic, stone): never force a dark charcoal table under bright swatches!
        if all_luma >= 112.0:
            suggested_rig = "editorial_bright"
            suggested_surface = "warm_limestone" if color_temp == "warm" else "clean_paper"
        elif color_temp == "warm":
            suggested_rig = "wabi_mineral"
            suggested_surface = "mineral_plaster"
        else:
            suggested_rig = "neutral_commercial"
            suggested_surface = "dark_slate"
    else:
        if backdrop_tone == "bright":
            suggested_rig = "editorial_bright"
            suggested_surface = "warm_limestone" if color_temp == "warm" else "clean_paper"
        elif backdrop_tone == "mid" and color_temp == "warm":
            suggested_rig = "wabi_mineral"
            suggested_surface = "mineral_plaster"
        elif backdrop_tone == "dark" and border_luma < 38.0:
            suggested_rig = "luxury_dark"
            suggested_surface = "dark_slate"
        else:
            suggested_rig = "neutral_commercial"
            suggested_surface = "dark_slate"

    return {
        "is_material_swatch": bool(is_material_swatch),
        "backdrop_tone": backdrop_tone,
        "color_temp": color_temp,
        "suggested_rig": suggested_rig,
        "suggested_surface": suggested_surface,
        "border_mean_luma": round(border_luma, 2),
        "center_mean_luma": round(center_luma, 2),
        "rb_balance": round(rb_diff, 2),
    }


def _enrich_photo_measurement(rec: dict, im: Any, box: Sequence[float], periodic: bool) -> dict:
    """Add display-hint hex, linear RGB, 3-cluster palette, chroma guard, finish hint, and optional FFT pitch."""
    core = _imp("pbr_core")
    ref = _imp("pbr_reference")
    enriched = dict(rec)
    ms = rec.get("midtone_srgb")
    if isinstance(ms, str) and ms.strip().startswith("#") and len(ms.strip()) == 7:
        hx = ms.strip().lower()
        enriched["midtone_hex"] = hx
        enriched["approx_linear_rgb"] = [round(c, 4) for c in core.hex_to_linear(hx)]
        enriched["albedo_note"] = "display_hint_only_separate_lighting_and_specular"
    elif isinstance(ms, (list, tuple)) and len(ms) >= 3:
        r_i, g_i, b_i = [max(0, min(255, int(round(float(v))))) for v in ms[:3]]
        enriched["midtone_hex"] = f"#{r_i:02x}{g_i:02x}{b_i:02x}"
        enriched["approx_linear_rgb"] = [
            round(core.srgb_to_linear(r_i / 255.0), 4),
            round(core.srgb_to_linear(g_i / 255.0), 4),
            round(core.srgb_to_linear(b_i / 255.0), 4),
        ]
        enriched["albedo_note"] = "display_hint_only_separate_lighting_and_specular"

    # Extract box crop for v2.1.0 multi-cluster palette + chroma guard + surface finish hint
    h, w = im.shape[:2]
    a, b_y, c, d = [max(0.0, min(1.0, float(v))) for v in box]
    y0, y1 = max(0, min(h - 1, round(b_y * h))), max(1, min(h, round(d * h)))
    x0, x1 = max(0, min(w - 1, round(a * w))), max(1, min(w, round(c * w)))
    crop = im[y0:max(y0 + 1, y1), x0:max(x0 + 1, x1)]

    clusters, max_sat, chroma_guard = _compute_color_clusters(crop, k=3)
    enriched["color_clusters"] = clusters
    enriched["max_saturation"] = max_sat
    enriched["chroma_guard"] = chroma_guard
    enriched["surface_finish_hint"] = _classify_surface_finish(crop, rec)

    # Empirical Mode A Micro-Contrast / Smooth Patina Guard (#17/#19): prevents turning smooth patina into crunchy noise!
    if rec.get("usable"):
        g75 = rec.get("gradient_p75")
        ls = rec.get("local_signal") or {}
        above32 = ls.get("above32") if ls.get("usable") else None
        if g75 is not None:
            g_val = float(g75)
            a_val = float(above32) if above32 is not None else 0.0
            if g_val < 5.5 and a_val < 0.04:
                enriched["surface_contrast_hint"] = "smooth_patina_low_noise"
            elif g_val >= 11.0 or a_val >= 0.10:
                enriched["surface_contrast_hint"] = "high_contrast_distress"
            else:
                enriched["surface_contrast_hint"] = "moderate_grain"

    if periodic and rec.get("usable"):
        try:
            ph = ref.pattern_hints(im, list(box))
            enriched["pattern_hints"] = ph
            if ph.get("peaks"):
                coh = float(rec.get("orientation_confidence") or 0.0)
                enriched["orientation_note"] = (
                    "low_orientation_confidence: visually verify peak axis_deg on crop to avoid specular-dot aliasing"
                    if coh < 0.35
                    else "visually confirm peak axis_deg matches real weave/knurl rows before converting period_px"
                )
        except Exception as exc:
            enriched["pattern_hints_error"] = str(exc)
    return enriched


def photo(
    image_path: Union[str, Path],
    *,
    regions: Optional[Dict[str, Sequence[float]]] = None,
    periodic: bool = False,
) -> dict:
    """Analyze a reference photo (Mode A) in BOTH plain Python and Blender (zero Pillow needed in Blender).

    Separates specular peaks (`>=249`) & crushed shadows (`<12`) before computing clean midtone sRGB,
    hex, approx linear RGB (display hint only!), planar-detrended `local_signal`, gradient/anisotropy,
    and optional 2D FFT `pattern_hints` (`periodic=True`) for weave/knurl/twill periods.
    """
    pfirst = _imp("pbr_first")
    ref = _imp("pbr_reference")
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Reference image not found: {path}")

    im = ref.load_srgb(path)
    h, w = im.shape[:2]
    report = pfirst.photo(path, regions=regions)

    if regions is None:
        # Also auto-measure top 3 clean candidates so a 1-line `pf.photo(path)` immediately gives numbers!
        auto_meas: Dict[str, Any] = {}
        for idx, cand in enumerate(report.get("candidates", [])[:3]):
            box = cand.get("box")
            if not box and isinstance(cand.get("examples"), list) and cand["examples"]:
                box = cand["examples"][0].get("box")
            if not box:
                continue
            rec = ref.measure(im, box)
            a, b_y, c, d = [float(v) for v in box]
            if rec.get("usable"):
                rec["local_signal"] = pfirst._local_signals(im[round(b_y * h):round(d * h), round(a * w):round(c * w)])
            fft_box = box
            if periodic and min(round(c * w) - round(a * w), round(d * h) - round(b_y * h)) < 48 and min(w, h) >= 64:
                cx, cy = 0.5 * (a + c), 0.5 * (b_y + d)
                hw = min(0.25, max(32.0 / w, 0.5 * (c - a)))
                hh = min(0.25, max(32.0 / h, 0.5 * (d - b_y)))
                x0 = max(0.0, min(1.0 - 2 * hw, cx - hw))
                y0 = max(0.0, min(1.0 - 2 * hh, cy - hh))
                fft_box = [x0, y0, min(1.0, x0 + 2 * hw), min(1.0, y0 + 2 * hh)]
            enriched = _enrich_photo_measurement(rec, im, fft_box, periodic=periodic)
            enriched["box"] = [round(float(v), 4) for v in box]
            auto_meas[f"candidate_{idx}"] = enriched
        if not auto_meas and min(w, h) >= 32:
            cbox = [0.2, 0.2, 0.8, 0.8]
            rec = ref.measure(im, cbox)
            if rec.get("usable"):
                rec["local_signal"] = pfirst._local_signals(im[round(0.2 * h):round(0.8 * h), round(0.2 * w):round(0.8 * w)])
            enriched = _enrich_photo_measurement(rec, im, cbox, periodic=periodic)
            enriched["box"] = cbox
            auto_meas["center_fallback"] = enriched
        report["measurements"] = auto_meas
    else:
        enriched_meas = {}
        for name, box in regions.items():
            rec = report["measurements"].get(name, {})
            enriched_meas[name] = _enrich_photo_measurement(rec, im, box, periodic=periodic)
        report["measurements"] = enriched_meas
    report["scene_mood"] = _classify_scene_mood(im)
    return report


def fetch_scan(
    query_or_id: str,
    *,
    resolution: str = "2k",
    out_dir: Optional[Union[str, Path]] = None,
    download: bool = True,
    limit: int = 5,
) -> dict:
    """Search & fetch real CC0 2K photogrammetry PBR scans from Poly Haven (plain Python & Blender).

    Gracefully returns `status="offline_or_unavailable"` when offline and uncached instead of crashing.
    """
    import re
    fca = _imp("fetch_cc0_assets")
    q = str(query_or_id or "").strip()
    if not q:
        raise ValueError("query_or_id must be a non-empty Poly Haven ID or search query.")

    is_exact_id = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", q)) and (" " not in q)
    out_p = Path(out_dir) if out_dir is not None else None
    candidates: List[dict] = []
    chosen_id: Optional[str] = None
    pbr_res: Optional[dict] = None
    note = ""

    # 1. Fast path: exact cached or direct Poly Haven ID
    if is_exact_id:
        cache_dir = fca._resolve_cache_dir(q, out_dir=out_p)
        cached = fca._try_load_cached_pbr_set(q, cache_dir, str(resolution).lower(), "jpg", strict_res=False)
        if cached is not None:
            pbr_res = cached
            chosen_id = q
        elif download:
            try:
                pbr_res = fca.fetch_polyhaven_pbr_set(q, out_dir=out_p, res=str(resolution).lower(), verbose=False)
                chosen_id = q
            except Exception as exc:
                note = f"Direct ID '{q}' lookup fell back to search ({exc})."

    # 2. Catalog search (for multi-word queries or when direct ID wasn't found)
    if pbr_res is None:
        try:
            candidates = fca.search_polyhaven_textures(q, limit=max(1, int(limit)))
            if candidates:
                chosen_id = str(candidates[0]["asset_id"])
                if download:
                    pbr_res = fca.fetch_polyhaven_pbr_set(
                        chosen_id, out_dir=out_p, res=str(resolution).lower(), verbose=False,
                    )
        except Exception as exc:
            note = f"Offline or network unavailable while querying Poly Haven: {exc}"

    if pbr_res is not None:
        return {
            "status": "ok",
            "query": q,
            "asset_id": str(pbr_res.get("asset_id") or chosen_id or ""),
            "tile_size_m": float(pbr_res.get("tile_size_m", 0.5)),
            "maps": {
                "albedo": pbr_res.get("albedo"),
                "normal": pbr_res.get("normal"),
                "roughness": pbr_res.get("roughness"),
                "displacement": pbr_res.get("displacement"),
            },
            "cache_dir": str(pbr_res.get("cache_dir") or ""),
            "candidates": [
                {"asset_id": c["asset_id"], "name": c.get("name"), "tile_size_m": c.get("tile_size_m")}
                for c in candidates[:limit]
            ],
            "license": str(pbr_res.get("license", "CC0")),
            "source_url": str(pbr_res.get("source_url", "")),
            "cache_hit": bool(pbr_res.get("cache_hit", False)),
            "note": note,
        }

    return {
        "status": "search_only" if (not download and candidates) else "offline_or_unavailable",
        "query": q,
        "asset_id": chosen_id,
        "tile_size_m": float(candidates[0].get("tile_size_m", 0.5)) if candidates else None,
        "maps": {"albedo": None, "normal": None, "roughness": None, "displacement": None},
        "cache_dir": "",
        "candidates": [
            {"asset_id": c["asset_id"], "name": c.get("name"), "tile_size_m": c.get("tile_size_m")}
            for c in candidates[:limit]
        ],
        "license": "CC0",
        "source_url": f"https://polyhaven.com/a/{chosen_id}" if chosen_id else "",
        "cache_hit": False,
        "note": note or ("No download requested (download=False)." if not download else "No matching Poly Haven scan found."),
    }


def _write_png_stdlib(path: Path, arr_u8: Any) -> None:
    """Minimal zero-dependency PNG writer (RGB or L uint8 NumPy array) for Blender Python without Pillow."""
    import struct
    import zlib
    import numpy as np

    arr = np.ascontiguousarray(arr_u8, dtype=np.uint8)
    if arr.ndim == 2:
        h, w = arr.shape
        color_type = 0  # grayscale
        raw_rows = b"".join(b"\x00" + arr[y].tobytes() for y in range(h))
    elif arr.ndim == 3 and arr.shape[2] == 3:
        h, w, _ = arr.shape
        color_type = 2  # RGB
        raw_rows = b"".join(b"\x00" + arr[y].tobytes() for y in range(h))
    else:
        raise ValueError(f"Unsupported array shape for PNG writer: {arr.shape}")

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0)
    idat = zlib.compress(raw_rows, level=6)
    png_bytes = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes)


def make_dial_texture(
    output_path: Union[str, Path],
    *,
    diameter_px: int = 2048,
    bg_rgb: Tuple[int, int, int] = (12, 24, 52),
    index_rgb: Tuple[int, int, int] = (225, 228, 232),
    accent_rgb: Tuple[int, int, int] = (210, 175, 110),
    brand_text: str = "CHRONOGRAPH",
    sub_text: str = "AUTOMATIC",
    numerals: str = "arabic",
    subdials: int = 3,
) -> dict:
    """Generate crisp horology/instrument dial sRGB color PNG + Non-Color pad-print mask PNG.

    Uses Pillow when available (with crisp typography, sunburst base, 60-minute track, indices,
    and optional 2/3 chronograph subdials), and falls back cleanly to pure NumPy antialiased rendering.
    Wire `mask_path` (Non-Color) to invert `Metallic` so pad-printed ink sits matte (`Metallic=0.0`)
    cleanly over a metallic sunburst dial underneath!
    """
    import numpy as np

    size = max(256, int(diameter_px))
    color_p = Path(output_path).resolve()
    color_p.parent.mkdir(parents=True, exist_ok=True)
    mask_p = color_p.with_name(f"{color_p.stem}_print_mask{color_p.suffix or '.png'}")

    bg = tuple(max(0, min(255, int(c))) for c in bg_rgb[:3])
    idx_c = tuple(max(0, min(255, int(c))) for c in index_rgb[:3])
    acc_c = tuple(max(0, min(255, int(c))) for c in accent_rgb[:3])
    num_style = str(numerals or "arabic").strip().lower()
    n_sub = max(0, min(3, int(subdials)))

    # 1. Subtle radial sunburst base array in NumPy (shared by PIL & fallback paths)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    cx = cy = (size - 1) * 0.5
    dx = (xx - cx) / max(1.0, size * 0.5)
    dy = (yy - cy) / max(1.0, size * 0.5)
    rad = np.hypot(dx, dy)
    ang = np.arctan2(dy, dx)
    sunburst = 0.90 + 0.16 * np.cos(2.0 * ang - 0.6) + 0.05 * np.sin(90.0 * ang)
    vignette = np.clip(1.04 - 0.24 * (rad ** 1.8), 0.72, 1.06)
    mod = sunburst * vignette
    base_arr = np.empty((size, size, 3), dtype=np.uint8)
    for ch in range(3):
        base_arr[:, :, ch] = np.clip(bg[ch] * mod, 0, 255).astype(np.uint8)
    mask_arr = np.zeros((size, size), dtype=np.uint8)

    # Subdial layouts (normalized around center)
    sub_centers: List[Tuple[float, float, float]] = []
    if n_sub == 2:
        sub_centers = [(-0.42, 0.0, 0.21), (0.42, 0.0, 0.21)]
    elif n_sub >= 3:
        sub_centers = [(-0.43, 0.0, 0.19), (0.43, 0.0, 0.19), (0.0, 0.43, 0.19)]

    # Slightly darker recessed concentric guilloche rings on subdials
    for sx, sy, sr in sub_centers:
        sr_d = np.hypot(dx - sx, dy - sy)
        inside = sr_d < sr
        rings = 0.80 + 0.06 * np.sin(sr_d[inside] * size * 0.35)
        for ch in range(3):
            base_arr[:, :, ch][inside] = np.clip(base_arr[:, :, ch][inside].astype(np.float32) * rings, 0, 255).astype(np.uint8)

    used_pil = False
    try:
        from PIL import Image, ImageDraw, ImageFont

        img = Image.fromarray(base_arr, mode="RGB")
        msk = Image.fromarray(mask_arr, mode="L")
        draw_c = ImageDraw.Draw(img)
        draw_m = ImageDraw.Draw(msk)
        r_px = size * 0.5

        def _load_font(px: int) -> Any:
            for fname in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
                try:
                    return ImageFont.truetype(fname, max(10, int(px)))
                except Exception:
                    continue
            return ImageFont.load_default()

        # Outer chapter ring + 60 minute ticks + 12 bold hour batons
        for i in range(60):
            a = math.radians(i * 6.0 - 90.0)
            is_hr = (i % 5 == 0)
            r0 = r_px * (0.835 if is_hr else 0.875)
            r1 = r_px * 0.935
            w_l = max(2, int(round(size * (0.0085 if is_hr else 0.0028))))
            p0 = (cx + r0 * math.cos(a), cy + r0 * math.sin(a))
            p1 = (cx + r1 * math.cos(a), cy + r1 * math.sin(a))
            col_l = acc_c if (is_hr and i == 0) else idx_c
            draw_c.line([p0, p1], fill=col_l, width=w_l)
            draw_m.line([p0, p1], fill=255, width=w_l)

        # Crisp circle track
        ring_r = r_px * 0.945
        draw_c.ellipse([cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r], outline=idx_c, width=max(2, int(size * 0.0025)))
        draw_m.ellipse([cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r], outline=255, width=max(2, int(size * 0.0025)))

        # Numerals (arabic / roman)
        if num_style in ("arabic", "roman"):
            romans = ["12", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI"]
            arabics = ["12", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11"]
            labels = romans if num_style == "roman" else arabics
            f_num = _load_font(int(size * 0.056))
            for h_idx, txt in enumerate(labels):
                # Skip numerals that collide with 3/6/9 subdials
                if n_sub >= 2 and h_idx in (3, 9):
                    continue
                if n_sub >= 3 and h_idx == 6:
                    continue
                a = math.radians(h_idx * 30.0 - 90.0)
                rn = r_px * 0.725
                tx, ty = cx + rn * math.cos(a), cy + rn * math.sin(a)
                col_t = acc_c if h_idx == 0 else idx_c
                draw_c.text((tx, ty), txt, fill=col_t, font=f_num, anchor="mm")
                draw_m.text((tx, ty), txt, fill=255, font=f_num, anchor="mm")

        # Subdial tick tracks
        for sx, sy, sr in sub_centers:
            scx, scy, srp = cx + sx * r_px, cy + sy * r_px, sr * r_px
            draw_c.ellipse([scx - srp, scy - srp, scx + srp, scy + srp], outline=acc_c, width=max(2, int(size * 0.002)))
            draw_m.ellipse([scx - srp, scy - srp, scx + srp, scy + srp], outline=255, width=max(2, int(size * 0.002)))
            for k in range(12):
                ka = math.radians(k * 30.0 - 90.0)
                kr0 = srp * (0.76 if k % 3 == 0 else 0.84)
                kr1 = srp * 0.96
                kw = max(1, int(size * (0.0032 if k % 3 == 0 else 0.0018)))
                draw_c.line([(scx + kr0 * math.cos(ka), scy + kr0 * math.sin(ka)), (scx + kr1 * math.cos(ka), scy + kr1 * math.sin(ka))], fill=idx_c, width=kw)
                draw_m.line([(scx + kr0 * math.cos(ka), scy + kr0 * math.sin(ka)), (scx + kr1 * math.cos(ka), scy + kr1 * math.sin(ka))], fill=255, width=kw)

        # Brand & subtitle pad-print typography
        if brand_text:
            f_br = _load_font(int(size * 0.036))
            draw_c.text((cx, cy - r_px * 0.34), str(brand_text), fill=idx_c, font=f_br, anchor="mm")
            draw_m.text((cx, cy - r_px * 0.34), str(brand_text), fill=255, font=f_br, anchor="mm")
        if sub_text:
            f_sub = _load_font(int(size * 0.022))
            sub_y = cy - r_px * 0.25 if n_sub >= 3 else cy + r_px * 0.30
            draw_c.text((cx, sub_y), str(sub_text), fill=acc_c, font=f_sub, anchor="mm")
            draw_m.text((cx, sub_y), str(sub_text), fill=255, font=f_sub, anchor="mm")

        img.save(color_p, format="PNG")
        msk.save(mask_p, format="PNG")
        used_pil = True
    except ImportError:
        # Pure-NumPy antialiased fallback (works inside Blender Python with zero Pillow!)
        print_cov = np.zeros((size, size), dtype=np.float32)
        accent_cov = np.zeros((size, size), dtype=np.float32)
        px_w = 2.0 / size

        # Outer circular track
        ring_d = np.abs(rad - 0.945)
        print_cov = np.maximum(print_cov, np.clip(1.0 - ring_d / (px_w * 2.5), 0.0, 1.0))

        # 60 minute ticks + 12 bold hour batons via exact angular distance
        ang_deg = (np.degrees(ang) + 90.0) % 360.0
        d_min = np.abs(((ang_deg + 3.0) % 6.0) - 3.0)
        d_hr = np.abs(((ang_deg + 15.0) % 30.0) - 15.0)
        min_arc = np.radians(d_min) * np.maximum(rad, 0.01)
        hr_arc = np.radians(d_hr) * np.maximum(rad, 0.01)

        min_tick = np.clip(1.0 - min_arc / 0.0045, 0.0, 1.0) * ((rad >= 0.875) & (rad <= 0.935))
        hr_tick = np.clip(1.0 - hr_arc / 0.014, 0.0, 1.0) * ((rad >= 0.78) & (rad <= 0.935))
        top12 = hr_tick * ((ang_deg < 10.0) | (ang_deg > 350.0))
        print_cov = np.maximum(print_cov, np.maximum(min_tick, hr_tick))
        accent_cov = np.maximum(accent_cov, top12)

        # Subdial tracks
        for sx, sy, sr in sub_centers:
            srad = np.hypot(dx - sx, dy - sy)
            sang = (np.degrees(np.arctan2(dy - sy, dx - sx)) + 90.0) % 360.0
            sd_ring = np.abs(srad - sr)
            accent_cov = np.maximum(accent_cov, np.clip(1.0 - sd_ring / (px_w * 2.2), 0.0, 1.0))
            sd_tick = np.clip(1.0 - (np.radians(np.abs(((sang + 15.0) % 30.0) - 15.0)) * np.maximum(srad, 0.01)) / 0.004, 0.0, 1.0)
            sd_tick *= (srad >= sr * 0.78) & (srad <= sr * 0.96)
            print_cov = np.maximum(print_cov, sd_tick)

        tot_cov = np.clip(np.maximum(print_cov, accent_cov), 0.0, 1.0)
        for ch in range(3):
            c_ink = np.where(accent_cov > 0.5, float(acc_c[ch]), float(idx_c[ch]))
            base_arr[:, :, ch] = np.clip(base_arr[:, :, ch] * (1.0 - tot_cov) + c_ink * tot_cov, 0, 255).astype(np.uint8)
        mask_arr = np.clip(tot_cov * 255.0, 0, 255).astype(np.uint8)
        _write_png_stdlib(color_p, base_arr)
        _write_png_stdlib(mask_p, mask_arr)

    return {
        "status": "ok",
        "color_path": str(color_p),
        "mask_path": str(mask_p),
        "diameter_px": size,
        "renderer": "pillow" if used_pil else "numpy_fallback",
        "shader_hint": (
            "Load color_path as sRGB into Base Color, and mask_path as Non-Color into an inverted Metallic Mix "
            "(1.0 - print_mask -> Metallic, so pad-print ink stays Metallic=0.0 over metallic sunburst dial!)."
        ),
    }


def pitch(
    span_mm: float,
    periods: float,
    *,
    direction_mm_per_px: Optional[float] = None,
    circumference: bool = False,
) -> dict:
    """Compute physical pattern pitch (`interval_mm`, `cycles_per_mm`) and Nyquist aliasing risk."""
    return _imp("pbr_first").pitch(
        span_mm,
        periods,
        direction_mm_per_px=direction_mm_per_px,
        circumference=circumference,
    )


# ---------------------------------------------------------------------------
# 2. Scene Inspection, UV Auto-Fix & Commercial Studio Rigs (Blender 5.2.1)
# ---------------------------------------------------------------------------

def inspect(
    objects: Optional[Any] = None,
    *,
    check_uv: bool = True,
    check_camera: bool = True,
    limit: int = 24,
) -> dict:
    """Read-only pre-flight inspection combining geometry scale, slots, UV stretch p90, shading, and camera `mm_per_px`."""
    b = _require_bpy("inspect")
    pfirst = _imp("pbr_first")
    audit = _imp("pbr_scene_audit")
    meshes = _resolve_mesh_objects(objects)
    if not meshes:
        return {
            "mesh_count": 0,
            "camera": b.context.scene.camera.name if b.context.scene.camera else None,
            "mm_per_scene_unit": float(b.context.scene.unit_settings.scale_length) * 1000.0,
            "objects": [],
        }

    base = pfirst.scene(meshes, limit=max(1, min(128, int(limit))), components=True, camera=bool(check_camera))
    unit_m = float(b.context.scene.unit_settings.scale_length)

    for item in base.get("objects", []):
        obj = b.data.objects.get(item["name"])
        if obj is None or obj.type != "MESH":
            continue
        item["part_size_m"] = round(max(float(d) for d in obj.dimensions) * unit_m, 5)
        me = obj.data
        has_uv = bool(me and len(me.uv_layers) > 0)
        if check_uv:
            p90 = float(audit._measure_uv_stretch_p90(obj)) if has_uv else 999.0
            item["uv_stretch_p90"] = round(p90, 3) if p90 < 999.0 else None
            item["needs_uv_fix"] = (not has_uv) or (p90 > 2.5)
        n_polys = len(me.polygons) if me else 0
        flat_polys = sum(1 for poly in me.polygons if not poly.use_smooth) if me else 0
        item["poly_count"] = n_polys
        item["flat_face_ratio"] = round(flat_polys / max(1, n_polys), 3)
        item["has_custom_normals"] = bool(getattr(me, "has_custom_normals", False))
        item["has_bevel_or_subsurf"] = any(m.type in ("BEVEL", "SUBSURF") for m in obj.modifiers)
    return base


_UV_MODE_ALIASES: Dict[str, str] = {
    "cylindrical": "cylinder",
    "box": "box_pca",
}

_SKIP_HYGIENE_MODS = ("BEVEL", "SUBSURF", "EDGE_SPLIT", "WEIGHTED_NORMAL", "MULTIRES", "REMESH")


def fix_uv(
    objects: Optional[Any] = None,
    *,
    mode: str = "auto",
    uv_layer: str = "PBR_AutoUV",
    axis: Optional[Union[str, Sequence[float]]] = None,
    shading_hygiene: bool = True,
) -> dict:
    """Non-destructive real-world-scale (`1.0 UV = 1.0 m`) UV projection + CAD-safe shading hygiene.

    Creates/updates `uv_layer` (default `'PBR_AutoUV'`) without overwriting user's original `UVMap`.
    Normalizes friendly mode aliases (`'cylindrical' -> 'cylinder'`, `'box' -> 'box_pca'`).
    Automatically preserves dense (`>3000` polys), already-smooth (`flat_face_ratio < 0.05`),
    custom-normal, or `BEVEL`/`SUBSURF`/`EDGE_SPLIT`/`WEIGHTED_NORMAL` meshes without altering geometry.
    """
    b = _require_bpy("fix_uv")
    core = _imp("pbr_core")
    meshes = _resolve_mesh_objects(objects)
    unit_m = float(b.context.scene.unit_settings.scale_length)
    raw_mode = str(mode).strip().lower()
    resolved_mode = _UV_MODE_ALIASES.get(raw_mode, raw_mode)
    results: List[dict] = []

    for obj in meshes:
        uv_res = core.auto_fix_uv_real_world_scale(
            obj,
            mode=resolved_mode,
            uv_layer_name=uv_layer,
            axis_override=axis,
            replace_uv=False,
        )
        shading_res: Any = "skipped"
        if shading_hygiene:
            me = obj.data
            n_polys = len(me.polygons) if me else 0
            flat_polys = sum(1 for poly in me.polygons if not poly.use_smooth) if me else 0
            flat_ratio = flat_polys / max(1, n_polys)
            has_custom = bool(getattr(me, "has_custom_normals", False))
            has_existing_mod = any(m.type in _SKIP_HYGIENE_MODS for m in obj.modifiers)
            if has_custom or has_existing_mod or n_polys > 3000 or flat_ratio < 0.05:
                shading_res = "preserved_cad_or_smooth_mesh"
            else:
                max_dim_m = max(float(d) for d in obj.dimensions) * unit_m
                bev_w = min(0.0015, max(0.0002, max_dim_m * 0.004))
                shading_res = core.apply_lookdev_shading_hygiene(obj, bevel_width_m=bev_w)
        results.append({
            "object": obj.name,
            "uv": uv_res,
            "shading": shading_res,
        })
    return {"processed": len(results), "mode": resolved_mode, "uv_layer": uv_layer, "results": results}


_RIG_DEFAULT_HDRI: Dict[str, str] = {
    "neutral_commercial": "neutral_softbox",
    "wabi_mineral": "soft_wrap",
    "cold_warm_contour": "high_contrast_strip",
    "editorial_bright": "soft_wrap",
    "arch_interior": "neutral_softbox",
    "metal_darkroom": "high_contrast_strip",
    "luxury_dark": "high_contrast_strip",
    "jewelry_caustics": "high_contrast_strip",
    "textile_raking": "soft_wrap",
    "beverage_backlit": "commercial_beauty",
    "standard": "neutral_softbox",
    "neutral": "neutral_softbox",
    "arch_daylight": "neutral_softbox",
}


def studio(
    rig: str = "neutral_commercial",
    *,
    target_objects: Optional[Sequence[Any]] = None,
    front_az_deg: float = 0.0,
    floor_glare_free: bool = True,
    floor_light_linking: bool = True,
    preserve_camera: bool = False,
    samples: int = 112,
    exposure: Optional[float] = None,
    look: Optional[str] = None,
    hdri_preset: Optional[str] = None,
    surface: Optional[str] = None,
    mood: str = "warm",
    preview: bool = False,
    **kwargs: Any,
) -> dict:
    """Activate one of 12 calibrated, scale-invariant decoupled photographic studio rigs (v2.1.0).

    Rigs (12 verified presets):
    - `'neutral_commercial'` (#1 default): Clean 5500K neutral key + decoupled glossy silks + >=4.5:1 Key:Fill
      + 2 matte-black negative-fill flags + textured `dark_slate` (or custom `surface`) sweep. Zero color wash!
    - `'editorial_bright'`: Directional window key (>=4.0:1), `0.20x` HDRI, 2 matte-black negative-fill flags,
      textured `warm_limestone` / `clean_paper` / `mineral_plaster` / `dark_slate` surface.
    - `'wabi_mineral'`: Moody side-window natural light (`>=4.0:1`), dark textured `mineral_plaster` floor & rear
      limewash wall + 2 black negative-fill flags for ceramics, stoneware, leather, and craft wood.
    - `'cold_warm_contour'`: Dramatic darkroom with decoupled glossy-ONLY silhouette rims (`visible_diffuse=False`
      so matte blacks never tint orange!), >=5:1 Key:Falloff, 2 black negative-fill flags.
    - `'arch_interior'`: Inside-corner camera + contrasting rear architectural room (dark recessed doorway,
      bronze frame, bright window + dark mullions, warm oak rear floor) for authentic mirror reflections!
    - `'beverage_backlit'`: Cohesive `mood='warm'` (default amber/whiskey) or `mood='cool'` darkfield + backlit scrim.
    - `'textile_raking'`, `'jewelry_caustics'`, `'metal_darkroom'`, `'luxury_dark'`, `'arch_daylight'`, `'neutral'`.
    """
    _require_bpy("studio")
    cs = _imp("pbr_calib_studio")
    rig_key = str(rig or "neutral_commercial").strip().lower()
    resolved_hdri = hdri_preset if hdri_preset is not None else _RIG_DEFAULT_HDRI.get(rig_key, "neutral_softbox")
    return cs.activate_calib_studio(
        hdri_preset=resolved_hdri,
        studio_rig=rig_key,
        target_objects=target_objects,
        front_az_deg=front_az_deg,
        floor_glare_free=floor_glare_free,
        floor_light_linking=floor_light_linking,
        preserve_camera=preserve_camera,
        samples=samples,
        exposure=exposure,
        look=look,
        surface=surface,
        mood=mood,
        preview=preview,
        **kwargs,
    )


def exclude_lens_glare(
    lens_objects: Any,
    *,
    keep_catchlight: bool = True,
    catchlight_names: Optional[Sequence[str]] = None,
) -> dict:
    """Apply Blender 5.2.1 Cycles Light Linking EXCLUDE on studio/key/fill/rim lights for optical lenses.

    Preserves any existing light-linking entries (e.g., floor exclusion) per light while leaving
    tiny catchlight emitters (`GlassCatch`/`LensCatch`/`catchlight_names`) active so lenses stay
    85%+ obsidian black with a single crisp catchlight!
    """
    b = _require_bpy("exclude_lens_glare")
    lenses = _resolve_mesh_objects(lens_objects)
    if not lenses:
        raise ValueError("exclude_lens_glare() requires at least one valid MESH lens object.")

    lens_names = {o.name for o in lenses}
    explicit_keep = {str(n) for n in (catchlight_names or [])}
    catch_keywords = ("glasscatch", "lenscatch", "catchlight", "ar_crescent", "lens_catch")

    excluded_lights: List[str] = []
    kept_catchlights: List[str] = []

    for lobj in b.context.scene.objects:
        if lobj.type != "LIGHT" or not hasattr(lobj, "light_linking"):
            continue
        lname_low = lobj.name.lower()
        is_catch = bool(
            keep_catchlight
            and (lobj.name in explicit_keep or any(k in lname_low for k in catch_keywords))
        )
        if is_catch:
            kept_catchlights.append(lobj.name)
            continue

        # Preserve any existing light-linking receiver entries (without mutating shared collections!)
        existing_pairs: List[Tuple[Any, str]] = []
        old_col = lobj.light_linking.receiver_collection
        if old_col is not None:
            for ob, co in zip(list(old_col.objects), list(old_col.collection_objects)):
                if ob.name not in lens_names:
                    existing_pairs.append((ob, co.light_linking.link_state))

        col_name = f"LL_LensExcl_{lobj.name}"
        stale = b.data.collections.get(col_name)
        if stale is not None and stale != old_col:
            b.data.collections.remove(stale)
        elif stale is not None and stale == old_col:
            lobj.light_linking.receiver_collection = None
            b.data.collections.remove(stale)

        ll_col = b.data.collections.new(col_name)
        state_map: Dict[str, str] = {}
        for ob, st in existing_pairs:
            if ob.name not in ll_col.objects:
                ll_col.objects.link(ob)
                state_map[ob.name] = st
        for lob in lenses:
            if lob.name not in ll_col.objects:
                ll_col.objects.link(lob)
            state_map[lob.name] = "EXCLUDE"

        for ob, co in zip(ll_col.objects, ll_col.collection_objects):
            co.light_linking.link_state = state_map.get(ob.name, "EXCLUDE")

        lobj.light_linking.receiver_collection = ll_col
        excluded_lights.append(lobj.name)

    return {
        "status": "ok",
        "lens_objects": [o.name for o in lenses],
        "excluded_lights": excluded_lights,
        "kept_catchlights": kept_catchlights,
    }


def link_light_targets(
    light_obj: Any,
    *,
    include_objects: Optional[Sequence[Any]] = None,
    exclude_objects: Optional[Sequence[Any]] = None,
    collection_name: Optional[str] = None,
) -> dict:
    """Configure Blender 5.2.1 Cycles Light Linking (`INCLUDE` / `EXCLUDE`) on a light in 1 line.

    Enables 3-tier commercial isolation (e.g., lens-only sparkle catchlight vs chassis-only bezel rim
    vs floor exclusion) without context-dependent operators.
    """
    b = _require_bpy("link_light_targets")
    lobj = b.data.objects.get(light_obj) if isinstance(light_obj, str) else light_obj
    if lobj is None or not hasattr(lobj, "light_linking"):
        raise ValueError(f"Expected a valid Light/emitter object with light_linking, got: {light_obj!r}")

    col_name = collection_name or f"LL_{lobj.name}"
    old = b.data.collections.get(col_name)
    if old is not None:
        b.data.collections.remove(old)
    ll_col = b.data.collections.new(col_name)

    def _to_objs(items: Optional[Sequence[Any]]) -> List[Any]:
        if not items:
            return []
        seq = [items] if isinstance(items, (str, b.types.Object)) else list(items)
        out = []
        for it in seq:
            ob = b.data.objects.get(it) if isinstance(it, str) else it
            if ob is None:
                raise KeyError(f"Light-linking target object not found: {it!r}")
            out.append(ob)
        return out

    inc_objs = _to_objs(include_objects)
    exc_objs = _to_objs(exclude_objects)
    inc_names = {o.name for o in inc_objs}
    exc_names = {o.name for o in exc_objs}

    for ob in inc_objs:
        if ob.name not in ll_col.objects:
            ll_col.objects.link(ob)
    for ob in exc_objs:
        if ob.name not in ll_col.objects:
            ll_col.objects.link(ob)

    # Verified Blender 5.2.1 API: pair `ll_col.objects` with `ll_col.collection_objects` by index
    for ob, co in zip(ll_col.objects, ll_col.collection_objects):
        if ob.name in exc_names:
            co.light_linking.link_state = "EXCLUDE"
        elif ob.name in inc_names:
            co.light_linking.link_state = "INCLUDE"

    lobj.light_linking.receiver_collection = ll_col
    return {
        "light": lobj.name,
        "collection": ll_col.name,
        "included": [o.name for o in inc_objs],
        "excluded": [o.name for o in exc_objs],
    }


def probe_reflection(
    u: float,
    v: float,
    *,
    expect: Optional[str] = None,
    camera: Optional[Any] = None,
    smooth: bool = True,
) -> dict:
    """Trace first-surface camera reflection at normalized image coords `(u, v)` (top-left origin).

    Diagnoses what a dark lens or washed-out metal surface is actually reflecting (floor, void, blocker).
    """
    _require_bpy("probe_reflection")
    return _imp("pbr_reflection").probe(u, v, expect=expect, camera=camera, smooth=smooth)


def place_reflection_card(
    probe_res: dict,
    *,
    mode: str = "strip",
    name: Optional[str] = None,
    distance_mm: Optional[float] = None,
    angle: Optional[Tuple[float, float]] = None,
    roll: Optional[float] = None,
    strength: Optional[float] = None,
    density: Optional[float] = None,
) -> dict:
    """Place a feathered glossy-only reflection strip, dark shade flag, or lens glint card from `probe_reflection()`.

    `mode`: `'strip'` (bright highlight ribbon), `'shade'` (dark flag curing bright-floor metal wash),
    or `'lens'` (controlled sparkle catchlight curing pitch-black lenses).
    """
    _require_bpy("place_reflection_card")
    ob = _imp("pbr_reflection").diagnostic(
        probe_res,
        mode=mode,
        distance_mm=distance_mm,
        angle=angle,
        roll=roll,
        strength=strength,
        density=density,
        name=name,
    )
    return {
        "card_name": ob.name,
        "mode": mode,
        "target_object": probe_res.get("object"),
        "span_mm": list(ob.get("lizi_span_mm", [])),
        "object": ob,
    }


def restore_studio(remove_studio: bool = False) -> dict:
    """Non-destructively restore original scene world, camera, lights, and color management."""
    _require_bpy("restore_studio")
    return _imp("pbr_calib_studio").restore_original_scene(remove_studio=remove_studio)


def switch_camera(cam_key: str = "Hero34") -> dict:
    """Switch active camera among `'Hero34'`, `'Grazing80'`, `'Macro'`, `'BackRim'`."""
    _require_bpy("switch_camera")
    return _imp("pbr_calib_studio").switch_calib_camera(cam_key=cam_key)


# ---------------------------------------------------------------------------
# 3. NodeGroups, Safe `factory_micro` Realism Upgrade & Builders
# ---------------------------------------------------------------------------

def list_nodegroups() -> List[str]:
    """Return all 23 verified Blender 5.2.1 Cycles nodegroup names."""
    return list(_imp("pbr_nodegroups").NODEGROUP_BUILDERS.keys())


def nodegroup(name: str, *, force_rebuild: bool = False) -> Any:
    """Get or create one of the 23 verified Blender 5.2.1 Cycles nodegroups (or alias e.g. `NG_CarbonWeave`)."""
    _require_bpy("nodegroup")
    return _imp("pbr_nodegroups").get_or_create_nodegroup(name, force_rebuild=force_rebuild)


def ensure_nodegroups(*, force_rebuild: bool = False) -> dict:
    """Ensure all 23 verified Cycles 5.2.1 nodegroups exist in `bpy.data.node_groups`."""
    _require_bpy("ensure_nodegroups")
    return _imp("pbr_nodegroups").ensure_all_nodegroups(force_rebuild=force_rebuild)


def _find_primary_bsdfs(nt: Any) -> List[Any]:
    out = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial" and n.is_active_output), None)
    if out is None:
        out = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"), None)
    if out is None:
        return []
    found: List[Any] = []
    seen = set()
    stack = [out]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        if node.bl_idname in ("ShaderNodeBsdfPrincipled", "ShaderNodeBsdfMetallic"):
            found.append(node)
            continue
        for inp in node.inputs:
            if inp.is_linked:
                for lk in inp.links:
                    stack.append(lk.from_node)
    return found


def apply_factory_micro(
    mat: Any,
    *,
    part_size_m: float = 0.25,
    roughness_delta: float = 0.025,
    bevel_radius_m: Optional[float] = None,
    micro_grain_um: float = 0.0,
    ao_cavity_darkening: float = 0.18,
    force: bool = False,
) -> dict:
    """Non-destructively inject Tier-0.5 `factory_micro` manufacturing tolerances into ANY native BSDF shader.

    Adds:
    1. Scale-aware `ShaderNodeBevel` micro-edge catchlights (chained cleanly with existing Normal).
    2. Subtle dual-frequency 3D Object-space roughness breathability (`±roughness_delta`).
    3. Optional scale-accurate µm micro-grain bump (`micro_grain_um > 0`).
    4. Optional soft crevice AO darkening (`ao_cavity_darkening > 0`, skipped on transmissive optics).
    NEVER injects random scratches, automatic edge chipping, or unrequested dust!
    """
    b = _require_bpy("apply_factory_micro")
    core = _imp("pbr_core")
    m = _resolve_material(mat)
    m.use_fake_user = True
    nt = m.node_tree
    if nt is None:
        raise RuntimeError(f"Material '{m.name}' has no node_tree.")

    if not force and any(n.get("lizi_factory_micro") for n in nt.nodes):
        return {"material": m.name, "status": "already_applied", "added_nodes": []}

    bsdfs = _find_primary_bsdfs(nt)
    if not bsdfs:
        raise ValueError(f"No reachable Principled/Metallic BSDF found in material '{m.name}'.")

    unit_m = max(1e-6, float(b.context.scene.unit_settings.scale_length))
    span_m = max(0.005, float(part_size_m))
    bev_m = (
        float(bevel_radius_m)
        if bevel_radius_m is not None
        else max(0.00025, min(0.0025, span_m * 0.0022))
    )
    r_delta = max(0.0, min(0.12, float(roughness_delta)))
    grain_um = max(0.0, float(micro_grain_um))
    ao_dark = max(0.0, min(0.45, float(ao_cavity_darkening)))

    added: List[str] = []
    frame = core.make_frame(nt, "Lizi_FactoryMicro", "Lizi · Factory-Micro Tolerances", (0.18, 0.25, 0.22))
    frame["lizi_factory_micro"] = True

    def _tag(n: Any) -> Any:
        n["lizi_factory_micro"] = True
        added.append(n.name)
        return n

    bsdf = bsdfs[0]
    bx, by = float(bsdf.location.x), float(bsdf.location.y)

    tc = _tag(core.add_node(nt, "ShaderNodeTexCoord", (bx - 1120, by - 120), "FM_ObjectCoord", parent=frame))
    obj_vec = core.sock_by_id(tc.outputs, "Object")

    # 1. Dual-frequency 3D Roughness Breathability (Macro + Meso)
    if r_delta > 1e-5 and "Roughness" in bsdf.inputs:
        n_macro = _tag(core.add_node(nt, "ShaderNodeTexNoise", (bx - 900, by - 40), "FM_Rough_Macro", parent=frame))
        core.sock_by_id(n_macro.inputs, "Scale").default_value = round(2.6 / span_m, 3)
        core.sock_by_id(n_macro.inputs, "Detail").default_value = 3.0
        core.sock_by_id(n_macro.inputs, "Roughness").default_value = 0.50
        nt.links.new(obj_vec, core.sock_by_id(n_macro.inputs, "Vector"))

        n_meso = _tag(core.add_node(nt, "ShaderNodeTexNoise", (bx - 900, by - 260), "FM_Rough_Meso", parent=frame))
        core.sock_by_id(n_meso.inputs, "Scale").default_value = round(14.0 / span_m, 3)
        core.sock_by_id(n_meso.inputs, "Detail").default_value = 5.0
        core.sock_by_id(n_meso.inputs, "Roughness").default_value = 0.55
        nt.links.new(obj_vec, core.sock_by_id(n_meso.inputs, "Vector"))

        n_blend = _tag(core.add_mix(nt, "FLOAT", factor=0.35, clamp_factor=True, loc=(bx - 680, by - 140), label="FM_Rough_DualBlend", parent=frame))
        _, fa, fb, fres = core.mix_sockets(n_blend)
        nt.links.new(core.sock_by_id(n_macro.outputs, "Fac"), fa)
        nt.links.new(core.sock_by_id(n_meso.outputs, "Fac"), fb)

        r_map = _tag(core.add_map_range(nt, 0.25, 0.75, -r_delta, r_delta, "SMOOTHERSTEP", True, (bx - 480, by - 140), "FM_Rough_Delta", parent=frame))
        nt.links.new(fres, core.sock_by_id(r_map.inputs, "Value"))

        r_in = core.sock_by_id(bsdf.inputs, "Roughness")
        r_add = _tag(core.add_node(nt, "ShaderNodeMath", (bx - 260, by - 140), "FM_Rough_Apply", parent=frame))
        r_add.operation = "ADD"
        r_add.use_clamp = False
        if r_in.is_linked:
            nt.links.new(r_in.links[0].from_socket, core.sock_by_id(r_add.inputs, "Value"))
        else:
            core.sock_by_id(r_add.inputs, "Value").default_value = float(r_in.default_value)
        nt.links.new(core.sock_by_id(r_map.outputs, "Result"), core.sock_by_id(r_add.inputs, "Value_001"))

        r_clamp = _tag(core.add_node(nt, "ShaderNodeClamp", (bx - 120, by - 140), "FM_Rough_Clamp", parent=frame))
        core.sock_by_id(r_clamp.inputs, "Min").default_value = 0.015
        core.sock_by_id(r_clamp.inputs, "Max").default_value = 0.98
        nt.links.new(core.sock_by_id(r_add.outputs, "Value"), core.sock_by_id(r_clamp.inputs, "Value"))
        nt.links.new(core.sock_by_id(r_clamp.outputs, "Result"), r_in)

    # 2. Scale-Aware Bevel Edge Catchlight + Optional µm Micro-Grain Bump
    if "Normal" in bsdf.inputs:
        n_in = core.sock_by_id(bsdf.inputs, "Normal")
        prev_normal = n_in.links[0].from_socket if n_in.is_linked else None

        bev = _tag(core.add_node(nt, "ShaderNodeBevel", (bx - 480, by - 400), "FM_Bevel_EdgeCatch", parent=frame))
        bev.samples = 4
        core.sock_by_id(bev.inputs, "Radius").default_value = bev_m / unit_m
        if prev_normal is not None:
            nt.links.new(prev_normal, core.sock_by_id(bev.inputs, "Normal"))
        cur_normal = core.sock_by_id(bev.outputs, "Normal")

        if grain_um > 0.0:
            gn = _tag(core.add_node(nt, "ShaderNodeTexNoise", (bx - 700, by - 560), "FM_MicroGrain_Noise", parent=frame))
            # Scale inversely with grain size (e.g. 12um grain -> ~380/m fine industrial bead/mold grain)
            grain_scale = max(60.0, min(2200.0, 4500.0 / max(4.0, grain_um)))
            core.sock_by_id(gn.inputs, "Scale").default_value = round(grain_scale, 1)
            core.sock_by_id(gn.inputs, "Detail").default_value = 6.0
            core.sock_by_id(gn.inputs, "Roughness").default_value = 0.60
            nt.links.new(obj_vec, core.sock_by_id(gn.inputs, "Vector"))

            gb = _tag(core.add_bump(
                nt,
                strength=0.35,
                distance_m=grain_um * 1e-6,
                filter_width=0.08,
                invert=False,
                loc=(bx - 260, by - 440),
                label="FM_MicroGrain_Bump",
                parent=frame,
            ))
            nt.links.new(core.sock_by_id(gn.outputs, "Fac"), core.sock_by_id(gb.inputs, "Height"))
            nt.links.new(cur_normal, core.sock_by_id(gb.inputs, "Normal"))
            cur_normal = core.sock_by_id(gb.outputs, "Normal")

        nt.links.new(cur_normal, n_in)

    # 3. Optional Soft Crevice AO Darkening (skipped on transmissive optics and pure physical conductors without Base Color)
    is_transmissive = False
    if bsdf.bl_idname == "ShaderNodeBsdfPrincipled" and "Transmission Weight" in bsdf.inputs:
        tr_s = core.sock_by_id(bsdf.inputs, "Transmission Weight")
        is_transmissive = (not tr_s.is_linked) and (float(tr_s.default_value) >= 0.4)

    has_base_col = "Base Color" in bsdf.inputs and not (
        bsdf.bl_idname == "ShaderNodeBsdfMetallic" and getattr(bsdf, "fresnel_type", "F82") == "PHYSICAL_CONDUCTOR"
    )
    if ao_dark > 1e-5 and has_base_col and not is_transmissive:
        bc_in = core.sock_by_id(bsdf.inputs, "Base Color")
        ao = _tag(core.add_node(nt, "ShaderNodeAmbientOcclusion", (bx - 520, by + 180), "FM_Crevice_AO", parent=frame))
        ao.samples = 8
        core.sock_by_id(ao.inputs, "Distance").default_value = min(0.035, span_m * 0.06) / unit_m

        ao_mix = _tag(core.add_mix(
            nt,
            data_type="RGBA",
            blend_type="MULTIPLY",
            factor=ao_dark,
            clamp_factor=True,
            clamp_result=False,
            loc=(bx - 240, by + 160),
            label="FM_Crevice_AO_Mul",
            parent=frame,
        ))
        _, ca, cb, cres = core.mix_sockets(ao_mix)
        if bc_in.is_linked:
            nt.links.new(bc_in.links[0].from_socket, ca)
        else:
            ca.default_value = tuple(bc_in.default_value)
        nt.links.new(core.sock_by_id(ao.outputs, "Color"), cb)
        nt.links.new(cres, bc_in)

    return {
        "material": m.name,
        "status": "applied",
        "bsdf_type": bsdf.bl_idname,
        "part_size_m": span_m,
        "bevel_radius_m": round(bev_m, 6),
        "roughness_delta": r_delta,
        "micro_grain_um": grain_um,
        "ao_cavity_darkening": ao_dark if (has_base_col and not is_transmissive) else 0.0,
        "added_nodes": added,
    }


def build_material(
    spec_dict: dict,
    *,
    wear_mode: str = "factory_micro",
    wear_tier: int = 0,
    custom_texture_dir: Optional[str] = None,
    assign_to_objects: bool = True,
) -> dict:
    """Safe wrapper over `pbr_builders.build_material_from_spec` defaulting strictly to `factory_micro` (zero fake wear)."""
    _require_bpy("build_material")
    builders = _imp("pbr_builders")
    spec = dict(spec_dict)
    fparams = dict(spec.get("family_params") or {})
    fparams.setdefault("wear_mode", wear_mode)
    spec["family_params"] = fparams
    if "wear_tier" not in spec:
        spec["wear_tier"] = int(wear_tier)
    return builders.build_material_from_spec(
        spec,
        default_wear_tier=int(wear_tier),
        custom_texture_dir=custom_texture_dir,
        assign_to_objects=assign_to_objects,
    )


def _parse_color_rgba(val: Union[str, Sequence[float]]) -> Tuple[float, float, float, float]:
    core = _imp("pbr_core")
    if isinstance(val, str):
        r, g, b = core.hex_to_linear(val)
        return (float(r), float(g), float(b), 1.0)
    vals = [float(x) for x in val[:3]]
    if any(v > 1.0 for v in vals):
        vals = [core.srgb_to_linear(max(0.0, min(255.0, v)) / 255.0) for v in vals]
    return (
        max(0.0, min(1.0, vals[0])),
        max(0.0, min(1.0, vals[1])),
        max(0.0, min(1.0, vals[2])),
        1.0,
    )


def _build_quick_crushed_velvet(
    mat_name: str,
    *,
    color: Optional[Union[str, Sequence[float]]] = None,
    sheen_color: Optional[Union[str, Sequence[float]]] = None,
    roughness: Optional[float] = None,
    nap_scale: Optional[float] = None,
    pile_scale: Optional[float] = None,
    grazing_strength: Optional[float] = None,
    bump_strength: Optional[float] = None,
    obj: Optional[Any] = None,
    replace_existing: bool = True,
) -> dict:
    """Build a zero-warning Cycles 5.2.1 crushed-velvet material backed by `NG_CrushedVelvet`."""
    b = _require_bpy("quick_material")
    core = _imp("pbr_core")
    ng = nodegroup("NG_CrushedVelvet")

    mat = core.ensure_material(mat_name, clear=True, new_version=not replace_existing)
    mat.use_fake_user = True
    nt = mat.node_tree
    nt.nodes.clear()

    gn = core.add_node(nt, "ShaderNodeGroup", (0, 0), "CrushedVelvet")
    gn.node_tree = ng
    out = core.add_node(nt, "ShaderNodeOutputMaterial", (320, 0), "Material_Output")
    nt.links.new(gn.outputs["BSDF"], out.inputs["Surface"])

    if color is not None:
        base_rgba = _parse_color_rgba(color)
        gn.inputs["Base Color"].default_value = base_rgba
        if sheen_color is None:
            # Derive harmonious luminous grazing rose/tint automatically when custom Base Color is provided
            lifted = tuple(min(0.95, 0.42 + 0.52 * (c ** 0.55)) for c in base_rgba[:3])
            warm = (0.95, 0.92, 0.88)
            auto_sh = tuple(min(0.96, 0.65 * lifted[i] + 0.35 * warm[i]) for i in range(3)) + (1.0,)
            gn.inputs["Sheen Color"].default_value = auto_sh
    if sheen_color is not None:
        gn.inputs["Sheen Color"].default_value = _parse_color_rgba(sheen_color)
    if roughness is not None:
        gn.inputs["Base Roughness"].default_value = max(0.35, min(0.98, float(roughness)))
    if nap_scale is not None:
        gn.inputs["Nap Scale"].default_value = float(nap_scale)
    if pile_scale is not None:
        gn.inputs["Pile Scale"].default_value = float(pile_scale)
    if grazing_strength is not None:
        gn.inputs["Grazing Strength"].default_value = max(0.0, min(1.0, float(grazing_strength)))
    if bump_strength is not None:
        gn.inputs["Bump Strength"].default_value = max(0.0, min(1.0, float(bump_strength)))

    assigned: List[str] = []
    if obj is not None:
        items = [obj] if isinstance(obj, (str, b.types.Object)) else list(obj)
        for item in items:
            ob = b.data.objects.get(item) if isinstance(item, str) else item
            if ob is None or ob.type != "MESH":
                continue
            if len(ob.data.materials) == 0:
                ob.data.materials.append(mat)
            else:
                ob.data.materials[0] = mat
            assigned.append(ob.name)

    return {
        "status": "ok",
        "material_name": mat.name,
        "family": "leather_fabric",
        "variant": "crushed_velvet",
        "nodegroup": ng.name,
        "wear_mode": "factory_micro",
        "imperfection_stack": [],
        "assigned_objects": assigned,
    }


def _assign_quick_mat(mat: Any, obj: Optional[Any]) -> List[str]:
    b = _require_bpy("quick_material")
    assigned: List[str] = []
    if obj is not None:
        items = [obj] if isinstance(obj, (str, b.types.Object)) else list(obj)
        for item in items:
            ob = b.data.objects.get(item) if isinstance(item, str) else item
            if ob is None or ob.type != "MESH":
                continue
            if len(ob.data.materials) == 0:
                ob.data.materials.append(mat)
            else:
                ob.data.materials[0] = mat
            assigned.append(ob.name)
    return assigned


def _build_quick_leather_embossed(
    mat_name: str,
    *,
    color: Optional[Union[str, Sequence[float]]] = None,
    roughness: Optional[float] = None,
    grain_scale: Optional[float] = None,
    bump_distance_mm: Optional[float] = None,
    bump_strength: Optional[float] = None,
    valley_darkening: Optional[float] = None,
    specular: Optional[float] = None,
    warp_strength: Optional[float] = None,
    obj: Optional[Any] = None,
    replace_existing: bool = True,
) -> dict:
    """Build industrial embossed leatherette (camera vulcanite/audio/steering) backed by `NG_LeatherGrain_Embossed`."""
    _require_bpy("quick_material")
    core = _imp("pbr_core")
    ng = nodegroup("NG_LeatherGrain_Embossed")

    mat = core.ensure_material(mat_name, clear=True, new_version=not replace_existing)
    mat.use_fake_user = True
    nt = mat.node_tree
    nt.nodes.clear()

    gn = core.add_node(nt, "ShaderNodeGroup", (0, 0), "LeatherEmbossed")
    gn.node_tree = ng
    out = core.add_node(nt, "ShaderNodeOutputMaterial", (320, 0), "Material_Output")
    nt.links.new(gn.outputs["BSDF"], out.inputs["Surface"])

    if color is not None:
        gn.inputs["Base Color"].default_value = _parse_color_rgba(color)
    if roughness is not None:
        gn.inputs["Roughness"].default_value = max(0.20, min(0.85, float(roughness)))
    if grain_scale is not None:
        gn.inputs["Grain Scale"].default_value = max(250.0, min(2000.0, float(grain_scale)))
    if bump_distance_mm is not None:
        gn.inputs["Bump Distance mm"].default_value = max(0.04, min(0.35, float(bump_distance_mm)))
    if bump_strength is not None:
        gn.inputs["Bump Strength"].default_value = max(0.0, min(1.0, float(bump_strength)))
    if valley_darkening is not None:
        gn.inputs["Valley Darkening"].default_value = max(0.45, min(1.0, float(valley_darkening)))
    if specular is not None:
        gn.inputs["Specular"].default_value = max(0.15, min(0.55, float(specular)))
    if warp_strength is not None:
        gn.inputs["Warp Strength"].default_value = max(0.0, min(0.80, float(warp_strength)))

    assigned = _assign_quick_mat(mat, obj)
    return {
        "status": "ok",
        "material_name": mat.name,
        "family": "leather_fabric",
        "variant": "leather_embossed",
        "nodegroup": ng.name,
        "wear_mode": "factory_micro",
        "imperfection_stack": [],
        "assigned_objects": assigned,
    }


def _build_quick_leather_smooth(
    mat_name: str,
    *,
    color: Optional[Union[str, Sequence[float]]] = None,
    roughness: Optional[float] = None,
    grain_scale: Optional[float] = None,
    bump_distance_mm: Optional[float] = None,
    bump_strength: Optional[float] = None,
    valley_darkening: Optional[float] = None,
    specular: Optional[float] = None,
    obj: Optional[Any] = None,
    replace_existing: bool = True,
) -> dict:
    """Build smooth vegetable-tanned bridle / strap / watch-band / nappa leather backed by `NG_LeatherGrain_Smooth`."""
    _require_bpy("quick_material")
    core = _imp("pbr_core")
    ng = nodegroup("NG_LeatherGrain_Smooth")

    mat = core.ensure_material(mat_name, clear=True, new_version=not replace_existing)
    mat.use_fake_user = True
    nt = mat.node_tree
    nt.nodes.clear()

    gn = core.add_node(nt, "ShaderNodeGroup", (0, 0), "LeatherSmooth")
    gn.node_tree = ng
    out = core.add_node(nt, "ShaderNodeOutputMaterial", (320, 0), "Material_Output")
    nt.links.new(gn.outputs["BSDF"], out.inputs["Surface"])

    if color is not None:
        gn.inputs["Base Color"].default_value = _parse_color_rgba(color)
    if roughness is not None:
        gn.inputs["Roughness"].default_value = max(0.18, min(0.80, float(roughness)))
    if grain_scale is not None:
        gn.inputs["Grain Scale"].default_value = max(600.0, min(4000.0, float(grain_scale)))
    if bump_distance_mm is not None:
        gn.inputs["Bump Distance mm"].default_value = max(0.015, min(0.20, float(bump_distance_mm)))
    if bump_strength is not None:
        gn.inputs["Bump Strength"].default_value = max(0.0, min(0.85, float(bump_strength)))
    if valley_darkening is not None:
        gn.inputs["Valley Darkening"].default_value = max(0.65, min(1.0, float(valley_darkening)))
    if specular is not None:
        gn.inputs["Specular"].default_value = max(0.15, min(0.55, float(specular)))

    assigned = _assign_quick_mat(mat, obj)
    return {
        "status": "ok",
        "material_name": mat.name,
        "family": "leather_fabric",
        "variant": "leather_smooth",
        "nodegroup": ng.name,
        "wear_mode": "factory_micro",
        "imperfection_stack": [],
        "assigned_objects": assigned,
    }


def quick_material(
    name: str,
    family: Optional[str] = None,
    variant: Optional[str] = None,
    *,
    color: Optional[Union[str, Sequence[float]]] = None,
    part_size_m: float = 0.20,
    roughness: Optional[float] = None,
    coat_roughness: Optional[float] = None,
    wear_mode: str = "factory_micro",
    wear_tier: int = 0,
    obj: Optional[Any] = None,
    replace_existing: bool = True,
    **overrides: Any,
) -> dict:
    """1-line material builder (zero JSON spec files needed, `factory_micro` default, zero random scratches).

    Supports both full `(name, family, variant)` and category shorthands:
        pf.quick_material("velvet", color=(0.22, 0.018, 0.032), obj="Sofa")
        pf.quick_material("vulcanite", obj="Camera_Body")          # NG_LeatherGrain_Embossed (0.11mm)
        pf.quick_material("strap_leather", obj="Camera_Strap")     # NG_LeatherGrain_Smooth (0.05mm)
        pf.quick_material("M_Carbon", "automotive_paint", "carbon_fiber_3k_gloss", part_size_m=0.28, obj="Arm_L")
    """
    b = _require_bpy("quick_material")

    velvet_tokens = {"velvet", "crushed_velvet", "velvet_crushed"}
    embossed_tokens = {"leather_embossed", "vulcanite", "camera_leather", "embossed_leather"}
    smooth_leather_tokens = {
        "leather_smooth", "nappa", "smooth_leather", "aniline",
        "strap_leather", "saddle_leather", "bridle", "bridle_leather",
    }
    name_l = str(name).strip().lower()
    fam_l = str(family).strip().lower() if family is not None else ""
    var_l = str(variant).strip().lower() if variant is not None else ""

    if (
        (family is None and variant is None and name_l in velvet_tokens)
        or (variant is None and fam_l in velvet_tokens)
        or (fam_l == "leather_fabric" and var_l in velvet_tokens and str(wear_mode) == "factory_micro" and int(wear_tier) == 0)
    ):
        mat_name = "M_CrushedVelvet" if (family is None and variant is None) else str(name)
        return _build_quick_crushed_velvet(
            mat_name,
            color=color,
            sheen_color=overrides.get("sheen_color"),
            roughness=roughness,
            nap_scale=overrides.get("nap_scale"),
            pile_scale=overrides.get("pile_scale"),
            grazing_strength=overrides.get("grazing_strength"),
            bump_strength=overrides.get("bump_strength"),
            obj=obj,
            replace_existing=replace_existing,
        )

    if (
        (family is None and variant is None and name_l in embossed_tokens)
        or (variant is None and fam_l in embossed_tokens)
        or (fam_l == "leather_fabric" and var_l in embossed_tokens and str(wear_mode) == "factory_micro" and int(wear_tier) == 0)
    ):
        mat_name = "M_Leather_Embossed" if (family is None and variant is None) else str(name)
        return _build_quick_leather_embossed(
            mat_name,
            color=color,
            roughness=roughness,
            grain_scale=overrides.get("grain_scale"),
            bump_distance_mm=overrides.get("bump_distance_mm"),
            bump_strength=overrides.get("bump_strength"),
            valley_darkening=overrides.get("valley_darkening"),
            specular=overrides.get("specular"),
            warp_strength=overrides.get("warp_strength"),
            obj=obj,
            replace_existing=replace_existing,
        )

    if (
        (family is None and variant is None and name_l in smooth_leather_tokens)
        or (variant is None and fam_l in smooth_leather_tokens)
        or (fam_l == "leather_fabric" and var_l in smooth_leather_tokens and str(wear_mode) == "factory_micro" and int(wear_tier) == 0)
    ):
        mat_name = "M_Leather_Smooth" if (family is None and variant is None) else str(name)
        return _build_quick_leather_smooth(
            mat_name,
            color=color,
            roughness=roughness,
            grain_scale=overrides.get("grain_scale", overrides.get("pore_scale")),
            bump_distance_mm=overrides.get("bump_distance_mm"),
            bump_strength=overrides.get("bump_strength"),
            valley_darkening=overrides.get("valley_darkening"),
            specular=overrides.get("specular"),
            obj=obj,
            replace_existing=replace_existing,
        )

    if family is None or variant is None:
        raise ValueError(
            "quick_material(name, family, variant, ...) requires `family` and `variant` "
            "(or shorthand `velvet` / `leather_embossed` / `vulcanite` / `leather_smooth` / `strap_leather` / `saddle_leather` / `bridle`)."
        )

    spec: Dict[str, Any] = {
        "material_name": str(name),
        "family": str(family),
        "variant": str(variant),
        "part_size_m": float(part_size_m),
        "wear_tier": int(wear_tier),
        "replace_existing": bool(replace_existing),
        "family_params": {"wear_mode": str(wear_mode)},
    }
    if color is not None:
        if isinstance(color, str):
            spec["base_color_srgb"] = color
        else:
            vals = [float(x) for x in color[:3]]
            if any(v > 1.0 for v in vals):
                spec["base_color_srgb"] = vals
            else:
                spec["base_color_linear"] = vals
    if roughness is not None:
        spec["roughness"] = float(roughness)
    if coat_roughness is not None:
        spec["coat_roughness"] = float(coat_roughness)

    assign = False
    if obj is not None:
        items = [obj] if isinstance(obj, (str, b.types.Object)) else list(obj)
        spec["target_objects"] = [o.name if isinstance(o, b.types.Object) else str(o) for o in items]
        assign = True

    for k, v in overrides.items():
        if v is not None:
            spec[k] = v

    res = build_material(spec, wear_mode=wear_mode, wear_tier=wear_tier, assign_to_objects=assign)
    mat = b.data.materials.get(res["material_name"])
    if mat is not None:
        mat.use_fake_user = True
    return res


# ---------------------------------------------------------------------------
# 4. Mode C Surgical Slot Forking & Evidence-Gated Contact Wear
# ---------------------------------------------------------------------------

def _deep_copy_nodegroups(nt: Any, suffix: str, copied: Dict[str, str]) -> None:
    if nt is None:
        return
    for n in nt.nodes:
        if n.bl_idname == "ShaderNodeGroup" and n.node_tree is not None:
            orig_ng = n.node_tree
            if orig_ng.name in copied:
                n.node_tree = bpy.data.node_groups[copied[orig_ng.name]]
            else:
                ng_copy = orig_ng.copy()
                ng_copy.name = f"{orig_ng.name}_{suffix}"
                ng_copy.use_fake_user = True
                copied[orig_ng.name] = ng_copy.name
                n.node_tree = ng_copy
                _deep_copy_nodegroups(ng_copy, suffix, copied)


def fork_slot(
    obj: Any,
    slot_idx: int = 0,
    *,
    new_name: Optional[str] = None,
    isolate_mesh: bool = True,
) -> dict:
    """Mode C non-destructive isolation: single-user mesh copy + deep-copied material & nodegroups (preserves images!)."""
    b = _require_bpy("fork_slot")
    target = b.data.objects.get(obj) if isinstance(obj, str) else obj
    if target is None or target.type != "MESH":
        raise ValueError(f"Expected a valid MESH object, got: {obj!r}")
    if not isinstance(slot_idx, int) or slot_idx < 0 or slot_idx >= len(target.material_slots):
        raise IndexError(f"slot_idx {slot_idx} out of range for '{target.name}' (slots={len(target.material_slots)}).")

    mesh_isolated = False
    if isolate_mesh and target.data.users > 1:
        target.data = target.data.copy()
        mesh_isolated = True

    slot = target.material_slots[slot_idx]
    orig_mat = slot.material
    if orig_mat is None:
        mat_name = new_name or f"{target.name}_Slot{slot_idx}_Refined"
        new_mat = _imp("pbr_core").ensure_material(mat_name, clear=True, new_version=True)
        slot.material = new_mat
        return {
            "object": target.name,
            "slot_idx": slot_idx,
            "mesh_isolated": mesh_isolated,
            "original_material": None,
            "new_material": new_mat.name,
            "copied_nodegroups": {},
            "material": new_mat,
        }

    new_mat = orig_mat.copy()
    new_mat.name = new_name or f"{orig_mat.name}_Refined"
    new_mat.use_fake_user = True
    copied_ngs: Dict[str, str] = {}
    _deep_copy_nodegroups(new_mat.node_tree, "Refined", copied_ngs)
    slot.material = new_mat
    return {
        "object": target.name,
        "slot_idx": slot_idx,
        "mesh_isolated": mesh_isolated,
        "original_material": orig_mat.name,
        "new_material": new_mat.name,
        "copied_nodegroups": copied_ngs,
        "material": new_mat,
    }


def add_contact_wear(
    mat: Any,
    obj: Any,
    kind: str,
    *,
    action: str,
    center: Sequence[float],
    motion: Sequence[float],
    length_mm: float,
    width_mm: float,
    depth_mm: float,
    evidence: str,
    normal: Optional[Sequence[float]] = None,
    slot: Optional[int] = None,
    strength: float = 0.45,
    radius_mm: float = 0.0,
    max_gap_mm: float = 0.5,
    mark: Any = None,
) -> dict:
    """Evidence-gated localized contact wear wrapper over `pbr_wear.apply()` (NEVER global random scratches)."""
    b = _require_bpy("add_contact_wear")
    wear = _imp("pbr_wear")
    m = _resolve_material(mat)
    target = b.data.objects.get(obj) if isinstance(obj, str) else obj
    if target is None or target.type != "MESH":
        raise ValueError(f"Expected a valid MESH object, got: {obj!r}")
    nt = m.node_tree
    if nt is None:
        raise RuntimeError(f"Material '{m.name}' has no node_tree.")
    bsdf = next(
        (n for n in _find_primary_bsdfs(nt) if n.bl_idname in ("ShaderNodeBsdfPrincipled", "ShaderNodeBsdfMetallic")),
        None,
    )
    if bsdf is None:
        raise ValueError(f"No reachable Principled or Metallic BSDF found in '{m.name}' for add_contact_wear().")
    return wear.apply(
        nt,
        bsdf,
        target,
        kind,
        action=action,
        center=center,
        motion=motion,
        length_mm=length_mm,
        width_mm=width_mm,
        depth_mm=depth_mm,
        evidence=evidence,
        normal=normal,
        slot=slot,
        strength=strength,
        radius_mm=radius_mm,
        max_gap_mm=max_gap_mm,
        mark=mark,
    )


# ---------------------------------------------------------------------------
# 5. Anti-CG Lint, Solo Mask, Pack & Fast Non-Destructive Preview
# ---------------------------------------------------------------------------

def lint(
    material_names: Optional[Sequence[str]] = None,
    *,
    check_packed: bool = False,
    include_orphans: bool = False,
) -> dict:
    """Run Blender 5.2.1 API & Anti-CG physical lint across scene materials."""
    _require_bpy("lint")
    return _imp("pbr_lint_and_solo").lint_materials(
        material_names=material_names,
        check_packed=check_packed,
        include_orphans=include_orphans,
    )


def solo_mask(
    material_name: str,
    mask_keyword: str = "Convex Wear Mask",
    output_path: Union[str, Path] = "solo_mask.png",
    *,
    samples: int = 24,
    resolution: Tuple[int, int] = (1024, 576),
) -> dict:
    """Non-destructively solo-render a black/white mask socket to verify wear/dust placement."""
    _require_bpy("solo_mask")
    return _imp("pbr_lint_and_solo").render_solo_mask(
        material_name=material_name,
        mask_keyword=mask_keyword,
        output_path=output_path,
        samples=samples,
        resolution=resolution,
    )


def pack() -> dict:
    """Pack all external textures and fonts into the active `.blend` for 100% self-contained delivery."""
    _require_bpy("pack")
    return _imp("pbr_core").pack_all_with_fonts()


def render_preview(
    output_path: Union[str, Path],
    *,
    width: int = 1280,
    height: int = 720,
    samples: int = 48,
    camera: Optional[str] = None,
    timeout_s: float = 600.0,
) -> dict:
    """Non-destructively render a fast GPU preview and return highlight clipping (`clip_gt248_pct`) & `mean_luma`."""
    b = _require_bpy("render_preview")
    core = _imp("pbr_core")
    ref = _imp("pbr_reference")
    import numpy as np

    sc = b.context.scene
    orig_rx, orig_ry = sc.render.resolution_x, sc.render.resolution_y
    orig_pct = sc.render.resolution_percentage
    orig_samples = sc.cycles.samples
    orig_fmt = sc.render.image_settings.file_format
    orig_depth = sc.render.image_settings.color_depth
    orig_fp = sc.render.filepath
    orig_cam = sc.camera

    out_p = Path(output_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    try:
        if camera is not None:
            cam_obj = b.data.objects.get(camera) or b.data.objects.get(_imp("pbr_calib_studio").CALIB_CAM_NAMES.get(camera, ""))
            if cam_obj is None or cam_obj.type != "CAMERA":
                raise KeyError(f"Camera '{camera}' not found.")
            sc.camera = cam_obj
        sc.render.resolution_x = int(width)
        sc.render.resolution_y = int(height)
        sc.render.resolution_percentage = 100
        sc.cycles.samples = max(1, int(samples))
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_depth = "8"
        sc.render.filepath = str(out_p)
        with core.GpuCyclesMutex(timeout_s=timeout_s):
            b.ops.render.render(write_still=True)
    finally:
        sc.render.resolution_x = orig_rx
        sc.render.resolution_y = orig_ry
        sc.render.resolution_percentage = orig_pct
        sc.cycles.samples = orig_samples
        sc.render.image_settings.file_format = orig_fmt
        sc.render.image_settings.color_depth = orig_depth
        sc.render.filepath = orig_fp
        sc.camera = orig_cam

    im = ref.load_srgb(out_p)
    rgb = im[:, :, :3].astype(np.float32)
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    clip_pct = float((rgb.max(axis=2) >= 248.0).mean() * 100.0)
    return {
        "output_path": str(out_p),
        "size": [int(im.shape[1]), int(im.shape[0])],
        "samples": int(samples),
        "mean_luma": round(float(luma.mean()), 2),
        "p95_luma": round(float(np.percentile(luma, 95)), 2),
        "clip_gt248_pct": round(clip_pct, 3),
    }


# ---------------------------------------------------------------------------
# 6. Unified CLI (`photo`, `pitch`, `conductor`, `inspect`, `lint`)
# ---------------------------------------------------------------------------

def _cli_main(argv: Optional[Sequence[str]] = None) -> None:
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]

    parser = argparse.ArgumentParser(description="lizi-pbr-skill unified CLI (plain Python & Blender 5.2.1)")
    parser.add_argument("--version", action="version", version=f"lizi-pbr-skill {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_photo = sub.add_parser("photo", help="Analyze reference photo midtones, local contrast & optional FFT pitch")
    p_photo.add_argument("image", type=Path)
    p_photo.add_argument("--regions", type=Path, default=None, help="Optional JSON file mapping name -> [x0,y0,x1,y1]")
    p_photo.add_argument("--periodic", action="store_true", help="Compute 2D FFT pattern_hints for weaves/knurls")

    p_pitch = sub.add_parser("pitch", help="Compute physical pattern pitch & Nyquist check")
    p_pitch.add_argument("span_mm", type=float)
    p_pitch.add_argument("periods", type=float)
    p_pitch.add_argument("--mm-per-px", type=float, default=None)
    p_pitch.add_argument("--circumference", action="store_true")

    p_cond = sub.add_parser("conductor", help="Lookup measured (eta, k, linear_f0, edge_tint) optical constants")
    p_cond.add_argument("metal", nargs="?", default=None, help="Metal symbol or name (omit to list all)")

    p_insp = sub.add_parser("inspect", help="Read-only Blender scene geometry/UV/camera inspection")
    p_insp.add_argument("--object", action="append", default=None)
    p_insp.add_argument("--limit", type=int, default=24)

    p_lint = sub.add_parser("lint", help="Run Blender 5.2.1 Anti-CG & API lint on active .blend")
    p_lint.add_argument("--check-packed", action="store_true")
    p_lint.add_argument("--include-orphans", action="store_true")

    p_scan = sub.add_parser("fetch-scan", help="Search & fetch real 2K CC0 PBR scans from Poly Haven")
    p_scan.add_argument("query_or_id", help="Poly Haven texture ID or descriptive query (e.g. 'walnut wood')")
    p_scan.add_argument("--resolution", default="2k", help="Target resolution (1k, 2k, 4k)")
    p_scan.add_argument("--out-dir", default=None, help="Optional cache directory override")
    p_scan.add_argument("--no-download", action="store_true", help="Search catalog only without downloading")
    p_scan.add_argument("--limit", type=int, default=5)

    p_dial = sub.add_parser("make-dial", help="Generate crisp watch/instrument dial PNG + Non-Color pad-print mask")
    p_dial.add_argument("output", type=Path, help="Output dial PNG path")
    p_dial.add_argument("--diameter", type=int, default=2048)
    p_dial.add_argument("--brand", default="CHRONOGRAPH")
    p_dial.add_argument("--sub", default="AUTOMATIC")
    p_dial.add_argument("--numerals", choices=["arabic", "roman", "baton"], default="arabic")
    p_dial.add_argument("--subdials", type=int, default=3)

    args = parser.parse_args(list(argv))

    if args.cmd == "photo":
        reg = json.loads(args.regions.read_text("utf-8-sig")) if args.regions else None
        res = photo(args.image, regions=reg, periodic=args.periodic)
    elif args.cmd == "pitch":
        res = pitch(args.span_mm, args.periods, direction_mm_per_px=args.mm_per_px, circumference=args.circumference)
    elif args.cmd == "conductor":
        res = {"conductors": list_conductors()} if not args.metal else conductor(args.metal)
    elif args.cmd == "inspect":
        res = inspect(args.object, limit=args.limit)
    elif args.cmd == "lint":
        res = lint(check_packed=args.check_packed, include_orphans=args.include_orphans)
    elif args.cmd == "fetch-scan":
        res = fetch_scan(
            args.query_or_id,
            resolution=args.resolution,
            out_dir=args.out_dir,
            download=not args.no_download,
            limit=args.limit,
        )
    elif args.cmd == "make-dial":
        res = make_dial_texture(
            args.output,
            diameter_px=args.diameter,
            brand_text=args.brand,
            sub_text=args.sub,
            numerals=args.numerals,
            subdials=args.subdials,
        )
    else:
        raise SystemExit(2)

    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()
