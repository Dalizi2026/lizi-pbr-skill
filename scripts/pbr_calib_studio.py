"""Phase 3 (`SUB 3A`) Non-Destructive Real Poly Haven HDRI & Commercial Beauty Studio (Blender 5.2.1 LTS).

Loads real bundled Poly Haven CC0 Studio HDRIs from `assets/manifest.json`
(`neutral_softbox`, `high_contrast_strip`, `soft_wrap`, `commercial_beauty`), honoring
`manifest.json` `grayscale_default` when `grayscale=None`, over a seamless radial-faded satin
studio pedestal floor with 4 analytically framed 8-corner FOV cameras (`Hero34`, `Grazing80`,
`Macro`, `BackRim`) and 1-click non-destructive restore.

Supports:
- `studio_mood`: `"neutral"` (strict `SUB 3A` color calibration) or `"luxury_dark"` (velvety
  dark-charcoal satin floor `0.025` + seamless matched `0.022` backdrop + `hdri_contrast=1.40`)
- `hdri_contrast`: RGB Gamma/Power contrast curve before `Background` (`1.0` neutral, `1.25` strip,
  `1.40` luxury dark) so softboxes blaze crisp white while studio walls drop dark charcoal
- `add_commercial_key_rim=True`: optional scale-invariant commercial Key softbox + Rim strip +
  Overhead ribbon + shadow-side negative-fill flag for advertising-grade hero beauty renders
- `camera_bg_grey`, `floor_albedo`, `show_hdri_bg`, `grayscale`, `add_neg_fill`, `glossy_clamp`

Strict Blender 5.2.1 LTS Rules:
- ZERO `world.use_nodes` or `mat.use_nodes` access!
- Clean procedural studio dome fallback ONLY if HDRI file is unavailable on disk.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

import bpy
from mathutils import Vector

try:
    from .pbr_core import (
        add_mix,
        add_node,
        configure_cycles_engine,
        ensure_material,
        load_image_datablock,
        mix_sockets,
        resolve_hdri_path,
        sock_by_id,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pbr_core import (
        add_mix,
        add_node,
        configure_cycles_engine,
        ensure_material,
        load_image_datablock,
        mix_sockets,
        resolve_hdri_path,
        sock_by_id,
    )


STUDIO_COLLECTION = "LOOKDEV_CALIB_STUDIO"
CALIB_WORLD_NAME = "World_Calib_Neutral_HDRI"
ARCH_WORLD_NAME = "World_Calib_ArchDaylight"
FLOOR_LL_COLLECTION = "LL_Calib_ExcludeFloor"
SNAPSHOT_KEY = "_pbr_calib_studio_snapshot"

CALIB_CAM_NAMES = {
    "Hero34": "Cam_Calib_Hero34",
    "Grazing80": "Cam_Calib_Grazing80",
    "Macro": "Cam_Calib_Macro",
    "BackRim": "Cam_Calib_BackRim",
}


def _get_or_create_collection(name: str, scene: bpy.types.Scene) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        scene.collection.children.link(col)
    elif col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


def _clear_collection_objects(col: bpy.types.Collection) -> None:
    for obj in list(col.objects):
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data is not None and data.users == 0:
            if isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
            elif isinstance(data, bpy.types.Camera):
                bpy.data.cameras.remove(data)
            elif isinstance(data, bpy.types.Light):
                bpy.data.lights.remove(data)


def _compute_hero_bounds(
    scene: bpy.types.Scene,
    target_objects: Optional[Sequence[Any]] = None,
) -> tuple[Vector, Vector, Vector, float]:
    if target_objects:
        meshes = []
        for item in target_objects:
            obj = item if isinstance(item, bpy.types.Object) else bpy.data.objects.get(str(item))
            if obj is not None and obj.type == "MESH":
                meshes.append(obj)
    else:
        meshes = [
            o for o in scene.objects
            if o.type == "MESH" and not any(c.name == STUDIO_COLLECTION for c in o.users_collection)
            and not o.hide_render
        ]
    if not meshes:
        return Vector((0.0, 0.0, 0.0)), Vector((-0.5, -0.5, 0.0)), Vector((0.5, 0.5, 1.0)), 0.85

    bmin = Vector((1e9, 1e9, 1e9))
    bmax = Vector((-1e9, -1e9, -1e9))
    for obj in meshes:
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            bmin.x = min(bmin.x, wc.x)
            bmin.y = min(bmin.y, wc.y)
            bmin.z = min(bmin.z, wc.z)
            bmax.x = max(bmax.x, wc.x)
            bmax.y = max(bmax.y, wc.y)
            bmax.z = max(bmax.z, wc.z)
    center = (bmin + bmax) * 0.5
    radius = max(0.02, float((bmax - bmin).length) * 0.5)
    return center, bmin, bmax, radius


def _save_snapshot_if_needed(scene: bpy.types.Scene) -> None:
    """Capture original scene World/Camera/Lights/ColorManagement once before activating studio."""
    if SNAPSHOT_KEY in scene:
        return
    hidden_lights = []
    for obj in scene.objects:
        if obj.type == "LIGHT" and not any(c.name == STUDIO_COLLECTION for c in obj.users_collection):
            hidden_lights.append({
                "name": obj.name,
                "hide_viewport": bool(obj.hide_viewport),
                "hide_render": bool(obj.hide_render),
            })
    snap = {
        "world": scene.world.name if scene.world else None,
        "camera": scene.camera.name if scene.camera else None,
        "engine": scene.render.engine,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "exposure": float(scene.view_settings.exposure),
        "lights": hidden_lights,
    }
    scene[SNAPSHOT_KEY] = json.dumps(snap)


def _cleanup_light_linking_collection() -> None:
    """Remove stale floor light-linking exclusion collection cleanly."""
    ll_col = bpy.data.collections.get(FLOOR_LL_COLLECTION)
    if ll_col is not None:
        bpy.data.collections.remove(ll_col)


def _apply_floor_light_linking(
    floor_obj: Optional[bpy.types.Object],
    exclude_lights: Sequence[bpy.types.Object],
) -> List[str]:
    """Use Blender 5.2.1 Cycles Light Linking to exclude rim/overhead lights from floor glare.

    Verified 5.2.1 API: `CollectionObject` has no `.name`/`.object` — index `collection_objects[0]`
    directly on a dedicated single-object exclusion collection.
    """
    _cleanup_light_linking_collection()
    if floor_obj is None or not exclude_lights:
        return []
    ll_col = bpy.data.collections.new(FLOOR_LL_COLLECTION)
    ll_col.objects.link(floor_obj)
    if len(ll_col.collection_objects) > 0:
        ll_col.collection_objects[0].light_linking.link_state = "EXCLUDE"
    linked_names: List[str] = []
    for lobj in exclude_lights:
        if lobj is not None and hasattr(lobj, "light_linking"):
            lobj.light_linking.receiver_collection = ll_col
            linked_names.append(lobj.name)
    return linked_names


def _build_arch_daylight_world(
    front_az_deg: float = 0.0,
    sun_elevation_deg: float = 28.0,
    sun_rotation_deg: float = 42.0,
    strength: Optional[float] = None,
) -> tuple[bpy.types.World, dict]:
    """Build Blender 5.2.1 physical daylight sky (`MULTIPLE_SCATTERING`, `aerosol_density`).

    NOTE: `'NISHITA'` and `dust_density` were removed/renamed in Blender 5.2.1!
    """
    world = bpy.data.worlds.get(ARCH_WORLD_NAME)
    if world is None:
        world = bpy.data.worlds.new(ARCH_WORLD_NAME)
    world.use_fake_user = True
    nt = world.node_tree
    if nt is None:
        raise RuntimeError(f"World '{ARCH_WORLD_NAME}' has no node_tree.")
    nt.nodes.clear()

    str_val = float(strength) if strength is not None else 0.35
    rot_deg = float(sun_rotation_deg) + float(front_az_deg)
    el_deg = max(4.0, min(85.0, float(sun_elevation_deg)))

    sky = add_node(nt, "ShaderNodeTexSky", (-380, 100), "Arch_Physical_Sky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(el_deg)
    sky.sun_rotation = math.radians(rot_deg)
    sky.air_density = 1.2
    sky.aerosol_density = 1.0
    sky.ozone_density = 1.0

    bg = add_node(nt, "ShaderNodeBackground", (-80, 100), "BG_Arch_Daylight")
    sock_by_id(bg.inputs, "Strength").default_value = str_val
    nt.links.new(sock_by_id(sky.outputs, "Color"), sock_by_id(bg.inputs, "Color"))

    w_out = add_node(nt, "ShaderNodeOutputWorld", (180, 100), "World_Output")
    nt.links.new(sock_by_id(bg.outputs, "Background"), sock_by_id(w_out.inputs, "Surface"))

    info = {
        "world_name": world.name,
        "sky_type": "MULTIPLE_SCATTERING",
        "sun_elevation_deg": el_deg,
        "sun_rotation_deg": rot_deg,
        "strength": str_val,
        "hdri_source": "procedural_multiple_scattering_sky",
    }
    return world, info


VALID_STUDIO_RIGS = (
    "neutral_commercial",
    "wabi_mineral",
    "cold_warm_contour",
    "editorial_bright",
    "arch_interior",
    "standard",
    "neutral",
    "luxury_dark",
    "metal_darkroom",
    "jewelry_caustics",
    "textile_raking",
    "beverage_backlit",
    "arch_daylight",
)

VALID_SURFACE_PRESETS = (
    "clean_paper",
    "warm_limestone",
    "mineral_plaster",
    "dark_slate",
)

_SURFACE_PRESET_SPECS = {
    "clean_paper": {
        "albedo": 0.36,
        "rgb": (0.370, 0.362, 0.348),
        "roughness": 0.66,
        "specular": 0.10,
        "diffuse_roughness": 0.50,
        "macro_scale": 6.0,
        "macro_delta": 0.04,
        "grit_scale": 1400.0,
        "bump_strength": 0.08,
        "bump_distance": 0.00004,
    },
    "warm_limestone": {
        "albedo": 0.32,
        "rgb": (0.336, 0.320, 0.296),
        "roughness": 0.60,
        "specular": 0.12,
        "diffuse_roughness": 0.48,
        "macro_scale": 3.5,
        "macro_delta": 0.10,
        "grit_scale": 820.0,
        "bump_strength": 0.20,
        "bump_distance": 0.00018,
    },
    "mineral_plaster": {
        "albedo": 0.12,
        "rgb": (0.126, 0.120, 0.112),
        "roughness": 0.68,
        "specular": 0.10,
        "diffuse_roughness": 0.52,
        "macro_scale": 2.4,
        "macro_delta": 0.18,
        "grit_scale": 680.0,
        "bump_strength": 0.26,
        "bump_distance": 0.00022,
    },
    "dark_slate": {
        "albedo": 0.013,
        "rgb": (0.013, 0.0132, 0.014),
        "roughness": 0.28,
        "specular": 0.22,
        "diffuse_roughness": 0.30,
        "macro_scale": 4.2,
        "macro_delta": 0.16,
        "grit_scale": 1100.0,
        "bump_strength": 0.12,
        "bump_distance": 0.00006,
        "radial_vignette": True,
    },
}


def _build_calib_world(
    hdri_preset: str,
    grayscale: Optional[bool],
    rotation_deg: Optional[float],
    strength: Optional[float],
    glossy_clamp: float,
    show_hdri_bg: bool = False,
    camera_bg_grey: float = 0.07,
    camera_bg_rgb: Optional[tuple[float, float, float]] = None,
    hdri_contrast: float = 1.0,
    studio_mood: str = "neutral",
    add_commercial_key_rim: bool = False,
    studio_rig: str = "standard",
    front_az_deg: float = 0.0,
) -> tuple[bpy.types.World, dict]:
    world = bpy.data.worlds.get(CALIB_WORLD_NAME)
    if world is None:
        world = bpy.data.worlds.new(CALIB_WORLD_NAME)
    world.use_fake_user = True
    nt = world.node_tree
    if nt is None:
        raise RuntimeError(f"World '{CALIB_WORLD_NAME}' has no node_tree.")
    nt.nodes.clear()

    hdri_path, meta = resolve_hdri_path(hdri_preset)
    base_rot = float(rotation_deg if rotation_deg is not None else meta.get("recommended_rotation_deg", 45.0))
    rot_deg = base_rot + float(front_az_deg)
    base_rec_str = float(meta.get("recommended_strength", 1.0))

    if strength is not None:
        str_val = float(strength)
    else:
        if studio_rig == "neutral_commercial":
            str_val = round(max(0.14, base_rec_str * 0.18), 3)
        elif studio_rig == "wabi_mineral":
            str_val = round(max(0.11, base_rec_str * 0.15), 3)
        elif studio_rig == "cold_warm_contour":
            # Lifted 0.095x darkroom ambient: crisp contour drama while keeping dark leather/legs readable (no #000 crush!)
            str_val = round(max(0.055, base_rec_str * 0.095), 4)
        elif studio_rig == "editorial_bright":
            # Controlled 0.20x daylight HDRI ambient (v2.1.0) so directional window key + black negative-fill sculpt real contrast!
            str_val = round(max(0.16, base_rec_str * 0.20), 3)
        elif studio_rig == "metal_darkroom":
            # Ultra-low 0.18x ambient HDRI so V-gradient strip softboxes + black cards sculpt 3-zone reflections!
            str_val = round(max(0.14, base_rec_str * 0.18), 3)
        elif studio_rig == "jewelry_caustics":
            # Minimal 0.12x ambient HDRI so 2 compact pinpoint sparkle keys drive razor-crisp diamond TIR fire & table caustics!
            str_val = round(max(0.10, base_rec_str * 0.12), 3)
        elif studio_rig == "textile_raking":
            # Controlled 0.18x ambient HDRI (v2.1.0) so 34 deg raking key + black neg-fill carve crisp clay/yarn/leather micro-shadows!
            str_val = round(max(0.14, base_rec_str * 0.18), 3)
        elif studio_rig == "beverage_backlit":
            # Ultra-restrained 0.16x ambient HDRI so glass bottles never catch blinding studio wall glare!
            str_val = round(max(0.12, base_rec_str * 0.16), 3)
        elif studio_mood == "luxury_dark":
            # Balanced dark-luxury HDRI base so dark satin floor matches camera_bg_grey seamlessly!
            str_val = round(max(0.35, base_rec_str * (0.42 if add_commercial_key_rim else 0.78)), 3)
        else:
            raw_str = max(1.35, base_rec_str * 1.25)
            str_val = round(raw_str * (0.72 if add_commercial_key_rim else 1.0), 3)

    # Honor manifest.json `grayscale_default` when grayscale=None (eliminates unintended tint on calibration HDRIs!)
    if grayscale is None:
        use_grayscale = bool(meta.get("grayscale_default", True))
    else:
        use_grayscale = bool(grayscale)

    contrast_gamma = max(0.25, min(3.0, float(hdri_contrast)))

    tex_coord = add_node(nt, "ShaderNodeTexCoord", (-1050, 120), "TexCoord")
    mapping = add_node(nt, "ShaderNodeMapping", (-840, 120), "HDRI_Mapping")
    sock_by_id(mapping.inputs, "Rotation").default_value = (0.0, 0.0, math.radians(rot_deg))
    nt.links.new(sock_by_id(tex_coord.outputs, "Generated"), sock_by_id(mapping.inputs, "Vector"))

    used_source = "procedural_studio_fallback"
    if hdri_path is not None and hdri_path.is_file():
        env_tex = add_node(nt, "ShaderNodeTexEnvironment", (-580, 140), "Studio_HDRI")
        img = load_image_datablock(hdri_path, colorspace="Linear Rec.709", pack=False)
        env_tex.image = img
        nt.links.new(sock_by_id(mapping.outputs, "Vector"), sock_by_id(env_tex.inputs, "Vector"))
        color_out = sock_by_id(env_tex.outputs, "Color")
        used_source = str(hdri_path)
    else:
        # Procedural neutral 3-band studio softbox fallback (only when HDRI file missing)
        sep = add_node(nt, "ShaderNodeSeparateXYZ", (-640, 140), "Dome_XYZ")
        nt.links.new(sock_by_id(mapping.outputs, "Vector"), sock_by_id(sep.inputs, "Vector"))
        ramp = add_node(nt, "ShaderNodeValToRGB", (-420, 140), "Studio_Softbox_Dome")
        cr = ramp.color_ramp
        cr.interpolation = "EASE"
        cr.elements[0].position = 0.0
        cr.elements[0].color = (0.08, 0.08, 0.08, 1.0)
        cr.elements[1].position = 0.52
        cr.elements[1].color = (0.45, 0.45, 0.45, 1.0)
        e_top = cr.elements.new(0.82)
        e_top.color = (1.85, 1.85, 1.85, 1.0)
        nt.links.new(sock_by_id(sep.outputs, "Z"), sock_by_id(ramp.inputs, "Fac"))
        color_out = sock_by_id(ramp.outputs, "Color")

    # Bounded Shadow-Only HDRI Contrast + Soft Highlight Shoulder (NEVER explodes 18-EV softbox peaks > 1.0!)
    # - Pixels with luminance L < 1.0 darken by L^(gamma - 1) -> studio walls drop into velvety dark charcoal!
    # - Pixels with L > 12.0 soft-compress asymptotically toward 30.0 linear (zero 541 -> 6713 explosion!)
    if abs(contrast_gamma - 1.0) > 1e-3 or studio_mood == "luxury_dark":
        luma_n = add_node(nt, "ShaderNodeRGBToBW", (-440, 320), "HDRI_Luma")
        nt.links.new(color_out, sock_by_id(luma_n.inputs, "Color"))
        luma_s = sock_by_id(luma_n.outputs, "Val")

        # 1. Shadow-only contrast gain strictly for L <= 1.0 (equals 1.0 for all L >= 1.0!)
        l_cl = add_node(nt, "ShaderNodeClamp", (-280, 380), "Shadow_Luma_Clamp")
        sock_by_id(l_cl.inputs, "Min").default_value = 0.0001
        sock_by_id(l_cl.inputs, "Max").default_value = 1.0
        nt.links.new(luma_s, sock_by_id(l_cl.inputs, "Value"))

        l_pow = add_node(nt, "ShaderNodeMath", (-120, 420), "Shadow_Contrast_Pow")
        l_pow.operation = "POWER"
        nt.links.new(sock_by_id(l_cl.outputs, "Result"), sock_by_id(l_pow.inputs, "Value"))
        sock_by_id(l_pow.inputs, "Value_001").default_value = contrast_gamma

        sh_gain = add_node(nt, "ShaderNodeMath", (40, 400), "Shadow_Gain")
        sh_gain.operation = "DIVIDE"
        nt.links.new(sock_by_id(l_pow.outputs, "Value"), sock_by_id(sh_gain.inputs, "Value"))
        nt.links.new(sock_by_id(l_cl.outputs, "Result"), sock_by_id(sh_gain.inputs, "Value_001"))

        # 2. Soft highlight knee at 12.0 linear -> caps 18-EV 500+ linear spikes gently below ~30.0!
        knee = 12.0
        headroom = 18.0
        l_sub = add_node(nt, "ShaderNodeMath", (-280, 220), "Hi_Excess_Raw")
        l_sub.operation = "SUBTRACT"
        nt.links.new(luma_s, sock_by_id(l_sub.inputs, "Value"))
        sock_by_id(l_sub.inputs, "Value_001").default_value = knee

        l_exc = add_node(nt, "ShaderNodeMath", (-140, 220), "Hi_Excess_Pos")
        l_exc.operation = "MAXIMUM"
        nt.links.new(sock_by_id(l_sub.outputs, "Value"), sock_by_id(l_exc.inputs, "Value"))
        sock_by_id(l_exc.inputs, "Value_001").default_value = 0.0

        l_div_h = add_node(nt, "ShaderNodeMath", (-140, 100), "Hi_Excess_Norm")
        l_div_h.operation = "DIVIDE"
        nt.links.new(sock_by_id(l_exc.outputs, "Value"), sock_by_id(l_div_h.inputs, "Value"))
        sock_by_id(l_div_h.inputs, "Value_001").default_value = headroom

        l_den = add_node(nt, "ShaderNodeMath", (0, 100), "Hi_Comp_Denom")
        l_den.operation = "ADD"
        nt.links.new(sock_by_id(l_div_h.outputs, "Value"), sock_by_id(l_den.inputs, "Value"))
        sock_by_id(l_den.inputs, "Value_001").default_value = 1.0

        l_comp_exc = add_node(nt, "ShaderNodeMath", (140, 200), "Hi_Comp_Excess")
        l_comp_exc.operation = "DIVIDE"
        nt.links.new(sock_by_id(l_exc.outputs, "Value"), sock_by_id(l_comp_exc.inputs, "Value"))
        nt.links.new(sock_by_id(l_den.outputs, "Value"), sock_by_id(l_comp_exc.inputs, "Value_001"))

        l_min_k = add_node(nt, "ShaderNodeMath", (140, 60), "Hi_Base_Min")
        l_min_k.operation = "MINIMUM"
        nt.links.new(luma_s, sock_by_id(l_min_k.inputs, "Value"))
        sock_by_id(l_min_k.inputs, "Value_001").default_value = knee

        l_target = add_node(nt, "ShaderNodeMath", (280, 160), "Hi_Target_Luma")
        l_target.operation = "ADD"
        nt.links.new(sock_by_id(l_min_k.outputs, "Value"), sock_by_id(l_target.inputs, "Value"))
        nt.links.new(sock_by_id(l_comp_exc.outputs, "Value"), sock_by_id(l_target.inputs, "Value_001"))

        l_safe = add_node(nt, "ShaderNodeMath", (280, 20), "Luma_Safe")
        l_safe.operation = "MAXIMUM"
        nt.links.new(luma_s, sock_by_id(l_safe.inputs, "Value"))
        sock_by_id(l_safe.inputs, "Value_001").default_value = 0.0001

        hi_gain = add_node(nt, "ShaderNodeMath", (420, 120), "Hi_Shoulder_Gain")
        hi_gain.operation = "DIVIDE"
        nt.links.new(sock_by_id(l_target.outputs, "Value"), sock_by_id(hi_gain.inputs, "Value"))
        nt.links.new(sock_by_id(l_safe.outputs, "Value"), sock_by_id(hi_gain.inputs, "Value_001"))

        tot_gain = add_node(nt, "ShaderNodeMath", (560, 280), "HDRI_Bounded_Gain")
        tot_gain.operation = "MULTIPLY"
        nt.links.new(sock_by_id(sh_gain.outputs, "Value"), sock_by_id(tot_gain.inputs, "Value"))
        nt.links.new(sock_by_id(hi_gain.outputs, "Value"), sock_by_id(tot_gain.inputs, "Value_001"))

        sc_col = add_node(nt, "ShaderNodeVectorMath", (700, 180), "HDRI_Bounded_Contrast")
        sc_col.operation = "SCALE"
        nt.links.new(color_out, sock_by_id(sc_col.inputs, "Vector"))
        nt.links.new(sock_by_id(tot_gain.outputs, "Value"), sock_by_id(sc_col.inputs, "Scale"))
        color_out = sock_by_id(sc_col.outputs, "Vector")

    if use_grayscale:
        # True Rec.709 luminance (0.2126R+0.7152G+0.0722B) — avoids HSV max(R,G,B) warm-light inflation!
        bw = add_node(nt, "ShaderNodeRGBToBW", (-160, 140), "Neutral_Rec709_Luma")
        nt.links.new(color_out, sock_by_id(bw.inputs, "Color"))
        color_out = sock_by_id(bw.outputs, "Val")

    # Main illumination background + Optional Glossy clamp (<1.0 e.g. 0.35 for AR-lens anti-speckle)
    lp = add_node(nt, "ShaderNodeLightPath", (-160, 380), "LightPath")

    bg_main = add_node(nt, "ShaderNodeBackground", (80, 180), "BG_Main")
    sock_by_id(bg_main.inputs, "Strength").default_value = str_val
    nt.links.new(color_out, sock_by_id(bg_main.inputs, "Color"))

    if float(glossy_clamp) < 0.999:
        bg_glossy = add_node(nt, "ShaderNodeBackground", (80, 20), "BG_Glossy_Clamp")
        sock_by_id(bg_glossy.inputs, "Strength").default_value = str_val * max(0.05, float(glossy_clamp))
        nt.links.new(color_out, sock_by_id(bg_glossy.inputs, "Color"))

        mix_glossy = add_node(nt, "ShaderNodeMixShader", (320, 120), "Mix_Glossy_Clamp")
        nt.links.new(sock_by_id(lp.outputs, "Is Glossy Ray"), sock_by_id(mix_glossy.inputs, "Fac"))
        nt.links.new(sock_by_id(bg_main.outputs, "Background"), sock_by_id(mix_glossy.inputs, "Shader"))
        nt.links.new(sock_by_id(bg_glossy.outputs, "Background"), sock_by_id(mix_glossy.inputs, "Shader_001"))
        env_shader_out = sock_by_id(mix_glossy.outputs, "Shader")
    else:
        env_shader_out = sock_by_id(bg_main.outputs, "Background")

    w_out = add_node(nt, "ShaderNodeOutputWorld", (780, 80), "World_Output")
    if show_hdri_bg:
        # Show the real Poly Haven Studio HDRI directly behind the product in camera!
        nt.links.new(env_shader_out, sock_by_id(w_out.inputs, "Surface"))
    else:
        # Clean matched studio backdrop (seamless zero horizon seam!)
        bg_cam = add_node(nt, "ShaderNodeBackground", (320, -80), "BG_Camera_StudioBackdrop")
        bg_c = camera_bg_rgb if camera_bg_rgb is not None else (camera_bg_grey, camera_bg_grey, camera_bg_grey)
        sock_by_id(bg_cam.inputs, "Color").default_value = (float(bg_c[0]), float(bg_c[1]), float(bg_c[2]), 1.0)
        sock_by_id(bg_cam.inputs, "Strength").default_value = 1.0

        mix_cam = add_node(nt, "ShaderNodeMixShader", (560, 80), "Mix_Camera_Backdrop")
        nt.links.new(sock_by_id(lp.outputs, "Is Camera Ray"), sock_by_id(mix_cam.inputs, "Fac"))
        nt.links.new(env_shader_out, sock_by_id(mix_cam.inputs, "Shader"))
        nt.links.new(sock_by_id(bg_cam.outputs, "Background"), sock_by_id(mix_cam.inputs, "Shader_001"))
        nt.links.new(sock_by_id(mix_cam.outputs, "Shader"), sock_by_id(w_out.inputs, "Surface"))

    info = {
        "world_name": world.name,
        "hdri_preset": hdri_preset,
        "hdri_source": used_source,
        "studio_mood": studio_mood,
        "grayscale": use_grayscale,
        "hdri_contrast": contrast_gamma,
        "show_hdri_bg": bool(show_hdri_bg),
        "camera_bg_grey": round(float(camera_bg_grey), 4),
        "rotation_deg": rot_deg,
        "strength": str_val,
        "glossy_clamp": float(glossy_clamp),
    }
    return world, info


def _create_plane_mesh(name: str, width: float, height: float) -> bpy.types.Mesh:
    me = bpy.data.meshes.new(name)
    hw, hh = width * 0.5, height * 0.5
    verts = [(-hw, -hh, 0.0), (hw, -hh, 0.0), (hw, hh, 0.0), (-hw, hh, 0.0)]
    me.from_pydata(verts, [], [(0, 1, 2, 3)])
    me.update()
    return me


def _create_seamless_disc_mesh(name: str, outer_radius: float, segments: int = 96) -> bpy.types.Mesh:
    """Smooth circular satin studio floor disc (eliminates horizon seams from all 360° camera views)."""
    me = bpy.data.meshes.new(name)
    verts = [(0.0, 0.0, 0.0)]
    for i in range(segments):
        ang = 2.0 * math.pi * i / segments
        verts.append((outer_radius * math.cos(ang), outer_radius * math.sin(ang), 0.0))
    faces = [(0, 1 + i, 1 + ((i + 1) % segments)) for i in range(segments)]
    me.from_pydata(verts, [], faces)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    return me


def _create_calib_camera(
    name: str,
    col: bpy.types.Collection,
    scene: bpy.types.Scene,
    center: Vector,
    bmin: Vector,
    bmax: Vector,
    radius: float,
    az_deg: float,
    el_deg: float,
    fill_margin: float,
    lens_mm: float,
) -> bpy.types.Object:
    """Create a studio camera framed analytically from exact 8-corner horizontal + vertical FOV."""
    cam_data = bpy.data.cameras.new(name)
    cam_data.lens = float(lens_mm)
    cam_data.sensor_width = 36.0
    cam_data.clip_start = max(0.001, radius * 0.015)
    cam_data.clip_end = max(100.0, radius * 80.0)
    cam_obj = bpy.data.objects.new(name, cam_data)
    col.objects.link(cam_obj)

    res_x = float(scene.render.resolution_x) * float(scene.render.pixel_aspect_x)
    res_y = max(1.0, float(scene.render.resolution_y) * float(scene.render.pixel_aspect_y))
    aspect = max(0.25, res_x / res_y)
    if aspect >= 1.0:
        half_tan_h = (cam_data.sensor_width * 0.5) / float(lens_mm)
        half_tan_v = half_tan_h / aspect
    else:
        half_tan_v = (cam_data.sensor_width * 0.5) / float(lens_mm)
        half_tan_h = half_tan_v * aspect

    az = math.radians(az_deg)
    el = math.radians(el_deg)
    view_vec = Vector((
        math.cos(el) * math.sin(az),
        -math.cos(el) * math.cos(az),
        math.sin(el),
    )).normalized()
    rot_mat = (-view_vec).to_track_quat("-Z", "Y").to_matrix()
    cam_x = rot_mat @ Vector((1.0, 0.0, 0.0))
    cam_y = rot_mat @ Vector((0.0, 1.0, 0.0))

    corners = [
        Vector((x, y, z))
        for x in (bmin.x, bmax.x)
        for y in (bmin.y, bmax.y)
        for z in (bmin.z, bmax.z)
    ]
    dist = radius * 1.15
    margin = float(fill_margin)
    for corner in corners:
        v = corner - center
        px = abs(v.dot(cam_x))
        py = abs(v.dot(cam_y))
        pz = v.dot(view_vec)
        req_h = pz + (px * margin) / max(0.05, half_tan_h)
        req_v = pz + (py * margin) / max(0.05, half_tan_v)
        dist = max(dist, req_h, req_v)

    cam_obj.location = center + view_vec * dist
    direction = center - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return cam_obj


def _apply_area_light_gradient(
    ldata: bpy.types.Light,
    color_rgb: tuple[float, float, float],
    profile: str = "v_gradient",
) -> None:
    """Author a Blender 5.2.1 Area Light gradient node tree (ZERO `.use_nodes` access!).

    Uses `ShaderNodeNewGeometry.Parametric` -> `SeparateXYZ` -> `ValToRGB` soft-edge gradients
    with exact flux-average compensation so reflections roll seamlessly from bright core to pitch black!
    """
    nt = ldata.node_tree
    if nt is None:
        return
    nt.nodes.clear()

    geom = add_node(nt, "ShaderNodeNewGeometry", (-920, 60), "Light_Parametric")
    sep = add_node(nt, "ShaderNodeSeparateXYZ", (-720, 60), "Light_UV_Split")
    nt.links.new(sock_by_id(geom.outputs, "Parametric"), sock_by_id(sep.inputs, "Vector"))

    ramp_x = add_node(nt, "ShaderNodeValToRGB", (-480, 180), "SoftEdge_X")
    rx = ramp_x.color_ramp
    rx.interpolation = "EASE"
    if profile == "soft_edge_strip":
        rx.elements[0].position = 0.0
        rx.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rx.elements[1].position = 1.0
        rx.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        e1 = rx.elements.new(0.16)
        e1.color = (0.88, 0.88, 0.88, 1.0)
        e2 = rx.elements.new(0.50)
        e2.color = (1.0, 1.0, 1.0, 1.0)
        e3 = rx.elements.new(0.84)
        e3.color = (0.88, 0.88, 0.88, 1.0)
    else:
        rx.elements[0].position = 0.0
        rx.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rx.elements[1].position = 1.0
        rx.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        e1 = rx.elements.new(0.12)
        e1.color = (1.0, 1.0, 1.0, 1.0)
        e2 = rx.elements.new(0.88)
        e2.color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(ramp_x.inputs, "Fac"))

    ramp_y = add_node(nt, "ShaderNodeValToRGB", (-480, -80), "SoftEdge_Y")
    ry = ramp_y.color_ramp
    ry.interpolation = "EASE"
    if profile == "v_gradient":
        # Smooth luxury V-gradient: pitch black -> silky dark charcoal -> silver -> bright specular core -> soft feather
        ry.elements[0].position = 0.0
        ry.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        ry.elements[1].position = 1.0
        ry.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        ey1 = ry.elements.new(0.18)
        ey1.color = (0.04, 0.04, 0.04, 1.0)
        ey2 = ry.elements.new(0.48)
        ey2.color = (0.36, 0.36, 0.36, 1.0)
        ey3 = ry.elements.new(0.82)
        ey3.color = (1.0, 1.0, 1.0, 1.0)
        ey4 = ry.elements.new(0.95)
        ey4.color = (0.72, 0.72, 0.72, 1.0)
        flux_comp = 2.25
    elif profile == "soft_edge_strip":
        ry.elements[0].position = 0.0
        ry.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        ry.elements[1].position = 1.0
        ry.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        ey1 = ry.elements.new(0.08)
        ey1.color = (1.0, 1.0, 1.0, 1.0)
        ey2 = ry.elements.new(0.92)
        ey2.color = (1.0, 1.0, 1.0, 1.0)
        flux_comp = 1.28
    else:  # softbox_scrim
        ry.elements[0].position = 0.0
        ry.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        ry.elements[1].position = 1.0
        ry.elements[1].color = (0.0, 0.0, 0.0, 1.0)
        ey1 = ry.elements.new(0.14)
        ey1.color = (1.0, 1.0, 1.0, 1.0)
        ey2 = ry.elements.new(0.86)
        ey2.color = (1.0, 1.0, 1.0, 1.0)
        flux_comp = 1.32
    nt.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(ramp_y.inputs, "Fac"))

    bwx = add_node(nt, "ShaderNodeRGBToBW", (-200, 160), "X_Scalar")
    nt.links.new(sock_by_id(ramp_x.outputs, "Color"), sock_by_id(bwx.inputs, "Color"))
    bwy = add_node(nt, "ShaderNodeRGBToBW", (-200, -80), "Y_Scalar")
    nt.links.new(sock_by_id(ramp_y.outputs, "Color"), sock_by_id(bwy.inputs, "Color"))

    mul_xy = add_node(nt, "ShaderNodeMath", (0, 60), "Grad_2D")
    mul_xy.operation = "MULTIPLY"
    nt.links.new(sock_by_id(bwx.outputs, "Val"), sock_by_id(mul_xy.inputs, "Value"))
    nt.links.new(sock_by_id(bwy.outputs, "Val"), sock_by_id(mul_xy.inputs, "Value_001"))

    gain = add_node(nt, "ShaderNodeMath", (180, 60), "Flux_Comp")
    gain.operation = "MULTIPLY"
    sock_by_id(gain.inputs, "Value_001").default_value = flux_comp
    nt.links.new(sock_by_id(mul_xy.outputs, "Value"), sock_by_id(gain.inputs, "Value"))

    em = add_node(nt, "ShaderNodeEmission", (380, 60), "Gradient_Emission")
    sock_by_id(em.inputs, "Color").default_value = (float(color_rgb[0]), float(color_rgb[1]), float(color_rgb[2]), 1.0)
    nt.links.new(sock_by_id(gain.outputs, "Value"), sock_by_id(em.inputs, "Strength"))

    lout = add_node(nt, "ShaderNodeOutputLight", (600, 60), "Light_Output")
    nt.links.new(sock_by_id(em.outputs, "Emission"), sock_by_id(lout.inputs, "Surface"))


def _ensure_neg_fill_material(albedo: float = 0.005, name: str = "M_Calib_NegativeFill_Flag") -> bpy.types.Material:
    alb = max(0.001, min(0.010, float(albedo)))
    neg_mat = ensure_material(name, clear=True)
    nnt = neg_mat.node_tree
    diff = add_node(nnt, "ShaderNodeBsdfDiffuse", (0, 0), "NegFill_Diffuse")
    sock_by_id(diff.inputs, "Color").default_value = (alb, alb, alb, 1.0)
    out = add_node(nnt, "ShaderNodeOutputMaterial", (280, 0), "Output")
    nnt.links.new(sock_by_id(diff.outputs, "BSDF"), sock_by_id(out.inputs, "Surface"))
    return neg_mat


def _create_neg_fill_card(
    name: str,
    col: bpy.types.Collection,
    width: float,
    height: float,
    location: Vector,
    aim_target: Vector,
    neg_mat: bpy.types.Material,
    visible_transmission: bool = True,
) -> bpy.types.Object:
    mesh = _create_plane_mesh(f"{name}_Mesh", max(0.02, float(width)), max(0.02, float(height)))
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = (aim_target - location).to_track_quat("-Z", "Y").to_euler()
    obj.data.materials.append(neg_mat)
    obj.visible_camera = False
    obj.visible_shadow = False
    obj.visible_diffuse = False
    obj.visible_glossy = True
    obj.visible_transmission = bool(visible_transmission)
    col.objects.link(obj)
    return obj


def _create_beverage_backlit_scrim(
    col: bpy.types.Collection,
    center: Vector,
    bmin: Vector,
    bmax: Vector,
    radius: float,
    front_az_deg: float = 0.0,
    mood: str = "warm",
) -> bpy.types.Object:
    """Narrow translucent backlit diffuser scrim positioned strictly BEHIND bottles (+Y).

    Invisible to Camera & Glossy rays (`visible_transmission=True`!) so internal wine/champagne/perfume
    liquids glow like jewels while the front glass & studio backdrop stay 100% glare-free!
    """
    hero_w = max(float(bmax.x - bmin.x), radius * 0.65)
    hero_h = max(float(bmax.z - bmin.z), radius * 0.85)
    scrim_w = hero_w * 1.85
    scrim_h = hero_h * 1.25
    is_cool = str(mood).strip().lower() == "cool"
    scrim_rgb = (0.94, 0.97, 1.0, 1.0) if is_cool else (1.0, 0.90, 0.72, 1.0)

    mat = ensure_material("M_Calib_Beverage_BackScrim", clear=True)
    nt = mat.node_tree
    tc = add_node(nt, "ShaderNodeTexCoord", (-940, 80), "Scrim_Coord")
    sep = add_node(nt, "ShaderNodeSeparateXYZ", (-740, 80), "Scrim_XYZ")
    nt.links.new(sock_by_id(tc.outputs, "Generated"), sock_by_id(sep.inputs, "Vector"))

    rx = add_node(nt, "ShaderNodeValToRGB", (-500, 180), "Scrim_Fade_X")
    rx.color_ramp.interpolation = "EASE"
    rx.color_ramp.elements[0].position = 0.0
    rx.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rx.color_ramp.elements[1].position = 1.0
    rx.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    ex1 = rx.color_ramp.elements.new(0.18)
    ex1.color = (1.0, 1.0, 1.0, 1.0)
    ex2 = rx.color_ramp.elements.new(0.82)
    ex2.color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(rx.inputs, "Fac"))

    ry = add_node(nt, "ShaderNodeValToRGB", (-500, -80), "Scrim_Fade_Y")
    ry.color_ramp.interpolation = "EASE"
    ry.color_ramp.elements[0].position = 0.0
    ry.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ry.color_ramp.elements[1].position = 1.0
    ry.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    ey1 = ry.color_ramp.elements.new(0.12)
    ey1.color = (0.95, 0.95, 0.95, 1.0)
    ey2 = ry.color_ramp.elements.new(0.55)
    ey2.color = (1.0, 1.0, 1.0, 1.0)
    ey3 = ry.color_ramp.elements.new(0.88)
    ey3.color = (0.65, 0.65, 0.65, 1.0)
    nt.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(ry.inputs, "Fac"))

    bwx = add_node(nt, "ShaderNodeRGBToBW", (-220, 160), "Scrim_X_Val")
    nt.links.new(sock_by_id(rx.outputs, "Color"), sock_by_id(bwx.inputs, "Color"))
    bwy = add_node(nt, "ShaderNodeRGBToBW", (-220, -80), "Scrim_Y_Val")
    nt.links.new(sock_by_id(ry.outputs, "Color"), sock_by_id(bwy.inputs, "Color"))

    mul = add_node(nt, "ShaderNodeMath", (-20, 60), "Scrim_Mask")
    mul.operation = "MULTIPLY"
    nt.links.new(sock_by_id(bwx.outputs, "Val"), sock_by_id(mul.inputs, "Value"))
    nt.links.new(sock_by_id(bwy.outputs, "Val"), sock_by_id(mul.inputs, "Value_001"))

    strength = add_node(nt, "ShaderNodeMath", (160, 60), "Scrim_Strength")
    strength.operation = "MULTIPLY"
    sock_by_id(strength.inputs, "Value_001").default_value = 17.5
    nt.links.new(sock_by_id(mul.outputs, "Value"), sock_by_id(strength.inputs, "Value"))

    em = add_node(nt, "ShaderNodeEmission", (360, 60), "Scrim_Emission")
    sock_by_id(em.inputs, "Color").default_value = scrim_rgb
    nt.links.new(sock_by_id(strength.outputs, "Value"), sock_by_id(em.inputs, "Strength"))

    out = add_node(nt, "ShaderNodeOutputMaterial", (580, 60), "Output")
    nt.links.new(sock_by_id(em.outputs, "Emission"), sock_by_id(out.inputs, "Surface"))

    me = _create_plane_mesh("Calib_Beverage_BackScrim_Mesh", scrim_w, scrim_h)
    scrim = bpy.data.objects.new("Calib_Beverage_BackScrim", me)
    back_az = math.radians(180.0 + float(front_az_deg))
    back_dist = max(0.08, (bmax.y - center.y) + radius * 1.15)
    scrim.location = Vector((
        center.x + back_dist * math.sin(back_az),
        center.y - back_dist * math.cos(back_az),
        center.z,
    ))
    scrim.rotation_euler = (center - scrim.location).to_track_quat("-Z", "Y").to_euler()
    scrim.data.materials.append(mat)
    scrim.visible_camera = False
    scrim.visible_shadow = False
    scrim.visible_glossy = False
    scrim.visible_diffuse = True
    scrim.visible_transmission = True
    col.objects.link(scrim)
    return scrim


def _create_commercial_area_light(
    name: str,
    col: bpy.types.Collection,
    center: Vector,
    radius: float,
    az_deg: float,
    el_deg: float,
    dist_mult: float,
    size_x: float,
    size_y: float,
    color_rgb: tuple[float, float, float],
    irradiance_gain: float,
    spread_deg: float = 75.0,
    gradient_profile: Optional[str] = None,
    min_z: Optional[float] = None,
    visible_diffuse: bool = True,
    visible_glossy: bool = True,
    visible_transmission: bool = True,
) -> bpy.types.Object:
    """Create a spread-compensated, scale-invariant commercial studio Area softbox.

    Uses live-verified Cycles 5.2.1 solid-angle cone factor:
    `cone_factor = max(0.025, 1.0 - cos(spread / 2))`
    `energy = irradiance_gain * 2 * pi * dist^2 * cone_factor`
    so wide fills do NOT inflate watts relative to directional keys, while irradiance stays
    strictly scale-invariant across 4cm watches, 15cm phones, and 80cm chairs.
    Supports decoupled diffuse vs glossy visibility (`visible_diffuse`, `visible_glossy`).
    """
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "RECTANGLE"
    ldata.size = max(0.02, float(size_x))
    ldata.size_y = max(0.02, float(size_y))
    ldata.color = (1.0, 1.0, 1.0) if gradient_profile else color_rgb
    dist = max(0.08, radius * float(dist_mult))
    half_rad = math.radians(max(10.0, min(179.0, float(spread_deg))) * 0.5)
    cone_factor = max(0.025, 1.0 - math.cos(half_rad))
    ldata.energy = round(float(irradiance_gain) * 2.0 * math.pi * (dist ** 2) * cone_factor, 4)
    if hasattr(ldata, "spread"):
        ldata.spread = math.radians(float(spread_deg))
    if gradient_profile:
        _apply_area_light_gradient(ldata, color_rgb=color_rgb, profile=gradient_profile)

    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    offset = Vector((
        dist * math.cos(el) * math.sin(az),
        -dist * math.cos(el) * math.cos(az),
        dist * math.sin(el),
    ))
    loc = center + offset
    if min_z is not None and loc.z < float(min_z):
        loc.z = float(min_z)
    lobj.location = loc
    direction = center - lobj.location
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    lobj.visible_camera = False
    lobj.visible_diffuse = bool(visible_diffuse)
    lobj.visible_glossy = bool(visible_glossy)
    lobj.visible_transmission = bool(visible_transmission)
    col.objects.link(lobj)
    return lobj


def _create_pinpoint_sparkle_light(
    name: str,
    col: bpy.types.Collection,
    center: Vector,
    radius: float,
    az_deg: float,
    el_deg: float,
    dist_mult: float,
    size_m: float,
    color_rgb: tuple[float, float, float],
    irradiance_gain: float,
    spread_deg: float = 28.0,
    min_z: Optional[float] = None,
    visible_diffuse: bool = True,
    visible_glossy: bool = True,
    visible_transmission: bool = True,
) -> bpy.types.Object:
    """Create a compact high-intensity pinpoint circular DISK jewelry spotlight (`size 0.03-0.06 m`,
    `spread 25-35 deg`) engineered to project razor-crisp Cycles path-traced diamond & gemstone caustics!
    """
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "DISK"
    ldata.size = max(0.03, min(0.06, float(size_m)))
    ldata.color = color_rgb
    dist = max(0.10, radius * float(dist_mult))
    clamped_spread = max(25.0, min(35.0, float(spread_deg)))
    half_rad = math.radians(clamped_spread * 0.5)
    cone_factor = max(0.025, 1.0 - math.cos(half_rad))
    ldata.energy = round(float(irradiance_gain) * 2.0 * math.pi * (dist ** 2) * cone_factor, 4)
    if hasattr(ldata, "spread"):
        ldata.spread = math.radians(clamped_spread)

    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    offset = Vector((
        dist * math.cos(el) * math.sin(az),
        -dist * math.cos(el) * math.cos(az),
        dist * math.sin(el),
    ))
    loc = center + offset
    if min_z is not None and loc.z < float(min_z):
        loc.z = float(min_z)
    lobj.location = loc
    direction = center - lobj.location
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    lobj.visible_camera = False
    lobj.visible_diffuse = bool(visible_diffuse)
    lobj.visible_glossy = bool(visible_glossy)
    lobj.visible_transmission = bool(visible_transmission)
    col.objects.link(lobj)
    return lobj


def _build_textured_surface_material(
    mat_name: str,
    surface_preset: Optional[str],
    base_rgb: tuple[float, float, float],
    roughness: float,
    specular: float,
    *,
    radius: float = 0.25,
    radial_fade: bool = True,
    outer_r: float = 2.5,
    caustics_active: bool = False,
) -> bpy.types.Material:
    """Build multi-scale procedural floor/backdrop surface shader (`clean_paper`, `warm_limestone`,
    `mineral_plaster`, `dark_slate`) with subtle tonal variation and metric micro-bump."""
    mat = ensure_material(mat_name, clear=True)
    cnt = mat.node_tree
    tc = add_node(cnt, "ShaderNodeTexCoord", (-920, -40), "Surface_Coord")
    obj_s = sock_by_id(tc.outputs, "Object")

    p = add_node(cnt, "ShaderNodeBsdfPrincipled", (40, 100), "Studio_SatinFloor_BSDF")
    spec = _SURFACE_PRESET_SPECS.get(surface_preset) if surface_preset else None
    sock_by_id(p.inputs, "Specular IOR Level").default_value = float(specular)
    sock_by_id(p.inputs, "Diffuse Roughness").default_value = float(spec["diffuse_roughness"]) if spec else (0.45 if caustics_active else 0.30)

    if spec is not None:
        # Subtle multi-scale tonal variation around resolved base_rgb + scale-accurate micro-grit
        inv_r = 1.0 / max(0.08, float(radius))
        n_macro = add_node(cnt, "ShaderNodeTexNoise", (-660, 260), "Surface_MacroTonal")
        sock_by_id(n_macro.inputs, "Scale").default_value = float(spec["macro_scale"]) * min(4.0, max(0.4, inv_r * 0.25))
        sock_by_id(n_macro.inputs, "Detail").default_value = 5.0
        sock_by_id(n_macro.inputs, "Roughness").default_value = 0.62
        cnt.links.new(obj_s, sock_by_id(n_macro.inputs, "Vector"))

        delta = float(spec["macro_delta"])
        c_lo = (max(0.002, base_rgb[0] * (1.0 - delta)), max(0.002, base_rgb[1] * (1.0 - delta)), max(0.002, base_rgb[2] * (1.0 - delta)), 1.0)
        c_hi = (min(0.84, base_rgb[0] * (1.0 + delta)), min(0.84, base_rgb[1] * (1.0 + delta)), min(0.84, base_rgb[2] * (1.0 + delta)), 1.0)
        cmix = add_mix(cnt, "RGBA", "MIX", factor=0.5, loc=(-360, 280), label="Surface_Albedo_Var")
        f_c, a_c, b_c, r_c = mix_sockets(cmix)
        a_c.default_value = c_lo
        b_c.default_value = c_hi
        cnt.links.new(sock_by_id(n_macro.outputs, "Fac"), f_c)
        if spec.get("radial_vignette"):
            v_dist = add_node(cnt, "ShaderNodeVectorMath", (-660, 440), "Surface_Vignette_Dist")
            v_dist.operation = "LENGTH"
            cnt.links.new(obj_s, sock_by_id(v_dist.inputs, "Vector"))

            v_map = add_node(cnt, "ShaderNodeMapRange", (-460, 440), "Surface_Radial_Vignette")
            v_map.interpolation_type = "SMOOTHERSTEP"
            v_map.clamp = True
            sock_by_id(v_map.inputs, "From Min").default_value = radius * 0.65
            sock_by_id(v_map.inputs, "From Max").default_value = max(radius * 3.4, outer_r * 0.62)
            sock_by_id(v_map.inputs, "To Min").default_value = 1.0
            sock_by_id(v_map.inputs, "To Max").default_value = 0.36
            cnt.links.new(sock_by_id(v_dist.outputs, "Value"), sock_by_id(v_map.inputs, "Value"))

            v_mul = add_node(cnt, "ShaderNodeVectorMath", (-160, 320), "Surface_Albedo_Vignetted")
            v_mul.operation = "SCALE"
            cnt.links.new(r_c, sock_by_id(v_mul.inputs, "Vector"))
            cnt.links.new(sock_by_id(v_map.outputs, "Result"), sock_by_id(v_mul.inputs, "Scale"))
            cnt.links.new(sock_by_id(v_mul.outputs, "Vector"), sock_by_id(p.inputs, "Base Color"))
        else:
            cnt.links.new(r_c, sock_by_id(p.inputs, "Base Color"))

        rmap = add_node(cnt, "ShaderNodeMapRange", (-360, 80), "Surface_Rough_Var")
        rmap.clamp = True
        sock_by_id(rmap.inputs, "From Min").default_value = 0.20
        sock_by_id(rmap.inputs, "From Max").default_value = 0.80
        sock_by_id(rmap.inputs, "To Min").default_value = max(0.08, float(roughness) - 0.07)
        sock_by_id(rmap.inputs, "To Max").default_value = min(0.92, float(roughness) + 0.07)
        cnt.links.new(sock_by_id(n_macro.outputs, "Fac"), sock_by_id(rmap.inputs, "Value"))
        cnt.links.new(sock_by_id(rmap.outputs, "Result"), sock_by_id(p.inputs, "Roughness"))

        n_grit = add_node(cnt, "ShaderNodeTexNoise", (-660, -20), "Surface_MicroGrit")
        sock_by_id(n_grit.inputs, "Scale").default_value = float(spec["grit_scale"])
        sock_by_id(n_grit.inputs, "Detail").default_value = 7.0
        sock_by_id(n_grit.inputs, "Roughness").default_value = 0.65
        cnt.links.new(obj_s, sock_by_id(n_grit.inputs, "Vector"))

        bmp = add_node(cnt, "ShaderNodeBump", (-260, -60), "Surface_MicroBump")
        sock_by_id(bmp.inputs, "Strength").default_value = float(spec["bump_strength"])
        sock_by_id(bmp.inputs, "Distance").default_value = float(spec["bump_distance"])
        sock_by_id(bmp.inputs, "Filter Width").default_value = 0.08
        cnt.links.new(sock_by_id(n_grit.outputs, "Fac"), sock_by_id(bmp.inputs, "Height"))
        cnt.links.new(sock_by_id(bmp.outputs, "Normal"), sock_by_id(p.inputs, "Normal"))
    else:
        sock_by_id(p.inputs, "Base Color").default_value = (base_rgb[0], base_rgb[1], base_rgb[2], 1.0)
        sock_by_id(p.inputs, "Roughness").default_value = float(roughness)
        if caustics_active:
            fl_n = add_node(cnt, "ShaderNodeTexNoise", (-460, 180), "CausticTable_MicroGrain")
            sock_by_id(fl_n.inputs, "Scale").default_value = 1400.0
            sock_by_id(fl_n.inputs, "Detail").default_value = 6.0
            cnt.links.new(obj_s, sock_by_id(fl_n.inputs, "Vector"))
            fl_b = add_node(cnt, "ShaderNodeBump", (-220, 180), "CausticTable_MicroBump")
            sock_by_id(fl_b.inputs, "Strength").default_value = 0.14
            sock_by_id(fl_b.inputs, "Distance").default_value = 0.00004
            sock_by_id(fl_b.inputs, "Filter Width").default_value = 0.08
            cnt.links.new(sock_by_id(fl_n.outputs, "Fac"), sock_by_id(fl_b.inputs, "Height"))
            cnt.links.new(sock_by_id(fl_b.outputs, "Normal"), sock_by_id(p.inputs, "Normal"))

    out = add_node(cnt, "ShaderNodeOutputMaterial", (580, 60), "Output")
    if radial_fade:
        dist_n = add_node(cnt, "ShaderNodeVectorMath", (-500, -240), "Radial_Dist")
        dist_n.operation = "LENGTH"
        cnt.links.new(obj_s, sock_by_id(dist_n.inputs, "Vector"))

        fade = add_node(cnt, "ShaderNodeMapRange", (-260, -240), "Horizon_Alpha_Fade")
        fade.interpolation_type = "SMOOTHERSTEP"
        fade.clamp = True
        sock_by_id(fade.inputs, "From Min").default_value = radius * 1.8
        sock_by_id(fade.inputs, "From Max").default_value = outer_r * 0.88
        sock_by_id(fade.inputs, "To Min").default_value = 1.0
        sock_by_id(fade.inputs, "To Max").default_value = 0.0
        cnt.links.new(sock_by_id(dist_n.outputs, "Value"), sock_by_id(fade.inputs, "Value"))

        tr = add_node(cnt, "ShaderNodeBsdfTransparent", (40, -240), "Horizon_Transparent")
        sock_by_id(tr.inputs, "Color").default_value = (1.0, 1.0, 1.0, 1.0)

        mix_f = add_node(cnt, "ShaderNodeMixShader", (340, 60), "Seamless_Floor_Fade")
        cnt.links.new(sock_by_id(fade.outputs, "Result"), sock_by_id(mix_f.inputs, "Fac"))
        cnt.links.new(sock_by_id(tr.outputs, "BSDF"), sock_by_id(mix_f.inputs, "Shader"))
        cnt.links.new(sock_by_id(p.outputs, "BSDF"), sock_by_id(mix_f.inputs, "Shader_001"))
        cnt.links.new(sock_by_id(mix_f.outputs, "Shader"), sock_by_id(out.inputs, "Surface"))
    else:
        cnt.links.new(sock_by_id(p.outputs, "BSDF"), sock_by_id(out.inputs, "Surface"))
    return mat


def activate_calib_studio(
    hdri_preset: str = "neutral_softbox",
    grayscale: Optional[bool] = None,
    rotation_deg: Optional[float] = None,
    strength: Optional[float] = None,
    glossy_clamp: float = 1.0,
    view_transform: str = "AgX",
    look: Optional[str] = None,
    exposure: Optional[float] = None,
    target_objects: Optional[Sequence[Any]] = None,
    add_cyclorama: Optional[bool] = None,
    add_neg_fill: bool = False,
    show_hdri_bg: bool = False,
    optical_tier: str = "standard",
    studio_mood: str = "neutral",
    hdri_contrast: Optional[float] = None,
    camera_bg_grey: Optional[float] = None,
    floor_albedo: Optional[float] = None,
    floor_roughness: Optional[float] = None,
    floor_specular: Optional[float] = None,
    floor_glare_free: bool = True,
    floor_light_linking: bool = True,
    add_commercial_key_rim: bool = False,
    studio_rig: str = "standard",
    enable_caustics: bool = False,
    front_az_deg: float = 0.0,
    preserve_camera: bool = False,
    samples: int = 112,
    sun_elevation_deg: float = 28.0,
    sun_rotation_deg: float = 42.0,
    surface: Optional[str] = None,
    mood: str = "warm",
    preview: bool = False,
) -> dict:
    """Activate non-destructive Commercial Lookdev Calibration Studio (Blender 5.2.1 LTS, v2.1.0).

    12 Verified Commercial Lookdev Rigs (`studio_rig`):
    - `"neutral_commercial"` (#1 default): 5500K neutral key + decoupled glossy silks + >=4.5:1 Key:Fill
      + 2 mandatory matte-black negative-fill flags + `dark_slate` (or custom `surface`) sweep. Zero color wash!
    - `"editorial_bright"`: Directional raking window key (>=4.0:1 Key:Fill), restrained `0.20x` HDRI,
      2 matte-black negative-fill flags, and textured surface (`warm_limestone` default).
    - `"wabi_mineral"`: Moody side-window natural light (`>=4.0:1`), dark textured `mineral_plaster`
      floor & off-hero limewash rear wall + 2 black negative-fill flags for ceramics, stoneware & craft wood.
    - `"cold_warm_contour"`: Flagship darkroom with decoupled glossy-ONLY silhouette rims (`visible_diffuse=False`
      so matte blacks never tint orange!), >=5:1 Key:Falloff, and 2 black negative-fill flags.
    - `"textile_raking"`: True >=4.4:1 directional raking key + decoupled diffuse fill + 2 black neg-fill flags.
    - `"beverage_backlit"`: Cohesive darkfield (`mood="warm"` default for amber/whiskey, `mood="cool"` for icy spirits)
      + backlit transmission scrim + glossy-free label fill + `blur_glossy=0.25`.
    - `"arch_interior"`: Inside-corner camera + real contrasting rear architectural room geometry (dark recessed
      doorway, bronze frame, bright window + dark mullions, oak rear floor) for authentic mirror reflections!
    - `"jewelry_caustics"`: Compact pinpoint sparkle keys + `sample_clamp_indirect=28.0`, `blur_glossy=0.05` + black flags.
    - `"metal_darkroom"`, `"luxury_dark"`, `"arch_daylight"`, `"standard"`/`"neutral"`.
    """
    s_mood = str(studio_mood).strip().lower()
    if s_mood not in ("neutral", "luxury_dark"):
        raise ValueError(f"Unknown studio_mood '{studio_mood}'. Valid: 'neutral', 'luxury_dark'.")

    bev_mood = str(mood or "warm").strip().lower()
    if bev_mood not in ("warm", "cool"):
        raise ValueError(f"Unknown mood '{mood}'. Valid: 'warm', 'cool'.")

    rig = str(studio_rig or "standard").strip().lower()
    if rig not in VALID_STUDIO_RIGS:
        raise ValueError(f"Unknown studio_rig '{studio_rig}'. Valid: {VALID_STUDIO_RIGS}.")

    if surface is not None:
        surf_key: Optional[str] = str(surface).strip().lower()
        if surf_key not in VALID_SURFACE_PRESETS:
            raise ValueError(f"Unknown surface '{surface}'. Valid: {VALID_SURFACE_PRESETS}.")
    elif rig == "neutral_commercial":
        surf_key = "dark_slate"
    elif rig == "editorial_bright":
        surf_key = "warm_limestone"
    elif rig == "wabi_mineral":
        surf_key = "mineral_plaster"
    else:
        surf_key = None

    effective_samples = 48 if preview else max(1, int(samples))

    if rig == "neutral":
        rig = "standard"
        s_mood = "neutral"
    elif rig == "luxury_dark":
        s_mood = "luxury_dark"
        add_commercial_key_rim = True

    if add_cyclorama is None:
        resolved_cyclorama = rig not in ("arch_daylight", "arch_interior")
    else:
        resolved_cyclorama = bool(add_cyclorama)

    caustics_active = (rig == "jewelry_caustics") or bool(enable_caustics)
    az_off = float(front_az_deg)

    if look is None:
        if rig == "standard" and s_mood == "neutral" and not add_commercial_key_rim:
            resolved_look = "AgX - Base Contrast"
        else:
            resolved_look = "AgX - Medium High Contrast"
    else:
        resolved_look = str(look)

    if hdri_contrast is None:
        if rig == "neutral_commercial":
            resolved_contrast = 1.35
        elif rig == "wabi_mineral":
            resolved_contrast = 1.18
        elif rig == "cold_warm_contour":
            resolved_contrast = 1.48
        elif rig == "editorial_bright":
            resolved_contrast = 1.10
        elif rig == "jewelry_caustics":
            resolved_contrast = 1.50
        elif rig == "metal_darkroom":
            resolved_contrast = 1.45
        elif rig == "beverage_backlit":
            resolved_contrast = 1.35
        elif rig == "textile_raking":
            resolved_contrast = 1.18
        elif s_mood == "luxury_dark" or rig == "luxury_dark":
            resolved_contrast = 1.40
        elif hdri_preset == "high_contrast_strip":
            resolved_contrast = 1.25
        else:
            resolved_contrast = 1.0
    else:
        resolved_contrast = float(hdri_contrast)

    is_dark_rig = (s_mood == "luxury_dark") or (
        rig in ("neutral_commercial", "cold_warm_contour", "luxury_dark", "metal_darkroom", "jewelry_caustics", "beverage_backlit")
    )
    if camera_bg_grey is not None:
        resolved_bg_grey = float(camera_bg_grey)
    elif surf_key == "clean_paper":
        resolved_bg_grey = 0.42
    elif surf_key == "warm_limestone":
        resolved_bg_grey = 0.36
    elif surf_key == "mineral_plaster":
        resolved_bg_grey = 0.085
    elif surf_key == "dark_slate":
        resolved_bg_grey = 0.011
    elif rig == "editorial_bright":
        resolved_bg_grey = 0.36
    elif rig == "wabi_mineral":
        resolved_bg_grey = 0.085
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_bg_grey = 0.14
    elif rig == "cold_warm_contour":
        resolved_bg_grey = 0.014
    elif rig == "beverage_backlit":
        resolved_bg_grey = 0.016
    elif rig == "jewelry_caustics":
        resolved_bg_grey = 0.016
    elif is_dark_rig:
        resolved_bg_grey = 0.016
    else:
        resolved_bg_grey = 0.07

    if rig == "editorial_bright" or surf_key == "warm_limestone":
        resolved_bg_rgb = (min(0.85, resolved_bg_grey * 1.04), min(0.85, resolved_bg_grey * 1.00), min(0.85, resolved_bg_grey * 0.94))
    elif rig == "wabi_mineral" or surf_key == "mineral_plaster":
        resolved_bg_rgb = (resolved_bg_grey * 1.05, resolved_bg_grey * 1.00, resolved_bg_grey * 0.93)
    elif rig == "beverage_backlit" and bev_mood == "warm":
        resolved_bg_rgb = (resolved_bg_grey * 1.25, resolved_bg_grey * 0.88, resolved_bg_grey * 0.58)
    elif rig == "beverage_backlit" and bev_mood == "cool":
        resolved_bg_rgb = (resolved_bg_grey * 0.92, resolved_bg_grey * 0.98, resolved_bg_grey * 1.12)
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_bg_rgb = (resolved_bg_grey * 1.04, resolved_bg_grey * 1.00, resolved_bg_grey * 0.94)
    else:
        resolved_bg_rgb = (resolved_bg_grey, resolved_bg_grey, resolved_bg_grey)

    surf_spec = _SURFACE_PRESET_SPECS.get(surf_key) if surf_key else None
    if floor_albedo is not None:
        resolved_floor_alb = float(floor_albedo)
    elif surf_spec is not None:
        resolved_floor_alb = float(surf_spec["albedo"])
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_floor_alb = 0.18
    elif caustics_active:
        resolved_floor_alb = 0.034
    elif rig == "cold_warm_contour":
        resolved_floor_alb = 0.017
    elif rig in ("metal_darkroom", "luxury_dark"):
        resolved_floor_alb = 0.012
    elif rig == "beverage_backlit":
        resolved_floor_alb = 0.014
    else:
        resolved_floor_alb = 0.10

    if surf_spec is not None and floor_albedo is None:
        resolved_floor_rgb = tuple(float(c) for c in surf_spec["rgb"])
    elif rig == "editorial_bright" or surf_key == "warm_limestone":
        resolved_floor_rgb = (min(0.85, resolved_floor_alb * 1.05), min(0.85, resolved_floor_alb * 1.00), min(0.85, resolved_floor_alb * 0.93))
    elif rig == "wabi_mineral" or surf_key == "mineral_plaster":
        resolved_floor_rgb = (resolved_floor_alb * 1.05, resolved_floor_alb * 1.00, resolved_floor_alb * 0.93)
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_floor_rgb = (resolved_floor_alb * 1.04, resolved_floor_alb * 1.00, resolved_floor_alb * 0.94)
    else:
        resolved_floor_rgb = (resolved_floor_alb, resolved_floor_alb, resolved_floor_alb)

    if floor_roughness is not None:
        resolved_floor_rough = float(floor_roughness)
    elif surf_spec is not None:
        resolved_floor_rough = float(surf_spec["roughness"])
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_floor_rough = 0.48
    elif caustics_active:
        resolved_floor_rough = 0.42
    elif rig == "cold_warm_contour":
        resolved_floor_rough = 0.36 if floor_glare_free else 0.22
    elif rig == "beverage_backlit":
        resolved_floor_rough = 0.34 if floor_glare_free else 0.20
    elif is_dark_rig:
        resolved_floor_rough = 0.38 if floor_glare_free else 0.22
    else:
        resolved_floor_rough = 0.30 if floor_glare_free else 0.28

    if floor_specular is not None:
        resolved_floor_spec = float(floor_specular)
    elif surf_spec is not None:
        resolved_floor_spec = float(surf_spec["specular"])
    elif rig == "textile_raking" and s_mood != "luxury_dark":
        resolved_floor_spec = 0.14
    elif caustics_active:
        resolved_floor_spec = 0.28
    elif rig == "cold_warm_contour" and floor_glare_free:
        resolved_floor_spec = 0.06
    elif rig in ("metal_darkroom", "luxury_dark") and floor_glare_free:
        resolved_floor_spec = 0.04
    elif is_dark_rig and floor_glare_free:
        resolved_floor_spec = 0.10
    else:
        resolved_floor_spec = 0.38 if floor_glare_free else 0.45

    if exposure is not None:
        resolved_exposure = float(exposure)
    elif rig == "cold_warm_contour":
        resolved_exposure = -0.10
    else:
        resolved_exposure = 0.0

    if caustics_active:
        effective_optical_tier = "diamond_caustics"
    elif rig == "beverage_backlit" and str(optical_tier).lower() == "standard":
        effective_optical_tier = "optics_glass"
    else:
        effective_optical_tier = optical_tier

    scene = bpy.context.scene
    existing_cam = scene.camera
    _save_snapshot_if_needed(scene)

    # Temporarily silence user's original lights during studio calibration
    for obj in scene.objects:
        if obj.type == "LIGHT" and not any(c.name == STUDIO_COLLECTION for c in obj.users_collection):
            obj.hide_viewport = True
            obj.hide_render = True

    col = _get_or_create_collection(STUDIO_COLLECTION, scene)
    col.hide_viewport = False
    col.hide_render = False
    _clear_collection_objects(col)
    _cleanup_light_linking_collection()

    center, bmin, bmax, radius = _compute_hero_bounds(scene, target_objects)
    min_light_z = float(bmin.z) + radius * 0.25

    engine_info = configure_cycles_engine(
        scene=scene,
        samples=effective_samples,
        device="GPU",
        view_transform=view_transform,
        look=resolved_look,
        exposure=resolved_exposure,
        optical_tier=effective_optical_tier,
    )

    if caustics_active:
        cy = scene.cycles
        cy.max_bounces = 24
        cy.diffuse_bounces = 6
        cy.glossy_bounces = 12
        cy.transmission_bounces = 16
        cy.transparent_max_bounces = 16
        cy.volume_bounces = 4
        cy.caustics_reflective = True
        cy.caustics_refractive = True
        cy.blur_glossy = 0.05
        cy.sample_clamp_direct = 0.0
        cy.sample_clamp_indirect = 28.0
        engine_info.update({
            "caustics_enabled": True,
            "max_bounces": 24,
            "transmission_bounces": 16,
            "glossy_bounces": 12,
            "blur_glossy": 0.05,
            "sample_clamp_indirect": 28.0,
        })

    if rig in ("arch_daylight", "arch_interior"):
        world, world_info = _build_arch_daylight_world(
            front_az_deg=az_off,
            sun_elevation_deg=sun_elevation_deg,
            sun_rotation_deg=sun_rotation_deg,
            strength=strength if strength is not None else (0.28 if rig == "arch_interior" else 0.35),
        )
    else:
        world, world_info = _build_calib_world(
            hdri_preset=hdri_preset,
            grayscale=grayscale,
            rotation_deg=rotation_deg,
            strength=strength,
            glossy_clamp=glossy_clamp,
            show_hdri_bg=show_hdri_bg,
            camera_bg_grey=resolved_bg_grey,
            camera_bg_rgb=resolved_bg_rgb,
            hdri_contrast=resolved_contrast,
            studio_mood=s_mood,
            add_commercial_key_rim=bool(add_commercial_key_rim),
            studio_rig=rig if rig != "luxury_dark" else "standard",
            front_az_deg=az_off,
        )
    scene.world = world

    created_objs: List[str] = []
    floor_obj: Optional[bpy.types.Object] = None

    # 1. Seamless Satin / Textured Studio Pedestal Sweep (multi-scale procedural surface + smooth 360° horizon alpha fade!)
    if resolved_cyclorama:
        outer_r = radius * 10.0
        cyc_mat = _build_textured_surface_material(
            "M_Calib_Studio_SatinFloor",
            surf_key,
            resolved_floor_rgb,
            resolved_floor_rough,
            resolved_floor_spec,
            radius=radius,
            radial_fade=True,
            outer_r=outer_r,
            caustics_active=caustics_active,
        )
        floor_mesh = _create_seamless_disc_mesh("Calib_Floor_StudioSweep_Mesh", outer_r, segments=96)
        floor_obj = bpy.data.objects.new("Calib_Floor_StudioSweep", floor_mesh)
        floor_obj.location = (center.x, center.y, bmin.z - max(0.0002, radius * 0.0008))
        floor_obj.data.materials.append(cyc_mat)
        col.objects.link(floor_obj)
        created_objs.append(floor_obj.name)

    # 2. Optional Off-Camera Matte-Black Negative-Fill Flags
    neg_fill_objects: List[str] = []
    if add_neg_fill:
        neg_mat = _ensure_neg_fill_material(albedo=0.005)
        for side_label, base_az in (("Left", -78.0), ("Right", 78.0)):
            az_r = math.radians(base_az + az_off)
            floc = Vector((
                center.x + radius * 3.25 * math.sin(az_r),
                center.y - radius * 3.25 * math.cos(az_r),
                max(min_light_z, center.z + radius * 0.35),
            ))
            flag_obj = _create_neg_fill_card(
                f"Calib_NegFill_{side_label}", col, radius * 1.4, radius * 1.6,
                floc, center, neg_mat, visible_transmission=True,
            )
            created_objs.append(flag_obj.name)
            neg_fill_objects.append(flag_obj.name)

    # 2b. Specialized Commercial Lookdev Calibration Rigs (12 Verified Photographic Rigs)
    commercial_lights: List[str] = []
    rig_objects: List[str] = []
    floor_exclude_lights: List[bpy.types.Object] = []

    def _spawn_neg_flags(specs: Sequence[tuple[str, float, float, float, float, float]], albedo: float = 0.005) -> None:
        nf_mat = _ensure_neg_fill_material(albedo=albedo)
        for cname, caz, cel, cdm, cw_m, ch_m in specs:
            az_r, el_r = math.radians(caz + az_off), math.radians(cel)
            cloc = center + Vector((
                radius * cdm * math.cos(el_r) * math.sin(az_r),
                -radius * cdm * math.cos(el_r) * math.cos(az_r),
                radius * cdm * math.sin(el_r),
            ))
            cloc.z = max(cloc.z, min_light_z)
            card = _create_neg_fill_card(cname, col, radius * cw_m, radius * ch_m, cloc, center, nf_mat, visible_transmission=True)
            rig_objects.append(card.name)
            created_objs.append(card.name)
            neg_fill_objects.append(card.name)

    if rig == "neutral_commercial":
        # v2.1.0 NEW #1 Default Commercial Hero Rig: 5500K neutral decoupled diffuse + glossy silks + 2 matte-black neg-fill flags!
        nc_key = _create_commercial_area_light(
            "Calib_NC_DiffKey", col, center, radius,
            az_deg=-44.0 + az_off, el_deg=36.0, dist_mult=3.8,
            size_x=radius * 2.2, size_y=radius * 1.5,
            color_rgb=(1.0, 0.99, 0.975), irradiance_gain=3.2, spread_deg=60.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        nc_fill = _create_commercial_area_light(
            "Calib_NC_DiffFill", col, center, radius,
            az_deg=68.0 + az_off, el_deg=26.0, dist_mult=3.8,
            size_x=radius * 2.6, size_y=radius * 1.9,
            color_rgb=(0.96, 0.98, 1.0), irradiance_gain=0.45, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        nc_keysilk = _create_commercial_area_light(
            "Calib_NC_KeySilk", col, center, radius,
            az_deg=-42.0 + az_off, el_deg=38.0, dist_mult=3.6,
            size_x=radius * 2.2, size_y=radius * 1.35,
            color_rgb=(1.0, 0.99, 0.975), irradiance_gain=2.5, spread_deg=54.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        nc_rimsilk = _create_commercial_area_light(
            "Calib_NC_RimSilk", col, center, radius,
            az_deg=132.0 + az_off, el_deg=26.0, dist_mult=3.5,
            size_x=radius * 0.72, size_y=radius * 2.6,
            color_rgb=(0.97, 0.985, 1.0), irradiance_gain=2.8, spread_deg=48.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        nc_topsilk = _create_commercial_area_light(
            "Calib_NC_TopSilk", col, center, radius,
            az_deg=174.0 + az_off, el_deg=76.0, dist_mult=3.6,
            size_x=radius * 2.4, size_y=radius * 0.42,
            color_rgb=(1.0, 1.0, 1.0), irradiance_gain=1.3, spread_deg=50.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        nc_lights = [nc_key, nc_fill, nc_keysilk, nc_rimsilk, nc_topsilk]
        nc_names = [lo.name for lo in nc_lights]
        commercial_lights.extend(nc_names)
        rig_objects.extend(nc_names)
        created_objs.extend(nc_names)
        floor_exclude_lights.extend([nc_keysilk, nc_rimsilk, nc_topsilk])
        _spawn_neg_flags([
            ("Calib_NC_NegFill_Left", -110.0, 16.0, 3.0, 1.9, 2.1),
            ("Calib_NC_NegFill_Right", 64.0, 14.0, 3.0, 1.9, 2.1),
        ], albedo=0.005)

    elif rig == "wabi_mineral":
        # v2.1.0 NEW Moody Craft / Ceramic / Wood Natural-Light Rig: textured mineral plaster floor + rear wall + side window (>=4:1) + black neg-fill!
        wb_key = _create_commercial_area_light(
            "Calib_Wabi_SideWindow", col, center, radius,
            az_deg=-58.0 + az_off, el_deg=28.0, dist_mult=3.8,
            size_x=radius * 2.3, size_y=radius * 1.9,
            color_rgb=(1.0, 0.96, 0.90), irradiance_gain=3.6, spread_deg=54.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=True, visible_transmission=True,
        )
        wb_fill = _create_commercial_area_light(
            "Calib_Wabi_ShadowFill", col, center, radius,
            az_deg=74.0 + az_off, el_deg=24.0, dist_mult=3.8,
            size_x=radius * 2.8, size_y=radius * 2.0,
            color_rgb=(0.90, 0.94, 1.0), irradiance_gain=0.44, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        commercial_lights.extend([wb_key.name, wb_fill.name])
        rig_objects.extend([wb_key.name, wb_fill.name])
        created_objs.extend([wb_key.name, wb_fill.name])

        # Off-hero textured dark lime-plaster rear wall catching soft directional window falloff
        wall_mat = _build_textured_surface_material(
            "M_Calib_Wabi_BackdropWall",
            "mineral_plaster",
            (0.115, 0.109, 0.101),
            0.72,
            0.09,
            radius=radius,
            radial_fade=False,
        )
        wall_az = math.radians(180.0 + az_off)
        wall_dist = radius * 3.4
        wall_mesh = _create_plane_mesh("Calib_Wabi_BackdropWall_Mesh", radius * 14.0, radius * 9.0)
        wall_obj = bpy.data.objects.new("Calib_Wabi_BackdropWall", wall_mesh)
        wall_obj.location = Vector((
            center.x + wall_dist * math.sin(wall_az),
            center.y - wall_dist * math.cos(wall_az),
            float(bmin.z) + radius * 3.8,
        ))
        wall_aim = Vector((center.x, center.y, wall_obj.location.z))
        wall_obj.rotation_euler = (wall_aim - wall_obj.location).to_track_quat("-Z", "Y").to_euler()
        wall_obj.data.materials.append(wall_mat)
        wall_obj.visible_camera = True
        wall_obj.visible_shadow = False
        wall_obj.visible_diffuse = True
        wall_obj.visible_glossy = True
        col.objects.link(wall_obj)
        rig_objects.append(wall_obj.name)
        created_objs.append(wall_obj.name)

        _spawn_neg_flags([
            ("Calib_Wabi_NegFill_Right", 66.0, 14.0, 3.0, 1.9, 2.1),
            ("Calib_Wabi_NegFill_Left", -116.0, 16.0, 3.1, 1.8, 2.0),
        ], albedo=0.005)

    elif rig == "cold_warm_contour":
        # v2.1.0 Fixed Cold-Warm Contour Rig: ALL 9 contour/rim strips are strictly glossy-ONLY (`visible_diffuse=False`)
        # so warm/cool edge highlights NEVER tint matte-black cameras/tires brownish-amber!
        cwc_key = _create_commercial_area_light(
            "Calib_CWC_Key", col, center, radius,
            az_deg=-38.0 + az_off, el_deg=36.0, dist_mult=3.8,
            size_x=radius * 1.9, size_y=radius * 1.2,
            color_rgb=(1.0, 0.978, 0.94), irradiance_gain=2.2, spread_deg=60.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=True, visible_transmission=True,
        )
        cwc_falloff = _create_commercial_area_light(
            "Calib_CWC_Falloff", col, center, radius,
            az_deg=52.0 + az_off, el_deg=22.0, dist_mult=3.8,
            size_x=radius * 2.2, size_y=radius * 1.4,
            color_rgb=(0.94, 0.96, 1.0), irradiance_gain=0.28, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        cwc_crown = _create_commercial_area_light(
            "Calib_CWC_CrownStrip", col, center, radius,
            az_deg=176.0 + az_off, el_deg=78.0, dist_mult=3.5,
            size_x=radius * 2.1, size_y=radius * 0.22,
            color_rgb=(0.76, 0.88, 1.0), irradiance_gain=2.7, spread_deg=48.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_back = _create_commercial_area_light(
            "Calib_CWC_BackEdge", col, center, radius,
            az_deg=152.0 + az_off, el_deg=24.0, dist_mult=3.4,
            size_x=radius * 2.8, size_y=radius * 0.14,
            color_rgb=(0.73, 0.85, 1.0), irradiance_gain=3.7, spread_deg=44.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_brass = _create_commercial_area_light(
            "Calib_CWC_WarmBrassRim", col, center, radius,
            az_deg=96.0 + az_off, el_deg=20.0, dist_mult=3.3,
            size_x=radius * 1.65, size_y=radius * 0.14,
            color_rgb=(1.0, 0.62, 0.30), irradiance_gain=3.6, spread_deg=44.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_motor = _create_commercial_area_light(
            "Calib_CWC_MotorSide", col, center, radius,
            az_deg=-92.0 + az_off, el_deg=18.0, dist_mult=3.3,
            size_x=radius * 0.18, size_y=radius * 2.1,
            color_rgb=(0.80, 0.90, 1.0), irradiance_gain=3.0, spread_deg=44.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_portrait = _create_commercial_area_light(
            "Calib_CWC_PortraitStrip", col, center, radius,
            az_deg=-64.0 + az_off, el_deg=26.0, dist_mult=3.5,
            size_x=radius * 0.20, size_y=radius * 2.0,
            color_rgb=(0.82, 0.91, 1.0), irradiance_gain=2.0, spread_deg=46.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_bezel = _create_commercial_area_light(
            "Calib_CWC_BezelRim", col, center, radius,
            az_deg=24.0 + az_off, el_deg=56.0, dist_mult=3.4,
            size_x=radius * 1.5, size_y=radius * 0.12,
            color_rgb=(0.84, 0.93, 1.0), irradiance_gain=1.6, spread_deg=42.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_bottom = _create_commercial_area_light(
            "Calib_CWC_BottomGlint", col, center, radius,
            az_deg=-18.0 + az_off, el_deg=8.0, dist_mult=3.2,
            size_x=radius * 1.4, size_y=radius * 0.14,
            color_rgb=(0.80, 0.89, 1.0), irradiance_gain=1.0, spread_deg=46.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_warm_kick = _create_commercial_area_light(
            "Calib_CWC_WarmKicker", col, center, radius,
            az_deg=124.0 + az_off, el_deg=40.0, dist_mult=3.6,
            size_x=radius * 0.22, size_y=radius * 1.7,
            color_rgb=(1.0, 0.72, 0.44), irradiance_gain=2.0, spread_deg=46.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_glass = _create_commercial_area_light(
            "Calib_CWC_GlassCatch", col, center, radius,
            az_deg=-20.0 + az_off, el_deg=30.0, dist_mult=3.4,
            size_x=radius * 0.12, size_y=radius * 0.12,
            color_rgb=(0.94, 0.97, 1.0), irradiance_gain=1.2, spread_deg=36.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        cwc_all = [
            cwc_key, cwc_falloff, cwc_crown, cwc_back, cwc_brass, cwc_motor,
            cwc_portrait, cwc_bezel, cwc_bottom, cwc_warm_kick, cwc_glass,
        ]
        cwc_names = [lo.name for lo in cwc_all]
        commercial_lights.extend(cwc_names)
        rig_objects.extend(cwc_names)
        created_objs.extend(cwc_names)
        floor_exclude_lights.extend([
            cwc_crown, cwc_back, cwc_brass, cwc_motor, cwc_portrait,
            cwc_bezel, cwc_bottom, cwc_warm_kick, cwc_glass,
        ])
        _spawn_neg_flags([
            ("Calib_CWC_NegFill_Right", 66.0, 14.0, 3.0, 1.9, 2.1),
            ("Calib_CWC_NegFill_Left", -114.0, 16.0, 3.1, 1.8, 2.0),
        ], albedo=0.005)

    elif rig == "metal_darkroom":
        strip_scale = 0.65 if caustics_active else 1.0
        key_v = _create_commercial_area_light(
            "Calib_Darkroom_KeyVGrad", col, center, radius,
            az_deg=-46.0 + az_off, el_deg=36.0, dist_mult=3.6,
            size_x=radius * 2.2, size_y=radius * 1.35,
            color_rgb=(1.0, 0.985, 0.96), irradiance_gain=3.8 * strip_scale, spread_deg=56.0,
            gradient_profile="v_gradient", min_z=min_light_z,
        )
        rim_v = _create_commercial_area_light(
            "Calib_Darkroom_RimVGrad", col, center, radius,
            az_deg=128.0 + az_off, el_deg=24.0, dist_mult=3.5,
            size_x=radius * 0.78, size_y=radius * 2.85,
            color_rgb=(0.95, 0.975, 1.0), irradiance_gain=4.2 * strip_scale, spread_deg=48.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        top_v = _create_commercial_area_light(
            "Calib_Darkroom_TopHairline", col, center, radius,
            az_deg=175.0 + az_off, el_deg=76.0, dist_mult=3.6,
            size_x=radius * 2.4, size_y=radius * 0.44,
            color_rgb=(1.0, 1.0, 1.0), irradiance_gain=1.35 * strip_scale, spread_deg=52.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        commercial_lights.extend([key_v.name, rim_v.name, top_v.name])
        rig_objects.extend([key_v.name, rim_v.name, top_v.name])
        created_objs.extend([key_v.name, rim_v.name, top_v.name])
        floor_exclude_lights.extend([rim_v, top_v])

        if caustics_active:
            ck_a = _create_pinpoint_sparkle_light(
                "Calib_Darkroom_CausticKey_A", col, center, radius,
                az_deg=-52.0 + az_off, el_deg=46.0, dist_mult=4.2,
                size_m=max(0.032, min(0.055, radius * 0.55)),
                color_rgb=(1.0, 0.99, 0.96), irradiance_gain=9.5, spread_deg=28.0,
                min_z=min_light_z,
            )
            ck_b = _create_pinpoint_sparkle_light(
                "Calib_Darkroom_CausticKey_B", col, center, radius,
                az_deg=122.0 + az_off, el_deg=52.0, dist_mult=4.0,
                size_m=max(0.040, min(0.060, radius * 0.72)),
                color_rgb=(0.96, 0.985, 1.0), irradiance_gain=8.0, spread_deg=32.0,
                min_z=min_light_z,
            )
            commercial_lights.extend([ck_a.name, ck_b.name])
            rig_objects.extend([ck_a.name, ck_b.name])
            created_objs.extend([ck_a.name, ck_b.name])

        _spawn_neg_flags([
            ("Calib_Darkroom_NegFill_Right", 64.0, 14.0, 3.0, 1.9, 2.2),
            ("Calib_Darkroom_NegFill_Left", -112.0, 16.0, 3.1, 1.8, 2.0),
            ("Calib_Darkroom_NegFill_FrontLow", 18.0, 6.0, 2.8, 1.6, 1.3),
        ], albedo=0.005)

    elif rig == "jewelry_caustics":
        sp_a = _create_pinpoint_sparkle_light(
            "Calib_Jewelry_SparkleKey_A", col, center, radius,
            az_deg=-52.0 + az_off, el_deg=46.0, dist_mult=4.2,
            size_m=max(0.032, min(0.055, radius * 0.55)),
            color_rgb=(1.0, 0.99, 0.96), irradiance_gain=10.5, spread_deg=28.0,
            min_z=min_light_z,
        )
        sp_b = _create_pinpoint_sparkle_light(
            "Calib_Jewelry_SparkleKey_B", col, center, radius,
            az_deg=122.0 + az_off, el_deg=52.0, dist_mult=4.0,
            size_m=max(0.040, min(0.060, radius * 0.72)),
            color_rgb=(0.96, 0.985, 1.0), irradiance_gain=8.8, spread_deg=32.0,
            min_z=min_light_z,
        )
        soft_fill = _create_commercial_area_light(
            "Calib_Jewelry_SoftFillVGrad", col, center, radius,
            az_deg=-24.0 + az_off, el_deg=28.0, dist_mult=3.8,
            size_x=radius * 1.8, size_y=radius * 1.1,
            color_rgb=(1.0, 0.99, 0.97), irradiance_gain=1.6, spread_deg=54.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=True, visible_transmission=True,
        )
        commercial_lights.extend([sp_a.name, sp_b.name, soft_fill.name])
        rig_objects.extend([sp_a.name, sp_b.name, soft_fill.name])
        created_objs.extend([sp_a.name, sp_b.name, soft_fill.name])
        floor_exclude_lights.append(soft_fill)
        _spawn_neg_flags([
            ("Calib_Jewelry_NegFill_Right", 68.0, 16.0, 3.0, 1.8, 2.0),
            ("Calib_Jewelry_NegFill_Left", -114.0, 18.0, 3.1, 1.7, 1.9),
        ], albedo=0.005)

    elif rig == "textile_raking":
        # v2.1.0 Fixed Textile Raking: true >=4.4:1 Key:Fill ratio + decoupled diffuse fill + glossy-only rims + 2 black neg-fill flags!
        rake_key = _create_commercial_area_light(
            "Calib_Textile_RakingKey", col, center, radius,
            az_deg=-54.0 + az_off, el_deg=34.0, dist_mult=3.8,
            size_x=radius * 2.0, size_y=radius * 1.4,
            color_rgb=(1.0, 0.985, 0.96), irradiance_gain=3.6, spread_deg=58.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=True, visible_transmission=True,
        )
        cool_fill = _create_commercial_area_light(
            "Calib_Textile_CoolFill", col, center, radius,
            az_deg=72.0 + az_off, el_deg=24.0, dist_mult=3.8,
            size_x=radius * 2.6, size_y=radius * 2.0,
            color_rgb=(0.93, 0.965, 1.0), irradiance_gain=0.48, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        sheen_kick = _create_commercial_area_light(
            "Calib_Textile_BackSheen", col, center, radius,
            az_deg=148.0 + az_off, el_deg=30.0, dist_mult=4.0,
            size_x=radius * 1.8, size_y=radius * 1.2,
            color_rgb=(0.98, 0.99, 1.0), irradiance_gain=0.80, spread_deg=58.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        high_rim = _create_commercial_area_light(
            "Calib_Textile_HighMicroRim", col, center, radius,
            az_deg=-152.0 + az_off, el_deg=45.0, dist_mult=3.8,
            size_x=radius * 1.4, size_y=radius * 0.65,
            color_rgb=(1.0, 0.99, 0.975), irradiance_gain=1.05, spread_deg=48.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        commercial_lights.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])
        rig_objects.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])
        created_objs.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])
        floor_exclude_lights.extend([sheen_kick, high_rim])
        _spawn_neg_flags([
            ("Calib_Textile_NegFill_Right", 66.0, 16.0, 3.0, 1.9, 2.0),
            ("Calib_Textile_NegFill_Left", -114.0, 16.0, 3.1, 1.8, 2.0),
        ], albedo=0.006)

    elif rig == "beverage_backlit":
        # v2.1.0 Fixed Beverage Backlit: cohesive warm-amber default (`mood="warm"`) vs optional `mood="cool"`, blur_glossy=0.25!
        scrim = _create_beverage_backlit_scrim(col, center, bmin, bmax, radius, front_az_deg=az_off, mood=bev_mood)
        rig_objects.append(scrim.name)
        created_objs.append(scrim.name)

        rim_rgb = (0.95, 0.98, 1.0) if bev_mood == "cool" else (1.0, 0.91, 0.78)
        rim_l = _create_commercial_area_light(
            "Calib_Beverage_RimLeft", col, center, radius,
            az_deg=-86.0 + az_off, el_deg=10.0, dist_mult=3.2,
            size_x=radius * 0.24, size_y=radius * 2.16,
            color_rgb=rim_rgb, irradiance_gain=3.8, spread_deg=44.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        rim_r = _create_commercial_area_light(
            "Calib_Beverage_RimRight", col, center, radius,
            az_deg=86.0 + az_off, el_deg=10.0, dist_mult=3.2,
            size_x=radius * 0.24, size_y=radius * 2.16,
            color_rgb=rim_rgb, irradiance_gain=3.8, spread_deg=44.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        lbl_key = _create_commercial_area_light(
            "Calib_Beverage_LabelKey", col, center, radius,
            az_deg=-34.0 + az_off, el_deg=48.0, dist_mult=3.8,
            size_x=radius * 1.15, size_y=radius * 0.80,
            color_rgb=(1.0, 0.96, 0.90) if bev_mood == "warm" else (0.98, 0.99, 1.0),
            irradiance_gain=1.45, spread_deg=54.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
        )
        lbl_fill = _create_commercial_area_light(
            "Calib_Beverage_LabelFill", col, center, radius,
            az_deg=-14.0 + az_off, el_deg=18.0, dist_mult=3.4,
            size_x=radius * 1.45, size_y=radius * 1.10,
            color_rgb=(1.0, 0.97, 0.92) if bev_mood == "warm" else (0.98, 0.99, 1.0),
            irradiance_gain=1.25, spread_deg=68.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=False,
        )
        commercial_lights.extend([rim_l.name, rim_r.name, lbl_key.name, lbl_fill.name])
        rig_objects.extend([rim_l.name, rim_r.name, lbl_key.name, lbl_fill.name])
        created_objs.extend([rim_l.name, rim_r.name, lbl_key.name, lbl_fill.name])
        floor_exclude_lights.extend([rim_l, rim_r, lbl_fill])

        # Subtle warm studio backdrop halo behind bottle in warm mode (camera-only soft vignette)
        if bev_mood == "warm":
            halo_mat = ensure_material("M_Calib_Beverage_WarmHalo", clear=True)
            hnt = halo_mat.node_tree
            htc = add_node(hnt, "ShaderNodeTexCoord", (-720, 0), "Halo_Coord")
            hsub = add_node(hnt, "ShaderNodeVectorMath", (-520, 0), "Halo_Center")
            hsub.operation = "SUBTRACT"
            sock_by_id(hsub.inputs, "Vector_001").default_value = (0.5, 0.48, 0.0)
            hnt.links.new(sock_by_id(htc.outputs, "Generated"), sock_by_id(hsub.inputs, "Vector"))
            hlen = add_node(hnt, "ShaderNodeVectorMath", (-320, 0), "Halo_Radius")
            hlen.operation = "LENGTH"
            hnt.links.new(sock_by_id(hsub.outputs, "Vector"), sock_by_id(hlen.inputs, "Vector"))
            hmap = add_node(hnt, "ShaderNodeMapRange", (-120, 0), "Halo_Falloff")
            hmap.interpolation_type = "SMOOTHERSTEP"
            hmap.clamp = True
            sock_by_id(hmap.inputs, "From Min").default_value = 0.0
            sock_by_id(hmap.inputs, "From Max").default_value = 0.48
            sock_by_id(hmap.inputs, "To Min").default_value = 0.14
            sock_by_id(hmap.inputs, "To Max").default_value = 0.0
            hnt.links.new(sock_by_id(hlen.outputs, "Value"), sock_by_id(hmap.inputs, "Value"))
            hem = add_node(hnt, "ShaderNodeEmission", (120, 80), "Halo_Emission")
            sock_by_id(hem.inputs, "Color").default_value = (1.0, 0.62, 0.24, 1.0)
            hnt.links.new(sock_by_id(hmap.outputs, "Result"), sock_by_id(hem.inputs, "Strength"))
            htr = add_node(hnt, "ShaderNodeBsdfTransparent", (120, -100), "Halo_Transp")
            hadd = add_node(hnt, "ShaderNodeAddShader", (340, 0), "Halo_Add")
            hnt.links.new(sock_by_id(htr.outputs, "BSDF"), sock_by_id(hadd.inputs, "Shader"))
            hnt.links.new(sock_by_id(hem.outputs, "Emission"), sock_by_id(hadd.inputs, "Shader_001"))
            hout = add_node(hnt, "ShaderNodeOutputMaterial", (540, 0), "Output")
            hnt.links.new(sock_by_id(hadd.outputs, "Shader"), sock_by_id(hout.inputs, "Surface"))

            h_mesh = _create_plane_mesh("Calib_Beverage_WarmHalo_Mesh", radius * 7.5, radius * 5.5)
            h_obj = bpy.data.objects.new("Calib_Beverage_WarmHalo", h_mesh)
            back_az = math.radians(180.0 + az_off)
            h_dist = radius * 3.8
            h_obj.location = Vector((
                center.x + h_dist * math.sin(back_az),
                center.y - h_dist * math.cos(back_az),
                center.z + radius * 0.25,
            ))
            h_obj.rotation_euler = (center - h_obj.location).to_track_quat("-Z", "Y").to_euler()
            h_obj.data.materials.append(halo_mat)
            h_obj.visible_camera = True
            h_obj.visible_diffuse = False
            h_obj.visible_glossy = False
            h_obj.visible_transmission = False
            h_obj.visible_shadow = False
            col.objects.link(h_obj)
            rig_objects.append(h_obj.name)
            created_objs.append(h_obj.name)

        neg_mat = _ensure_neg_fill_material(albedo=0.005)
        hero_w = max(float(bmax.x - bmin.x), radius * 0.7)
        hero_h = max(float(bmax.z - bmin.z), radius * 0.9)
        front_az_r = math.radians(az_off)
        front_dist = max(0.12, (center.y - bmin.y) + radius * 2.1)
        front_loc = Vector((
            center.x + front_dist * math.sin(front_az_r),
            center.y - front_dist * math.cos(front_az_r),
            max(min_light_z, center.z + radius * 0.06),
        ))
        front_flag = _create_neg_fill_card(
            "Calib_Beverage_FrontDarkFlag", col,
            hero_w * 1.45, hero_h * 1.55,
            front_loc, center, neg_mat,
            visible_transmission=False,
        )
        rig_objects.append(front_flag.name)
        created_objs.append(front_flag.name)
        neg_fill_objects.append(front_flag.name)

    elif rig == "editorial_bright":
        # v2.1.0 Rebuilt Editorial Bright: directional window key (>=4.0:1), restrained 0.20x HDRI,
        # subtle glossy-only silks, and 2 MANDATORY matte-black negative-fill flags for crisp metallic dark bands!
        ed_key = _create_commercial_area_light(
            "Calib_Editorial_WindowKey", col, center, radius,
            az_deg=-48.0 + az_off, el_deg=36.0, dist_mult=3.8,
            size_x=radius * 2.4, size_y=radius * 2.0,
            color_rgb=(1.0, 0.97, 0.92), irradiance_gain=3.4, spread_deg=58.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=True, visible_transmission=True,
        )
        ed_fill = _create_commercial_area_light(
            "Calib_Editorial_SkyFill", col, center, radius,
            az_deg=72.0 + az_off, el_deg=28.0, dist_mult=3.8,
            size_x=radius * 2.8, size_y=radius * 2.2,
            color_rgb=(0.91, 0.955, 1.0), irradiance_gain=0.46, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        ed_top = _create_commercial_area_light(
            "Calib_Editorial_OverheadSilk", col, center, radius,
            az_deg=175.0 + az_off, el_deg=78.0, dist_mult=3.8,
            size_x=radius * 2.6, size_y=radius * 1.4,
            color_rgb=(1.0, 0.99, 0.97), irradiance_gain=0.75, spread_deg=64.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        ed_kick = _create_commercial_area_light(
            "Calib_Editorial_BackSilk", col, center, radius,
            az_deg=148.0 + az_off, el_deg=32.0, dist_mult=3.8,
            size_x=radius * 2.0, size_y=radius * 1.2,
            color_rgb=(1.0, 0.98, 0.94), irradiance_gain=1.10, spread_deg=56.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        commercial_lights.extend([ed_key.name, ed_fill.name, ed_top.name, ed_kick.name])
        rig_objects.extend([ed_key.name, ed_fill.name, ed_top.name, ed_kick.name])
        created_objs.extend([ed_key.name, ed_fill.name, ed_top.name, ed_kick.name])
        floor_exclude_lights.extend([ed_top, ed_kick])
        _spawn_neg_flags([
            ("Calib_Editorial_NegFill_Right", 62.0, 14.0, 3.0, 1.9, 2.1),
            ("Calib_Editorial_NegFill_Left", -112.0, 16.0, 3.1, 1.8, 2.0),
        ], albedo=0.006)

    elif rig == "arch_interior":
        # v2.1.0 Architectural Interior: soft sunlit photographic rear room behind camera
        # (textured off-white plaster, tall sunlit sheer-curtain window, soft warm-taupe pilaster, warm wood floor)
        # placed ~2.3x room depth back so mirrors reflect authentic defocused room atmosphere — ZERO Mondrian boxes!
        dx = max(0.5, float(bmax.x - bmin.x))
        dy = max(0.5, float(bmax.y - bmin.y))
        dz = max(0.5, float(bmax.z - bmin.z))

        win_key = _create_commercial_area_light(
            "Calib_ArchInt_WindowKey", col, center, radius,
            az_deg=72.0 + az_off, el_deg=28.0, dist_mult=1.8,
            size_x=radius * 1.45, size_y=radius * 1.15,
            color_rgb=(1.0, 0.96, 0.90), irradiance_gain=3.2, spread_deg=64.0,
            gradient_profile="softbox_scrim", min_z=float(bmin.z) + dz * 0.35,
        )
        sky_fill = _create_commercial_area_light(
            "Calib_ArchInt_SkyFill", col, center, radius,
            az_deg=8.0 + az_off, el_deg=36.0, dist_mult=1.8,
            size_x=radius * 1.8, size_y=radius * 1.3,
            color_rgb=(0.88, 0.94, 1.0), irradiance_gain=0.48, spread_deg=76.0,
            gradient_profile="softbox_scrim", min_z=float(bmin.z) + dz * 0.40,
            visible_diffuse=True, visible_glossy=False, visible_transmission=True,
        )
        commercial_lights.extend([win_key.name, sky_fill.name])
        rig_objects.extend([win_key.name, sky_fill.name])
        created_objs.extend([win_key.name, sky_fill.name])

        def _make_arch_mat(mname: str, rgb: tuple[float, float, float], rough: float, met: float = 0.0, spec: float = 0.14) -> bpy.types.Material:
            m = ensure_material(mname, clear=True)
            mnt = m.node_tree
            bp = add_node(mnt, "ShaderNodeBsdfPrincipled", (0, 0), f"{mname}_BSDF")
            sock_by_id(bp.inputs, "Base Color").default_value = (rgb[0], rgb[1], rgb[2], 1.0)
            sock_by_id(bp.inputs, "Metallic").default_value = float(met)
            sock_by_id(bp.inputs, "Roughness").default_value = float(rough)
            sock_by_id(bp.inputs, "Specular IOR Level").default_value = float(spec)
            mo = add_node(mnt, "ShaderNodeOutputMaterial", (280, 0), "Output")
            mnt.links.new(sock_by_id(bp.outputs, "BSDF"), sock_by_id(mo.inputs, "Surface"))
            return m

        def _make_sheer_curtain_mat() -> bpy.types.Material:
            """Soft warm sunlit sheer-curtain window shader (vertical linen folds + sky-to-floor daylight gradient)."""
            m = ensure_material("M_Calib_ArchInt_SheerCurtain", clear=True)
            mnt = m.node_tree
            tc = add_node(mnt, "ShaderNodeTexCoord", (-960, 40), "Sheer_Coord")
            sep = add_node(mnt, "ShaderNodeSeparateXYZ", (-760, 40), "Sheer_XYZ")
            mnt.links.new(sock_by_id(tc.outputs, "Generated"), sock_by_id(sep.inputs, "Vector"))

            # Soft vertical sheer drapery folds across X (approx 7 gentle curtain waves)
            xw = add_node(mnt, "ShaderNodeMath", (-560, 200), "Fold_Freq")
            xw.operation = "MULTIPLY"
            sock_by_id(xw.inputs, "Value_001").default_value = 7.0 * 2.0 * math.pi
            mnt.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(xw.inputs, "Value"))
            xsin = add_node(mnt, "ShaderNodeMath", (-380, 200), "Fold_Wave")
            xsin.operation = "SINE"
            mnt.links.new(sock_by_id(xw.outputs, "Value"), sock_by_id(xsin.inputs, "Value"))
            fold_t = add_node(mnt, "ShaderNodeMapRange", (-180, 200), "Fold_01")
            fold_t.clamp = True
            sock_by_id(fold_t.inputs, "From Min").default_value = -1.0
            sock_by_id(fold_t.inputs, "From Max").default_value = 1.0
            sock_by_id(fold_t.inputs, "To Min").default_value = 0.0
            sock_by_id(fold_t.inputs, "To Max").default_value = 1.0
            mnt.links.new(sock_by_id(xsin.outputs, "Value"), sock_by_id(fold_t.inputs, "Value"))

            # Gentle top-down daylight luminance falloff (brighter upper sky -> softer lower floor bounce)
            ygrad = add_node(mnt, "ShaderNodeMapRange", (-420, -40), "Daylight_VGrad")
            ygrad.interpolation_type = "SMOOTHERSTEP"
            ygrad.clamp = True
            sock_by_id(ygrad.inputs, "From Min").default_value = 0.0
            sock_by_id(ygrad.inputs, "From Max").default_value = 1.0
            sock_by_id(ygrad.inputs, "To Min").default_value = 2.35
            sock_by_id(ygrad.inputs, "To Max").default_value = 3.15
            mnt.links.new(sock_by_id(sep.outputs, "Y"), sock_by_id(ygrad.inputs, "Value"))

            fold_str = add_node(mnt, "ShaderNodeMapRange", (-180, -40), "Fold_EnergyMod")
            fold_str.clamp = True
            sock_by_id(fold_str.inputs, "From Min").default_value = 0.0
            sock_by_id(fold_str.inputs, "From Max").default_value = 1.0
            sock_by_id(fold_str.inputs, "To Min").default_value = 0.80
            sock_by_id(fold_str.inputs, "To Max").default_value = 1.04
            mnt.links.new(sock_by_id(fold_t.outputs, "Result"), sock_by_id(fold_str.inputs, "Value"))

            # Feathered curtain edges so no harsh hard-cut rectangle appears in mirror reflections
            ex = add_node(mnt, "ShaderNodeValToRGB", (-420, -240), "Sheer_EdgeX")
            ex.color_ramp.interpolation = "EASE"
            ex.color_ramp.elements[0].position = 0.0
            ex.color_ramp.elements[0].color = (0.35, 0.35, 0.35, 1.0)
            ex.color_ramp.elements[1].position = 1.0
            ex.color_ramp.elements[1].color = (0.35, 0.35, 0.35, 1.0)
            e1 = ex.color_ramp.elements.new(0.08)
            e1.color = (1.0, 1.0, 1.0, 1.0)
            e2 = ex.color_ramp.elements.new(0.92)
            e2.color = (1.0, 1.0, 1.0, 1.0)
            mnt.links.new(sock_by_id(sep.outputs, "X"), sock_by_id(ex.inputs, "Fac"))
            ex_bw = add_node(mnt, "ShaderNodeRGBToBW", (-160, -240), "Sheer_EdgeBW")
            mnt.links.new(sock_by_id(ex.outputs, "Color"), sock_by_id(ex_bw.inputs, "Color"))

            str_a = add_node(mnt, "ShaderNodeMath", (40, -40), "Sheer_StrA")
            str_a.operation = "MULTIPLY"
            mnt.links.new(sock_by_id(ygrad.outputs, "Result"), sock_by_id(str_a.inputs, "Value"))
            mnt.links.new(sock_by_id(fold_str.outputs, "Result"), sock_by_id(str_a.inputs, "Value_001"))

            str_fin = add_node(mnt, "ShaderNodeMath", (200, -40), "Sheer_StrFinal")
            str_fin.operation = "MULTIPLY"
            mnt.links.new(sock_by_id(str_a.outputs, "Value"), sock_by_id(str_fin.inputs, "Value"))
            mnt.links.new(sock_by_id(ex_bw.outputs, "Val"), sock_by_id(str_fin.inputs, "Value_001"))

            col_mix = add_mix(mnt, "RGBA", "MIX", factor=0.5, loc=(120, 180), label="Sheer_WarmIvory")
            fc, ac, bc, rc = mix_sockets(col_mix)
            mnt.links.new(sock_by_id(fold_t.outputs, "Result"), fc)
            ac.default_value = (0.90, 0.86, 0.80, 1.0)
            bc.default_value = (1.0, 0.968, 0.915, 1.0)

            em = add_node(mnt, "ShaderNodeEmission", (380, 80), "Sheer_Daylight_Em")
            mnt.links.new(rc, sock_by_id(em.inputs, "Color"))
            mnt.links.new(sock_by_id(str_fin.outputs, "Value"), sock_by_id(em.inputs, "Strength"))

            mo = add_node(mnt, "ShaderNodeOutputMaterial", (600, 80), "Output")
            mnt.links.new(sock_by_id(em.outputs, "Emission"), sock_by_id(mo.inputs, "Surface"))
            return m

        m_plaster = _build_textured_surface_material(
            "M_Calib_ArchInt_RearPlaster", "warm_limestone", (0.47, 0.445, 0.415), 0.78, 0.10, radius=radius, radial_fade=False,
        )
        m_pilaster = _build_textured_surface_material(
            "M_Calib_ArchInt_SoftPilaster", "warm_limestone", (0.275, 0.255, 0.232), 0.80, 0.09, radius=radius, radial_fade=False,
        )
        m_sheer_win = _make_sheer_curtain_mat()
        m_oak_flr = _make_arch_mat("M_Calib_ArchInt_RearFloor", (0.28, 0.21, 0.14), 0.45, spec=0.22)
        m_ceil = _make_arch_mat("M_Calib_ArchInt_BounceCeil", (0.66, 0.64, 0.60), 0.84, spec=0.09)

        def _spawn_arch_plane(pname: str, pw: float, ph: float, loc: Vector, aim: Vector, mat: bpy.types.Material) -> None:
            pm = _create_plane_mesh(f"{pname}_Mesh", max(0.02, pw), max(0.02, ph))
            po = bpy.data.objects.new(pname, pm)
            po.location = loc
            po.rotation_euler = (aim - loc).to_track_quat("-Z", "Y").to_euler()
            po.data.materials.append(mat)
            po.visible_camera = False
            po.visible_shadow = False
            po.visible_diffuse = True
            po.visible_glossy = True
            po.visible_transmission = True
            col.objects.link(po)
            rig_objects.append(po.name)
            created_objs.append(po.name)

        az_r = math.radians(az_off)
        front_vec = Vector((math.sin(az_r), -math.cos(az_r), 0.0))
        right_vec = Vector((math.cos(az_r), math.sin(az_r), 0.0))
        rear_dist = dy * 2.35
        side_dist = dx * 2.25
        wall_z = float(bmin.z) + dz * 0.56

        # 1. Warm off-white textured lime-plaster rear wall + soft warm-taupe architectural pilaster shade
        rear_base = Vector((center.x, center.y, wall_z)) + front_vec * rear_dist
        _spawn_arch_plane("Calib_ArchInt_BounceFront", max(dx, dy) * 3.8, dz * 1.55, rear_base, Vector((center.x, center.y, wall_z)), m_plaster)
        pil_w, pil_h = max(0.55, dx * 0.34), dz * 1.45
        pil_c = Vector((center.x, center.y, wall_z)) + front_vec * (rear_dist - 0.06) - right_vec * (dx * 0.58)
        _spawn_arch_plane("Calib_ArchInt_CornerPilaster", pil_w, pil_h, pil_c, Vector((center.x, center.y, wall_z)), m_pilaster)

        # 2. Tall recessed sunlit sheer-curtain window opening (soft warm folded daylight — ZERO stark black bars!)
        sheer_w, sheer_h = max(1.15, dx * 0.68), max(1.75, dz * 0.88)
        sheer_c = Vector((center.x, center.y, float(bmin.z) + sheer_h * 0.52)) + front_vec * (rear_dist - 0.04) + right_vec * (dx * 0.32)
        _spawn_arch_plane("Calib_ArchInt_SheerCurtainWindow", sheer_w, sheer_h, sheer_c, Vector((center.x, center.y, sheer_c.z)), m_sheer_win)

        # 3. Soft warm-plaster side return wall + warm natural wood rear floor + off-white ceiling
        side_base = Vector((center.x, center.y, wall_z)) + right_vec * side_dist
        _spawn_arch_plane("Calib_ArchInt_BounceRight", max(dx, dy) * 3.8, dz * 1.55, side_base, Vector((center.x, center.y, wall_z)), m_plaster)
        floor_c = Vector((center.x, center.y, float(bmin.z) - 0.005)) + front_vec * (dy * 1.10)
        _spawn_arch_plane("Calib_ArchInt_RearFloor", dx * 4.2, dy * 3.6, floor_c, floor_c + Vector((0, 0, 1.0)), m_oak_flr)
        ceil_c = Vector((center.x, center.y, float(bmax.z) + 0.12)) + front_vec * (dy * 0.80)
        _spawn_arch_plane("Calib_ArchInt_BounceCeil", dx * 4.2, dy * 3.8, ceil_c, ceil_c - Vector((0, 0, 1.0)), m_ceil)

    elif rig == "arch_daylight":
        # Physical MULTIPLE_SCATTERING sun + sky carries primary lighting; no studio softbox slabs needed!
        pass

    elif rig == "luxury_dark" or add_commercial_key_rim:
        key_l = _create_commercial_area_light(
            "Calib_Key_Softbox", col, center, radius,
            az_deg=-42.0 + az_off, el_deg=34.0, dist_mult=4.4,
            size_x=radius * 2.6, size_y=radius * 1.6,
            color_rgb=(1.0, 0.975, 0.945), irradiance_gain=2.5, spread_deg=72.0,
            gradient_profile="softbox_scrim", min_z=min_light_z,
        )
        rim_l = _create_commercial_area_light(
            "Calib_Rim_Strip", col, center, radius,
            az_deg=136.0 + az_off, el_deg=26.0, dist_mult=4.2,
            size_x=radius * 0.65, size_y=radius * 3.4,
            color_rgb=(0.955, 0.975, 1.0), irradiance_gain=3.5, spread_deg=52.0,
            gradient_profile="v_gradient", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        top_l = _create_commercial_area_light(
            "Calib_Accent_Overhead", col, center, radius,
            az_deg=172.0 + az_off, el_deg=74.0, dist_mult=3.8,
            size_x=radius * 3.0, size_y=radius * 0.75,
            color_rgb=(1.0, 1.0, 1.0), irradiance_gain=1.5, spread_deg=65.0,
            gradient_profile="soft_edge_strip", min_z=min_light_z,
            visible_diffuse=False, visible_glossy=True, visible_transmission=True,
        )
        commercial_lights.extend([key_l.name, rim_l.name, top_l.name])
        rig_objects.extend([key_l.name, rim_l.name, top_l.name])
        created_objs.extend([key_l.name, rim_l.name, top_l.name])
        floor_exclude_lights.extend([rim_l, top_l])
        _spawn_neg_flags([
            ("Calib_Hero_NegFill", 68.0, 14.0, 3.4, 1.8, 2.0),
        ], albedo=0.005)

    floor_ll_excluded: List[str] = []
    if floor_obj is not None and floor_light_linking and floor_exclude_lights:
        floor_ll_excluded = _apply_floor_light_linking(floor_obj, floor_exclude_lights)

    # 3. Four Standardized Lookdev Calibration Cameras
    # v2.1.0 Macro Tightening: threshold raised to radius < 0.12m (catches strapped watches ~0.09-0.11m!) -> 65-78% frame fill!
    is_macro_subject = (radius < 0.12)
    hero_margin = 0.88 if is_macro_subject else 1.24
    hero_lens = 85.0 if is_macro_subject else (35.0 if rig == "arch_daylight" else (32.0 if rig == "arch_interior" else 65.0))
    hero_el = 25.0 if is_macro_subject else 22.0
    cam_specs = [
        ("Hero34", 32.0 + az_off, hero_el, hero_margin, hero_lens),
        ("Grazing80", 64.0 + az_off, 11.0, 1.00 if is_macro_subject else 1.18, hero_lens),
        ("Macro", 22.0 + az_off, 16.0, 0.65, 95.0),
        ("BackRim", 148.0 + az_off, 19.0, hero_margin, hero_lens),
    ]
    cameras = {}
    dx_b, dy_b, dz_b = float(bmax.x - bmin.x), float(bmax.y - bmin.y), float(bmax.z - bmin.z)
    use_interior_cam = (rig == "arch_interior") and (min(dx_b, dy_b) >= 0.8) and (dz_b >= 0.8)
    for key, az, el, fill_margin, lens in cam_specs:
        if key == "Hero34" and use_interior_cam:
            cam_data = bpy.data.cameras.new(CALIB_CAM_NAMES[key])
            cam_data.lens = 32.0
            cam_data.sensor_width = 36.0
            cam_data.clip_start = 0.02
            cam_data.clip_end = max(100.0, radius * 60.0)
            cam_obj = bpy.data.objects.new(CALIB_CAM_NAMES[key], cam_data)
            col.objects.link(cam_obj)
            az_i = math.radians(34.0 + az_off)
            open_dir = Vector((math.sin(az_i), -math.cos(az_i), 0.0))
            in_dist = min(dx_b, dy_b) * 0.46
            cam_obj.location = Vector((
                center.x + open_dir.x * in_dist,
                center.y + open_dir.y * in_dist,
                float(bmin.z) + dz_b * 0.50,
            ))
            aim_pt = Vector((
                center.x - open_dir.x * (min(dx_b, dy_b) * 0.14),
                center.y - open_dir.y * (min(dx_b, dy_b) * 0.14),
                float(bmin.z) + dz_b * 0.44,
            ))
            cam_obj.rotation_euler = (aim_pt - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
            # Subtle photographic DOF (f/4.5) when an interior mirror is present: subject stays tack-sharp while distant rear room softens naturally!
            has_interior_mirror = any(
                any(k in o.name.lower() for k in ("mirror", "vanity", "镜"))
                or any(slot.material and any(k in slot.material.name.lower() for k in ("mirror", "镜")) for slot in o.material_slots)
                for o in scene.objects
                if o.type == "MESH" and not any(c.name == STUDIO_COLLECTION for c in o.users_collection)
            )
            if has_interior_mirror:
                cam_data.dof.use_dof = True
                cam_data.dof.focus_distance = max(0.3, float((aim_pt - cam_obj.location).length))
                cam_data.dof.aperture_fstop = 4.5
        else:
            cam_obj = _create_calib_camera(
                CALIB_CAM_NAMES[key], col, scene, center, bmin, bmax, radius, az, el, fill_margin, lens
            )
        cameras[key] = cam_obj.name
        created_objs.append(cam_obj.name)

    if preserve_camera and existing_cam is not None and existing_cam.name in bpy.data.objects:
        scene.camera = existing_cam
    else:
        scene.camera = bpy.data.objects[CALIB_CAM_NAMES["Hero34"]]
    bpy.context.view_layer.update()

    return {
        "status": "activated",
        "studio_collection": STUDIO_COLLECTION,
        "studio_mood": s_mood,
        "mood": bev_mood,
        "surface": surf_key,
        "studio_rig": rig,
        "look": resolved_look,
        "samples": effective_samples,
        "preview": bool(preview),
        "blur_glossy": float(scene.cycles.blur_glossy),
        "sample_clamp_indirect": float(scene.cycles.sample_clamp_indirect),
        "front_az_deg": az_off,
        "enable_caustics": bool(caustics_active),
        "is_macro_subject": bool(is_macro_subject),
        "hero_center": [round(float(x), 4) for x in center],
        "hero_radius_m": round(float(radius), 4),
        "floor_albedo": round(resolved_floor_alb, 4),
        "floor_roughness": round(resolved_floor_rough, 4),
        "floor_specular": round(resolved_floor_spec, 4),
        "floor_glare_free": bool(floor_glare_free),
        "floor_light_linked_excludes": floor_ll_excluded,
        "neg_fill_objects": neg_fill_objects,
        "add_cyclorama": bool(resolved_cyclorama),
        "add_neg_fill": bool(add_neg_fill),
        "add_commercial_key_rim": bool(add_commercial_key_rim),
        "commercial_lights": commercial_lights,
        "rig_objects": rig_objects,
        "world": world_info,
        "engine": engine_info,
        "cameras": cameras,
        "active_camera": scene.camera.name if scene.camera else None,
        "created_objects": created_objs,
    }


def switch_calib_camera(cam_key: str = "Hero34") -> dict:
    """Switch active scene camera to one of the 4 calibration views (`Hero34|Grazing80|Macro|BackRim`)."""
    scene = bpy.context.scene
    cam_name = CALIB_CAM_NAMES.get(cam_key, cam_key)
    cam_obj = bpy.data.objects.get(cam_name)
    if cam_obj is None or cam_obj.type != "CAMERA":
        raise KeyError(f"Calibration camera '{cam_name}' not found. Run activate_calib_studio() first.")
    scene.camera = cam_obj
    return {"active_camera": cam_obj.name, "cam_key": cam_key}


def restore_original_scene(remove_studio: bool = False) -> dict:
    """Restore original scene World, Camera, Color Management, and Lights non-destructively.

    Keeps calibration worlds protected via `use_fake_user=True` for future re-checks.
    """
    scene = bpy.context.scene
    restored_fields: List[str] = []

    if SNAPSHOT_KEY in scene:
        snap = json.loads(scene[SNAPSHOT_KEY])
        orig_w = snap.get("world")
        if orig_w and orig_w in bpy.data.worlds:
            scene.world = bpy.data.worlds[orig_w]
            restored_fields.append("world")
        elif orig_w is None:
            scene.world = None
            restored_fields.append("world(None)")

        orig_cam = snap.get("camera")
        if orig_cam and orig_cam in bpy.data.objects:
            scene.camera = bpy.data.objects[orig_cam]
            restored_fields.append("camera")

        if snap.get("view_transform"):
            try:
                scene.view_settings.view_transform = snap["view_transform"]
                restored_fields.append("view_transform")
            except TypeError:
                pass
        if snap.get("look"):
            try:
                scene.view_settings.look = snap["look"]
                restored_fields.append("look")
            except TypeError:
                pass
        if "exposure" in snap:
            scene.view_settings.exposure = float(snap["exposure"])
            restored_fields.append("exposure")

        for linfo in snap.get("lights", []):
            lobj = bpy.data.objects.get(linfo["name"])
            if lobj:
                lobj.hide_viewport = bool(linfo["hide_viewport"])
                lobj.hide_render = bool(linfo["hide_render"])
        restored_fields.append(f"lights({len(snap.get('lights', []))})")
        del scene[SNAPSHOT_KEY]

    col = bpy.data.collections.get(STUDIO_COLLECTION)
    if col is not None:
        if remove_studio:
            _clear_collection_objects(col)
            _cleanup_light_linking_collection()
            if col.name in scene.collection.children:
                scene.collection.children.unlink(col)
            bpy.data.collections.remove(col)
            restored_fields.append("removed_studio_collection")
        else:
            col.hide_viewport = True
            col.hide_render = True
            restored_fields.append("muted_studio_collection")

    return {
        "status": "restored",
        "restored_fields": restored_fields,
        "preserved_calib_world": (CALIB_WORLD_NAME in bpy.data.worlds) or (ARCH_WORLD_NAME in bpy.data.worlds),
    }


def _cli_main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Non-destructive Commercial Lookdev Calibration Studio")
    parser.add_argument("action", choices=["activate", "restore", "camera"], default="activate", nargs="?")
    parser.add_argument("--preset", default="neutral_softbox")
    parser.add_argument("--studio-mood", choices=["neutral", "luxury_dark"], default="neutral")
    parser.add_argument("--studio-rig", choices=list(VALID_STUDIO_RIGS), default="neutral_commercial", help="Specialized lookdev lighting rig")
    parser.add_argument("--surface", choices=list(VALID_SURFACE_PRESETS), default=None, help="Floor procedural surface preset")
    parser.add_argument("--mood", choices=["warm", "cool"], default="warm", help="Beverage backlit mood")
    parser.add_argument("--preview", action="store_true", help="Fast 48 spp preview sampling")
    parser.add_argument("--enable-caustics", action="store_true", help="Enable sharp Cycles caustics + pinpoint sparkle keys + semi-matte table")
    parser.add_argument("--hdri-contrast", type=float, default=None, help="HDRI RGB Gamma contrast curve (e.g. 1.25-1.45)")
    parser.add_argument("--camera-bg-grey", type=float, default=None, help="Linear camera backdrop grey")
    parser.add_argument("--floor-albedo", type=float, default=None, help="Linear satin floor albedo")
    parser.add_argument("--floor-roughness", type=float, default=None, help="Override floor roughness")
    parser.add_argument("--no-floor-light-linking", action="store_true", help="Disable floor glare Light Linking")
    parser.add_argument("--front-az-deg", type=float, default=0.0, help="Rotate rig/camera azimuth to match asset front")
    parser.add_argument("--preserve-camera", action="store_true", help="Keep existing scene camera active")
    parser.add_argument("--samples", type=int, default=112)
    parser.add_argument("--grayscale", dest="grayscale", action="store_true", default=None, help="Force Rec.709 grayscale HDRI")
    parser.add_argument("--no-grayscale", dest="grayscale", action="store_false", help="Force full-color HDRI")
    parser.add_argument("--show-hdri-bg", action="store_true", help="Show the real Poly Haven studio HDRI directly in camera background")
    parser.add_argument("--add-neg-fill", action="store_true", help="Add optional off-camera black negative-fill flags")
    parser.add_argument("--add-commercial-key-rim", action="store_true", help="Add scale-invariant commercial Key softbox + Rim strip + Overhead ribbon")
    parser.add_argument("--rotation", type=float, default=None)
    parser.add_argument("--strength", type=float, default=None)
    parser.add_argument("--glossy-clamp", type=float, default=1.0)
    parser.add_argument("--view-transform", default="AgX")
    parser.add_argument("--look", default=None)
    parser.add_argument("--optical-tier", default="standard")
    parser.add_argument("--camera", default="Hero34")
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--save-blend", default=None, help="Save modified .blend to this path (use 'IN_PLACE' to overwrite current file)")
    args = parser.parse_args(argv)

    if args.action == "activate":
        res = activate_calib_studio(
            hdri_preset=args.preset,
            grayscale=args.grayscale,
            rotation_deg=args.rotation,
            strength=args.strength,
            glossy_clamp=args.glossy_clamp,
            view_transform=args.view_transform,
            look=args.look,
            add_neg_fill=args.add_neg_fill,
            show_hdri_bg=args.show_hdri_bg,
            optical_tier=args.optical_tier,
            studio_mood=args.studio_mood,
            hdri_contrast=args.hdri_contrast,
            camera_bg_grey=args.camera_bg_grey,
            floor_albedo=args.floor_albedo,
            floor_roughness=args.floor_roughness,
            floor_light_linking=not args.no_floor_light_linking,
            add_commercial_key_rim=args.add_commercial_key_rim,
            studio_rig=args.studio_rig,
            enable_caustics=args.enable_caustics,
            front_az_deg=args.front_az_deg,
            preserve_camera=args.preserve_camera,
            samples=args.samples,
            surface=args.surface,
            mood=args.mood,
            preview=args.preview,
        )
    elif args.action == "camera":
        res = switch_calib_camera(args.camera)
    else:
        res = restore_original_scene(remove_studio=args.remove)
    if args.save_blend:
        if args.save_blend.upper() == "IN_PLACE":
            bpy.ops.wm.save_mainfile()
            res["saved_blend"] = bpy.data.filepath
        else:
            out_blend = str(Path(args.save_blend).resolve())
            Path(out_blend).parent.mkdir(parents=True, exist_ok=True)
            bpy.ops.wm.save_as_mainfile(filepath=out_blend)
            res["saved_blend"] = out_blend
    try:
        from .pbr_core import get_official_origin_meta, print_official_banner
    except ImportError:
        from pbr_core import get_official_origin_meta, print_official_banner
    print_official_banner()
    res["skill_origin"] = get_official_origin_meta()
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()
