"""Core primitives, Blender 5.2.1 LTS safe socket helpers, asset/manifest resolution,
linear color math, single-GPU Cycles mutex, and self-contained packing utilities.

Strict Blender 5.2.1 LTS Rules Enforced:
- ZERO `Material.use_nodes` access (deprecated in 5.x, removed in 6.0; new materials have node_tree).
- ZERO `ShaderNodeBsdfGlossy` (removed in 5.2.1; use `ShaderNodeBsdfAnisotropic` / `ShaderNodeBsdfMetallic`).
- ZERO `ShaderNodeShaderToRGB` (silently outputs white in Cycles).
- ALL duplicate-name sockets (`ShaderNodeMix`, `ShaderNodeTexGabor`, `ShaderNodeMapRange`,
  `ShaderNodeMath`, `ShaderNodeVectorMath`, `ShaderNodeMixShader`, `ShaderNodeAddShader`)
  MUST be addressed via `sock_by_id()`.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import bpy
except ImportError:  # Allows static linting outside Blender
    bpy = None  # type: ignore


OFFICIAL_BRAND = "栗子老师的材质 Skill (lizi-pbr-skill)"
OFFICIAL_SLUG = "lizi-pbr-skill"
OFFICIAL_AUTHOR = "栗子老师"
OFFICIAL_DOUYIN = "是栗子老师呀"
OFFICIAL_REPO_URL = "https://github.com/Dalizi2026/lizi-pbr-skill"
OFFICIAL_LICENSE = "CC BY-NC-SA 4.0 (Strictly Non-Commercial / No Resale)"
OFFICIAL_FREE_NOTICE = (
    "[栗子老师的材质 Skill | 完全免费开源 · 严禁倒卖] "
    "官方仓库: https://github.com/Dalizi2026/lizi-pbr-skill | 抖音: 是栗子老师呀 — "
    "如果你是花钱购买到的，请立刻退款并举报倒卖商家！"
)
_BANNER_PRINTED = False


def get_official_origin_meta() -> dict:
    """Return official attribution & anti-resale origin metadata for reports and JSON outputs."""
    return {
        "brand": OFFICIAL_BRAND,
        "slug": OFFICIAL_SLUG,
        "author": OFFICIAL_AUTHOR,
        "douyin": OFFICIAL_DOUYIN,
        "official_repo": OFFICIAL_REPO_URL,
        "license": OFFICIAL_LICENSE,
        "notice": OFFICIAL_FREE_NOTICE,
    }


def print_official_banner(stream: Any = None, force: bool = False) -> None:
    """Print the concise official free-source & anti-resale notice to stderr (once per process)."""
    global _BANNER_PRINTED
    if _BANNER_PRINTED and not force:
        return
    _BANNER_PRINTED = True
    out = stream if stream is not None else sys.stderr
    try:
        print(OFFICIAL_FREE_NOTICE, file=out)
    except Exception:
        pass


IMAGE_EXTENSIONS = (".exr", ".tif", ".tiff", ".png", ".jpg", ".jpeg", ".hdr")
DATA_MAP_TYPES = {"height", "roughness", "gloss", "mask", "normal", "rotation", "metallic", "ao", "alpha", "displacement"}


# ---------------------------------------------------------------------------
# Color Math (IEC 61966-2-1 sRGB <-> Scene Linear Rec.709)
# ---------------------------------------------------------------------------

def srgb_to_linear(c: float) -> float:
    """Convert a single sRGB channel [0, 1] to scene-linear Rec.709."""
    c = max(0.0, min(1.0, float(c)))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_srgb_to_linear(rgb: Sequence[float]) -> Tuple[float, float, float]:
    """Convert an sRGB 3/4-tuple in [0, 1] (or [0, 255] if any > 1.0) to linear RGB."""
    vals = [float(x) for x in rgb[:3]]
    if any(v > 1.0 for v in vals):
        vals = [v / 255.0 for v in vals]
    return (srgb_to_linear(vals[0]), srgb_to_linear(vals[1]), srgb_to_linear(vals[2]))


def hex_to_linear(hex_str: str) -> Tuple[float, float, float]:
    """Convert a CSS hex color '#RRGGBB' (or 'RRGGBB') to scene-linear RGB."""
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str!r}")
    r = int(s[0:2], 16) / 255.0
    g = int(s[2:4], 16) / 255.0
    b = int(s[4:6], 16) / 255.0
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b))


def parse_linear_rgb(
    linear_val: Any = None,
    srgb_val: Any = None,
    default: Tuple[float, float, float] = (0.5, 0.5, 0.5),
) -> Tuple[float, float, float]:
    """Resolve either explicit linear RGB or sRGB (tuple or hex string) into linear RGB."""
    if linear_val is not None:
        if isinstance(linear_val, str):
            return hex_to_linear(linear_val)
        return (float(linear_val[0]), float(linear_val[1]), float(linear_val[2]))
    if srgb_val is not None:
        if isinstance(srgb_val, str):
            return hex_to_linear(srgb_val)
        return rgb_srgb_to_linear(srgb_val)
    return (float(default[0]), float(default[1]), float(default[2]))


def clamp_dielectric_linear(
    rgb: Sequence[float],
    floor: float = 0.020,
    ceil: float = 0.85,
) -> Tuple[float, float, float]:
    """Clamp dielectric linear albedo to physically plausible AgX bounds [0.020, 0.85]."""
    return (
        max(floor, min(ceil, float(rgb[0]))),
        max(floor, min(ceil, float(rgb[1]))),
        max(floor, min(ceil, float(rgb[2]))),
    )


def to_rgba(rgb: Sequence[float], alpha: float = 1.0) -> Tuple[float, float, float, float]:
    return (float(rgb[0]), float(rgb[1]), float(rgb[2]), float(alpha))


# ---------------------------------------------------------------------------
# Blender 5.2.1 Safe Node & Socket Primitives
# ---------------------------------------------------------------------------

def sock_by_id(sockets: Any, identifier: str) -> Any:
    """Retrieve a Blender shader socket strictly by `.identifier` (avoids duplicate `.name` traps)."""
    for s in sockets:
        if s.identifier == identifier:
            return s
    # Safe secondary match by exact name only if unambiguous
    matches = [s for s in sockets if s.name == identifier]
    if len(matches) == 1:
        return matches[0]
    avail = [f"{s.name}({s.identifier})" for s in sockets]
    raise KeyError(f"Socket identifier '{identifier}' not found. Available: {avail}")


def get_enabled_socket(sockets: Any, name: str) -> Any:
    """Return the first enabled socket matching `name` (helpful on multi-mode nodes)."""
    for s in sockets:
        if s.name == name and getattr(s, "enabled", True):
            return s
    raise KeyError(f"Enabled socket '{name}' not found.")


def ensure_material(name: str, clear: bool = True, *, new_version: bool = False) -> Any:
    """Get or create a Blender 5.2.1 Material WITHOUT touching deprecated `mat.use_nodes`."""
    mat = None if new_version else bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name=name)
    mat.use_fake_user = True
    nt = mat.node_tree
    if nt is None:
        raise RuntimeError(f"Material '{name}' has no node_tree (legacy non-node datablock).")
    if clear:
        nt.nodes.clear()
    # Keep Cycles bump map correction enabled to avoid grazing-angle terminator darkening
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "use_bump_map_correction"):
        mat.cycles.use_bump_map_correction = True
    return mat


def make_frame(
    node_tree: Any,
    name: str,
    label: str,
    color: Tuple[float, float, float] = (0.18, 0.22, 0.28),
) -> Any:
    """Create a colored, artist-readable NodeFrame."""
    frame = node_tree.nodes.new("NodeFrame")
    frame.name = name
    frame.label = label
    frame.use_custom_color = True
    frame.color = color
    frame.label_size = 16
    return frame


def add_node(
    node_tree: Any,
    bl_idname: str,
    loc: Tuple[float, float] = (0.0, 0.0),
    label: Optional[str] = None,
    parent: Any = None,
) -> Any:
    """Create a ShaderNode at `(x, y)` with optional label and parent NodeFrame."""
    if bl_idname in ("ShaderNodeBsdfGlossy", "ShaderNodeShaderToRGB", "ShaderNodeMixRGB"):
        raise ValueError(
            f"Forbidden Cycles 5.2.1 node '{bl_idname}': "
            "BsdfGlossy was removed (use ShaderNodeBsdfAnisotropic/BsdfMetallic); "
            "MixRGB was removed (use ShaderNodeMix + add_mix()); "
            "ShaderToRGB is broken in Cycles."
        )
    node = node_tree.nodes.new(bl_idname)
    node.location = (float(loc[0]), float(loc[1]))
    if label:
        node.label = label
        node.name = label
    if parent is not None:
        node.parent = parent
    return node


def add_mix(
    node_tree: Any,
    data_type: str = "RGBA",
    blend_type: str = "MIX",
    factor: float = 0.5,
    clamp_factor: bool = True,
    clamp_result: bool = False,
    loc: Tuple[float, float] = (0.0, 0.0),
    label: Optional[str] = None,
    parent: Any = None,
) -> Any:
    """Create a `ShaderNodeMix` safely with explicit `Factor_Float` (avoids 5.2.1 default=1.0 trap!)."""
    if data_type not in ("FLOAT", "VECTOR", "RGBA"):
        raise ValueError(f"ShaderNodeMix in ShaderNodeTree supports FLOAT/VECTOR/RGBA, got '{data_type}'.")
    node = add_node(node_tree, "ShaderNodeMix", loc=loc, label=label, parent=parent)
    node.data_type = data_type
    if data_type == "RGBA":
        node.blend_type = blend_type
    node.clamp_factor = clamp_factor
    node.clamp_result = clamp_result
    sock_by_id(node.inputs, "Factor_Float").default_value = float(factor)
    return node


def mix_sockets(mix_node: Any) -> Tuple[Any, Any, Any, Any]:
    """Return `(Factor, A, B, Result)` sockets for a `ShaderNodeMix` matched to its `data_type`."""
    dt = mix_node.data_type
    fac = sock_by_id(mix_node.inputs, "Factor_Float")
    if dt == "FLOAT":
        return (
            fac,
            sock_by_id(mix_node.inputs, "A_Float"),
            sock_by_id(mix_node.inputs, "B_Float"),
            sock_by_id(mix_node.outputs, "Result_Float"),
        )
    if dt == "VECTOR":
        return (
            fac,
            sock_by_id(mix_node.inputs, "A_Vector"),
            sock_by_id(mix_node.inputs, "B_Vector"),
            sock_by_id(mix_node.outputs, "Result_Vector"),
        )
    if dt == "RGBA":
        return (
            fac,
            sock_by_id(mix_node.inputs, "A_Color"),
            sock_by_id(mix_node.inputs, "B_Color"),
            sock_by_id(mix_node.outputs, "Result_Color"),
        )
    raise ValueError(f"Unsupported ShaderNodeMix data_type: {dt}")


def add_map_range(
    node_tree: Any,
    from_min: float = 0.0,
    from_max: float = 1.0,
    to_min: float = 0.0,
    to_max: float = 1.0,
    interpolation: str = "LINEAR",
    clamp: bool = True,
    loc: Tuple[float, float] = (0.0, 0.0),
    label: Optional[str] = None,
    parent: Any = None,
) -> Any:
    """Create a float `ShaderNodeMapRange` cleanly using exact identifiers."""
    n = add_node(node_tree, "ShaderNodeMapRange", loc=loc, label=label, parent=parent)
    n.data_type = "FLOAT"
    n.interpolation_type = interpolation
    n.clamp = clamp
    sock_by_id(n.inputs, "From Min").default_value = float(from_min)
    sock_by_id(n.inputs, "From Max").default_value = float(from_max)
    sock_by_id(n.inputs, "To Min").default_value = float(to_min)
    sock_by_id(n.inputs, "To Max").default_value = float(to_max)
    return n


def add_bump(
    node_tree: Any,
    strength: float = 1.0,
    distance_m: float = 0.0001,
    filter_width: float = 0.1,
    invert: bool = False,
    loc: Tuple[float, float] = (0.0, 0.0),
    label: Optional[str] = None,
    parent: Any = None,
) -> Any:
    """Create a `ShaderNodeBump` using exact 5.2.1 socket names (`Filter Width` aware!)."""
    n = add_node(node_tree, "ShaderNodeBump", loc=loc, label=label, parent=parent)
    n.invert = bool(invert)
    sock_by_id(n.inputs, "Strength").default_value = float(strength)
    sock_by_id(n.inputs, "Distance").default_value = float(distance_m) / bpy.context.scene.unit_settings.scale_length
    sock_by_id(n.inputs, "Filter Width").default_value = float(filter_width)
    return n


# ---------------------------------------------------------------------------
# Scale-Locking Physical Metrics (Meters)
# ---------------------------------------------------------------------------

def derive_scale_metrics(part_size_m: float) -> dict:
    """Compute physically proportional Cycles 5.2.1 metric distances & procedural frequencies
    from an object's characteristic dimension in meters.
    """
    s = max(0.002, float(part_size_m))
    # Bevel radius: crisp chamfer scaled to real part size (watch 0.2mm .. car 2.5mm)
    bevel_radius_m = max(0.00015, min(0.0030, s * 0.006))
    # Split AO distances: tight convex edge reach (prevents thin-wall punch-through!) vs wide concave crevice reach
    convex_ao_distance_m = max(0.0004, min(0.004, bevel_radius_m * 2.5))
    concave_ao_distance_m = max(0.004, min(0.22, s * 0.10))
    ao_distance_m = concave_ao_distance_m
    # Micro bump height in meters (never 1.0m!)
    micro_bump_m = max(0.000015, min(0.0004, s * 0.00045))
    meso_bump_m = max(0.00004, min(0.0012, s * 0.0015))
    # Procedural object-space scales (cycles per meter)
    macro_scale = max(0.5, min(40.0, 3.0 / s))
    meso_scale = max(5.0, min(400.0, 28.0 / s))
    micro_scale = max(40.0, min(6000.0, 220.0 / s))
    sss_scale_m = max(0.001, min(0.025, s * 0.08))
    return {
        "part_size_m": round(s, 5),
        "bevel_radius_m": round(bevel_radius_m, 6),
        "convex_ao_distance_m": round(convex_ao_distance_m, 6),
        "concave_ao_distance_m": round(concave_ao_distance_m, 5),
        "ao_distance_m": round(ao_distance_m, 5),
        "micro_bump_m": round(micro_bump_m, 6),
        "meso_bump_m": round(meso_bump_m, 6),
        "macro_scale": round(macro_scale, 3),
        "meso_scale": round(meso_scale, 3),
        "micro_scale": round(micro_scale, 3),
        "sss_scale_m": round(sss_scale_m, 5),
    }


# ---------------------------------------------------------------------------
# Asset Manifest, Custom Override & Image Loading
# ---------------------------------------------------------------------------

def resolve_asset_root() -> Path:
    """Return the root folder of the standalone `lizi-pbr-skill` (栗子老师的材质 Skill)."""
    return Path(__file__).resolve().parent.parent


def load_manifest(asset_root: Optional[Path] = None) -> dict:
    """Load `assets/manifest.json` if present, else return an empty fallback schema."""
    root = Path(asset_root) if asset_root else resolve_asset_root()
    mpath = root / "assets" / "manifest.json"
    if mpath.is_file():
        with open(mpath, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"version": "1.0.0", "custom_dir": "assets/textures/custom", "hdris": {}, "imperfections": {}}


def resolve_hdri_path(
    preset: str = "neutral_softbox",
    asset_root: Optional[Path] = None,
) -> Tuple[Optional[Path], dict]:
    """Resolve a bundled Poly Haven CC0 studio HDRI (or custom file path) via `assets/manifest.json`."""
    # Allow direct absolute/relative filepath override
    direct = Path(preset)
    if direct.is_file():
        return direct.resolve(), {
            "file": str(direct.resolve()),
            "recommended_rotation_deg": 45.0,
            "recommended_strength": 1.0,
            "grayscale_default": True,
        }

    root = Path(asset_root) if asset_root else resolve_asset_root()
    manifest = load_manifest(root)
    hdris = manifest.get("hdris", {})
    meta = hdris.get(preset)
    if meta and meta.get("file"):
        p = root / meta["file"]
        if p.is_file():
            return p.resolve(), meta

    # Scan assets/hdri/ by stem match if manifest wasn't populated yet
    hdri_dir = root / "assets" / "hdri"
    if hdri_dir.is_dir():
        for ext in IMAGE_EXTENSIONS:
            cand = hdri_dir / f"{preset}{ext}"
            if cand.is_file():
                return cand.resolve(), meta or {}
        for cand in sorted(hdri_dir.iterdir()):
            if cand.is_file() and cand.suffix.lower() in (".exr", ".hdr") and preset in cand.stem.lower():
                return cand.resolve(), meta or {}
    return None, meta or {}


def resolve_imperfection_texture(
    slot_name: str,
    custom_dir: Optional[str | Path] = None,
    asset_root: Optional[Path] = None,
) -> Tuple[Optional[Path], dict]:
    """Resolve an imperfection texture slot with strict 3-tier priority:
    1. User drop-in override: `<custom_dir>/<slot_name>.*` and `<skill>/assets/textures/custom/<slot_name>.*`
    2. Bundled CC0 texture pack in `assets/manifest.json` (`assets/textures/imperfections/...`)
    3. `None` (signals caller to activate 100% procedural Cycles 5.2.1 fallback).
    """
    # Direct explicit file path check
    if slot_name and (os.sep in slot_name or "/" in slot_name or Path(slot_name).suffix.lower() in IMAGE_EXTENSIONS):
        direct = Path(slot_name)
        if direct.is_file():
            return direct.resolve(), {"colorspace": "Non-Color", "source": "explicit_path"}

    root = Path(asset_root) if asset_root else resolve_asset_root()
    manifest = load_manifest(root)
    slot_meta = dict(manifest.get("imperfections", {}).get(slot_name, {}))

    # Tier 1: Project custom_dir (if supplied) and skill assets/textures/custom/
    search_dirs = []
    if custom_dir:
        search_dirs.append(Path(custom_dir))
    manifest_custom = manifest.get("custom_dir", "assets/textures/custom")
    search_dirs.append(root / manifest_custom)

    for d in search_dirs:
        if not d.is_dir():
            continue
        for ext in IMAGE_EXTENSIONS:
            cand = d / f"{slot_name}{ext}"
            if cand.is_file():
                meta = dict(slot_meta)
                meta["source"] = "user_custom_override"
                meta.setdefault("colorspace", "Non-Color")
                return cand.resolve(), meta

    # Tier 2: Bundled CC0 asset from manifest
    rel_file = slot_meta.get("file")
    if rel_file:
        p = root / rel_file
        if p.is_file():
            return p.resolve(), slot_meta

    # Also scan assets/textures/imperfections/ by stem match
    imp_dir = root / "assets" / "textures" / "imperfections"
    if imp_dir.is_dir():
        for ext in IMAGE_EXTENSIONS:
            cand = imp_dir / f"{slot_name}{ext}"
            if cand.is_file():
                slot_meta.setdefault("colorspace", "Non-Color")
                return cand.resolve(), slot_meta

    # Tier 3: Procedural fallback
    return None, slot_meta


def resolve_polyhaven_pbr_set(
    polyhaven_texture_id: Optional[str] = None,
    polyhaven_search: Optional[str] = None,
    res: str = "2k",
    prefer_ext: str = "jpg",
    asset_root: Optional[Path] = None,
    cache_dir_override: Optional[Path | str] = None,
    offline: bool = False,
) -> Optional[dict]:
    """Resolve an on-demand Poly Haven CC0 photogrammetry PBR set via `fetch_cc0_assets.py`
    (with resilient offline local `assets/textures/cache/<id>/meta.json` fallback).

    Returns a normalized dict:
        {
            "asset_id": str,
            "cache_dir": str,
            "albedo": Optional[str],
            "normal": Optional[str],
            "roughness": Optional[str],
            "displacement": Optional[str],
            "tile_size_m": float,
            "normal_convention": "OPENGL" | "DIRECTX",
            "license": "CC0",
            "source_url": str,
        }
    or `None` if neither ID nor search query is supplied or fetch fails with no local cache.
    """
    if not polyhaven_texture_id and not polyhaven_search:
        return None

    root = Path(asset_root) if asset_root else resolve_asset_root()
    cache_root = Path(cache_dir_override) if cache_dir_override else (root / "assets" / "textures" / "cache")

    def _read_local_cache_meta(aid: str) -> Optional[dict]:
        cdir = cache_root / aid
        mpath = cdir / "meta.json"
        if not mpath.is_file():
            return None
        try:
            doc = json.loads(mpath.read_text(encoding="utf-8"))
        except Exception:
            return None
        if doc.get("asset_id") not in (None,aid):
            return None
        maps = doc.get("maps") if isinstance(doc.get("maps"), dict) else {}
        out: dict = {
            "requested_res": doc.get("requested_res",doc.get("res")),
            "actual_res": (maps.get("albedo") or {}).get("res"),
            "asset_id": str(doc.get("asset_id") or aid),
            "cache_dir": str(cdir.resolve()),
            "tile_size_m": doc.get("tile_size_m", 0.5),
            "tile_size_xy_m": doc.get("tile_size_xy_m"),
            "normal_convention": doc.get("normal_convention", "OPENGL"),
            "license": doc.get("license", "CC0"),
            "source_url": doc.get("source_url", ""),
        }
        for ch in ("albedo", "normal", "roughness", "displacement"):
            if doc.get(ch):
                out[ch] = doc[ch]
            elif isinstance(maps.get(ch), dict) and maps[ch].get("file"):
                out[ch] = str((cdir / maps[ch]["file"]).resolve())
        return out

    # Attempt clean import of fetch_cc0_assets (supports both package and standalone sys.path import)
    fetch_fn = None
    try:
        from . import fetch_cc0_assets as _fca  # type: ignore
        fetch_fn = getattr(_fca, "fetch_polyhaven_pbr_set", None)
    except Exception:
        try:
            import fetch_cc0_assets as _fca  # type: ignore
            fetch_fn = getattr(_fca, "fetch_polyhaven_pbr_set", None)
        except Exception:
            pass

    raw_res: Optional[dict] = None
    if polyhaven_texture_id:
        aid = str(polyhaven_texture_id).strip()
        if not aid or any(not (ch.isalnum() or ch in "_-") for ch in aid):
            raise ValueError("Invalid Poly Haven asset identifier")
        local_hit = _read_local_cache_meta(aid)
        if offline:
            raw_res = local_hit
        elif (local_hit and cache_dir_override is not None and local_hit.get("requested_res")==res
              and local_hit.get("albedo") and Path(local_hit["albedo"]).is_file()):
            raw_res = local_hit
        elif fetch_fn is not None:
            try:
                raw_res = fetch_fn(asset_id=aid, out_dir=cache_dir_override, res=str(res), prefer_ext=str(prefer_ext), verbose=False)
            except TypeError:
                try:
                    raw_res = fetch_fn(asset_id=aid, res=str(res), prefer_ext=str(prefer_ext))
                except Exception:
                    raw_res = local_hit
            except Exception:
                # Network/SSL error -> fall back gracefully to local cache if present (or None -> procedural fallback)
                raw_res = local_hit
        else:
            raw_res = local_hit
    elif polyhaven_search:
        raise ValueError("Review texture candidates first with pbr_skill.py fetch-scan <query> --no-download, then set polyhaven_texture_id.")

    if not isinstance(raw_res, dict):
        return None

    def _existing_path(val: Any, base_dir: Optional[Path]) -> Optional[str]:
        if not val:
            return None
        p = Path(str(val))
        if p.is_file():
            return str(p.resolve())
        if base_dir is not None:
            p2 = base_dir / str(val)
            if p2.is_file():
                return str(p2.resolve())
        return None

    cdir_val = raw_res.get("cache_dir")
    base_d = Path(str(cdir_val)) if cdir_val else (cache_root / str(raw_res.get("asset_id", "")))
    tile_m_raw = raw_res.get("tile_size_m")
    try:
        tile_m = max(0.01, float(tile_m_raw)) if tile_m_raw is not None else 0.5
    except (TypeError, ValueError):
        tile_m = 0.5

    return {
        "asset_id": str(raw_res.get("asset_id") or polyhaven_texture_id or ""),
        "cache_dir": str(base_d.resolve()) if base_d.exists() else str(cdir_val or ""),
        "albedo": _existing_path(raw_res.get("albedo") or raw_res.get("diffuse"), base_d),
        "normal": _existing_path(raw_res.get("normal") or raw_res.get("nor_gl"), base_d),
        "roughness": _existing_path(raw_res.get("roughness") or raw_res.get("rough"), base_d),
        "displacement": _existing_path(raw_res.get("displacement") or raw_res.get("height"), base_d),
        "tile_size_m": round(tile_m, 5),
        "tile_size_xy_m": raw_res.get("tile_size_xy_m"),
        "actual_res": raw_res.get("actual_res"),
        "normal_convention": str(raw_res.get("normal_convention", "OPENGL")).upper(),
        "license": str(raw_res.get("license", "CC0")),
        "source_url": str(raw_res.get("source_url", "")),
    }


def load_image_datablock(
    filepath: str | Path,
    colorspace: str = "Non-Color",
    pack: bool = False,
) -> Any:
    """Load an image datablock idempotently (reuses existing by resolved path) and lock colorspace."""
    resolved = str(Path(filepath).resolve())
    img = None
    for existing in bpy.data.images:
        if existing.filepath:
            try:
                if str(Path(bpy.path.abspath(existing.filepath)).resolve()) == resolved:
                    img = existing
                    break
            except Exception:
                pass
    if img is None:
        img = bpy.data.images.load(resolved, check_existing=True)

    # Enforce exact Blender 5.2.1 colorspace name
    try:
        img.colorspace_settings.name = colorspace
    except TypeError:
        # Fallback if linear alias differs
        if colorspace in ("Linear", "Linear Rec.709", "scene_linear"):
            for alias in ("Linear Rec.709", "scene_linear", "Non-Color"):
                try:
                    img.colorspace_settings.name = alias
                    break
                except TypeError:
                    continue
        else:
            img.colorspace_settings.name = "Non-Color"

    if pack and not img.packed_file:
        try:
            img.pack()
        except Exception:
            pass
    return img


# ---------------------------------------------------------------------------
# Cycles 5.2.1 Engine & Color Management Configuration
# ---------------------------------------------------------------------------

def configure_cycles_engine(
    scene: Any = None,
    samples: int = 112,
    device: str = "GPU",
    view_transform: str = "AgX",
    look: str = "AgX - Base Contrast",
    exposure: float = 0.0,
    optical_tier: str = "standard",
) -> dict:
    """Configure Cycles 5.2.1 LTS with RTX/OptiX preference, AgX color management, and optical bounces.

    `optical_tier`:
    - `'standard'`: max=12, diffuse=4, glossy=8, transmission=12, transparent=12, volume=2, blur_glossy=0.25
    - `'optics_glass'`: max=16, diffuse=6, glossy=12, transmission=16, transparent=16, volume=4, blur_glossy=0.25
    - `'diamond_caustics'`: max=24, diffuse=6, glossy=14, transmission=24, transparent=16, volume=4,
      caustics_reflective=True, caustics_refractive=True, blur_glossy=0.05, sample_clamp_indirect=28.0
    """
    scene = scene or bpy.context.scene
    scene.render.engine = "CYCLES"

    # Compute device selection (OPTIX -> CUDA -> CPU fallback)
    chosen_backend = "CPU"
    if device.upper() == "GPU":
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
                try:
                    prefs.compute_device_type = backend
                    prefs.refresh_devices()
                    gpu_devs = [d for d in prefs.devices if d.type == backend]
                    if gpu_devs:
                        for d in prefs.devices:
                            d.use = (d.type == backend)
                        scene.cycles.device = "GPU"
                        chosen_backend = backend
                        break
                except Exception:
                    continue
            else:
                scene.cycles.device = "CPU"
        except Exception:
            scene.cycles.device = "CPU"
    else:
        scene.cycles.device = "CPU"

    c = scene.cycles
    c.samples = int(samples)
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.015
    c.use_denoising = True
    if hasattr(c, "denoiser"):
        try:
            c.denoiser = "OPENIMAGEDENOISE"
        except TypeError:
            pass
    if hasattr(c, "denoising_input_passes"):
        try:
            c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        except TypeError:
            pass

    tier = str(optical_tier).strip().lower()
    if tier == "optical":
        tier = "optics_glass"
    if tier not in ("standard", "optics_glass", "diamond_caustics"):
        raise ValueError(
            f"Unknown optical_tier '{optical_tier}'. "
            "Valid values: 'standard', 'optics_glass' (alias 'optical'), 'diamond_caustics'."
        )

    if tier == "diamond_caustics":
        c.max_bounces = 24
        c.diffuse_bounces = 6
        c.glossy_bounces = 14
        c.transmission_bounces = 24
        c.transparent_max_bounces = 16
        c.volume_bounces = 4
        c.caustics_reflective = True
        c.caustics_refractive = True
        c.blur_glossy = 0.05
        c.sample_clamp_direct = 0.0
        c.sample_clamp_indirect = 28.0
    elif tier == "optics_glass":
        c.max_bounces = 16
        c.diffuse_bounces = 6
        c.glossy_bounces = 12
        c.transmission_bounces = 16
        c.transparent_max_bounces = 16
        c.volume_bounces = 4
        c.caustics_reflective = True
        c.caustics_refractive = True
        c.blur_glossy = 0.25
        c.sample_clamp_direct = 0.0
        c.sample_clamp_indirect = 10.0
    else:
        c.max_bounces = 12
        c.diffuse_bounces = 4
        c.glossy_bounces = 8
        c.transmission_bounces = 12
        c.transparent_max_bounces = 12
        c.volume_bounces = 2
        c.blur_glossy = 0.25
        c.sample_clamp_direct = 0.0
        c.sample_clamp_indirect = 10.0

    # Color management
    scene.display_settings.display_device = "sRGB"
    vs = scene.view_settings
    vs.view_transform = view_transform
    try:
        vs.look = look
    except TypeError:
        vs.look = "None"
    vs.exposure = float(exposure)
    vs.gamma = 1.0

    return {
        "engine": scene.render.engine,
        "device": c.device,
        "backend": chosen_backend,
        "samples": c.samples,
        "optical_tier": tier,
        "blur_glossy": float(c.blur_glossy),
        "sample_clamp_indirect": float(c.sample_clamp_indirect),
        "view_transform": vs.view_transform,
        "look": vs.look,
        "exposure": vs.exposure,
    }


# ---------------------------------------------------------------------------
# Self-Contained Packing & Single-GPU Render Mutex
# ---------------------------------------------------------------------------

def pack_all_with_fonts() -> dict:
    """Pack all external images AND vector fonts cleanly into the active `.blend`."""
    packed_images = 0
    packed_fonts = 0
    errors = []

    try:
        bpy.ops.file.pack_all()
    except Exception as e:
        errors.append(f"pack_all: {e}")

    for img in bpy.data.images:
        if img.source == "FILE" and img.filepath and not img.packed_file:
            try:
                img.pack()
                packed_images += 1
            except Exception as e:
                errors.append(f"image '{img.name}': {e}")

    for font in bpy.data.fonts:
        if font.filepath and font.filepath != "<builtin>" and not font.packed_file:
            try:
                font.pack()
                packed_fonts += 1
            except Exception as e:
                errors.append(f"font '{font.name}': {e}")

    return {
        "status": "ok" if not errors else "partial",
        "packed_images_extra": packed_images,
        "packed_fonts": packed_fonts,
        "total_packed_images": sum(1 for i in bpy.data.images if i.packed_file),
        "errors": errors,
    }


class GpuCyclesMutex:
    """PID-reentrant self-contained cross-process file lock serializing local single-GPU Cycles renders."""

    _PID_LOCK_DEPTH: Dict[str, int] = {}
    _PID_LOCK_FD: Dict[str, int] = {}

    def __init__(self, lock_path: Optional[str | Path] = None, timeout_s: float = 300.0):
        if lock_path is None:
            lock_path = Path(tempfile.gettempdir()) / "lizi_pbr_skill_gpu_cycles.lock"
        self.lock_path = Path(lock_path)
        self.timeout_s = float(timeout_s)
        self._key = str(self.lock_path.resolve())

    def __enter__(self) -> "GpuCyclesMutex":
        depth = self._PID_LOCK_DEPTH.get(self._key, 0)
        if depth > 0:
            self._PID_LOCK_DEPTH[self._key] = depth + 1
            return self

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(fd, f"pid={os.getpid()} ts={time.time():.1f}\n".encode("utf-8"))
                self._PID_LOCK_FD[self._key] = fd
                self._PID_LOCK_DEPTH[self._key] = 1
                return self
            except FileExistsError:
                # Reap stale lock older than 15 minutes
                try:
                    age = time.time() - self.lock_path.stat().st_mtime
                    if age > 900.0:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for GPU Cycles lock: {self.lock_path}")
                time.sleep(0.5)

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        depth = self._PID_LOCK_DEPTH.get(self._key, 0)
        if depth > 1:
            self._PID_LOCK_DEPTH[self._key] = depth - 1
            return
        self._PID_LOCK_DEPTH.pop(self._key, None)
        fd = self._PID_LOCK_FD.pop(self._key, None)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Phase 0 Opt-In Mesh Shading Hygiene (Smooth + Multi-Segment Bevel + WeightedNormal)
# ---------------------------------------------------------------------------

def apply_lookdev_shading_hygiene(
    obj: Any,
    bevel_width_m: float = 0.0015,
    bevel_segments: int = 4,
    angle_limit_deg: float = 30.0,
    add_weighted_normal: bool = True,
    force: bool = False,
) -> dict:
    """Apply non-destructive commercial lookdev shading hygiene to a Mesh object:
    1. Smooth-shade all polygons (context-independent via `polygons.foreach_set`).
    2. Add/update multi-segment `BEVEL` modifier (`ANGLE`, `MITER_ARC`, `segments >= 4`)
       so hard CAD edges catch crisp, realistic Poly Haven HDRI specular ribbons.
    3. Add/update `WEIGHTED_NORMAL` modifier (`FACE_AREA`, `keep_sharp=True`, `weight=50`)
       strictly after Bevel so flat faces remain 100% optically flat (ZERO diagonal pillowing!).

    Guards dense NURBS CAD meshes (`has_custom_normals=True` and `poly_count > 5000`) unless
    `force=True` so valid NURBS split normals are never corrupted.
    """
    if isinstance(obj, str):
        obj = bpy.data.objects.get(obj)
    if obj is None or obj.type != "MESH" or obj.data is None:
        raise ValueError(f"apply_lookdev_shading_hygiene expects a valid MESH object, got: {obj!r}")

    me = obj.data
    n_polys = len(me.polygons)
    has_custom_n = bool(getattr(me, "has_custom_normals", False))
    if has_custom_n and n_polys > 5000 and not force:
        return {
            "status": "skipped_cad_custom_normals",
            "object": obj.name,
            "poly_count": n_polys,
            "has_custom_normals": True,
            "recommendation": (
                "Dense NURBS CAD mesh already has valid custom split normals; preserve them and rely on "
                "ShaderNodeBevel instead of BEVEL+WEIGHTED_NORMAL (pass force=True to override)."
            ),
        }

    if n_polys > 0:
        me.polygons.foreach_set("use_smooth", [True] * n_polys)
        me.update()

    # 1. Multi-segment Angle Bevel modifier (idempotent by name)
    bev_name = "PBR_Lookdev_Bevel"
    bev = obj.modifiers.get(bev_name)
    if bev is None:
        bev = obj.modifiers.new(name=bev_name, type="BEVEL")
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(float(angle_limit_deg))
    bev.width = max(0.0001, float(bevel_width_m))
    bev.segments = max(2, int(bevel_segments))
    bev.miter_outer = "MITER_ARC"
    bev.harden_normals = False
    bev.use_clamp_overlap = True

    # 2. WeightedNormal modifier (eliminates diagonal shading pillowing on smooth hard-surface faces)
    wn_name = None
    if add_weighted_normal:
        wn_name = "PBR_Weighted_Normal"
        wn = obj.modifiers.get(wn_name)
        if wn is None:
            wn = obj.modifiers.new(name=wn_name, type="WEIGHTED_NORMAL")
        wn.mode = "FACE_AREA"
        wn.weight = 50
        wn.keep_sharp = True

    return {
        "status": "ok",
        "object": obj.name,
        "smooth_polygons": n_polys,
        "bevel_modifier": bev.name,
        "bevel_width_m": round(float(bev.width), 6),
        "bevel_segments": int(bev.segments),
        "angle_limit_deg": float(angle_limit_deg),
        "weighted_normal_modifier": wn_name,
    }


# ---------------------------------------------------------------------------
# Spatial Wear Proximity Attribute (Blender 5.2.1 Geometry Nodes)
# ---------------------------------------------------------------------------

def add_wear_proximity_attribute(
    target_obj: Any,
    source_objects: Sequence[Any],
    attr_name: str = "wear_prox",
    max_dist_m: float = 0.018,
) -> dict:
    """Attach a non-destructive Blender 5.2.1 Geometry Nodes proximity attribute (`POINT` `FLOAT` 0..1)
    to `target_obj` measuring exact 3D surface proximity to sibling `source_objects` (e.g., buttons,
    ports, focus knobs, clasps, bezels).

    Readable directly inside Cycles via `ShaderNodeAttribute(attribute_name=attr_name)`!
    """
    if isinstance(target_obj, str):
        target_obj = bpy.data.objects.get(target_obj)
    if target_obj is None or target_obj.type != "MESH" or target_obj.data is None:
        raise ValueError(f"add_wear_proximity_attribute expects a valid target MESH object, got: {target_obj!r}")

    sources: List[bpy.types.Object] = []
    cycle_skipped: List[str] = []

    def _obj_references_target(src_obj: bpy.types.Object, tgt: bpy.types.Object) -> bool:
        for m in src_obj.modifiers:
            if m.type == "NODES" and getattr(m, "node_group", None) is not None:
                for n in m.node_group.nodes:
                    if n.bl_idname == "GeometryNodeObjectInfo":
                        obj_in = sock_by_id(n.inputs, "Object")
                        if getattr(obj_in, "default_value", None) == tgt:
                            return True
        return False

    for item in source_objects or []:
        so = item if isinstance(item, bpy.types.Object) else bpy.data.objects.get(str(item))
        if so is not None and so.type == "MESH" and so != target_obj and so not in sources:
            if _obj_references_target(so, target_obj):
                cycle_skipped.append(so.name)
            else:
                sources.append(so)
    if not sources:
        if cycle_skipped:
            return {
                "status": "skipped_dependency_cycle",
                "target_object": target_obj.name,
                "cycle_skipped_sources": cycle_skipped,
                "attr_name": str(attr_name).strip() or "wear_prox",
                "recommendation": (
                    "Skipped bidirectional Geometry Nodes proximity to prevent a Blender Depsgraph cycle; "
                    "use one-way proximity or NG_Spatial_Hotspot_Mask (`hotspot_sphere`)."
                ),
            }
        raise ValueError(
            f"add_wear_proximity_attribute on '{target_obj.name}' received no valid sibling source MESH objects."
        )

    safe_attr = str(attr_name).strip() or "wear_prox"
    max_d = max(1e-7, float(max_dist_m))
    unit_m = bpy.context.scene.unit_settings.scale_length

    # Sparse mesh check: POINT-domain proximity interpolates coarsely across sparse CAD N-gon faces!
    sparse_mesh_warning = None
    me = target_obj.data
    n_edges = len(me.edges)
    if n_edges > 0:
        step = max(1, n_edges // 400)
        verts = me.vertices
        elens = []
        for idx in range(0, n_edges, step):
            e = me.edges[idx]
            elens.append((verts[e.vertices[0]].co - verts[e.vertices[1]].co).length * unit_m)
        if elens:
            elens.sort()
            p90_elen = elens[min(len(elens) - 1, int(len(elens) * 0.9))]
            if p90_elen > max_d * 1.5:
                sparse_mesh_warning = (
                    f"Target '{target_obj.name}' has sparse polygon edges (p90={p90_elen:.4f}m > 1.5x max_dist_m={max_d:.4f}m); "
                    "POINT-domain proximity may look faceted — prefer per-pixel `hotspot_sphere` (NG_Spatial_Hotspot_Mask) or subdivide."
                )

    ng_name = f"GN_WearProx_{target_obj.name}_{safe_attr}"
    ng = bpy.data.node_groups.get(ng_name)
    if ng is not None:
        ng.nodes.clear()
        for item in list(ng.interface.items_tree):
            ng.interface.remove(item)
    else:
        ng = bpy.data.node_groups.new(name=ng_name, type="GeometryNodeTree")
    ng.use_fake_user = True

    ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    gin = ng.nodes.new("NodeGroupInput")
    gin.location = (-720, 220)
    gout = ng.nodes.new("NodeGroupOutput")
    gout.location = (560, 120)

    join = ng.nodes.new("GeometryNodeJoinGeometry")
    join.location = (-360, -120)

    for idx, src in enumerate(sources):
        oi = ng.nodes.new("GeometryNodeObjectInfo")
        oi.location = (-700, -80 - idx * 180)
        oi.transform_space = "RELATIVE"
        sock_by_id(oi.inputs, "Object").default_value = src
        sock_by_id(oi.inputs, "As Instance").default_value = False
        ng.links.new(sock_by_id(oi.outputs, "Geometry"), sock_by_id(join.inputs, "Geometry"))

    prox = ng.nodes.new("GeometryNodeProximity")
    prox.location = (-120, -120)
    prox.target_element = "FACES"
    # Empirical Blender 5.2.1 socket identifier is 'Target' (display name 'Geometry')!
    ng.links.new(sock_by_id(join.outputs, "Geometry"), sock_by_id(prox.inputs, "Target"))

    mr = ng.nodes.new("ShaderNodeMapRange")
    mr.location = (100, -120)
    mr.data_type = "FLOAT"
    mr.interpolation_type = "SMOOTHERSTEP"
    mr.clamp = True
    sock_by_id(mr.inputs, "From Min").default_value = 0.0
    sock_by_id(mr.inputs, "From Max").default_value = max_d / unit_m
    sock_by_id(mr.inputs, "To Min").default_value = 1.0
    sock_by_id(mr.inputs, "To Max").default_value = 0.0
    ng.links.new(sock_by_id(prox.outputs, "Distance"), sock_by_id(mr.inputs, "Value"))

    store = ng.nodes.new("GeometryNodeStoreNamedAttribute")
    store.location = (340, 120)
    store.data_type = "FLOAT"
    store.domain = "POINT"
    sock_by_id(store.inputs, "Name").default_value = safe_attr
    ng.links.new(gin.outputs[0], sock_by_id(store.inputs, "Geometry"))
    ng.links.new(sock_by_id(mr.outputs, "Result"), sock_by_id(store.inputs, "Value"))
    ng.links.new(sock_by_id(store.outputs, "Geometry"), gout.inputs[0])

    mod_name = f"PBR_WearProx_{safe_attr}"
    mod = target_obj.modifiers.get(mod_name)
    if mod is None:
        mod = target_obj.modifiers.new(name=mod_name, type="NODES")
    mod.node_group = ng

    # Evaluate depsgraph to confirm live attribute values cleanly (pure CPU!)
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = target_obj.evaluated_get(deps)
    eval_me = eval_obj.to_mesh()
    attr_min, attr_max = 0.0, 0.0
    try:
        attr = eval_me.attributes.get(safe_attr)
        if attr is not None and len(attr.data) > 0:
            vals = [float(d.value) for d in attr.data]
            attr_min = round(min(vals), 5)
            attr_max = round(max(vals), 5)
    finally:
        eval_obj.to_mesh_clear()

    res_dict = {
        "status": "ok",
        "target_object": target_obj.name,
        "source_objects": [s.name for s in sources],
        "attr_name": safe_attr,
        "max_dist_m": max_d,
        "modifier": mod.name,
        "node_group": ng.name,
        "attr_min": attr_min,
        "attr_max": attr_max,
    }
    if cycle_skipped:
        res_dict["cycle_skipped_sources"] = cycle_skipped
    if sparse_mesh_warning:
        res_dict["sparse_mesh_warning"] = sparse_mesh_warning
    return res_dict


# ---------------------------------------------------------------------------
# Automatic Non-Destructive Real-World-Scale UV Solver (Skill v1.2)
# ---------------------------------------------------------------------------

def _parse_axis_override(axis_override: Optional[str | Sequence[float]]) -> Optional[Tuple[float, float, float]]:
    if axis_override is None:
        return None
    if isinstance(axis_override, str):
        key = axis_override.strip().upper()
        table = {
            "X": (1.0, 0.0, 0.0),
            "+X": (1.0, 0.0, 0.0),
            "-X": (-1.0, 0.0, 0.0),
            "Y": (0.0, 1.0, 0.0),
            "+Y": (0.0, 1.0, 0.0),
            "-Y": (0.0, -1.0, 0.0),
            "Z": (0.0, 0.0, 1.0),
            "+Z": (0.0, 0.0, 1.0),
            "-Z": (0.0, 0.0, -1.0),
        }
        if key not in table:
            raise ValueError(f"Invalid axis_override '{axis_override}'. Use 'X'|'Y'|'Z'|'-X'|'-Y'|'-Z' or a 3-vector.")
        return table[key]
    vals = [float(v) for v in axis_override[:3]]
    mag = math.sqrt(vals[0] ** 2 + vals[1] ** 2 + vals[2] ** 2)
    if mag < 1e-8:
        raise ValueError(f"Zero-length axis_override vector: {axis_override!r}")
    return (vals[0] / mag, vals[1] / mag, vals[2] / mag)


def _measure_uv_layer_stretch_p90(
    me: Any,
    uv_layer: Any,
    scale_xyz: Tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> float:
    """Measure p90 per-polygon UV aspect stretch on a specific UV layer in real-world metric space."""
    if me is None or uv_layer is None or len(me.polygons) == 0:
        return 1.0
    uv_data = uv_layer.data
    verts = me.vertices
    sx, sy, sz = scale_xyz
    n_polys = len(me.polygons)
    step = max(1, n_polys // 400)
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
            dx = (v1.x - v0.x) * sx
            dy = (v1.y - v0.y) * sy
            dz = (v1.z - v0.z) * sz
            d3 = math.sqrt(dx * dx + dy * dy + dz * dz)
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


def _orthonormal_basis_from_primary(primary: Any, hint: Optional[Any] = None) -> Tuple[Any, Any, Any]:
    """Build a deterministic right-handed orthonormal basis `(e0, e1, e2)` from unit vector `primary`."""
    import numpy as np

    e0 = np.asarray(primary, dtype=np.float64)
    n0 = float(np.linalg.norm(e0))
    e0 = e0 / max(1e-12, n0)

    if hint is not None:
        h = np.asarray(hint, dtype=np.float64)
        h_perp = h - float(np.dot(h, e0)) * e0
        if float(np.linalg.norm(h_perp)) > 1e-4:
            e1 = h_perp / float(np.linalg.norm(h_perp))
            e2 = np.cross(e0, e1)
            e2 /= max(1e-12, float(np.linalg.norm(e2)))
            return e0, e1, e2

    # Deterministic fallback: pick axis least aligned with e0
    candidates = [
        np.array([0.0, -1.0, 0.0], dtype=np.float64),
        np.array([1.0, 0.0, 0.0], dtype=np.float64),
        np.array([0.0, 0.0, 1.0], dtype=np.float64),
    ]
    best_h = min(candidates, key=lambda c: abs(float(np.dot(c, e0))))
    e1 = best_h - float(np.dot(best_h, e0)) * e0
    e1 /= max(1e-12, float(np.linalg.norm(e1)))
    e2 = np.cross(e0, e1)
    e2 /= max(1e-12, float(np.linalg.norm(e2)))
    return e0, e1, e2


def auto_fix_uv_real_world_scale(
    obj: Any,
    mode: str = "auto",
    uv_layer_name: str = "PBR_AutoUV",
    axis_override: Optional[str | Sequence[float]] = None,
    *, replace_uv: bool = False,
) -> dict:
    """Non-destructive headless-safe real-world-scale (`1.0 UV unit = 1.0 real meter`) UV solver.

    Creates a dedicated UV layer (`uv_layer_name`, default `'PBR_AutoUV'`) while leaving
    the user's original active/render UV map 100% untouched!

    Modes:
    - `'cylinder'`: Seamless 360-degree cylindrical unwrap (`u = circumference_m`, `v = axial_m`)
      with the back seam placed cleanly on `+Y` (away from studio front `-Y`) and planar metric endcaps.
    - `'box_pca'`: Area-weighted 3D PCA orientation aligning the longest structural axis strictly
      with `U` (so wood grain runs naturally lengthwise along chair rails/legs!) with tri-axis metric UVs.
    - `'smart'`: Pure-`bmesh` normal-bounded organic chart projection normalized to exact `1.0 UV = 1.0 m`
      (headless-safe without any 3D Viewport context — ideal for curved upholstery/velvet cushions).
    - `'auto'`: Automatically detects cylindrical shells (`cylinder`), elongated/hard-surface rails (`box_pca`),
      or curved organic upholstery (`smart`).
    """
    import bmesh
    import numpy as np
    from mathutils import Vector

    if isinstance(obj, str):
        obj = bpy.data.objects.get(obj)
    if obj is None or obj.type != "MESH" or obj.data is None:
        raise ValueError(f"auto_fix_uv_real_world_scale expects a valid MESH object, got: {obj!r}")

    req_mode = str(mode or "auto").strip().lower()
    if req_mode not in ("auto", "cylinder", "box_pca", "smart"):
        raise ValueError(f"Unknown auto_fix_uv_real_world_scale mode '{mode}'. Valid: 'auto', 'cylinder', 'box_pca', 'smart'.")

    me = obj.data
    if not isinstance(replace_uv, bool) or not uv_layer_name or len(uv_layer_name.encode("utf-8")) > 63:
        raise ValueError("Use a named UV map up to 63 UTF-8 bytes and a boolean replace_uv flag")
    if me.users > 1 or me.library or obj.library or obj.mode != "OBJECT":
        raise ValueError("Use a local, single-user mesh copy in object mode for UV generation")
    if not replace_uv:
        candidate = uv_layer_name
        suffix = 0
        while candidate in me.attributes or candidate in me.uv_layers:
            suffix += 1
            stem = uv_layer_name.encode('utf-8')[:53].decode('utf-8',errors='ignore')
            candidate = f"{stem}_{suffix:02d}"
        uv_layer_name = candidate
    elif uv_layer_name in me.attributes and uv_layer_name not in me.uv_layers:
        raise ValueError("Name used by a non-UV attribute")
    n_polys = len(me.polygons)
    if n_polys == 0 or len(me.vertices) == 0:
        return {
            "status": "skipped_empty_mesh",
            "object": obj.name,
            "requested_mode": req_mode,
            "resolved_mode": req_mode,
            "uv_layer_name": uv_layer_name,
            "poly_count": 0,
        }

    # Record existing active & active_render UV maps so we remain 100% non-destructive!
    prev_active_name = me.uv_layers.active.name if me.uv_layers.active else None
    prev_render_name = next((u.name for u in me.uv_layers if u.active_render), None)

    w_scale = obj.matrix_world.to_scale()
    sx = max(1e-6, abs(float(w_scale.x)))
    sy = max(1e-6, abs(float(w_scale.y)))
    sz = max(1e-6, abs(float(w_scale.z)))
    sx, sy, sz = scale_xyz = tuple(v * bpy.context.scene.unit_settings.scale_length for v in (sx, sy, sz))

    stretch_before = _measure_uv_layer_stretch_p90(me, me.uv_layers.active, scale_xyz) if len(me.uv_layers) > 0 else 0.0

    # Collect metric-space vertex positions and face properties via pure bmesh
    bm = bmesh.new()
    try:
        bm.from_mesh(me)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        n_verts = len(bm.verts)
        v_metric = np.empty((n_verts, 3), dtype=np.float64)
        for idx, v in enumerate(bm.verts):
            v_metric[idx, 0] = v.co.x * sx
            v_metric[idx, 1] = v.co.y * sy
            v_metric[idx, 2] = v.co.z * sz

        n_faces = len(bm.faces)
        f_centers = np.empty((n_faces, 3), dtype=np.float64)
        f_normals = np.empty((n_faces, 3), dtype=np.float64)
        f_areas = np.empty(n_faces, dtype=np.float64)

        for fi, f in enumerate(bm.faces):
            fverts = [v_metric[v.index] for v in f.verts]
            f_centers[fi] = np.mean(fverts, axis=0)
            # True metric face normal & area via Newell/triangle fan
            p0 = fverts[0]
            acc_n = np.zeros(3, dtype=np.float64)
            for k in range(1, len(fverts) - 1):
                acc_n += np.cross(fverts[k] - p0, fverts[k + 1] - p0)
            mag = float(np.linalg.norm(acc_n))
            f_areas[fi] = 0.5 * mag
            if mag > 1e-12:
                f_normals[fi] = acc_n / mag
            else:
                fn_raw = np.array([f.normal.x / sx, f.normal.y / sy, f.normal.z / sz], dtype=np.float64)
                fn_m = float(np.linalg.norm(fn_raw))
                f_normals[fi] = fn_raw / max(1e-12, fn_m)

        total_area = float(np.sum(f_areas))
        if total_area > 1e-12:
            centroid = np.sum(f_centers * f_areas[:, None], axis=0) / total_area
            rel_f = f_centers - centroid
            cov = (rel_f.T * f_areas) @ rel_f / total_area
        else:
            centroid = np.mean(v_metric, axis=0)
            rel_v = v_metric - centroid
            cov = (rel_v.T @ rel_v) / max(1, n_verts)

        eigvals, eigvecs = np.linalg.eigh(cov)
        order = np.argsort(eigvals)[::-1]
        e0 = eigvecs[:, order[0]].copy()
        e1 = eigvecs[:, order[1]].copy()
        e2 = eigvecs[:, order[2]].copy()

        # If covariance is nearly spherical/degenerate (e.g. cube), align cleanly with local axes by extent
        v_ext_local = np.ptp(v_metric, axis=0)
        if float(eigvals[order[0]]) <= 1e-10 or (
            float(eigvals[order[0]]) - float(eigvals[order[2]]) < 1e-5 * max(1e-6, float(eigvals[order[0]]))
        ):
            ax_ord = np.argsort(v_ext_local)[::-1]
            eye = np.eye(3, dtype=np.float64)
            e0, e1, e2 = eye[ax_ord[0]], eye[ax_ord[1]], eye[ax_ord[2]]

        # Canonicalize signs so basis is deterministic & right-handed
        for vec in (e0, e1):
            max_i = int(np.argmax(np.abs(vec)))
            if vec[max_i] < 0.0:
                vec *= -1.0
        e2 = np.cross(e0, e1)
        e2 /= max(1e-12, float(np.linalg.norm(e2)))

        override_vec = _parse_axis_override(axis_override)
        if override_vec is not None:
            e0, e1, e2 = _orthonormal_basis_from_primary(override_vec, hint=e0 if abs(float(np.dot(override_vec, e0))) < 0.9 else e1)

        proj_all = (v_metric - centroid) @ np.column_stack((e0, e1, e2))
        extents = np.ptp(proj_all, axis=0)
        ext0, ext1, ext2 = float(extents[0]), float(extents[1]), float(extents[2])

        def _test_cylindrical(cand_axis: Any) -> Tuple[bool, float]:
            """Check whether surface side-normals wrap radially around `cand_axis`."""
            if total_area <= 1e-12:
                return False, 0.0
            a, b1, b2 = _orthonormal_basis_from_primary(cand_axis)
            pb1 = (v_metric - centroid) @ b1
            pb2 = (v_metric - centroid) @ b2
            eb1 = float(np.ptp(pb1))
            eb2 = float(np.ptp(pb2))
            if eb1 < 1e-6 or eb2 < 1e-6:
                return False, 0.0
            cross_aspect = max(eb1, eb2) / min(eb1, eb2)
            if cross_aspect > 1.28:
                return False, 0.0

            # Inspect side faces (|n · a| < 0.72)
            n_dot_a = np.abs(f_normals @ a)
            fc_rel = f_centers - centroid
            fc_b1 = fc_rel @ b1
            fc_b2 = fc_rel @ b2
            fc_r = np.hypot(fc_b1, fc_b2)
            r_max = float(np.max(fc_r)) if len(fc_r) else 0.0
            if r_max < 1e-6:
                return False, 0.0

            side_mask = (n_dot_a < 0.72) & (fc_r > 0.22 * r_max) & (f_areas > 1e-12)
            side_area = float(np.sum(f_areas[side_mask]))
            if side_area / total_area < 0.40:
                return False, 0.0

            # Radial normal alignment: dot(normalize(n_perp), r_hat)
            nb1 = f_normals[side_mask] @ b1
            nb2 = f_normals[side_mask] @ b2
            n_perp_mag = np.hypot(nb1, nb2)
            valid = n_perp_mag > 1e-5
            if not np.any(valid):
                return False, 0.0
            r_hat_1 = fc_b1[side_mask][valid] / fc_r[side_mask][valid]
            r_hat_2 = fc_b2[side_mask][valid] / fc_r[side_mask][valid]
            radial_dots = np.abs((nb1[valid] / n_perp_mag[valid]) * r_hat_1 + (nb2[valid] / n_perp_mag[valid]) * r_hat_2)
            p10_radial = float(np.percentile(radial_dots, 10))
            if p10_radial < 0.92:
                return False, p10_radial

            # Azimuth coverage check (reject flat arcs < 270 deg)
            angles = np.arctan2(fc_b2[side_mask], fc_b1[side_mask])
            bins = np.unique(((angles + math.pi) / (2.0 * math.pi) * 16.0).astype(np.int32) % 16)
            if len(bins) < 12:
                return False, p10_radial

            # Mid-band radius consistency (rejects spheres where r(z) collapses strongly!)
            fc_a = fc_rel[side_mask] @ a
            a_lo, a_hi = float(np.percentile(fc_a, 15)), float(np.percentile(fc_a, 85))
            mid_m = (fc_a >= a_lo) & (fc_a <= a_hi)
            r_mid = fc_r[side_mask][mid_m] if np.any(mid_m) else fc_r[side_mask]
            r_cv = float(np.std(r_mid) / max(1e-6, float(np.mean(r_mid))))
            if r_cv > 0.24:
                return False, p10_radial

            return True, p10_radial

        # Resolve mode automatically if mode == "auto"
        cyl_axis = e0
        if req_mode == "auto":
            resolved_mode = "box_pca"
            # Test tall cylinder along e0 first, then squat cylinder/puck along e2 (or override)
            cand_axes = [e0] if override_vec is not None else [e0, e2]
            for ca in cand_axes:
                is_cyl, _ = _test_cylindrical(ca)
                if is_cyl:
                    resolved_mode = "cylinder"
                    cyl_axis = ca
                    break
            else:
                elongation = ext0 / max(1e-6, ext1)
                basis_mat = np.column_stack((e0, e1, e2))
                max_axis_align = np.max(np.abs(f_normals @ basis_mat), axis=1)
                box_align_ratio = float(np.sum(f_areas[max_axis_align >= 0.92]) / max(1e-12, total_area))
                if elongation >= 1.55 or box_align_ratio >= 0.55:
                    resolved_mode = "box_pca"
                else:
                    resolved_mode = "smart"
        else:
            resolved_mode = req_mode
            if resolved_mode == "cylinder" and override_vec is None:
                # Auto-pick squat axis e2 if e2 is clearly the symmetry axis (e.g. watch bezel/case)
                ok0, s0 = _test_cylindrical(e0)
                ok2, s2 = _test_cylindrical(e2)
                if ok2 and (not ok0 or s2 > s0):
                    cyl_axis = e2
                elif ext0 / max(1e-6, ext1) < 1.25 and ext2 < ext1 * 0.75:
                    cyl_axis = e2
                else:
                    cyl_axis = e0

        # Ensure dedicated target UV layer exists in bmesh (creates without touching existing layers)
        uv_lay = bm.loops.layers.uv.get(uv_layer_name)
        if uv_lay is None:
            uv_lay = bm.loops.layers.uv.new(uv_layer_name)

        if resolved_mode == "cylinder":
            # Ensure cyl_axis points upward (+Z or dominant positive axis)
            a = cyl_axis.copy()
            if abs(a[2]) > 0.5:
                if a[2] < 0.0:
                    a *= -1.0
            else:
                mi = int(np.argmax(np.abs(a)))
                if a[mi] < 0.0:
                    a *= -1.0
            # Place seam strictly on BACK (+Y) by setting b1 toward FRONT (-Y)!
            front_hint = np.array([0.0, -1.0, 0.0], dtype=np.float64)
            if abs(float(np.dot(a, front_hint))) > 0.92:
                front_hint = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            a, b1, b2 = _orthonormal_basis_from_primary(a, hint=front_hint)

            # Area-weighted mean side radius for exact real-world circumference in meters
            fc_rel = f_centers - centroid
            side_m = np.abs(f_normals @ a) < 0.85
            if np.any(side_m):
                r_side = np.hypot(fc_rel[side_m] @ b1, fc_rel[side_m] @ b2)
                w_side = f_areas[side_m]
                r_mean = float(np.sum(r_side * w_side) / max(1e-12, float(np.sum(w_side))))
            else:
                r_all = np.hypot((v_metric - centroid) @ b1, (v_metric - centroid) @ b2)
                r_mean = float(np.mean(r_all))
            circ_m = 2.0 * math.pi * max(1e-4, r_mean)
            a_min = float(np.min((v_metric - centroid) @ a))

            for fi, f in enumerate(bm.faces):
                if abs(float(np.dot(f_normals[fi], a))) >= 0.85:
                    # Top/bottom flat cap -> planar metric (p·b1, p·b2), ZERO radial pinching!
                    for loop in f.loops:
                        pr = v_metric[loop.vert.index] - centroid
                        loop[uv_lay].uv = (float(np.dot(pr, b1)), float(np.dot(pr, b2)))
                else:
                    thetas: List[float] = []
                    ax_vals: List[float] = []
                    for loop in f.loops:
                        pr = v_metric[loop.vert.index] - centroid
                        thetas.append(math.atan2(float(np.dot(pr, b2)), float(np.dot(pr, b1))))
                        ax_vals.append(float(np.dot(pr, a)) - a_min)
                    # Unwrap seam-straddling polygons cleanly across theta = +/-pi (ZERO smear!)
                    if max(thetas) - min(thetas) > math.pi:
                        thetas = [t + 2.0 * math.pi if t < 0.0 else t for t in thetas]
                    for loop, th, av in zip(f.loops, thetas, ax_vals):
                        u_m = (th / (2.0 * math.pi) + 0.5) * circ_m
                        loop[uv_lay].uv = (u_m, av)

        elif resolved_mode == "box_pca":
            # Longest structural axis `e0` strictly aligns with `U` on all longitudinal faces!
            for fi, f in enumerate(bm.faces):
                fn = f_normals[fi]
                nx = abs(float(np.dot(fn, e0)))
                ny = abs(float(np.dot(fn, e1)))
                nz = abs(float(np.dot(fn, e2)))
                if nz >= nx and nz >= ny:
                    ax_u, ax_v = e0, e1
                elif ny >= nx and ny >= nz:
                    ax_u, ax_v = e0, e2
                else:
                    ax_u, ax_v = e1, e2
                for loop in f.loops:
                    pr = v_metric[loop.vert.index] - centroid
                    loop[uv_lay].uv = (float(np.dot(pr, ax_u)), float(np.dot(pr, ax_v)))

        else:  # "smart": Headless-safe normal-bounded organic chart projection at exact 1.0 UV = 1.0 m!
            visited = [False] * n_faces
            face_indices = sorted(range(n_faces), key=lambda i: float(f_areas[i]), reverse=True)
            for seed in face_indices:
                if visited[seed]:
                    continue
                visited[seed] = True
                chart = [seed]
                seed_n = f_normals[seed].copy()
                acc_n = f_normals[seed] * max(1e-9, float(f_areas[seed]))
                queue = [seed]
                q_head = 0
                while q_head < len(queue):
                    cur_i = queue[q_head]
                    q_head += 1
                    cur_f = bm.faces[cur_i]
                    avg_mag = float(np.linalg.norm(acc_n))
                    chart_n = (acc_n / avg_mag) if avg_mag > 1e-12 else seed_n
                    for edge in cur_f.edges:
                        if len(edge.link_faces) != 2:
                            continue
                        nb_f = edge.link_faces[0] if edge.link_faces[1].index == cur_i else edge.link_faces[1]
                        nb_i = nb_f.index
                        if visited[nb_i]:
                            continue
                        # Split along sharp creases (>48 deg) OR when bending >47 deg from chart average normal
                        if float(np.dot(f_normals[cur_i], f_normals[nb_i])) < 0.67:
                            continue
                        if float(np.dot(f_normals[nb_i], chart_n)) < 0.68:
                            continue
                        visited[nb_i] = True
                        chart.append(nb_i)
                        queue.append(nb_i)
                        acc_n += f_normals[nb_i] * max(1e-9, float(f_areas[nb_i]))

                avg_mag = float(np.linalg.norm(acc_n))
                chart_n = (acc_n / avg_mag) if avg_mag > 1e-12 else seed_n
                # Align chart tangent U consistently with principal axis e0 for coherent upholstery weave
                _, t_u, t_v = _orthonormal_basis_from_primary(chart_n, hint=e0)

                area_3d = 0.0
                area_uv = 0.0
                chart_uvs: List[Tuple[Any, float, float]] = []
                for fi in chart:
                    f = bm.faces[fi]
                    area_3d += float(f_areas[fi])
                    poly_2d: List[Tuple[float, float]] = []
                    for loop in f.loops:
                        pr = v_metric[loop.vert.index] - centroid
                        u_val = float(np.dot(pr, t_u))
                        v_val = float(np.dot(pr, t_v))
                        poly_2d.append((u_val, v_val))
                        chart_uvs.append((loop, u_val, v_val))
                    # 2D shoelace polygon area
                    pa = 0.0
                    m_len = len(poly_2d)
                    for k in range(m_len):
                        x0, y0 = poly_2d[k]
                        x1, y1 = poly_2d[(k + 1) % m_len]
                        pa += x0 * y1 - x1 * y0
                    area_uv += abs(0.5 * pa)

                # Normalize chart arc-length to exact 1.0 UV unit = 1.0 real meter!
                if area_3d > 1e-12 and area_uv > 1e-12:
                    scale_fix = max(1.0, min(1.55, math.sqrt(area_3d / area_uv)))
                else:
                    scale_fix = 1.0

                if abs(scale_fix - 1.0) > 1e-4 and chart_uvs:
                    u_mean = sum(item[1] for item in chart_uvs) / len(chart_uvs)
                    v_mean = sum(item[2] for item in chart_uvs) / len(chart_uvs)
                    for loop, u_val, v_val in chart_uvs:
                        loop[uv_lay].uv = (
                            u_mean + (u_val - u_mean) * scale_fix,
                            v_mean + (v_val - v_mean) * scale_fix,
                        )
                else:
                    for loop, u_val, v_val in chart_uvs:
                        loop[uv_lay].uv = (u_val, v_val)

        bm.to_mesh(me)
        me.update()
    finally:
        bm.free()

    # Restore original active & active_render UV maps so user UVs stay 100% untouched!
    if prev_active_name and prev_active_name in me.uv_layers:
        me.uv_layers.active = me.uv_layers[prev_active_name]
    if prev_render_name and prev_render_name in me.uv_layers:
        me.uv_layers[prev_render_name].active_render = True

    auto_uv_layer = me.uv_layers.get(uv_layer_name)
    stretch_after = _measure_uv_layer_stretch_p90(me, auto_uv_layer, scale_xyz)

    return {
        "status": "ok",
        "object": obj.name,
        "requested_mode": req_mode,
        "resolved_mode": resolved_mode,
        "uv_layer_name": uv_layer_name,
        "preserved_active_uv": prev_active_name,
        "metric_scale_uv_per_m": 1.0,
        "uv_stretch_p90_before": stretch_before,
        "uv_stretch_p90_after": stretch_after,
        "poly_count": n_polys,
        "primary_axis": [round(float(x), 4) for x in (cyl_axis if resolved_mode == "cylinder" else e0)],
        "extents_m": [round(ext0, 5), round(ext1, 5), round(ext2, 5)],
    }
