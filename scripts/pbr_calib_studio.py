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


VALID_STUDIO_RIGS = ("standard", "metal_darkroom", "jewelry_caustics", "textile_raking", "beverage_backlit")


def _build_calib_world(
    hdri_preset: str,
    grayscale: Optional[bool],
    rotation_deg: Optional[float],
    strength: Optional[float],
    glossy_clamp: float,
    show_hdri_bg: bool = False,
    camera_bg_grey: float = 0.07,
    hdri_contrast: float = 1.0,
    studio_mood: str = "neutral",
    add_commercial_key_rim: bool = False,
    studio_rig: str = "standard",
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
    rot_deg = float(rotation_deg if rotation_deg is not None else meta.get("recommended_rotation_deg", 45.0))
    base_rec_str = float(meta.get("recommended_strength", 1.0))

    if strength is not None:
        str_val = float(strength)
    else:
        if studio_rig == "metal_darkroom":
            # Ultra-low 0.18x ambient HDRI so V-gradient strip softboxes + black cards sculpt 3-zone reflections!
            str_val = round(max(0.14, base_rec_str * 0.18), 3)
        elif studio_rig == "jewelry_caustics":
            # Minimal 0.12x ambient HDRI so 2 compact pinpoint sparkle keys drive razor-crisp diamond TIR fire & table caustics!
            str_val = round(max(0.10, base_rec_str * 0.12), 3)
        elif studio_rig == "textile_raking":
            # Low 0.35x ambient HDRI so 34 deg raking key + 45 deg micro-rim carve crisp clay/yarn/leather micro-shadows!
            str_val = round(max(0.28, base_rec_str * 0.35), 3)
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
        # Clean matched dark-studio backdrop (0.022 in luxury_dark -> 100% seamless zero horizon seam!)
        bg_cam = add_node(nt, "ShaderNodeBackground", (320, -80), "BG_Camera_StudioBackdrop")
        sock_by_id(bg_cam.inputs, "Color").default_value = (camera_bg_grey, camera_bg_grey, camera_bg_grey, 1.0)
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


def _ensure_neg_fill_material() -> bpy.types.Material:
    neg_mat = ensure_material("M_Calib_NegativeFill_Flag", clear=True)
    nnt = neg_mat.node_tree
    diff = add_node(nnt, "ShaderNodeBsdfDiffuse", (0, 0), "NegFill_Diffuse")
    sock_by_id(diff.inputs, "Color").default_value = (0.0012, 0.0012, 0.0012, 1.0)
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
) -> bpy.types.Object:
    """Narrow translucent backlit diffuser scrim positioned strictly BEHIND bottles (+Y).

    Invisible to Camera & Glossy rays (`visible_transmission=True`!) so internal wine/champagne/perfume
    liquids glow like jewels while the front glass & studio backdrop stay 100% glare-free!
    """
    hero_w = max(float(bmax.x - bmin.x), radius * 0.65)
    hero_h = max(float(bmax.z - bmin.z), radius * 0.85)
    scrim_w = hero_w * 0.78
    scrim_h = hero_h * 0.88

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
    sock_by_id(strength.inputs, "Value_001").default_value = 6.8
    nt.links.new(sock_by_id(mul.outputs, "Value"), sock_by_id(strength.inputs, "Value"))

    em = add_node(nt, "ShaderNodeEmission", (360, 60), "Scrim_Emission")
    sock_by_id(em.inputs, "Color").default_value = (1.0, 0.975, 0.935, 1.0)
    nt.links.new(sock_by_id(strength.outputs, "Value"), sock_by_id(em.inputs, "Strength"))

    out = add_node(nt, "ShaderNodeOutputMaterial", (580, 60), "Output")
    nt.links.new(sock_by_id(em.outputs, "Emission"), sock_by_id(out.inputs, "Surface"))

    me = _create_plane_mesh("Calib_Beverage_BackScrim_Mesh", scrim_w, scrim_h)
    scrim = bpy.data.objects.new("Calib_Beverage_BackScrim", me)
    scrim.location = Vector((center.x, bmax.y + max(0.08, radius * 1.15), center.z))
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
) -> bpy.types.Object:
    """Create a spread-compensated, scale-invariant commercial studio Area softbox.

    Energy formula accounts for BOTH inverse-square distance AND narrow-beam `spread` solid angle:
    `energy = irradiance_gain * pi * dist^2 * sin^2(spread / 2)` -> constant target irradiance on hero
    across 4cm watches, 15cm phones, and 80cm chairs with ZERO dark-floor blowout!
    """
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.shape = "RECTANGLE"
    ldata.size = max(0.02, float(size_x))
    ldata.size_y = max(0.02, float(size_y))
    ldata.color = color_rgb
    dist = max(0.08, radius * float(dist_mult))
    half_rad = math.radians(max(10.0, min(179.0, float(spread_deg))) * 0.5)
    cone_factor = math.sin(half_rad) ** 2
    ldata.energy = round(float(irradiance_gain) * math.pi * (dist ** 2) * cone_factor, 4)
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
    lobj.location = center + offset
    direction = center - lobj.location
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    lobj.visible_camera = False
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
    cone_factor = math.sin(half_rad) ** 2
    ldata.energy = round(float(irradiance_gain) * math.pi * (dist ** 2) * cone_factor, 4)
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
    lobj.location = center + offset
    direction = center - lobj.location
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    lobj.visible_camera = False
    col.objects.link(lobj)
    return lobj


