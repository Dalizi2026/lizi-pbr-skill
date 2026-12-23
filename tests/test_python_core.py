"""Pure-Python static hygiene audit & functional tests for `lizi-pbr-skill`.

Runs with zero Blender (`bpy`) dependency under `warnings.simplefilter('error', DeprecationWarning)`.
"""

from __future__ import annotations

import ast
import json
import math
import re
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

warnings.simplefilter("error", DeprecationWarning)

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
ASSETS_DIR = SKILL_ROOT / "assets"
REFS_DIR = SKILL_ROOT / "references"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def test_skill_layout_and_docs() -> None:
    skill_md = SKILL_ROOT / "SKILL.md"
    readme_md = SKILL_ROOT / "README.md"
    license_f = SKILL_ROOT / "LICENSE"
    assert skill_md.is_file(), "Missing SKILL.md"
    assert readme_md.is_file(), "Missing README.md"
    assert license_f.is_file(), "Missing LICENSE"

    lines = skill_md.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 72, f"SKILL.md too long ({len(lines)} lines > 72)"
    text = "\n".join(lines)
    assert "name: lizi-pbr-skill" in text, "SKILL.md frontmatter must declare name: lizi-pbr-skill"
    for req_tok in ("neutral_commercial", "editorial_bright", "wabi_mineral", "arch_interior",
                    "fetch_scan", "exclude_lens_glare", "make_dial_texture", "NG_CarbonWeave_Clearcoat",
                    "NG_CrushedVelvet", "NG_LeatherGrain_Embossed", "NG_LeatherGrain_Smooth"):
        assert req_tok in text, f"SKILL.md missing v2.1.0 token '{req_tok}'"
    assert "https://github.com/Dalizi2026/lizi-pbr-skill" in text, "Missing official repo attribution"
    assert "是栗子老师呀" in text, "Missing official Douyin attribution"
    assert "CC BY-NC-SA 4.0" in text, "Missing CC BY-NC-SA 4.0 declaration"

    # Verify ZERO hardcoded local paths anywhere inside the entire portable skill (portable paths)
    hardcoded_re = re.compile(r"(?:[A-Za-z]:\\(?:视频运营|Users|Program Files)|/Users/|X:\\|C:\\Users\\)", re.IGNORECASE)
    for fp in sorted(SKILL_ROOT.rglob("*")):
        if not fp.is_file() or "__pycache__" in fp.parts or fp.name == Path(__file__).name:
            continue
        if fp.suffix.lower() not in {".py", ".md", ".json", ".txt"}:
            continue
        ftxt = fp.read_text(encoding="utf-8-sig")
        assert not hardcoded_re.search(ftxt), (
            f"Hardcoded local user/drive path found in portable skill file {fp.relative_to(SKILL_ROOT)}"
        )

    # Verify manifest imperfection slot names referenced in 02_optical_and_shader_recipes.md actually exist!
    manifest = json.loads((ASSETS_DIR / "manifest.json").read_text(encoding="utf-8"))
    valid_slots = set((manifest.get("imperfections") or manifest.get("textures") or {}).keys())
    ref02 = (REFS_DIR / "02_optical_and_shader_recipes.md").read_text(encoding="utf-8")
    assert "leather_grain_normal" not in ref02 and "Concave AO Mask" not in ref02
    assert "Concave Crevice Mask" in ref02
    for slot_chk in ("carbon_twill_normal", "carbon_twill_mask", "brushed_linear", "perlage_rotation",
                     "fabric_weave_height", "fabric_weave_normal", "fabric_pilling_fuzz",
                     "leather_pores", "scratch_leather_creases", "wood_grain_pores",
                     "micro_scratches", "fingerprints_smudges", "edge_wear_grunge", "dust_speckle"):
        assert slot_chk in valid_slots, f"Doc slot '{slot_chk}' missing from assets/manifest.json"

    # Verify 04_tribology_and_wear.md documents exact valid pbr_contact enums!
    import pbr_contact as pc
    ref04 = (REFS_DIR / "04_tribology_and_wear.md").read_text(encoding="utf-8")
    for valid_enum in (*sorted(pc.PATCHES), *sorted(pc.TRACKS), *sorted(pc.RESPONSE.keys())):
        assert valid_enum in ref04, f"Missing pbr_contact enum '{valid_enum}' in 04_tribology_and_wear.md"

    expected_refs = [
        "01_blender52_api_and_lighting.md",
        "02_optical_and_shader_recipes.md",
        "03_photo_mode_a.md",
        "04_tribology_and_wear.md",
        "05_refine_mode_c.md",
    ]
    actual_refs = sorted(p.name for p in REFS_DIR.glob("*.md"))
    assert actual_refs == expected_refs, f"References mismatch: {actual_refs} != {expected_refs}"

    # Verify clean self-contained assets (~72.7 MB, NO stock/, NO .part, NO materials.json)
    assert (ASSETS_DIR / "manifest.json").is_file()
    assert not (ASSETS_DIR / "stock").exists(), "Bloated assets/stock/ must NOT be bundled"
    assert not (ASSETS_DIR / "materials.json").exists(), "Legacy materials.json must NOT be bundled"
    assert len(list((ASSETS_DIR / "hdri").glob("*.*"))) == 4, "Expected 4 CC0 HDRIs"
    assert len(list((ASSETS_DIR / "textures" / "imperfections").glob("*.png"))) == 25, "Expected 25 CC0 imperfection maps"
    assert (ASSETS_DIR / "optical" / "conductors.json").is_file()
    assert (ASSETS_DIR / "optical" / "fitted.json").is_file()
    assert not list(ASSETS_DIR.rglob("*.part")), "Found stray .part download file in assets/"
    print(f"[PASS] Layout, docs (SKILL.md={len(lines)}L), 5 references, and self-contained assets verified.")


