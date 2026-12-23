"""Headless Blender 5.2.1 LTS integration test suite for `lizi-pbr-skill`.

Non-rendering checks by default. Append -- --with-render to opt into a small CPU render.
Run via:
    blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tests/test_blender52_skill.py

Enforces `warnings.simplefilter('error', DeprecationWarning)` so ANY deprecated `.use_nodes`
or Blender 5.2 API regression immediately fails the test!
"""

from __future__ import annotations

import importlib
import math
import sys
import warnings
from pathlib import Path

warnings.simplefilter("error", DeprecationWarning)

import bpy
from mathutils import Vector

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _reset_scene() -> tuple[bpy.types.Object, bpy.types.Object, bpy.types.Object]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 1.0

    # Create hero body cube + cylinder + shared-mesh handle pair
    bpy.ops.mesh.primitive_cube_add(size=0.24, location=(0.0, 0.0, 0.12))
    body = bpy.context.active_object
    body.name = "Hero_Body"

    bpy.ops.mesh.primitive_cylinder_add(radius=0.05, depth=0.16, location=(0.18, 0.0, 0.08))
    cyl = bpy.context.active_object
    cyl.name = "Hero_Barrel"

    shared_mesh = body.data.copy()
    shared_mesh.name = "Shared_Handle_Mesh"
    handle_a = bpy.data.objects.new("Handle_Left", shared_mesh)
    handle_a.location = (-0.22, 0.0, 0.10)
    handle_a.scale = (0.25, 0.25, 0.50)
    sc.collection.objects.link(handle_a)

    handle_b = bpy.data.objects.new("Handle_Right", shared_mesh)
    handle_b.location = (-0.34, 0.0, 0.10)
    handle_b.scale = (0.25, 0.25, 0.50)
    sc.collection.objects.link(handle_b)

    # Add an existing user camera & light to test preserve_camera + restore_studio
    cam_d = bpy.data.cameras.new("User_Orig_Cam")
    cam_o = bpy.data.objects.new("User_Orig_Cam", cam_d)
    cam_o.location = (0.0, -0.9, 0.35)
    cam_o.rotation_euler = (Vector((0, 0, 0.12)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    sc.collection.objects.link(cam_o)
    sc.camera = cam_o

    bpy.context.view_layer.update()
    return body, cyl, handle_a


def test_import_all_19_modules() -> None:
    py_stems = sorted(p.stem for p in SCRIPTS_DIR.glob("*.py") if p.stem != "__init__")
    assert len(py_stems) == 18, f"Expected 18 importable modules + __init__, got {len(py_stems)}"
    for mod in py_stems:
        importlib.import_module(mod)
    print(f"[PASS] All 19 script modules imported cleanly in Blender {bpy.app.version_string} (zero warnings).")


def test_inspect_and_fix_uv() -> None:
    import pbr_skill as pf

    body, cyl, _ = _reset_scene()
    info = pf.inspect()
    assert info["mesh_count"] == 4
    assert info["camera"] == "User_Orig_Cam"
    body_row = next(r for r in info["objects"] if r["name"] == "Hero_Body")
    assert math.isclose(body_row["part_size_m"], 0.24, abs_tol=1e-3)
    assert "view" in body_row and body_row["view"]["mm_per_px"] > 0

    orig_uv_name = body.data.uv_layers.active.name if body.data.uv_layers.active else None
    uv_res = pf.fix_uv([body, cyl], mode="auto", shading_hygiene=True)
    assert uv_res["processed"] == 2
    assert "PBR_AutoUV" in body.data.uv_layers
    if orig_uv_name:
        assert orig_uv_name in body.data.uv_layers, "Original UVMap must never be deleted!"

    # Gate 1 regression #2: mode="cylindrical" and mode="box" aliases must NOT crash!
    cyl_res = pf.fix_uv([cyl], mode="cylindrical", axis="Z", shading_hygiene=False)
    assert cyl_res["mode"] == "cylinder"
    box_res = pf.fix_uv([body], mode="box", shading_hygiene=False)
    assert box_res["mode"] == "box_pca"

    # Gate 1 regression #1: safe shading_hygiene MUST skip dense (>3000 polys), smooth, and EDGE_SPLIT meshes!
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=64, radius=0.06, location=(0.4, 0, 0.06))
    dense_sph = bpy.context.active_object
    dense_sph.name = "Dense_CAD_Part"
    assert len(dense_sph.data.polygons) > 3000

    bpy.ops.mesh.primitive_cube_add(size=0.10, location=(0.6, 0, 0.05))
    edge_split_obj = bpy.context.active_object
    edge_split_obj.name = "EdgeSplit_Part"
    edge_split_obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")

    bpy.ops.mesh.primitive_cube_add(size=0.10, location=(0.8, 0, 0.05))
    smooth_obj = bpy.context.active_object
    smooth_obj.name = "AlreadySmooth_Part"
    smooth_obj.data.polygons.foreach_set("use_smooth", [True] * len(smooth_obj.data.polygons))
    smooth_obj.data.update()

    hyg_res = pf.fix_uv([dense_sph, edge_split_obj, smooth_obj], mode="auto", shading_hygiene=True)
    for row, ob in zip(hyg_res["results"], (dense_sph, edge_split_obj, smooth_obj)):
        assert row["shading"] == "preserved_cad_or_smooth_mesh", f"Should skip hygiene on {ob.name}, got {row}"
        assert "PBR_Lookdev_Bevel" not in ob.modifiers, f"Destructive BEVEL added to {ob.name}!"
    print("[PASS] pf.inspect(), non-destructive pf.fix_uv(), mode aliases, and dense/smooth/EDGE_SPLIT safety verified.")


def _check_key_fill_and_neg_flags(rig_res: dict, key_name: str, fill_name: str, center: Vector) -> None:
    """Verify Key:Fill Watt ratio >= 4.0, on-axis Irradiance ratio >= 5.0, decoupled fill, and black neg-fill flags."""
    key_o = bpy.data.objects[key_name]
    fill_o = bpy.data.objects[fill_name]
    watt_ratio = float(key_o.data.energy) / max(1e-9, float(fill_o.data.energy))
    assert watt_ratio >= 4.0, f"{rig_res['studio_rig']} Key/Fill Watt ratio {watt_ratio:.2f} < 4.0!"

    # On-axis irradiance I ~ P / (2*pi*d^2*(1 - cos(spread/2)))
    def _on_axis_irrad(lobj: bpy.types.Object) -> float:
        d = max(0.05, (lobj.location - center).length)
        cone = max(0.025, 1.0 - math.cos(float(lobj.data.spread) * 0.5))
        return float(lobj.data.energy) / (2.0 * math.pi * (d ** 2) * cone)

    irrad_ratio = _on_axis_irrad(key_o) / max(1e-9, _on_axis_irrad(fill_o))
    assert irrad_ratio >= 5.0, f"{rig_res['studio_rig']} Key/Fill Irradiance ratio {irrad_ratio:.2f} < 5.0!"
    assert fill_o.visible_glossy is False, f"{fill_name} must have visible_glossy=False (decoupled diffuse fill)!"

    nf_names = rig_res.get("neg_fill_objects") or []
    assert len(nf_names) >= 2, f"{rig_res['studio_rig']} must have >= 2 mandatory black negative-fill flags, got {nf_names}"
    for nfn in nf_names:
        nfo = bpy.data.objects[nfn]
        assert nfo.visible_camera is False and nfo.visible_glossy is True
        diff = next(n for n in nfo.data.materials[0].node_tree.nodes if n.bl_idname == "ShaderNodeBsdfDiffuse")
        alb = max(diff.inputs["Color"].default_value[:3])
        assert alb <= 0.01, f"Neg-fill {nfn} albedo {alb} > 0.01!"


def test_all_12_studio_rigs_light_linking_and_arch() -> None:
    import pbr_skill as pf
    import pbr_calib_studio as pcs

    body, cyl, _ = _reset_scene()

    # 1. NEW #1 default neutral_commercial (samples=112, preview=True -> 48, blur_glossy=0.25, >=4.5:1 Key:Fill, 2 neg-fill flags, decoupled silks!)
    res_def = pf.studio(target_objects=[body])
    assert res_def["studio_rig"] == "neutral_commercial", f"Default rig must be neutral_commercial, got {res_def['studio_rig']}"
    assert res_def["samples"] == 112 and bpy.context.scene.cycles.samples == 112
    assert math.isclose(bpy.context.scene.cycles.blur_glossy, 0.25, abs_tol=1e-4)
    assert res_def["surface"] == "dark_slate"
    assert math.isclose(res_def["floor_albedo"], 0.013, abs_tol=1e-4)
    assert math.isclose(res_def["floor_roughness"], 0.28, abs_tol=1e-4)
    assert math.isclose(res_def["floor_specular"], 0.22, abs_tol=1e-4)
    fl_mat = bpy.data.objects["Calib_Floor_StudioSweep"].data.materials[0]
    assert any(n.name == "Surface_Radial_Vignette" for n in fl_mat.node_tree.nodes), "dark_slate must include smooth radial vignette!"
    _check_key_fill_and_neg_flags(res_def, "Calib_NC_DiffKey", "Calib_NC_DiffFill", Vector(res_def["hero_center"]))
    assert bpy.data.objects["Calib_NC_DiffKey"].visible_glossy is False
    for silk_n in ("Calib_NC_KeySilk", "Calib_NC_RimSilk", "Calib_NC_TopSilk"):
        assert bpy.data.objects[silk_n].visible_diffuse is False, f"{silk_n} must be glossy-only!"
        assert silk_n in res_def["floor_light_linked_excludes"]

    res_prev = pf.studio("neutral_commercial", target_objects=[body], preview=True, surface="clean_paper")
    assert res_prev["samples"] == 48 and bpy.context.scene.cycles.samples == 48
    assert res_prev["surface"] == "clean_paper" and math.isclose(res_prev["floor_albedo"], 0.36, abs_tol=1e-3)

    # 2. Fixed cold_warm_contour: ALL 9 contour/rim/catch strips strictly visible_diffuse=False + >=5:1 Key:Falloff + front_az_deg HDRI sync!
    res_cwc0 = pf.studio("cold_warm_contour", target_objects=[body], front_az_deg=0.0, preview=True)
    assert res_cwc0["studio_rig"] == "cold_warm_contour"
    assert len(res_cwc0["commercial_lights"]) == 11, f"Expected 11 CWC lights, got {len(res_cwc0['commercial_lights'])}"
    assert len(res_cwc0["floor_light_linked_excludes"]) == 9
    assert res_cwc0["world"]["strength"] >= 0.05
    assert res_cwc0["floor_albedo"] >= 0.015 and res_cwc0["floor_specular"] <= 0.06
    assert math.isclose(bpy.context.scene.view_settings.exposure, -0.10, abs_tol=1e-4)
    _check_key_fill_and_neg_flags(res_cwc0, "Calib_CWC_Key", "Calib_CWC_Falloff", Vector(res_cwc0["hero_center"]))
    for strip_n in (
        "Calib_CWC_CrownStrip", "Calib_CWC_BackEdge", "Calib_CWC_WarmBrassRim",
        "Calib_CWC_MotorSide", "Calib_CWC_PortraitStrip", "Calib_CWC_BezelRim",
        "Calib_CWC_BottomGlint", "Calib_CWC_WarmKicker", "Calib_CWC_GlassCatch",
    ):
        assert bpy.data.objects[strip_n].visible_diffuse is False, f"{strip_n} MUST have visible_diffuse=False!"
    rot0 = res_cwc0["world"]["rotation_deg"]

    # Test pf.exclude_lens_glare() preserves floor exclusions AND keeps Calib_CWC_GlassCatch active!
    glare_res = pf.exclude_lens_glare([cyl], keep_catchlight=True)
    assert "Calib_CWC_GlassCatch" in glare_res["kept_catchlights"]
    assert "Calib_CWC_Key" in glare_res["excluded_lights"]
    assert "Calib_CWC_WarmBrassRim" in glare_res["excluded_lights"]
    rim_ll = bpy.data.objects["Calib_CWC_WarmBrassRim"].light_linking.receiver_collection
    rim_states = {o.name: co.light_linking.link_state for o, co in zip(rim_ll.objects, rim_ll.collection_objects)}
    assert rim_states.get(cyl.name) == "EXCLUDE" and rim_states.get("Calib_Floor_StudioSweep") == "EXCLUDE"

    # Gate 1 regression: front_az_deg MUST rotate default HDRI when rotation_deg=None!
    res_md = pf.studio("metal_darkroom", target_objects=[body], front_az_deg=90.0, preview=True)
    assert res_md["studio_rig"] == "metal_darkroom"
    assert res_md["floor_roughness"] >= 0.35 and res_md["floor_specular"] <= 0.05
    assert math.isclose(res_md["world"]["rotation_deg"], rot0 + 90.0, abs_tol=1e-3)
    assert len(res_md["floor_light_linked_excludes"]) >= 2

    ll_col = bpy.data.collections.get(pcs.FLOOR_LL_COLLECTION)
    assert ll_col is not None and len(ll_col.collection_objects) == 1
    assert ll_col.collection_objects[0].light_linking.link_state == "EXCLUDE"

    for lname in res_md["commercial_lights"]:
        lobj = bpy.data.objects[lname]
        if lobj.data.node_tree and len(lobj.data.node_tree.nodes) > 0:
            col_rgb = tuple(round(c, 4) for c in lobj.data.color)
            assert col_rgb == (1.0, 1.0, 1.0), f"Double color tint bug on {lname}: ldata.color={col_rgb}"
        assert lobj.location.z >= 0.0, f"Light {lname} clipped under floor!"

    # Test pf.link_light_targets() custom INCLUDE/EXCLUDE Light Linking
    key_l = bpy.data.objects[res_md["commercial_lights"][0]]
    ll_res = pf.link_light_targets(key_l, include_objects=[body], exclude_objects=["Calib_Floor_StudioSweep"])
    assert ll_res["included"] == [body.name] and ll_res["excluded"] == ["Calib_Floor_StudioSweep"]
    ll_c2 = bpy.data.collections[ll_res["collection"]]
    states = {o.name: co.light_linking.link_state for o, co in zip(ll_c2.objects, ll_c2.collection_objects)}
    assert states[body.name] == "INCLUDE" and states["Calib_Floor_StudioSweep"] == "EXCLUDE"

    # Test pf.probe_reflection() + pf.place_reflection_card() (strip / shade / lens)
    prb = pf.probe_reflection(0.5, 0.5)
    assert prb["hit"] is True
    card_s = pf.place_reflection_card(prb, mode="strip")
    card_d = pf.place_reflection_card(prb, mode="shade")
    card_l = pf.place_reflection_card(prb, mode="lens")
    assert all(c["object"].data.materials[0].node_tree is not None for c in (card_s, card_d, card_l))

    # 3. Rebuilt editorial_bright + NEW wabi_mineral + fixed textile_raking + warm/cool beverage_backlit
    r_ed = pf.studio("editorial_bright", target_objects=[body], preview=True)
    assert r_ed["surface"] == "warm_limestone" and r_ed["world"]["strength"] <= 0.25
    assert r_ed["floor_albedo"] >= 0.30 and r_ed["floor_roughness"] >= 0.55 and r_ed["floor_specular"] <= 0.14
    assert math.isclose(bpy.context.scene.view_settings.exposure, 0.0, abs_tol=1e-4)
    _check_key_fill_and_neg_flags(r_ed, "Calib_Editorial_WindowKey", "Calib_Editorial_SkyFill", Vector(r_ed["hero_center"]))
    assert bpy.data.objects["Calib_Editorial_OverheadSilk"].visible_diffuse is False
    assert bpy.data.objects["Calib_Editorial_BackSilk"].visible_diffuse is False

    r_wb = pf.studio("wabi_mineral", target_objects=[body], preview=True)
    assert r_wb["surface"] == "mineral_plaster" and math.isclose(r_wb["floor_albedo"], 0.12, abs_tol=1e-3)
    assert "Calib_Wabi_BackdropWall" in bpy.data.objects and bpy.data.objects["Calib_Wabi_BackdropWall"].visible_camera is True
    _check_key_fill_and_neg_flags(r_wb, "Calib_Wabi_SideWindow", "Calib_Wabi_ShadowFill", Vector(r_wb["hero_center"]))

    r_tr = pf.studio("textile_raking", target_objects=[body], preview=True)
    assert r_tr["floor_albedo"] >= 0.15 and r_tr["world"]["strength"] <= 0.24
    _check_key_fill_and_neg_flags(r_tr, "Calib_Textile_RakingKey", "Calib_Textile_CoolFill", Vector(r_tr["hero_center"]))
    assert bpy.data.objects["Calib_Textile_BackSheen"].visible_diffuse is False
    assert bpy.data.objects["Calib_Textile_HighMicroRim"].visible_diffuse is False

    r_bev_w = pf.studio("beverage_backlit", target_objects=[body], preview=True)
    assert r_bev_w["mood"] == "warm" and math.isclose(bpy.context.scene.cycles.blur_glossy, 0.25, abs_tol=1e-4)
    assert "Calib_Beverage_WarmHalo" in bpy.data.objects
    scrim_em_w = next(n for n in bpy.data.materials["M_Calib_Beverage_BackScrim"].node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
    assert scrim_em_w.inputs["Color"].default_value[0] > scrim_em_w.inputs["Color"].default_value[2], "Warm scrim must be amber-warm!"

    r_bev_c = pf.studio("beverage_backlit", target_objects=[body], mood="cool", preview=True)
    assert r_bev_c["mood"] == "cool" and "Calib_Beverage_WarmHalo" not in bpy.data.objects
    scrim_em_c = next(n for n in bpy.data.materials["M_Calib_Beverage_BackScrim"].node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
    assert scrim_em_c.inputs["Color"].default_value[2] > scrim_em_c.inputs["Color"].default_value[0], "Cool scrim must be cool-icy!"

    # 4. v2.1.0 Macro Hero34 threshold raised to radius < 0.12m (verify strapped watch with radius ~0.095m triggers 85mm macro!)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(2.0, 0.0, 0.03))
    watch_strap = bpy.context.active_object
    watch_strap.name = "Macro_Strapped_Watch"
    watch_strap.scale = (0.048, 0.180, 0.042)  # half-diag radius ~= 0.0955m!
    bpy.context.view_layer.update()
    r_mac = pf.studio("neutral_commercial", target_objects=[watch_strap], preview=True)
    assert 0.085 < r_mac["hero_radius_m"] < 0.12, f"Expected radius ~0.095m, got {r_mac['hero_radius_m']}"
    assert r_mac["is_macro_subject"] is True
    hero_cam = bpy.data.objects[r_mac["active_camera"]]
    assert math.isclose(hero_cam.data.lens, 85.0, abs_tol=1e-3), f"Expected 85mm macro lens, got {hero_cam.data.lens}"

    # 5. v2.1.0 arch_interior soft sunlit photographic rear room (sheer curtain window + soft pilaster + DOF f/4.5 for mirrors; ZERO Mondrian boxes!)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(10.0, 0.0, 1.1))
    room_mock = bpy.context.active_object
    room_mock.name = "Arch_Interior_MirrorRoom"
    room_mock.scale = (2.3, 2.1, 2.2)
    bpy.context.view_layer.update()
    r_ai = pf.studio("arch_interior", target_objects=[room_mock], preview=True)
    assert r_ai["add_cyclorama"] is False
    assert r_ai["world"]["sky_type"] == "MULTIPLE_SCATTERING"
    ai_cam = bpy.data.objects[r_ai["active_camera"]]
    assert 8.9 < ai_cam.location.x < 11.1 and -1.0 < ai_cam.location.y < 1.0 and 0.5 < ai_cam.location.z < 1.8
    assert ai_cam.data.dof.use_dof is True and math.isclose(ai_cam.data.dof.aperture_fstop, 4.5, abs_tol=1e-3)
    for arch_part in (
        "Calib_ArchInt_BounceFront", "Calib_ArchInt_CornerPilaster", "Calib_ArchInt_SheerCurtainWindow",
        "Calib_ArchInt_BounceRight", "Calib_ArchInt_RearFloor", "Calib_ArchInt_BounceCeil",
    ):
        ao = bpy.data.objects.get(arch_part)
        assert ao is not None, f"Missing soft arch_interior rear part: {arch_part}"
        assert (not ao.visible_camera) and ao.visible_glossy and ao.visible_diffuse
    for banned_box in ("Calib_ArchInt_DoorRecess", "Calib_ArchInt_Mullion_V", "Calib_ArchInt_Mullion_H"):
        assert bpy.data.objects.get(banned_box) is None, f"Old Mondrian rear box '{banned_box}' should be removed!"

    # 6. jewelry_caustics (clamp=28.0, blur_glossy=0.05, 2 black neg-fill flags!) + remaining rigs + arch_daylight
    sw = pf.switch_camera("Macro")
    assert sw["active_camera"] == "Cam_Calib_Macro"

    r_jew = pf.studio("jewelry_caustics", target_objects=[body], preview=True)
    assert math.isclose(bpy.context.scene.cycles.sample_clamp_indirect, 28.0, abs_tol=1e-4)
    assert math.isclose(bpy.context.scene.cycles.blur_glossy, 0.05, abs_tol=1e-4)
    assert len(r_jew["neg_fill_objects"]) >= 2

    for rig in ("luxury_dark", "neutral"):
        r = pf.studio(rig, target_objects=[body], preview=True)
        assert r["status"] == "activated"

    r_arch = pf.studio("arch_daylight", target_objects=[body], front_az_deg=15.0, preview=True)
    assert r_arch["add_cyclorama"] is False
    assert r_arch["world"]["sky_type"] == "MULTIPLE_SCATTERING"
    sky_node = next(n for n in bpy.context.scene.world.node_tree.nodes if n.bl_idname == "ShaderNodeTexSky")
    assert sky_node.sky_type == "MULTIPLE_SCATTERING" and math.isclose(sky_node.aerosol_density, 1.0, abs_tol=1e-4)

    # 7. Test preserve_camera=True & restore_studio(remove_studio=True)
    rest = pf.restore_studio(remove_studio=True)
    assert rest["status"] == "restored" and bpy.context.scene.camera.name == "User_Orig_Cam"
    assert bpy.data.collections.get(pcs.FLOOR_LL_COLLECTION) is None
    r_pres = pf.studio("neutral_commercial", target_objects=[body], preserve_camera=True, preview=True)
    assert r_pres["active_camera"] == "User_Orig_Cam"
    pf.restore_studio(remove_studio=True)

    import pbr_lightcard as plc
    strip = plc.reflection_strip("Test_Strip", (0.5, -0.5, 0.5), (0, 0, 0.12), 0.3, 0.6, 5.0)
    assert strip.data.materials[0].node_tree is not None

    print("[PASS] All 12 v2.1.0 decoupled studio rigs, >=4:1 Key:Fill math, black neg-fill flags, exclude_lens_glare, arch_interior rear doorway/mullions, jewelry clamp=28, and macro r<0.12m verified.")


def test_nodegroups_factory_micro_and_quick_material() -> None:
    import pbr_skill as pf

    body, cyl, _ = _reset_scene()
    ngs = pf.ensure_nodegroups(force_rebuild=True)
    assert ngs["count"] == 23 and len(ngs["nodegroups"]) == 23, f"Expected 23 nodegroups, got {ngs['count']}"
    assert len(pf.list_nodegroups()) == 23

    # Verify NG_CarbonWeave alias + Coat Normal strictly unlinked + v2.1.0 true metric 3K scale (500 = 2.0mm) & deep graphite colors!
    ng_cf_alias = pf.nodegroup("NG_CarbonWeave")
    assert ng_cf_alias.name == "NG_CarbonWeave_Clearcoat"
    cf_in = {i.name: i.default_value for i in ng_cf_alias.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert math.isclose(cf_in["Weave Scale"], 500.0, abs_tol=1e-3), f"Expected 3K Weave Scale=500.0, got {cf_in['Weave Scale']}"
    assert tuple(round(c, 4) for c in cf_in["Fiber Dark Color"][:3]) == (0.008, 0.0085, 0.0095)
    assert tuple(round(c, 4) for c in cf_in["Fiber Sheen Color"][:3]) == (0.032, 0.034, 0.038)
    cf_bsdf = next(n for n in ng_cf_alias.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    assert not cf_bsdf.inputs["Coat Normal"].is_linked, "NG_CarbonWeave_Clearcoat Coat Normal MUST stay unlinked!"

    # Verify NG_TranslucentAgate contains VolumeScatter + VolumeAbsorption
    ng_ag = pf.nodegroup("NG_TranslucentAgate")
    ag_types = {n.bl_idname for n in ng_ag.nodes}
    assert "ShaderNodeVolumeScatter" in ag_types and "ShaderNodeVolumeAbsorption" in ag_types

    # Verify NG_NaturalMarble_Stratified has ZERO Voronoi, and v2.1.0 rewritten NG_LeatherGrain_Soft kills SMOOTH_F1 warts + decouples color/roughness!
    ng_mb = pf.nodegroup("NG_NaturalMarble_Stratified")
    assert not any(n.bl_idname == "ShaderNodeTexVoronoi" for n in ng_mb.nodes), "Marble must have ZERO Voronoi!"
    ng_lt = pf.nodegroup("NG_LeatherGrain_Soft")
    assert not any(
        n.bl_idname == "ShaderNodeTexVoronoi" and n.feature == "SMOOTH_F1" for n in ng_lt.nodes
    ), "v2.1.0 NG_LeatherGrain_Soft must have ZERO SMOOTH_F1 isolated warts!"
    assert any(
        n.bl_idname == "ShaderNodeTexVoronoi" and n.feature == "DISTANCE_TO_EDGE" for n in ng_lt.nodes
    ), "v2.1.0 NG_LeatherGrain_Soft must use warped interlocking DISTANCE_TO_EDGE!"
    lt_in = {i.name: i.default_value for i in ng_lt.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert math.isclose(lt_in["Valley Darkening"], 0.90, abs_tol=1e-4) and math.isclose(lt_in["Grain Scale"], 680.0, abs_tol=1e-3)
    assert math.isclose(lt_in["Roughness"], 0.48, abs_tol=1e-4) and math.isclose(lt_in["Bump Strength"], 0.44, abs_tol=1e-4)
    assert math.isclose(lt_in["Bump Distance mm"], 0.14, abs_tol=1e-4)
    # Confirm scale-coupled warp + decoupled macro color/roughness noise nodes in NG_LeatherGrain_Soft
    assert any(n.bl_idname == "ShaderNodeMath" and n.operation == "DIVIDE" for n in ng_lt.nodes), "NG_LeatherGrain_Soft must use scale-coupled warp!"
    assert sum(1 for n in ng_lt.nodes if n.bl_idname == "ShaderNodeTexNoise") >= 5, "Expected warp + undulation + pores + decoupled macro color & roughness noises!"

    # Verify v2.1.0 22nd nodegroup NG_LeatherGrain_Embossed (scale-coupled warp + rounded DISTANCE_TO_EDGE + 0.11mm default)
    ng_le = pf.nodegroup("NG_LeatherGrain_Embossed")
    le_in = {i.name: i.default_value for i in ng_le.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert tuple(round(c, 4) for c in le_in["Base Color"][:3]) == (0.014, 0.0145, 0.015)
    assert math.isclose(le_in["Valley Darkening"], 0.78, abs_tol=1e-4) and math.isclose(le_in["Grain Scale"], 920.0, abs_tol=1e-3)
    assert math.isclose(le_in["Roughness"], 0.44, abs_tol=1e-4) and math.isclose(le_in["Specular"], 0.36, abs_tol=1e-4)
    assert math.isclose(le_in["Bump Strength"], 0.72, abs_tol=1e-4) and math.isclose(le_in["Bump Distance mm"], 0.11, abs_tol=1e-4)
    assert math.isclose(le_in["Warp Strength"], 0.35, abs_tol=1e-4)
    assert any(n.bl_idname == "ShaderNodeTexVoronoi" and n.feature == "DISTANCE_TO_EDGE" for n in ng_le.nodes)
    assert any(n.bl_idname == "ShaderNodeMath" and n.operation == "DIVIDE" for n in ng_le.nodes), "NG_LeatherGrain_Embossed must use scale-coupled warp!"
    assert any(n.bl_idname == "ShaderNodeMath" and n.operation == "POWER" and math.isclose(n.inputs[1].default_value, 0.65, abs_tol=1e-4) for n in ng_le.nodes)

    # Verify v2.1.0 23rd nodegroup NG_LeatherGrain_Smooth (straps/watch bands/bridle/nappa: Scale=1350, 0.075mm, Str=0.48, waxy Coat=0.10/0.34, Coat Normal unconnected)
    ng_ls = pf.nodegroup("NG_LeatherGrain_Smooth")
    ls_in = {i.name: i.default_value for i in ng_ls.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert tuple(round(c, 4) for c in ls_in["Base Color"][:3]) == (0.11, 0.042, 0.016)
    assert math.isclose(ls_in["Valley Darkening"], 0.92, abs_tol=1e-4) and math.isclose(ls_in["Grain Scale"], 1350.0, abs_tol=1e-3)
    assert math.isclose(ls_in["Roughness"], 0.43, abs_tol=1e-4) and math.isclose(ls_in["Specular"], 0.38, abs_tol=1e-4)
    assert math.isclose(ls_in["Bump Strength"], 0.48, abs_tol=1e-4) and math.isclose(ls_in["Bump Distance mm"], 0.075, abs_tol=1e-4)
    ls_bsdf = next(n for n in ng_ls.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    assert math.isclose(ls_bsdf.inputs["Coat Weight"].default_value, 0.10, abs_tol=1e-4)
    assert math.isclose(ls_bsdf.inputs["Coat Roughness"].default_value, 0.34, abs_tol=1e-4)
    assert not ls_bsdf.inputs["Coat Normal"].is_linked

    qm_vul1 = pf.quick_material("vulcanite")
    assert qm_vul1["nodegroup"] == "NG_LeatherGrain_Embossed" and qm_vul1["material_name"] == "M_Leather_Embossed"
    qm_vul2 = pf.quick_material("M_Cam_Leatherette", "camera_leather", color=(0.015, 0.015, 0.016))
    assert qm_vul2["nodegroup"] == "NG_LeatherGrain_Embossed"
    qm_vul3 = pf.quick_material("M_Steering_Embossed", "leather_fabric", "leather_embossed")
    assert qm_vul3["nodegroup"] == "NG_LeatherGrain_Embossed"
    qm_nap = pf.quick_material("M_Nappa_Seat", "leather_smooth", color=(0.12, 0.05, 0.025))
    assert qm_nap["variant"] == "leather_smooth" and qm_nap["nodegroup"] == "NG_LeatherGrain_Smooth"
    qm_str = pf.quick_material("strap_leather")
    assert qm_str["nodegroup"] == "NG_LeatherGrain_Smooth" and qm_str["material_name"] == "M_Leather_Smooth"
    qm_sad = pf.quick_material("M_Bridle_Belt", "saddle_leather")
    assert qm_sad["nodegroup"] == "NG_LeatherGrain_Smooth"
    qm_bri = pf.quick_material("M_Watch_Bridle", "leather_fabric", "bridle")
    assert qm_bri["nodegroup"] == "NG_LeatherGrain_Smooth"

    # Also test a standalone material using NG_LeatherGrain_Soft directly (0E/0W) and native warped+rounded DISTANCE_TO_EDGE on leather (0E/0W)!
    m_soft_lt = bpy.data.materials.new("M_Togo_Soft_Leather")
    m_soft_lt.use_fake_user = True
    snt = m_soft_lt.node_tree
    snt.nodes.clear()
    sgn = snt.nodes.new("ShaderNodeGroup")
    sgn.node_tree = ng_lt
    sout = snt.nodes.new("ShaderNodeOutputMaterial")
    snt.links.new(sgn.outputs["BSDF"], sout.inputs["Surface"])

    import pbr_core as pc
    m_nat_emb = bpy.data.materials.new("M_Native_Warped_Vulcanite")
    m_nat_emb.use_fake_user = True
    nnt = m_nat_emb.node_tree
    nbsdf = next(n for n in nnt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    nbsdf.inputs["Base Color"].default_value = (0.015, 0.015, 0.016, 1.0)
    ntc = nnt.nodes.new("ShaderNodeTexCoord")
    nnw = nnt.nodes.new("ShaderNodeTexNoise")
    nnw.inputs["Scale"].default_value = 110.0
    nnt.links.new(ntc.outputs["Object"], nnw.inputs["Vector"])
    nwmix = pc.add_mix(nnt, "VECTOR", factor=0.0004, label="Native_Warp")
    _, nwa, nwb, nwr = pc.mix_sockets(nwmix)
    nnt.links.new(ntc.outputs["Object"], nwa)
    nnt.links.new(nnw.outputs["Color"], nwb)
    nvor = nnt.nodes.new("ShaderNodeTexVoronoi")
    nvor.feature = "DISTANCE_TO_EDGE"
    nvor.inputs["Scale"].default_value = 900.0
    nnt.links.new(nwr, nvor.inputs["Vector"])
    nmr = nnt.nodes.new("ShaderNodeMapRange")
    nmr.interpolation_type = "SMOOTHERSTEP"
    nmr.inputs["From Max"].default_value = 0.36
    nnt.links.new(nvor.outputs["Distance"], nmr.inputs["Value"])
    nbmp = nnt.nodes.new("ShaderNodeBump")
    nbmp.inputs["Distance"].default_value = 0.00011
    nnt.links.new(nmr.outputs["Result"], nbmp.inputs["Height"])
    nnt.links.new(nbmp.outputs["Normal"], nbsdf.inputs["Normal"])

    ng_bb = pf.nodegroup("NG_BeadBlastedMetal")
    bb_in = {i.name: i.default_value for i in ng_bb.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert math.isclose(bb_in["Bump Distance um"], 45.0, abs_tol=1e-3) and math.isclose(bb_in["Roughness Variance"], 0.055, abs_tol=1e-4)
    assert sum(1 for n in ng_bb.nodes if n.bl_idname == "ShaderNodeBump") == 2, "Expected dual-scale cast + bead bumps!"

    ng_rb = pf.nodegroup("NG_VulcanizedRubber")
    rb_in = {i.name: i.default_value for i in ng_rb.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert math.isclose(rb_in["Specular"], 0.22, abs_tol=1e-4) and math.isclose(rb_in["Roughness"], 0.64, abs_tol=1e-4)
    assert max(rb_in["Base Color"][:3]) <= 0.014
    rb_bmp = next(n for n in ng_rb.nodes if n.bl_idname == "ShaderNodeBump")
    assert math.isclose(rb_bmp.inputs["Distance"].default_value, 0.00018, abs_tol=1e-6) and math.isclose(rb_bmp.inputs["Strength"].default_value, 0.35, abs_tol=1e-4)

    # Verify v2.1.0 21st nodegroup NG_CrushedVelvet (inputs, AO-gated sheen, LayerWeight(0.33), Specular=0.05, dual bumps, quick_material("velvet"))
    ng_cv = pf.nodegroup("NG_CrushedVelvet")
    cv_in = {i.name: i.default_value for i in ng_cv.interface.items_tree if getattr(i, "in_out", None) == "INPUT" and hasattr(i, "default_value")}
    assert tuple(round(c, 4) for c in cv_in["Base Color"][:3]) == (0.22, 0.018, 0.032)
    assert tuple(round(c, 4) for c in cv_in["Sheen Color"][:3]) == (0.94, 0.56, 0.64)
    assert math.isclose(cv_in["Nap Scale"], 3.0, abs_tol=1e-4) and math.isclose(cv_in["Pile Scale"], 3200.0, abs_tol=1e-3)
    assert math.isclose(cv_in["Grazing Strength"], 0.72, abs_tol=1e-4) and math.isclose(cv_in["Bump Strength"], 0.42, abs_tol=1e-4)
    assert math.isclose(cv_in["Base Roughness"], 0.78, abs_tol=1e-4)
    cv_bsdf = next(n for n in ng_cv.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    assert math.isclose(cv_bsdf.inputs["Specular IOR Level"].default_value, 0.05, abs_tol=1e-4)
    assert cv_bsdf.inputs["Sheen Weight"].is_linked and cv_bsdf.inputs["Sheen Roughness"].is_linked
    cv_lw = next(n for n in ng_cv.nodes if n.bl_idname == "ShaderNodeLayerWeight")
    assert math.isclose(cv_lw.inputs["Blend"].default_value, 0.33, abs_tol=1e-4)
    cv_bmps = sorted(n.inputs["Distance"].default_value for n in ng_cv.nodes if n.bl_idname == "ShaderNodeBump")
    assert len(cv_bmps) == 2 and math.isclose(cv_bmps[0], 0.00025, abs_tol=1e-6) and math.isclose(cv_bmps[1], 0.00040, abs_tol=1e-6)

    qm_vel1 = pf.quick_material("velvet")
    assert qm_vel1["nodegroup"] == "NG_CrushedVelvet" and qm_vel1["material_name"] == "M_CrushedVelvet"
    qm_vel2 = pf.quick_material("M_Velvet_Emerald", "velvet", color=(0.02, 0.14, 0.08))
    assert qm_vel2["nodegroup"] == "NG_CrushedVelvet"
    qm_vel3 = pf.quick_material("M_Velvet_Sofa", "leather_fabric", "velvet")
    assert qm_vel3["nodegroup"] == "NG_CrushedVelvet"

    # 1. Native Principled BSDF upgraded with pf.apply_factory_micro()
    m_nat = bpy.data.materials.new("M_Native_ABS")
    m_nat.use_fake_user = True
    nt = m_nat.node_tree
    bsdf = next(n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.028, 0.030, 0.034, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.42
    body.data.materials.append(m_nat)

    fm1 = pf.apply_factory_micro(m_nat, part_size_m=0.24, roughness_delta=0.025, micro_grain_um=12.0, ao_cavity_darkening=0.18)
    assert fm1["status"] == "applied"
    assert len(fm1["added_nodes"]) >= 8
    fm1_dup = pf.apply_factory_micro(m_nat)
    assert fm1_dup["status"] == "already_applied", "apply_factory_micro must be idempotent!"

    # 2. Native ShaderNodeBsdfMetallic (PHYSICAL_CONDUCTOR from pf.conductor("Ti")) upgraded with apply_factory_micro()
    ti = pf.conductor("titanium")
    m_ti = bpy.data.materials.new("M_Native_Ti")
    m_ti.use_fake_user = True
    tnt = m_ti.node_tree
    tnt.nodes.clear()
    mb = tnt.nodes.new("ShaderNodeBsdfMetallic")
    mb.fresnel_type = "PHYSICAL_CONDUCTOR"
    mb.inputs["IOR"].default_value = ti["eta"]
    mb.inputs["Extinction"].default_value = ti["k"]
    mb.inputs["Roughness"].default_value = 0.22
    out = tnt.nodes.new("ShaderNodeOutputMaterial")
    tnt.links.new(mb.outputs["BSDF"], out.inputs["Surface"])
    cyl.data.materials.append(m_ti)

    fm2 = pf.apply_factory_micro(m_ti, part_size_m=0.16, roughness_delta=0.02)
    assert fm2["status"] == "applied" and fm2["bsdf_type"] == "ShaderNodeBsdfMetallic"

    # Gate 1 regression #3: pf.add_contact_wear() MUST work on ShaderNodeBsdfMetallic!
    w_ti = pf.add_contact_wear(
        m_ti, cyl, "metal",
        action="slide", center=(0.0, -0.05, 0.0), motion=(0.0, 0.0, 1.0),
        length_mm=28.0, width_mm=0.20, depth_mm=4.0,
        evidence="user requested lens barrel mount slide track",
    )
    assert "mask" in w_ti and "delta" in w_ti

    # 3. pf.quick_material() defaults strictly to factory_micro (Wear Strength == 0, ZERO scratch maps, ZERO dust!)
    qm = pf.quick_material("M_Carbon_Hero", "automotive_paint", "carbon_fiber_3k_gloss", part_size_m=0.28)
    assert qm["imperfection_stack"] == [], f"Unexpected global imperfections in factory_micro: {qm['imperfection_stack']}"
    m_carb = bpy.data.materials[qm["material_name"]]
    curv_node = next(n for n in m_carb.node_tree.nodes if n.bl_idname == "ShaderNodeGroup" and n.node_tree.name == "NG_CAD_Curvature_AO_Mask")
    assert curv_node.inputs["Wear Strength"].default_value == 0.0, "Wear Strength must be 0.0 in factory_micro!"
    assert not any(
        n.bl_idname == "ShaderNodeGroup" and n.node_tree and n.node_tree.name == "NG_Surface_Dust_Layer"
        for n in m_carb.node_tree.nodes
    ), "Auto dust must NOT be present in factory_micro!"

    # Clean materials (including 0.001 optical black pupil & 0.015 vulcanized rubber!) must 100% PASS lint with 0E / 0W!
    m_pupil = bpy.data.materials.new("M_Optical_Lens_Pupil")
    m_pupil.use_fake_user = True
    pb = next(n for n in m_pupil.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    pb.inputs["Base Color"].default_value = (0.001, 0.001, 0.002, 1.0)
    pb.inputs["Roughness"].default_value = 0.92
    pb.inputs["Specular IOR Level"].default_value = 0.04

    m_tire = bpy.data.materials.new("M_Car_Tire_Rubber")
    m_tire.use_fake_user = True
    tb = next(n for n in m_tire.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    tb.inputs["Base Color"].default_value = (0.015, 0.015, 0.016, 1.0)
    tb.inputs["Roughness"].default_value = 0.62
    tb.inputs["Specular IOR Level"].default_value = 0.30

    rep = pf.lint([
        "M_Native_ABS", "M_Native_Ti", m_carb.name, m_pupil.name, m_tire.name,
        qm_vel1["material_name"], qm_vel2["material_name"], qm_vel3["material_name"],
        qm_vul1["material_name"], qm_vul2["material_name"], qm_vul3["material_name"],
        qm_nap["material_name"], qm_str["material_name"], qm_sad["material_name"], qm_bri["material_name"],
        m_soft_lt.name, m_nat_emb.name,
    ])
    assert rep["status"] == "PASS" and rep["error_count"] == 0 and rep["warning_count"] == 0, f"Clean materials failed lint: {rep}"
    print("[PASS] 23 nodegroups (incl. v2.1.0 NG_LeatherGrain_Soft rewrite + NG_LeatherGrain_Smooth + NG_LeatherGrain_Embossed), quick_material shorthands, and 0E/0W lint PASS verified.")


def test_mode_c_fork_and_evidence_wear_and_lint_catches() -> None:
    import pbr_skill as pf

    body, _, handle_a = _reset_scene()
    handle_b = bpy.data.objects["Handle_Right"]
    assert handle_a.data == handle_b.data and handle_a.data.users == 2

    # Shared material containing a nodegroup + image datablock
    shared_mat = bpy.data.materials.new("M_Shared_Handle")
    shared_mat.use_fake_user = True
    nt = shared_mat.node_tree
    bsdf = next(n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.03, 0.03, 0.032, 1.0)
    ng = pf.nodegroup("NG_CAD_Curvature_AO_Mask")
    gn = nt.nodes.new("ShaderNodeGroup")
    gn.node_tree = ng
    img = bpy.data.images.new("Shared_Test_Tex", width=8, height=8)
    img.colorspace_settings.name = "Non-Color"
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    handle_a.data.materials.append(shared_mat)

    img_count_before = len(bpy.data.images)
    fork = pf.fork_slot(handle_a, 0, new_name="M_Handle_Left_Refined", isolate_mesh=True)
    assert fork["mesh_isolated"] is True
    assert handle_a.data != handle_b.data and handle_a.data.users == 1
    assert handle_b.material_slots[0].material == shared_mat
    assert handle_a.material_slots[0].material == fork["material"]
    assert len(fork["copied_nodegroups"]) == 1
    assert len(bpy.data.images) == img_count_before, "fork_slot must preserve (not duplicate) Image datablocks!"

    # Evidence-gated contact wear: MUST reject missing evidence, SUCCEED with evidence
    failed_empty = False
    try:
        pf.add_contact_wear(
            fork["material"], handle_a, "plastic",
            action="grip", center=(0.0, -0.12, 0.0), motion=(0.0, 0.0, 1.0),
            length_mm=50.0, width_mm=20.0, depth_mm=10.0, evidence="",
        )
    except ValueError:
        failed_empty = True
    assert failed_empty, "add_contact_wear must reject empty evidence!"

    w_res = pf.add_contact_wear(
        fork["material"], handle_a, "plastic",
        action="grip", center=(0.0, -0.12, 0.0), motion=(0.0, 0.0, 1.0),
        length_mm=50.0, width_mm=20.0, depth_mm=10.0,
        evidence="user requested ergonomic palm grip sheen",
    )
    assert "zone" in w_res and "mask" in w_res

    # Synthetic Lint Trap Verification (must catch errors + ALL empirical lookdev rules!)
    bad = bpy.data.materials.new("M_Bad_Carbon_Test")
    bad.use_fake_user = True
    bnt = bad.node_tree
    bbsdf = next(n for n in bnt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    bbsdf.inputs["Coat Weight"].default_value = 1.0
    bbsdf.inputs["Coat Roughness"].default_value = 0.14  # Hazy clearcoat trap!

    # Unmasked scratch texture wired straight into Bump AND Metallic (SCRATCH_TO_METALLIC_BYPASS ERROR)!
    scr_img = bpy.data.images.new("micro_scratches_test.png", width=8, height=8)
    scr_img.colorspace_settings.name = "Non-Color"
    scr_tex = bnt.nodes.new("ShaderNodeTexImage")
    scr_tex.name = "Global_Scratch_Map"
    scr_tex.image = scr_img
    bad_bump = bnt.nodes.new("ShaderNodeBump")
    bad_bump.inputs["Distance"].default_value = 1.0  # Legacy 1.0m bump trap!
    bnt.links.new(scr_tex.outputs["Color"], bad_bump.inputs["Height"])
    bnt.links.new(bad_bump.outputs["Normal"], bbsdf.inputs["Normal"])
    bnt.links.new(scr_tex.outputs["Color"], bbsdf.inputs["Metallic"])

    # Thin Film 0..1 trap + ShaderToRGB ban
    lw = bnt.nodes.new("ShaderNodeLayerWeight")
    bnt.links.new(lw.outputs["Facing"], bbsdf.inputs["Thin Film Thickness"])
    s2rgb = bnt.nodes.new("ShaderNodeShaderToRGB")

    # Separate test materials for v2.1.0 lint catches:
    # 1) CARBON_COAT_NORMAL_BUMPED (ERROR), 2) VORONOI_SHARP_EDGE_ORGANIC (WARN),
    # 3) OPTICAL_THINFILM_MAGENTA_TRAP (WARN on 110nm @ 1.38), 4) PARTIAL_METALLIC_NONPHYSICAL (INFO, not WARN!)
    m_bad_cf = bpy.data.materials.new("M_Bad_Carbon_CoatBumped")
    m_bad_cf.use_fake_user = True
    cf_nt = m_bad_cf.node_tree
    cf_b = next(n for n in cf_nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    cf_b.inputs["Coat Weight"].default_value = 1.0
    cf_b.inputs["Coat Roughness"].default_value = 0.03
    cf_nm = cf_nt.nodes.new("ShaderNodeNormalMap")
    cf_nt.links.new(cf_nm.outputs["Normal"], cf_b.inputs["Coat Normal"])

    m_bad_mb = bpy.data.materials.new("M_Bad_Marble_Voronoi")
    m_bad_mb.use_fake_user = True
    mb_nt = m_bad_mb.node_tree
    mb_vor = mb_nt.nodes.new("ShaderNodeTexVoronoi")
    mb_vor.feature = "DISTANCE_TO_EDGE"

    m_bad_ar = bpy.data.materials.new("M_Bad_Pink_Crystal")
    m_bad_ar.use_fake_user = True
    ar_b = next(n for n in m_bad_ar.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    ar_b.inputs["Transmission Weight"].default_value = 1.0
    ar_b.inputs["Roughness"].default_value = 0.006
    ar_b.inputs["Thin Film Thickness"].default_value = 110.0  # 4 * 1.38 * 110 = 607.2nm -> magenta!
    ar_b.inputs["Thin Film IOR"].default_value = 1.38

    m_pmet = bpy.data.materials.new("M_Info_PartialMetal_Raw")
    m_pmet.use_fake_user = True
    pm_b = next(n for n in m_pmet.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    pm_b.inputs["Metallic"].default_value = 0.55
    pm_b.inputs["Coat Weight"].default_value = 0.0

    m_fog = bpy.data.materials.new("M_Bad_Lens_Glass")
    m_fog.use_fake_user = True
    fg_b = next(n for n in m_fog.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    fg_b.inputs["Transmission Weight"].default_value = 1.0
    fg_b.inputs["Roughness"].default_value = 0.074

    # v2.1.0 Leather lint traps:
    # (a) Raw unwarped DISTANCE_TO_EDGE -> Bump on leather MUST still trigger VORONOI_SHARP_EDGE_ORGANIC
    m_bad_lt_raw = bpy.data.materials.new("M_Bad_Raw_Vulcanite")
    m_bad_lt_raw.use_fake_user = True
    rnt = m_bad_lt_raw.node_tree
    rbsdf = next(n for n in rnt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    rbsdf.inputs["Base Color"].default_value = (0.015, 0.015, 0.016, 1.0)
    rvor = rnt.nodes.new("ShaderNodeTexVoronoi")
    rvor.feature = "DISTANCE_TO_EDGE"
    rbmp = rnt.nodes.new("ShaderNodeBump")
    rbmp.inputs["Distance"].default_value = 0.00012
    rnt.links.new(rvor.outputs["Distance"], rbmp.inputs["Height"])
    rnt.links.new(rbmp.outputs["Normal"], rbsdf.inputs["Normal"])

    # (b) Narrow strap regression: NG_LeatherGrain_Soft(Grain Scale=834, Bump Distance mm=0.436) MUST trigger LEATHER_BUMP_ASPECT_EXCESSIVE!
    m_bad_lt_foam = bpy.data.materials.new("M_Bad_Foam_Camera_Leather")
    m_bad_lt_foam.use_fake_user = True
    fnt = m_bad_lt_foam.node_tree
    fnt.nodes.clear()
    fgn = fnt.nodes.new("ShaderNodeGroup")
    fgn.node_tree = pf.nodegroup("NG_LeatherGrain_Soft")
    fgn.inputs["Grain Scale"].default_value = 834.0
    fgn.inputs["Bump Distance mm"].default_value = 0.436
    fout = fnt.nodes.new("ShaderNodeOutputMaterial")
    fnt.links.new(fgn.outputs["BSDF"], fout.inputs["Surface"])

    # (c) Raw high-scale Voronoi (>=650) -> MapRange -> excessive Bump (>0.30mm) on leather MUST also trigger LEATHER_BUMP_ASPECT_EXCESSIVE!
    import pbr_core as pc
    m_bad_lt_raw_aspect = bpy.data.materials.new("M_Bad_Aspect_Raw_Leather")
    m_bad_lt_raw_aspect.use_fake_user = True
    ant = m_bad_lt_raw_aspect.node_tree
    absdf = next(n for n in ant.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    absdf.inputs["Base Color"].default_value = (0.015, 0.015, 0.016, 1.0)
    atc = ant.nodes.new("ShaderNodeTexCoord")
    an_w = ant.nodes.new("ShaderNodeTexNoise")
    ant.links.new(atc.outputs["Object"], an_w.inputs["Vector"])
    awm = pc.add_mix(ant, "VECTOR", factor=0.0004, label="Aspect_Warp")
    _, awa, awb, awr = pc.mix_sockets(awm)
    ant.links.new(atc.outputs["Object"], awa)
    ant.links.new(an_w.outputs["Color"], awb)
    avor = ant.nodes.new("ShaderNodeTexVoronoi")
    avor.feature = "DISTANCE_TO_EDGE"
    avor.inputs["Scale"].default_value = 880.0
    ant.links.new(awr, avor.inputs["Vector"])
    amr = ant.nodes.new("ShaderNodeMapRange")
    ant.links.new(avor.outputs["Distance"], amr.inputs["Value"])
    abmp = ant.nodes.new("ShaderNodeBump")
    abmp.inputs["Distance"].default_value = 0.00042
    ant.links.new(amr.outputs["Result"], abmp.inputs["Height"])
    ant.links.new(abmp.outputs["Normal"], absdf.inputs["Normal"])

    # (d) v2.1.0 Part-Width-Aware Narrow Strap Guard: 10.16mm strap with Grain Scale=585 -> MUST warn LEATHER_GRAIN_TOO_COARSE_FOR_PART, then clear to 0E/0W on NG_LeatherGrain_Smooth(1800, 0.05mm)!
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.2, 0.0, 0.02))
    narrow_strap = bpy.context.active_object
    narrow_strap.name = "Camera_Neck_Strap_10mm"
    narrow_strap.scale = (0.20, 0.01016, 0.003)  # 200mm long x 10.16mm wide x 3mm thick
    bpy.context.view_layer.update()

    m_coarse_strap = bpy.data.materials.new("M_Bad_Coarse_Strap_Leather")
    m_coarse_strap.use_fake_user = True
    csnt = m_coarse_strap.node_tree
    csnt.nodes.clear()
    csgn = csnt.nodes.new("ShaderNodeGroup")
    csgn.node_tree = pf.nodegroup("NG_LeatherGrain_Soft")
    csgn.inputs["Grain Scale"].default_value = 585.0
    csgn.inputs["Bump Distance mm"].default_value = 0.14
    csout = csnt.nodes.new("ShaderNodeOutputMaterial")
    csnt.links.new(csgn.outputs["BSDF"], csout.inputs["Surface"])
    narrow_strap.data.materials.append(m_coarse_strap)

    coarse_rep = pf.lint([m_coarse_strap.name])
    coarse_warns = {w["code"] for w in coarse_rep["warnings"]}
    assert "LEATHER_GRAIN_TOO_COARSE_FOR_PART" in coarse_warns, f"Expected LEATHER_GRAIN_TOO_COARSE_FOR_PART on 10.16mm strap @ Scale=585, got {coarse_rep}"

    # Also verify coiled 3D camera strap (global bbox d_min=57.8mm > 45mm) with Scale=585 triggers LEATHER_GRAIN_TOO_COARSE_FOR_PART!
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.8, 0.0, 0.05))
    coiled_strap = bpy.context.active_object
    coiled_strap.name = "Camera_SLR_Strap"
    coiled_strap.scale = (0.263, 0.214, 0.058)
    bpy.context.view_layer.update()
    m_coiled = m_coarse_strap.copy()
    m_coiled.name = "Harness_Coiled_Strap_Coarse"
    m_coiled.use_fake_user = True
    coiled_strap.data.materials.append(m_coiled)
    coiled_warns = {w["code"] for w in pf.lint([m_coiled.name])["warnings"]}
    assert "LEATHER_GRAIN_TOO_COARSE_FOR_PART" in coiled_warns, f"Coiled 3D strap @ Scale=585 must trigger LEATHER_GRAIN_TOO_COARSE_FOR_PART, got {coiled_warns}"

    # Switch strap to NG_LeatherGrain_Smooth(1800, 0.05mm) -> MUST pass cleanly with 0E/0W!
    qm_clean_strap = pf.quick_material("M_Clean_Bridle_Strap", "strap_leather", obj=narrow_strap)
    clean_strap_rep = pf.lint([qm_clean_strap["material_name"]])
    assert clean_strap_rep["status"] == "PASS" and clean_strap_rep["error_count"] == 0 and clean_strap_rep["warning_count"] == 0, (
        f"NG_LeatherGrain_Smooth on 10.16mm strap should pass 0E/0W, got {clean_strap_rep}"
    )

    bad_rep = pf.lint([
        bad.name, m_bad_cf.name, m_bad_mb.name, m_bad_ar.name, m_pmet.name, m_fog.name,
        m_bad_lt_raw.name, m_bad_lt_foam.name, m_bad_lt_raw_aspect.name,
    ])
    err_codes = {e["code"] for e in bad_rep["errors"]}
    warn_codes = {w["code"] for w in bad_rep["warnings"]}
    warn_by_mat = {(w["material"], w["code"]) for w in bad_rep["warnings"]}
    info_codes = {i["code"] for i in bad_rep.get("info", [])}
    assert bad_rep["status"] == "FAIL"
    assert "BANNED_SHADER_TO_RGB" in err_codes
    assert "IMPLAUSIBLE_BUMP_DISTANCE" in err_codes
    assert "THIN_FILM_UNIT_TRAP" in err_codes
    assert "SCRATCH_TO_METALLIC_BYPASS" in err_codes, f"Missing SCRATCH_TO_METALLIC_BYPASS in {err_codes}"
    assert "CARBON_COAT_NORMAL_BUMPED" in err_codes, f"Missing CARBON_COAT_NORMAL_BUMPED in {err_codes}"
    assert "HAZY_CLEARCOAT_SUSPECT" in warn_codes, f"Missing HAZY_CLEARCOAT_SUSPECT in {warn_codes}"
    assert "UNMASKED_SCRATCH_TEXTURE" in warn_codes, f"Missing UNMASKED_SCRATCH_TEXTURE in {warn_codes}"
    assert "VORONOI_SHARP_EDGE_ORGANIC" in warn_codes, f"Missing VORONOI_SHARP_EDGE_ORGANIC in {warn_codes}"
    assert ("M_Bad_Raw_Vulcanite", "VORONOI_SHARP_EDGE_ORGANIC") in warn_by_mat, f"Raw unwarped leather Voronoi not caught: {warn_by_mat}"
    assert ("M_Bad_Foam_Camera_Leather", "LEATHER_BUMP_ASPECT_EXCESSIVE") in warn_by_mat, f"NG_LeatherGrain_Soft(834, 0.436mm) not caught: {warn_by_mat}"
    assert ("M_Bad_Aspect_Raw_Leather", "LEATHER_BUMP_ASPECT_EXCESSIVE") in warn_by_mat, f"Raw high-scale Voronoi excess bump not caught: {warn_by_mat}"
    assert ("M_Bad_Aspect_Raw_Leather", "VORONOI_SHARP_EDGE_ORGANIC") not in warn_by_mat, "Warped+rounded leather Voronoi should NOT trigger VORONOI_SHARP_EDGE_ORGANIC!"
    assert "OPTICAL_THINFILM_MAGENTA_TRAP" in warn_codes, f"Missing OPTICAL_THINFILM_MAGENTA_TRAP in {warn_codes}"
    assert "OPTICAL_GLASS_TOO_ROUGH" in warn_codes, f"Missing OPTICAL_GLASS_TOO_ROUGH in {warn_codes}"
    assert "PARTIAL_METALLIC_NONPHYSICAL" not in warn_codes and "PARTIAL_METALLIC_NONPHYSICAL" in info_codes

    pack_res = pf.pack()
    assert isinstance(pack_res, dict)

    # Verify zero-Pillow Blender pf.photo() + pf.make_dial_texture() fallback inside Blender!
    import tempfile
    mid_png = SKILL_ROOT / "assets" / "textures" / "imperfections" / "brushed_linear.png"
    ph_res = pf.photo(mid_png, regions={"center": [0.25, 0.25, 0.75, 0.75]}, periodic=True)
    assert ph_res["measurements"]["center"]["usable"] is True
    assert "color_clusters" in ph_res["measurements"]["center"] and "scene_mood" in ph_res
    with tempfile.TemporaryDirectory() as td_dial:
        d_res = pf.make_dial_texture(Path(td_dial) / "blender_dial.png", diameter_px=512)
        assert Path(d_res["color_path"]).is_file() and Path(d_res["mask_path"]).is_file()

    if "--with-render" not in sys.argv:
        print("[PASS] Refinement, wear, lint, photo and packing. [SKIP] Cycles preview.")
        return

    # Verify non-destructive pf.render_preview() (fast 128x72 4spp smoke render + settings restore)
    pf.studio("neutral_commercial", target_objects=[body], samples=16)
    sc = bpy.context.scene
    sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = 640, 360
    with tempfile.TemporaryDirectory() as td:
        prev_png = Path(td) / "smoke_preview.png"
        pr = pf.render_preview(prev_png, width=128, height=72, samples=4)
        assert prev_png.is_file() and pr["size"] == [128, 72]
        assert 0.0 <= pr["clip_gt248_pct"] <= 100.0 and pr["mean_luma"] >= 0.0
    assert (sc.render.resolution_x, sc.render.resolution_y) == (640, 360), "render_preview must restore resolution!"
    assert sc.cycles.samples == 16, "render_preview must restore samples!"
    print("[PASS] Mode C fork_slot, evidence-gated add_contact_wear, synthetic Anti-CG lint traps, Blender pf.photo(), pf.render_preview(), and pf.pack() verified.")


if __name__ == "__main__":
    test_import_all_19_modules()
    test_inspect_and_fix_uv()
    test_all_12_studio_rigs_light_linking_and_arch()
    test_nodegroups_factory_micro_and_quick_material()
    test_mode_c_fork_and_evidence_wear_and_lint_catches()
    print("Blender 5.2.1 checks passed for lizi-pbr-skill v2.1.0 (selected tests).")