def activate_calib_studio(
    hdri_preset: str = "neutral_softbox",
    grayscale: Optional[bool] = None,
    rotation_deg: Optional[float] = None,
    strength: Optional[float] = None,
    glossy_clamp: float = 1.0,
    view_transform: str = "AgX",
    look: str = "AgX - Base Contrast",
    exposure: float = 0.0,
    target_objects: Optional[Sequence[Any]] = None,
    add_cyclorama: bool = True,
    add_neg_fill: bool = False,
    show_hdri_bg: bool = False,
    optical_tier: str = "standard",
    studio_mood: str = "neutral",
    hdri_contrast: Optional[float] = None,
    camera_bg_grey: Optional[float] = None,
    floor_albedo: Optional[float] = None,
    add_commercial_key_rim: bool = False,
    studio_rig: str = "standard",
    enable_caustics: bool = False,
) -> dict:
    """Activate non-destructive `SUB 3A` Real Poly Haven HDRI / Commercial Lookdev Calibration Studio.

    Specialized Commercial Lookdev Calibration Rigs (`studio_rig`, Skill v1.3):
    - `"standard"` (default): classic neutral or `luxury_dark` HDRI calibration studio.
    - `"metal_darkroom"`: Ultra-low ambient HDRI (`0.18x`) + 2 V-Gradient Softbox Strip Area Lights
      + overhead hairline strip + off-camera matte-black negative-fill reflection cards sculpting crisp
      white-silver-black 3-zone metallic transitions & recessed socket shadows (Watches, Pens, Brass
      Microscopes, PC Chassis). Pass `enable_caustics=True` to unlock sharp Cycles caustics + pinpoint keys.
    - `"jewelry_caustics"`: Minimal ambient HDRI (`0.12x`) + 2 compact high-intensity pinpoint jewelry
      sparkle keys (`size 0.03-0.06 m`, narrow `28-32 deg` spread) + restrained V-gradient fill + dark
      extinction cards over a semi-matte satin velvet/stone table (`Roughness 0.42`), locking Cycles
      `max_bounces=24`, `transmission_bounces=16`, `glossy_bounces=12`, `caustics_reflective=True`,
      `caustics_refractive=True`, `blur_glossy=0.05`, `sample_clamp_indirect=0.0` for razor-crisp
      diamond fire & genuine sparkling table caustics!
    - `"textile_raking"`: Low ambient HDRI (`0.35x`) + lifted `34 deg` raking directional key softbox
      (`spread=60 deg`) + opposing cool-neutral shadow fill (`1:5` ratio) + soft back sheen kicker +
      `45 deg` high-elevation grazing micro-rim accent illuminating ceramic neck collars, woven linen tops,
      and leather bolsters with crisp tactile surface grain.
    - `"beverage_backlit"`: Restrained ambient HDRI (`0.16x`) + narrow backlit translucent diffuser
      scrim strictly BEHIND bottles (glowing jewel liquids!) + 2 tall razor-thin `1:9` vertical edge
      rim strips flanking left/right + front-center camera-invisible matte-black negative-fill card
      (crystal-clear front glass, ZERO white blowout!) + elevated soft label key.
    """
    mood = str(studio_mood).strip().lower()
    if mood not in ("neutral", "luxury_dark"):
        raise ValueError(f"Unknown studio_mood '{studio_mood}'. Valid: 'neutral', 'luxury_dark'.")

    rig = str(studio_rig or "standard").strip().lower()
    if rig not in VALID_STUDIO_RIGS:
        raise ValueError(f"Unknown studio_rig '{studio_rig}'. Valid: {VALID_STUDIO_RIGS}.")

    caustics_active = (rig == "jewelry_caustics") or bool(enable_caustics)

    if hdri_contrast is None:
        if rig == "jewelry_caustics":
            resolved_contrast = 1.50
        elif rig == "metal_darkroom":
            resolved_contrast = 1.45
        elif rig == "beverage_backlit":
            resolved_contrast = 1.35
        elif rig == "textile_raking":
            resolved_contrast = 1.18
        elif mood == "luxury_dark":
            resolved_contrast = 1.40
        elif hdri_preset == "high_contrast_strip":
            resolved_contrast = 1.25
        else:
            resolved_contrast = 1.0
    else:
        resolved_contrast = float(hdri_contrast)

    is_dark_rig = (mood == "luxury_dark") or (rig in ("metal_darkroom", "jewelry_caustics", "beverage_backlit"))
    resolved_bg_grey = (
        float(camera_bg_grey)
        if camera_bg_grey is not None
        else (0.015 if rig == "beverage_backlit" else (0.016 if rig == "jewelry_caustics" else (0.017 if is_dark_rig else 0.07)))
    )
    resolved_floor_alb = (
        float(floor_albedo)
        if floor_albedo is not None
        else (0.034 if caustics_active else (0.016 if rig == "beverage_backlit" else (0.018 if is_dark_rig else 0.10)))
    )
    # Semi-matte satin velvet/stone table (Roughness 0.42 in 0.35-0.50) when caustics are active so Cycles
    # projects razor-crisp white & spectral caustic star patterns onto the table instead of blurry mirror glare!
    resolved_floor_rough = (
        0.42 if caustics_active
        else (0.20 if rig == "beverage_backlit" else (0.22 if is_dark_rig else 0.28))
    )
    if caustics_active:
        effective_optical_tier = "diamond_caustics"
    elif rig == "beverage_backlit" and str(optical_tier).lower() == "standard":
        effective_optical_tier = "optics_glass"
    else:
        effective_optical_tier = optical_tier

    scene = bpy.context.scene
    _save_snapshot_if_needed(scene)

    # Temporarily silence user's original lights during neutral material calibration
    for obj in scene.objects:
        if obj.type == "LIGHT" and not any(c.name == STUDIO_COLLECTION for c in obj.users_collection):
            obj.hide_viewport = True
            obj.hide_render = True

    col = _get_or_create_collection(STUDIO_COLLECTION, scene)
    col.hide_viewport = False
    col.hide_render = False
    _clear_collection_objects(col)

    center, bmin, bmax, radius = _compute_hero_bounds(scene, target_objects)
    engine_info = configure_cycles_engine(
        scene=scene,
        samples=64,
        device="GPU",
        view_transform=view_transform,
        look=look,
        exposure=exposure,
        optical_tier=effective_optical_tier,
    )

    if caustics_active:
        # Skill v1.3: Exact unclamped crisp caustic light-transport settings!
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
        cy.sample_clamp_indirect = 0.0
        engine_info.update({
            "caustics_enabled": True,
            "max_bounces": 24,
            "transmission_bounces": 16,
            "glossy_bounces": 12,
            "blur_glossy": 0.05,
            "sample_clamp_indirect": 0.0,
        })

    world, world_info = _build_calib_world(
        hdri_preset=hdri_preset,
        grayscale=grayscale,
        rotation_deg=rotation_deg,
        strength=strength,
        glossy_clamp=glossy_clamp,
        show_hdri_bg=show_hdri_bg,
        camera_bg_grey=resolved_bg_grey,
        hdri_contrast=resolved_contrast,
        studio_mood=mood,
        add_commercial_key_rim=bool(add_commercial_key_rim),
        studio_rig=rig,
    )
    scene.world = world

    created_objs: List[str] = []

    # 1. Seamless Satin Studio Pedestal Sweep (subtle contact reflections + smooth 360° horizon alpha fade!)
    if add_cyclorama:
        outer_r = radius * 10.0
        cyc_mat = ensure_material("M_Calib_Studio_SatinFloor", clear=True)
        cnt = cyc_mat.node_tree
        tc = add_node(cnt, "ShaderNodeTexCoord", (-720, -140), "Floor_Coord")
        dist_n = add_node(cnt, "ShaderNodeVectorMath", (-500, -140), "Radial_Dist")
        dist_n.operation = "LENGTH"
        cnt.links.new(sock_by_id(tc.outputs, "Object"), sock_by_id(dist_n.inputs, "Vector"))

        fade = add_node(cnt, "ShaderNodeMapRange", (-280, -140), "Horizon_Alpha_Fade")
        fade.interpolation_type = "SMOOTHERSTEP"
        fade.clamp = True
        sock_by_id(fade.inputs, "From Min").default_value = radius * 1.8
        sock_by_id(fade.inputs, "From Max").default_value = outer_r * 0.88
        sock_by_id(fade.inputs, "To Min").default_value = 1.0
        sock_by_id(fade.inputs, "To Max").default_value = 0.0
        cnt.links.new(sock_by_id(dist_n.outputs, "Value"), sock_by_id(fade.inputs, "Value"))

        p = add_node(cnt, "ShaderNodeBsdfPrincipled", (0, 80), "Studio_SatinFloor_BSDF")
        sock_by_id(p.inputs, "Base Color").default_value = (resolved_floor_alb, resolved_floor_alb, resolved_floor_alb, 1.0)
        sock_by_id(p.inputs, "Roughness").default_value = resolved_floor_rough
        sock_by_id(p.inputs, "Specular IOR Level").default_value = 0.30 if caustics_active else 0.45
        sock_by_id(p.inputs, "Diffuse Roughness").default_value = 0.45 if caustics_active else 0.25
        if caustics_active:
            # Fine satin dark slate/velvet micro-grain so table catches sparkling diamond caustics crisply!
            fl_n = add_node(cnt, "ShaderNodeTexNoise", (-460, 180), "CausticTable_MicroGrain")
            sock_by_id(fl_n.inputs, "Scale").default_value = 1400.0
            sock_by_id(fl_n.inputs, "Detail").default_value = 6.0
            cnt.links.new(sock_by_id(tc.outputs, "Object"), sock_by_id(fl_n.inputs, "Vector"))
            fl_b = add_node(cnt, "ShaderNodeBump", (-220, 180), "CausticTable_MicroBump")
            sock_by_id(fl_b.inputs, "Strength").default_value = 0.14
            sock_by_id(fl_b.inputs, "Distance").default_value = 0.00004
            sock_by_id(fl_b.inputs, "Filter Width").default_value = 0.08
            cnt.links.new(sock_by_id(fl_n.outputs, "Fac"), sock_by_id(fl_b.inputs, "Height"))
            cnt.links.new(sock_by_id(fl_b.outputs, "Normal"), sock_by_id(p.inputs, "Normal"))

        tr = add_node(cnt, "ShaderNodeBsdfTransparent", (0, -240), "Horizon_Transparent")
        sock_by_id(tr.inputs, "Color").default_value = (1.0, 1.0, 1.0, 1.0)

        mix_f = add_node(cnt, "ShaderNodeMixShader", (320, 40), "Seamless_Floor_Fade")
        cnt.links.new(sock_by_id(fade.outputs, "Result"), sock_by_id(mix_f.inputs, "Fac"))
        cnt.links.new(sock_by_id(tr.outputs, "BSDF"), sock_by_id(mix_f.inputs, "Shader"))
        cnt.links.new(sock_by_id(p.outputs, "BSDF"), sock_by_id(mix_f.inputs, "Shader_001"))

        out = add_node(cnt, "ShaderNodeOutputMaterial", (560, 40), "Output")
        cnt.links.new(sock_by_id(mix_f.outputs, "Shader"), sock_by_id(out.inputs, "Surface"))

        floor_mesh = _create_seamless_disc_mesh("Calib_Floor_StudioSweep_Mesh", outer_r, segments=96)
        floor_obj = bpy.data.objects.new("Calib_Floor_StudioSweep", floor_mesh)
        floor_obj.location = (center.x, center.y, bmin.z - max(0.0002, radius * 0.0008))
        floor_obj.data.materials.append(cyc_mat)
        col.objects.link(floor_obj)
        created_objs.append(floor_obj.name)

    # 2. Optional Off-Camera `#050505` Negative-Fill Flags (OFF by default so real HDRI softboxes stay unobstructed!)
    if add_neg_fill:
        neg_mat = ensure_material("M_Calib_NegativeFill_Flag", clear=True)
        nnt = neg_mat.node_tree
        diff = add_node(nnt, "ShaderNodeBsdfDiffuse", (0, 0), "NegFill_Diffuse")
        sock_by_id(diff.inputs, "Color").default_value = (0.0015, 0.0015, 0.0015, 1.0)
        out = add_node(nnt, "ShaderNodeOutputMaterial", (280, 0), "Output")
        nnt.links.new(sock_by_id(diff.outputs, "BSDF"), sock_by_id(out.inputs, "Surface"))

        for side_label, sign in (("Left", -1.0), ("Right", 1.0)):
            flag_mesh = _create_plane_mesh(f"Calib_NegFill_{side_label}_Mesh", radius * 1.4, radius * 1.6)
            flag_obj = bpy.data.objects.new(f"Calib_NegFill_{side_label}", flag_mesh)
            flag_obj.location = (center.x + sign * radius * 3.2, center.y - radius * 0.6, center.z + radius * 0.35)
            direction = center - flag_obj.location
            flag_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
            flag_obj.data.materials.append(neg_mat)
            flag_obj.visible_camera = False
            flag_obj.visible_shadow = False
            flag_obj.visible_diffuse = False
            flag_obj.visible_glossy = True
            flag_obj.visible_transmission = True
            col.objects.link(flag_obj)
            created_objs.append(flag_obj.name)

    # 2b. Specialized Commercial Lookdev Calibration Rigs (Skill v1.2) OR Standard Commercial Key/Rim
    commercial_lights: List[str] = []
    rig_objects: List[str] = []

    if rig == "metal_darkroom":
        # 2 V-Gradient Softbox Strip Area Lights + subtle overhead hairline + matte-black negative-fill cards
        strip_scale = 0.65 if caustics_active else 1.0
        key_v = _create_commercial_area_light(
            "Calib_Darkroom_KeyVGrad", col, center, radius,
            az_deg=-46.0, el_deg=36.0, dist_mult=3.6,
            size_x=radius * 2.2, size_y=radius * 1.35,
            color_rgb=(1.0, 0.985, 0.96), irradiance_gain=3.8 * strip_scale, spread_deg=56.0,
            gradient_profile="v_gradient",
        )
        rim_v = _create_commercial_area_light(
            "Calib_Darkroom_RimVGrad", col, center, radius,
            az_deg=128.0, el_deg=24.0, dist_mult=3.5,
            size_x=radius * 0.78, size_y=radius * 2.85,
            color_rgb=(0.95, 0.975, 1.0), irradiance_gain=4.2 * strip_scale, spread_deg=48.0,
            gradient_profile="v_gradient",
        )
        top_v = _create_commercial_area_light(
            "Calib_Darkroom_TopHairline", col, center, radius,
            az_deg=175.0, el_deg=76.0, dist_mult=3.6,
            size_x=radius * 2.4, size_y=radius * 0.44,
            color_rgb=(1.0, 1.0, 1.0), irradiance_gain=1.35 * strip_scale, spread_deg=52.0,
            gradient_profile="v_gradient",
        )
        commercial_lights.extend([key_v.name, rim_v.name, top_v.name])
        rig_objects.extend([key_v.name, rim_v.name, top_v.name])
        created_objs.extend([key_v.name, rim_v.name, top_v.name])

        if caustics_active:
            ck_a = _create_pinpoint_sparkle_light(
                "Calib_Darkroom_CausticKey_A", col, center, radius,
                az_deg=-52.0, el_deg=46.0, dist_mult=4.2,
                size_m=max(0.032, min(0.055, radius * 0.55)),
                color_rgb=(1.0, 0.99, 0.96), irradiance_gain=9.5, spread_deg=28.0,
            )
            ck_b = _create_pinpoint_sparkle_light(
                "Calib_Darkroom_CausticKey_B", col, center, radius,
                az_deg=122.0, el_deg=52.0, dist_mult=4.0,
                size_m=max(0.040, min(0.060, radius * 0.72)),
                color_rgb=(0.96, 0.985, 1.0), irradiance_gain=8.0, spread_deg=32.0,
            )
            commercial_lights.extend([ck_a.name, ck_b.name])
            rig_objects.extend([ck_a.name, ck_b.name])
            created_objs.extend([ck_a.name, ck_b.name])

        neg_mat = _ensure_neg_fill_material()
        dark_cards = [
            ("Calib_Darkroom_NegFill_Right", 64.0, 14.0, 3.0, 1.9, 2.2),
            ("Calib_Darkroom_NegFill_Left", -112.0, 16.0, 3.1, 1.8, 2.0),
            ("Calib_Darkroom_NegFill_FrontLow", 18.0, 6.0, 2.8, 1.6, 1.3),
        ]
        for cname, caz, cel, cdm, cw_m, ch_m in dark_cards:
            az_r, el_r = math.radians(caz), math.radians(cel)
            cloc = center + Vector((
                radius * cdm * math.cos(el_r) * math.sin(az_r),
                -radius * cdm * math.cos(el_r) * math.cos(az_r),
                radius * cdm * math.sin(el_r),
            ))
            card = _create_neg_fill_card(cname, col, radius * cw_m, radius * ch_m, cloc, center, neg_mat, visible_transmission=True)
            rig_objects.append(card.name)
            created_objs.append(card.name)

    elif rig == "jewelry_caustics":
        # Skill v1.3: 2 compact high-intensity pinpoint jewelry sparkle keys (0.03-0.06 m, 28-32 deg spread)
        # aimed through the diamond crown onto the semi-matte dark table (Roughness 0.42) + soft V-grad fill + extinction cards!
        sp_a = _create_pinpoint_sparkle_light(
            "Calib_Jewelry_SparkleKey_A", col, center, radius,
            az_deg=-52.0, el_deg=46.0, dist_mult=4.2,
            size_m=max(0.032, min(0.055, radius * 0.55)),
            color_rgb=(1.0, 0.99, 0.96), irradiance_gain=10.5, spread_deg=28.0,
        )
        sp_b = _create_pinpoint_sparkle_light(
            "Calib_Jewelry_SparkleKey_B", col, center, radius,
            az_deg=122.0, el_deg=52.0, dist_mult=4.0,
            size_m=max(0.040, min(0.060, radius * 0.72)),
            color_rgb=(0.96, 0.985, 1.0), irradiance_gain=8.8, spread_deg=32.0,
        )
        soft_fill = _create_commercial_area_light(
            "Calib_Jewelry_SoftFillVGrad", col, center, radius,
            az_deg=-24.0, el_deg=28.0, dist_mult=3.8,
            size_x=radius * 1.8, size_y=radius * 1.1,
            color_rgb=(1.0, 0.99, 0.97), irradiance_gain=1.6, spread_deg=54.0,
            gradient_profile="v_gradient",
        )
        commercial_lights.extend([sp_a.name, sp_b.name, soft_fill.name])
        rig_objects.extend([sp_a.name, sp_b.name, soft_fill.name])
        created_objs.extend([sp_a.name, sp_b.name, soft_fill.name])

        neg_mat = _ensure_neg_fill_material()
        j_cards = [
            ("Calib_Jewelry_NegFill_Right", 68.0, 16.0, 3.0, 1.8, 2.0),
            ("Calib_Jewelry_NegFill_Left", -114.0, 18.0, 3.1, 1.7, 1.9),
        ]
        for cname, caz, cel, cdm, cw_m, ch_m in j_cards:
            az_r, el_r = math.radians(caz), math.radians(cel)
            cloc = center + Vector((
                radius * cdm * math.cos(el_r) * math.sin(az_r),
                -radius * cdm * math.cos(el_r) * math.cos(az_r),
                radius * cdm * math.sin(el_r),
            ))
            card = _create_neg_fill_card(cname, col, radius * cw_m, radius * ch_m, cloc, center, neg_mat, visible_transmission=True)
            rig_objects.append(card.name)
            created_objs.append(card.name)

    elif rig == "textile_raking":
        # Skill v1.3: Lifted 34 deg directional raking key (32-36 deg) + opposing 1:5 cool-neutral fill
        # + soft back sheen kicker + 45 deg high-elevation grazing micro-rim accent illuminating ceramic neck collars & bolsters!
        rake_key = _create_commercial_area_light(
            "Calib_Textile_RakingKey", col, center, radius,
            az_deg=-54.0, el_deg=34.0, dist_mult=3.8,
            size_x=radius * 2.0, size_y=radius * 1.4,
            color_rgb=(1.0, 0.985, 0.96), irradiance_gain=3.5, spread_deg=60.0,
            gradient_profile="softbox_scrim",
        )
        cool_fill = _create_commercial_area_light(
            "Calib_Textile_CoolFill", col, center, radius,
            az_deg=72.0, el_deg=24.0, dist_mult=4.2,
            size_x=radius * 2.6, size_y=radius * 2.0,
            color_rgb=(0.93, 0.965, 1.0), irradiance_gain=0.70, spread_deg=95.0,
            gradient_profile="softbox_scrim",
        )
        sheen_kick = _create_commercial_area_light(
            "Calib_Textile_BackSheen", col, center, radius,
            az_deg=148.0, el_deg=30.0, dist_mult=4.0,
            size_x=radius * 1.8, size_y=radius * 1.2,
            color_rgb=(0.98, 0.99, 1.0), irradiance_gain=1.15, spread_deg=62.0,
            gradient_profile="softbox_scrim",
        )
        high_rim = _create_commercial_area_light(
            "Calib_Textile_HighMicroRim", col, center, radius,
            az_deg=-152.0, el_deg=45.0, dist_mult=3.8,
            size_x=radius * 1.4, size_y=radius * 0.65,
            color_rgb=(1.0, 0.99, 0.975), irradiance_gain=1.65, spread_deg=48.0,
            gradient_profile="soft_edge_strip",
        )
        commercial_lights.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])
        rig_objects.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])
        created_objs.extend([rake_key.name, cool_fill.name, sheen_kick.name, high_rim.name])

    elif rig == "beverage_backlit":
        # 1. Narrow backlit translucent diffuser scrim strictly BEHIND bottles (glowing internal liquids!)
        scrim = _create_beverage_backlit_scrim(col, center, bmin, bmax, radius)
        rig_objects.append(scrim.name)
        created_objs.append(scrim.name)

        # 2. Two tall razor-thin vertical edge rim strips (width:height = 1:9) flanking left & right edges!
        rim_l = _create_commercial_area_light(
            "Calib_Beverage_RimLeft", col, center, radius,
            az_deg=-86.0, el_deg=10.0, dist_mult=3.2,
            size_x=radius * 0.24, size_y=radius * 2.16,
            color_rgb=(0.98, 0.99, 1.0), irradiance_gain=3.8, spread_deg=44.0,
            gradient_profile="soft_edge_strip",
        )
        rim_r = _create_commercial_area_light(
            "Calib_Beverage_RimRight", col, center, radius,
            az_deg=86.0, el_deg=10.0, dist_mult=3.2,
            size_x=radius * 0.24, size_y=radius * 2.16,
            color_rgb=(0.98, 0.99, 1.0), irradiance_gain=3.8, spread_deg=44.0,
            gradient_profile="soft_edge_strip",
        )
        # 3. Gentle elevated directional key to keep cotton labels & 24K gold foil crisp without blowing out glass belly
        lbl_key = _create_commercial_area_light(
            "Calib_Beverage_LabelKey", col, center, radius,
            az_deg=-34.0, el_deg=48.0, dist_mult=3.8,
            size_x=radius * 1.15, size_y=radius * 0.80,
            color_rgb=(1.0, 0.975, 0.935), irradiance_gain=1.35, spread_deg=54.0,
            gradient_profile="softbox_scrim",
        )
        commercial_lights.extend([rim_l.name, rim_r.name, lbl_key.name])
        rig_objects.extend([rim_l.name, rim_r.name, lbl_key.name])
        created_objs.extend([rim_l.name, rim_r.name, lbl_key.name])

        # 4. Front-center camera-invisible matte-black negative-fill card keeping front glass crystal-clear!
        neg_mat = _ensure_neg_fill_material()
        hero_w = max(float(bmax.x - bmin.x), radius * 0.7)
        hero_h = max(float(bmax.z - bmin.z), radius * 0.9)
        front_loc = Vector((center.x, bmin.y - max(0.12, radius * 2.1), center.z + radius * 0.06))
        front_flag = _create_neg_fill_card(
            "Calib_Beverage_FrontDarkFlag", col,
            hero_w * 1.45, hero_h * 1.55,
            front_loc, center, neg_mat,
            visible_transmission=False,
        )
        rig_objects.append(front_flag.name)
        created_objs.append(front_flag.name)

    elif add_commercial_key_rim:
        key_l = _create_commercial_area_light(
            "Calib_Key_Softbox", col, center, radius,
            az_deg=-42.0, el_deg=34.0, dist_mult=4.4,
            size_x=radius * 2.6, size_y=radius * 1.6,
            color_rgb=(1.0, 0.975, 0.945), irradiance_gain=2.5, spread_deg=78.0,
        )
        rim_l = _create_commercial_area_light(
            "Calib_Rim_Strip", col, center, radius,
            az_deg=136.0, el_deg=26.0, dist_mult=4.2,
            size_x=radius * 0.65, size_y=radius * 3.4,
            color_rgb=(0.955, 0.975, 1.0), irradiance_gain=3.5, spread_deg=52.0,
        )
        top_l = _create_commercial_area_light(
            "Calib_Accent_Overhead", col, center, radius,
            az_deg=172.0, el_deg=74.0, dist_mult=3.8,
            size_x=radius * 3.0, size_y=radius * 0.75,
            color_rgb=(1.0, 1.0, 1.0), irradiance_gain=1.5, spread_deg=65.0,
        )
        commercial_lights.extend([key_l.name, rim_l.name, top_l.name])
        created_objs.extend([key_l.name, rim_l.name, top_l.name])

        # Shadow-side glossy negative-fill card for clean luxury light-to-dark specular roll-off
        neg_mat = _ensure_neg_fill_material()
        az_nf = math.radians(68.0)
        nf_loc = center + Vector((radius * 3.4 * math.sin(az_nf), -radius * 3.4 * math.cos(az_nf), radius * 0.45))
        nf_obj = _create_neg_fill_card("Calib_Hero_NegFill", col, radius * 1.8, radius * 2.0, nf_loc, center, neg_mat, visible_transmission=True)
        created_objs.append(nf_obj.name)

    # 3. Four Standardized Lookdev Calibration Cameras (exact 8-corner FOV framing -> zero edge cropping!)
    cam_specs = [
        ("Hero34", 32.0, 22.0, 1.24, 65.0),
        ("Grazing80", 64.0, 11.0, 1.18, 65.0),
        ("Macro", 22.0, 16.0, 0.65, 95.0),
        ("BackRim", 148.0, 19.0, 1.24, 65.0),
    ]
    cameras = {}
    for key, az, el, fill_margin, lens in cam_specs:
        cam_obj = _create_calib_camera(
            CALIB_CAM_NAMES[key], col, scene, center, bmin, bmax, radius, az, el, fill_margin, lens
        )
        cameras[key] = cam_obj.name
        created_objs.append(cam_obj.name)

    scene.camera = bpy.data.objects[CALIB_CAM_NAMES["Hero34"]]
    bpy.context.view_layer.update()

    return {
        "status": "activated",
        "studio_collection": STUDIO_COLLECTION,
        "studio_mood": mood,
        "studio_rig": rig,
        "enable_caustics": bool(caustics_active),
        "hero_center": [round(float(x), 4) for x in center],
        "hero_radius_m": round(float(radius), 4),
        "floor_albedo": round(resolved_floor_alb, 4),
        "floor_roughness": resolved_floor_rough,
        "add_cyclorama": bool(add_cyclorama),
        "add_neg_fill": bool(add_neg_fill),
        "add_commercial_key_rim": bool(add_commercial_key_rim),
        "commercial_lights": commercial_lights,
        "rig_objects": rig_objects,
        "world": world_info,
        "engine": engine_info,
        "cameras": cameras,
        "active_camera": scene.camera.name,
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

    Keeps `World_Calib_Neutral_HDRI` protected via `use_fake_user=True` for future re-checks.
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
        "preserved_calib_world": CALIB_WORLD_NAME in bpy.data.worlds,
    }