def test_scripts_ast_and_imports() -> None:
    py_files = sorted(SCRIPTS_DIR.glob("*.py"))
    kept = {p.stem for p in py_files}
    assert len(py_files) == 19, f"Expected exactly 19 script modules, found {len(py_files)}: {sorted(kept)}"

    # Allow guard strings ONLY in pbr_core.py and pbr_lint_and_solo.py
    guard_allow = {"pbr_core.py", "pbr_lint_and_solo.py"}

    for p in py_files:
        src = p.read_text(encoding="utf-8-sig")
        tree = ast.parse(src, str(p))

        for node in ast.walk(tree):
            # 1. ZERO .use_nodes attribute access in executable code!
            if isinstance(node, ast.Attribute) and node.attr == "use_nodes":
                raise AssertionError(f"Forbidden `.use_nodes` attribute access in {p.name}:{node.lineno}")
            # 2. ZERO .dust_density attribute access (renamed to aerosol_density in 5.2.1!)
            if isinstance(node, ast.Attribute) and node.attr == "dust_density":
                raise AssertionError(f"Removed 5.2.1 `.dust_density` access in {p.name}:{node.lineno}")
            # 3. ZERO broken internal pbr_* imports!
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("pbr_") and alias.name not in kept:
                        raise AssertionError(f"Broken import `{alias.name}` in {p.name}:{node.lineno}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith("pbr_") and mod not in kept:
                    raise AssertionError(f"Broken from-import `{mod}` in {p.name}:{node.lineno}")
                if node.level > 0:
                    for alias in node.names:
                        if alias.name.startswith("pbr_") and alias.name not in kept:
                            raise AssertionError(f"Broken relative import `.{alias.name}` in {p.name}:{node.lineno}")
            # 4. ZERO removed nodes or 'NISHITA' string literals in executable AST!
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value == "NISHITA":
                    raise AssertionError(f"Removed Blender 5.2.1 sky_type 'NISHITA' in {p.name}:{node.lineno}")
                if p.name not in guard_allow and node.value in (
                    "ShaderNodeBsdfGlossy",
                    "ShaderNodeMixRGB",
                    "ShaderNodeShaderToRGB",
                ):
                    raise AssertionError(f"Forbidden node `{node.value}` in {p.name}:{node.lineno}")

        # 5. Also catch dynamic _tool('pbr_...') / _imp('pbr_...') calls
        for m in re.finditer(r"_(?:tool|imp)\(['\"](pbr_\w+)['\"]\)", src):
            target = m.group(1)
            assert target in kept, f"Broken dynamic import `{target}` in {p.name}"

    print(f"[PASS] AST & import audit passed across all {len(py_files)} modules (zero .use_nodes, zero broken imports, zero NISHITA/MixRGB/BsdfGlossy).")


def test_conductor_and_pitch() -> None:
    import pbr_skill as pf
    assert pf.__version__ == "2.1.0"

    metals = pf.list_conductors()
    assert len(metals) == 12, f"Expected 12 measured conductors, got {len(metals)}"
    for alias in ("Ti", "titanium", "Au", "gold", "Fe", "steel", "Al", "aluminum", "Cu70Zn30", "brass", "bronze"):
        rec = pf.conductor(alias)
        assert len(rec["eta"]) == 3 and len(rec["k"]) == 3
        assert len(rec["linear_f0"]) == 3 and len(rec["edge_tint"]) == 3
        assert all(0.0 <= v <= 1.0 for v in rec["linear_f0"])
        assert all(0.0 <= v <= 1.0 for v in rec["edge_tint"])

    p1 = pf.pitch(42.0, 21, direction_mm_per_px=0.5, circumference=True)
    assert math.isclose(p1["interval_mm"], 2.0, rel_tol=1e-6)
    assert p1["under_nyquist"] is False

    p2 = pf.pitch(42.0, 100, direction_mm_per_px=0.5)
    assert p2["under_nyquist"] is True
    print("[PASS] pf.conductor() (12 metals + aliases) and pf.pitch() verified.")


def test_photo_mode_a_and_cli() -> None:
    import numpy as np
    from PIL import Image
    import pbr_skill as pf

    with tempfile.TemporaryDirectory() as td:
        img_path = Path(td) / "synthetic_twill.png"
        # Build a 256x256 synthetic dark charcoal carbon twill patch with subtle specular strip & shadow corner
        yy, xx = np.mgrid[0:256, 0:256].astype(np.float32)
        twill = np.sin(2.0 * math.pi * (xx + yy) / 12.0) * 14.0
        ramp = (xx / 255.0) * 18.0
        base_r = np.clip(62.0 + ramp + twill, 0, 255)
        base_g = np.clip(65.0 + ramp + twill, 0, 255)
        base_b = np.clip(72.0 + ramp + twill, 0, 255)
        rgb = np.stack([base_r, base_g, base_b], axis=2).astype(np.uint8)
        # Add small clipped specular glare bar on far left & shadow bar on far right
        rgb[:, :12, :] = 255
        rgb[:, -12:, :] = 4
        Image.fromarray(rgb, mode="RGB").save(img_path)

        rep = pf.photo(img_path, regions={"twill_core": [0.2, 0.2, 0.8, 0.8]}, periodic=True)
        m = rep["measurements"]["twill_core"]
        assert m["usable"] is True
        assert m["midtone_hex"].startswith("#") and len(m["midtone_hex"]) == 7
        assert len(m["approx_linear_rgb"]) == 3
        assert m["albedo_note"] == "display_hint_only_separate_lighting_and_specular"
        assert m["local_signal"]["usable"] is True
        assert m.get("surface_contrast_hint") in ("smooth_patina_low_noise", "moderate_grain", "high_contrast_distress")
        # v2.1.0 Mode A upgrades: color_clusters, chroma_guard, surface_finish_hint, scene_mood
        assert isinstance(m.get("color_clusters"), list) and len(m["color_clusters"]) >= 1
        assert m["color_clusters"][0]["role"] == "base"
        assert all("area_pct" in cl and "hex" in cl and "approx_linear_rgb" in cl and "saturation" in cl for cl in m["color_clusters"])
        assert m["chroma_guard"] == "neutral_low_chroma_do_not_hallucinate_vivid_veins"
        assert m["surface_finish_hint"] in ("clearcoat_smooth_over_pattern", "glossy_specular", "satin_sheen", "matte_diffuse")
        assert isinstance(rep.get("scene_mood"), dict)
        assert rep["scene_mood"]["backdrop_tone"] in ("bright", "mid", "dark")
        assert rep["scene_mood"]["color_temp"] in ("warm", "neutral", "cool")
        assert rep["scene_mood"]["suggested_rig"] in ("editorial_bright", "wabi_mineral", "neutral_commercial", "luxury_dark")

        assert "pattern_hints" in m and isinstance(m["pattern_hints"].get("peaks"), list)
        assert len(m["pattern_hints"]["peaks"]) >= 1, f"Expected 2D FFT to detect periodic twill, got: {m['pattern_hints']}"
        assert "orientation_note" in m
        pk = m["pattern_hints"]["peaks"][0]
        assert "axis_deg" in pk and "period_px" in pk and pk["period_px"] > 4.0

        # Clearcoat over textured twill highlight spike detection
        cc_rgb = rgb.copy()
        cc_rgb[100:112, 100:132, :] = 246  # Crisp specular clearcoat bar inside region
        cc_path = Path(td) / "clearcoat_twill.png"
        Image.fromarray(cc_rgb, mode="RGB").save(cc_path)
        rep_cc = pf.photo(cc_path, regions={"hero": [0.2, 0.2, 0.8, 0.8]})
        assert rep_cc["measurements"]["hero"]["surface_finish_hint"] == "clearcoat_smooth_over_pattern", (
            f"Expected clearcoat_smooth_over_pattern, got {rep_cc['measurements']['hero']['surface_finish_hint']}"
        )

        # Bright warm studio backdrop (non-swatch: dark object on bright table) -> scene_mood suggests editorial_bright
        warm_bg = np.full((128, 128, 3), [220, 212, 198], dtype=np.uint8)
        warm_bg[36:92, 36:92] = [40, 38, 36]
        warm_path = Path(td) / "bright_table.png"
        Image.fromarray(warm_bg, mode="RGB").save(warm_path)
        rep_warm = pf.photo(warm_path)
        assert rep_warm["scene_mood"]["is_material_swatch"] is False
        assert rep_warm["scene_mood"]["backdrop_tone"] == "bright"
        assert rep_warm["scene_mood"]["suggested_rig"] == "editorial_bright"

        # v2.1.0 Swatch detection: full-bleed pale natural oak swatch (luma ~142, warm) -> MUST suggest editorial_bright (warm_limestone), NOT dark wabi_mineral!
        oak_sw = np.full((128, 128, 3), [168, 136, 98], dtype=np.uint8)
        oak_sw[:, ::4, :] = np.clip(oak_sw[:, ::4, :].astype(np.int32) - 10, 0, 255).astype(np.uint8)
        oak_path = Path(td) / "pale_oak_swatch.png"
        Image.fromarray(oak_sw, mode="RGB").save(oak_path)
        rep_oak = pf.photo(oak_path)
        assert rep_oak["scene_mood"]["is_material_swatch"] is True
        assert rep_oak["scene_mood"]["suggested_rig"] == "editorial_bright", f"Pale oak swatch got wrong rig: {rep_oak['scene_mood']}"
        assert rep_oak["scene_mood"]["suggested_surface"] == "warm_limestone"

        # Dark warm swatch (luma ~65) -> suggests wabi_mineral
        dark_sw = np.full((128, 128, 3), [82, 62, 46], dtype=np.uint8)
        dark_path = Path(td) / "dark_walnut_swatch.png"
        Image.fromarray(dark_sw, mode="RGB").save(dark_path)
        rep_dark = pf.photo(dark_path)
        assert rep_dark["scene_mood"]["is_material_swatch"] is True
        assert rep_dark["scene_mood"]["suggested_rig"] == "wabi_mineral"

        # Smooth low-noise patina synthetic check (08-ref.jpg regression guard)
        patina_path = Path(td) / "smooth_patina.png"
        smooth = np.clip(np.stack([84.0 + ramp * 0.4, 55.0 + ramp * 0.3, 27.0 + ramp * 0.2], axis=2), 0, 255).astype(np.uint8)
        Image.fromarray(smooth, mode="RGB").save(patina_path)
        rep_pat = pf.photo(patina_path, regions={"grip": [0.2, 0.2, 0.8, 0.8]})
        assert rep_pat["measurements"]["grip"]["surface_contrast_hint"] == "smooth_patina_low_noise"

        # Also test auto-candidate mode (regions=None)
        rep_auto = pf.photo(img_path, periodic=True)
        assert len(rep_auto["measurements"]) >= 1

        # v2.1.0: pf.make_dial_texture() (both PIL & CLI)
        dial_out = Path(td) / "test_chrono_dial.png"
        dial_res = pf.make_dial_texture(dial_out, diameter_px=512, brand_text="LIZI", subdials=3)
        assert dial_res["status"] == "ok"
        assert Path(dial_res["color_path"]).is_file() and Path(dial_res["color_path"]).stat().st_size > 2000
        assert Path(dial_res["mask_path"]).is_file() and Path(dial_res["mask_path"]).stat().st_size > 1000
        msk_arr = np.asarray(Image.open(dial_res["mask_path"]))
        assert int(msk_arr.max()) >= 200 and int(msk_arr.min()) == 0, "Dial print mask should separate ink (255) from metal (0)"

        # v2.1.0: pf.fetch_scan() offline-safe schema check (using impossible non-existent ID + download=False)
        scan_res = pf.fetch_scan("nonexistent_offline_scan_xyz_99999", download=False)
        for req_k in ("status", "query", "asset_id", "tile_size_m", "maps", "cache_dir", "candidates"):
            assert req_k in scan_res, f"Missing key '{req_k}' in pf.fetch_scan() response"
        assert set(scan_res["maps"].keys()) == {"albedo", "normal", "roughness", "displacement"}

        # Test CLI subcommands (`conductor`, `pitch`, `photo`, `make-dial`, `fetch-scan`)
        cli_dial = Path(td) / "cli_dial.png"
        for cmd in (
            [sys.executable, str(SCRIPTS_DIR / "pbr_skill.py"), "conductor", "titanium"],
            [sys.executable, str(SCRIPTS_DIR / "pbr_skill.py"), "pitch", "42", "21", "--mm-per-px", "0.5"],
            [sys.executable, str(SCRIPTS_DIR / "pbr_skill.py"), "photo", str(img_path), "--periodic"],
            [sys.executable, str(SCRIPTS_DIR / "pbr_skill.py"), "make-dial", str(cli_dial), "--diameter", "512"],
            [sys.executable, str(SCRIPTS_DIR / "pbr_skill.py"), "fetch-scan", "nonexistent_offline_scan_xyz_99999", "--no-download"],
        ):
            proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
            data = json.loads(proc.stdout)
            assert isinstance(data, dict)

    print("[PASS] pf.photo() v2.1.0 (clusters/chroma_guard/finish_hint/scene_mood/FFT), pf.make_dial_texture(), pf.fetch_scan(), & CLI verified.")


if __name__ == "__main__":
    test_skill_layout_and_docs()
    test_scripts_ast_and_imports()
    test_conductor_and_pitch()
    test_photo_mode_a_and_cli()
    print("ALL PYTHON CORE TESTS PASSED (100%).")
