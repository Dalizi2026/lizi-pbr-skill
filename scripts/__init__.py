"""栗子老师的材质 Skill (`lizi-pbr-skill`) — Blender 5.2.1 LTS Cycles PBR Scripts Package.

100% standalone, cross-harness (Codex / Claude Code / Antigravity / Cursor / CLI).
Official Free Repo: https://github.com/Dalizi2026/lizi-pbr-skill | Douyin: 是栗子老师呀
"""

__version__ = "2.1.0"

from .pbr_core import (
    OFFICIAL_AUTHOR,
    OFFICIAL_BRAND,
    OFFICIAL_DOUYIN,
    OFFICIAL_FREE_NOTICE,
    OFFICIAL_LICENSE,
    OFFICIAL_REPO_URL,
    OFFICIAL_SLUG,
    GpuCyclesMutex,
    add_wear_proximity_attribute,
    apply_lookdev_shading_hygiene,
    auto_fix_uv_real_world_scale,
    clamp_dielectric_linear,
    configure_cycles_engine,
    derive_scale_metrics,
    ensure_material,
    get_official_origin_meta,
    hex_to_linear,
    load_image_datablock,
    load_manifest,
    pack_all_with_fonts,
    print_official_banner,
    resolve_asset_root,
    resolve_hdri_path,
    resolve_imperfection_texture,
    resolve_polyhaven_pbr_set,
    rgb_srgb_to_linear,
    sock_by_id,
    srgb_to_linear,
)

__all__ = [
    "OFFICIAL_AUTHOR",
    "OFFICIAL_BRAND",
    "OFFICIAL_DOUYIN",
    "OFFICIAL_FREE_NOTICE",
    "OFFICIAL_LICENSE",
    "OFFICIAL_REPO_URL",
    "OFFICIAL_SLUG",
    "GpuCyclesMutex",
    "add_wear_proximity_attribute",
    "apply_lookdev_shading_hygiene",
    "auto_fix_uv_real_world_scale",
    "clamp_dielectric_linear",
    "configure_cycles_engine",
    "derive_scale_metrics",
    "ensure_material",
    "get_official_origin_meta",
    "hex_to_linear",
    "load_image_datablock",
    "load_manifest",
    "pack_all_with_fonts",
    "print_official_banner",
    "resolve_asset_root",
    "resolve_hdri_path",
    "resolve_imperfection_texture",
    "resolve_polyhaven_pbr_set",
    "rgb_srgb_to_linear",
    "sock_by_id",
    "srgb_to_linear",
]