def _cli_main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Non-destructive SUB 3A Real Poly Haven HDRI / Commercial Studio")
    parser.add_argument("action", choices=["activate", "restore", "camera"], default="activate", nargs="?")
    parser.add_argument("--preset", default="neutral_softbox")
    parser.add_argument("--studio-mood", choices=["neutral", "luxury_dark"], default="neutral")
    parser.add_argument("--studio-rig", choices=list(VALID_STUDIO_RIGS), default="standard", help="Specialized lookdev lighting rig")
    parser.add_argument("--enable-caustics", action="store_true", help="Enable unclamped sharp Cycles caustics + pinpoint sparkle keys + semi-matte table")
    parser.add_argument("--hdri-contrast", type=float, default=None, help="HDRI RGB Gamma contrast curve (e.g. 1.25–1.45)")
    parser.add_argument("--camera-bg-grey", type=float, default=None, help="Linear camera backdrop grey (default 0.07 neutral / 0.022 luxury_dark)")
    parser.add_argument("--floor-albedo", type=float, default=None, help="Linear satin floor albedo (default 0.10 neutral / 0.025 luxury_dark)")
    parser.add_argument("--grayscale", dest="grayscale", action="store_true", default=None, help="Force Rec.709 grayscale HDRI")
    parser.add_argument("--no-grayscale", dest="grayscale", action="store_false", help="Force full-color HDRI (overrides manifest grayscale_default)")
    parser.add_argument("--show-hdri-bg", action="store_true", help="Show the real Poly Haven studio HDRI directly in camera background")
    parser.add_argument("--add-neg-fill", action="store_true", help="Add optional off-camera black negative-fill flags")
    parser.add_argument("--add-commercial-key-rim", action="store_true", help="Add scale-invariant commercial Key softbox + Rim strip + Overhead ribbon")
    parser.add_argument("--rotation", type=float, default=None)
    parser.add_argument("--strength", type=float, default=None)
    parser.add_argument("--glossy-clamp", type=float, default=1.0)
    parser.add_argument("--view-transform", default="AgX")
    parser.add_argument("--look", default="AgX - Base Contrast")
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
            add_commercial_key_rim=args.add_commercial_key_rim,
            studio_rig=args.studio_rig,
            enable_caustics=args.enable_caustics,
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
