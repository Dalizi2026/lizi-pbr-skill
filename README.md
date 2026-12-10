# 🌰 栗子老师的材质 Skill（`lizi-pbr-skill` `v1.3.0`）

> [!IMPORTANT]
> **官方免费开源 · 严禁任何形式倒卖（FREE & OPEN-SOURCE · STRICTLY NO RESALE）**  
> - **作者**：栗子老师（抖音：**是栗子老师呀** | GitHub：[https://github.com/Dalizi2026/](https://github.com/Dalizi2026/)）
> - **唯一官方免费开源仓库**：[https://github.com/Dalizi2026/lizi-pbr-skill](https://github.com/Dalizi2026/lizi-pbr-skill)
> - **防骗提醒**：本项目完全免费开源！如果你是在闲鱼、淘宝、小红书、付费网盘或付费群**花钱买到的，请立刻申请退款并向平台举报倒卖商家**！详情见 [LICENSE](./LICENSE)。

**Commercial Photorealistic Multi-Layer PBR Material Engineering, Simple-Prompt Autopilot, Hybrid Photogrammetry Asset Cache, Real-World-Scale Auto-UV, 3D-Space Spatial Tribology Wear, 6-Band Physical Cauchy Dispersion & 4 Specialized Lookdev Studio Rigs for Blender 5.2+ LTS (Cycles).**

A 100% standalone, self-contained Antigravity Agent Skill for authoring physically researched, multi-layer Cycles 5.2+ PBR materials via **Blender MCP** or **headless Blender CLI**, complete with:
- **Simple-Prompt Autopilot Decision Matrix (`v1.3`)**: turn any **1-sentence casual user prompt** into production-locked decisions — automatic natural-language → `wear_tier (0–3)` mapping, automatic product category → `studio_rig` selection, and zero-tweak physical shader defaults across metals, AG glass, dark ABS, Cauchy diamonds, stoneware, textiles, leather, and wood.
- **Hybrid Asset Architecture (`~73 MB` offline core + on-demand Poly Haven CC0 photogrammetry cache)**:
  - **Bundled offline (`assets/manifest.json` v1.1.0)**: **4 real Poly Haven CC0 Studio HDRIs** + **25 seamless 2K CC0 universal micro-defect/micro-structure maps** + zero-config `assets/textures/custom/` overrides + 100% procedural Cycles 5.2.1 fallback.
  - **On-demand photogrammetry (`assets/textures/cache/`, gitignored)**: `scripts/fetch_cc0_assets.py` searches & auto-downloads real 1K/2K/4K CC0 PBR sets (`Diffuse` `sRGB`, `nor_gl` OpenGL `+Y` `Non-Color`, `Rough`, `Displacement` + physical `tile_size_m`) directly from Poly Haven's public API with 24h catalog caching, instant zero-network cache hits, HTTP `Range` resume, and non-destructive `Multiply` tinting in `pbr_builders.py`.
- **3-Tier Automatic UV & Real-World-Scale UV Solver (`auto_fix_uv_real_world_scale` / `PBR_AutoUV`)**: non-destructive pure-`bmesh`+`numpy` headless solver (`1.0 UV unit = 1.0 real meter`) supporting seamless cylindrical unwrap (`cylinder`), PCA lengthwise rail alignment (`box_pca`), and organic chart projection (`smart`) — plus a **HARD BAN on Voronoi random-rotation anti-tiling on directional fabrics/wood/carbon/brushed metals** AND **mandatory 3D `OBJECT_BOX` sampling on all wear/chip breakup maps (`ALWAYS_3D_OBJECT_BOX_SLOTS`)** so UV-mapped cylinders never suffer vertical UV-seam cuts.
- **4 Specialized Commercial Lookdev Calibration Rigs (`studio_rig`) + `--enable-caustics`**:
  - `"metal_darkroom"` (V-gradient softbox strips + 3 negative-fill cards; optional `enable_caustics=True`)
  - **`"jewelry_caustics"` (`v1.3`)** (`max_bounces=24`, `transmission_bounces=16`, `glossy_bounces=12`, `blur_glossy=0.05`, `sample_clamp_indirect=0.0`, 2 compact `0.032–0.06 m` pinpoint sparkle disk lights over a `Roughness=0.42` satin dark table for true sparkling white & spectral table caustics!)
  - `"textile_raking"` (`v1.3`: lifted **`34°`** directional raking key + `1:5` shadow fill + back sheen + **`45°` `Calib_Textile_HighMicroRim`** to crisply illuminate ceramic neck collars, weaves & leather)
  - `"beverage_backlit"` (translucent rear liquid scrim + `1:9` tall vertical rim strips + front-center dark flag)
  - alongside `"standard"` (`neutral` & `luxury_dark`).
- **6-Band Energy-Conserving Physical Cauchy Spectral Diamond (`NG_Dispersion_Glass_RGB` `v1.3`)**: 6 Cauchy-spaced `ShaderNodeBsdfGlass` (`MULTI_GGX`) bands (`656 nm` Red → `420 nm` Violet, unity RGB sum `(1,1,1)`, `n_d=2.4175`, `V_d=55.3`, default `dispersion_boost=1.0`) giving every wavelength its own physical Fresnel + Total Internal Reflection critical angle.
- **12-Point Automated Anti-CG Forensic Guardrails (`v1.3`)**: surgical physical fixes & 6 automated lint sentinels (`DIRECTIONAL_VORONOI_ANTITILE_BANNED` [ERROR], `WEAR_BREAKUP_UV_SEAM_RISK` [ERROR], `WOOD_PROCEDURAL_WAVE_CARTOON`, `DARK_ABS_BUMP_TOO_COARSE`, `DARK_ABS_ALBEDO_WASHED_OUT`, `CERAMIC_UNWARPED_VORONOI_POLKADOTS`, `DIAMOND_DISPERSION_BOOST_HIGH`).
- **Structural & Ergonomic Spatial Wear-Zone Engine (`wear_zones`)** — backed by real-world tribology (`references/05_wear_tribology_and_spatial_zones.md`), `NG_CAD_Curvature_AO_Mask` (`NODEGROUP_VERSION="1.3"` with `Raw Convex Edge` convexity gating & razor-thin `(4*m*(1-m))^4 * 0.35` primer lip), `audit_scene()` 3D part-adjacency telemetry, Blender 5.2.1 Geometry Nodes `add_wear_proximity_attribute()`, and `NG_Spatial_Hotspot_Mask`.

---

## Core Workflow (`SUB 3A -> SUB 3B -> QA 6A -> V3 Lock -> SUB 3C`)

```text
Phase 0: Read-Only Scene, Part-Adjacency, 3-Tier UV & Shading Hygiene Audit
         (mm-scale blocker, uv_stretch_p90 > 3.5 -> AUTO_UV_METRIC, NURBS custom normals, bevels)
   ↓
Phase 1 & 1.5: Structural Material BOM + Simple-Prompt Autopilot + Spatial Wear-Zone Analysis (wear_zones)
   ↓
Phase 2: Mandatory Dual-Track Web Research (Physical Optics + 3D Artist Recipes)
         + On-Demand Poly Haven CC0 Photogrammetry Fetch (assets/textures/cache/)
   ↓
[User Gate or Simple-Prompt Autopilot Execution]: Wear Tier (0-3) & Commercial Rig Routing
   ↓
Phase 3 (SUB 3A): Non-Destructive Poly Haven HDRI / 4 Specialized Commercial Lookdev Rigs
                  (standard | metal_darkroom | jewelry_caustics | textile_raking | beverage_backlit)
   ↓
Phase 4 (SUB 3B): 3-Tier Multi-Layer Cycles 5.2.1 PBR + PBR_AutoUV + 3D-Space Wear Breakup + 6-Band Cauchy
   ↓
Phase 5 (QA 6A -> V3 -> SUB 3C): Automated Physical & Anti-CG Lint + Dual Solo Masks + 4-Cam Renders
                                 -> Scene Restore + Pack Assets + Lighting Handoff Report
```

---

## Installation

### Option A — Workspace-Scoped (Recommended for Project Repos)
Copy or clone this folder into your workspace's `.agents/skills/` directory:

```text
<your-workspace>/
└── .agents/
    └── skills/
        └── lizi-pbr-skill/
            ├── SKILL.md
            ├── LICENSE
            ├── assets/
            ├── examples/
            ├── references/
            └── scripts/
```

### Option B — Global User Installation (Available Across All Projects)
Copy `lizi-pbr-skill/` into your global Antigravity skills folder:

- **macOS / Linux**: `~/.gemini/antigravity/skills/lizi-pbr-skill/`
- **Windows**: `%USERPROFILE%\.gemini\antigravity\skills\lizi-pbr-skill\`

Verify all 29 bundled CC0 offline assets at any time using Python's standard library (zero pip dependencies):

```bash
python scripts/fetch_cc0_assets.py --verify
```

---

## Directory Overview

```text
lizi-pbr-skill/
├── .gitignore                                    # Excludes __pycache__/, *.blend1, assets/textures/cache/* (keeps cache/README.md)
├── LICENSE                                       # CC BY-NC-SA 4.0 (Strictly Non-Commercial / No Resale) + upstream CC0 asset notice
├── SKILL.md                                      # 栗子老师的材质 Skill v1.3.0 entry point, Simple-Prompt Autopilot, 6-phase SOP & 12 Anti-CG Guardrails
├── README.md                                     # This guide
├── assets/
│   ├── manifest.json                             # Offline v1.1.0 registry (4 CC0 Studio HDRIs + 25 universal micro-defect slots)
│   ├── hdri/                                     # 4 bundled 2K Poly Haven CC0 Studio HDRIs (~21 MB total, works offline)
│   │   ├── neutral_softbox_studio_small_09_2k.exr
│   │   ├── high_contrast_strip_monochrome_studio_04_2k.hdr
│   │   ├── soft_wrap_studio_small_08_2k.exr
│   │   └── commercial_beauty_wooden_studio_19_2k.hdr
│   └── textures/
│       ├── imperfections/                        # 25 seamless 2K Non-Color CC0 universal wear/micro-detail PNGs (~52 MB, offline)
│       ├── cache/                                # Gitignored local on-demand Poly Haven CC0 photogrammetry PBR cache
│       │   └── README.md                         # Tracked cache usage & layout documentation
│       └── custom/                               # Drop your own 4K/8K textures here for highest-priority auto-override
│           └── README.md
├── references/                                   # Progressive-disclosure technical manuals
│   ├── 01_cycles_52_api_and_pitfalls.md          # Blender 5.2.1 sockets, IDs, 3-Tier UV matrix, caustics & automated lint sentinels
│   ├── 02_physical_optical_database.md           # Hybrid photogrammetry, 6-band Cauchy dispersion, n/k, F82, Ra->r & micro-scales
│   ├── 03_cycles_shader_patterns_and_mask_algebra.md  # Cycles 5.2.1 commercial shader patterns & mask algebra
│   ├── 04_commercial_material_recipes.md         # 12 commercial families, 12 Anti-CG forensic recipes & 8-class defect stacks (v1.3)
│   └── 05_wear_tribology_and_spatial_zones.md    # Real-world tribology, 3D wear breakup, convexity gating & 9-archetype atlas (v1.3)
├── scripts/                                      # Dual-mode (Blender MCP + Headless CLI) Python modules
│   ├── __init__.py                               # Exports auto_fix_uv_real_world_scale, resolve_polyhaven_pbr_set, etc.
│   ├── pbr_core.py                               # Cycles 5.2.1 primitives, PBR_AutoUV metric UV solver, Poly Haven resolver, GeoNodes proximity, GpuCyclesMutex
│   ├── pbr_scene_audit.py                        # Phase 0 scene/scale/UV-stretch(>3.5)/custom-normal/part-adjacency audit
│   ├── pbr_calib_studio.py                       # Phase 3 SUB 3A HDRI studio + 4 specialized commercial lookdev rigs (incl. jewelry_caustics & 34° textile_raking)
│   ├── pbr_nodegroups.py                         # 11 reusable Cycles 5.2.1 ShaderNodeGroups (v1.3: Raw Convex Edge, thin primer lip, 6-band Cauchy diamond)
│   ├── pbr_builders.py                           # Parameterized 3-tier builders for 12 families (v1.3: 3D wear breakup, acid-etched AG glass, clean dark ABS, crisp stoneware)
│   ├── pbr_lint_and_solo.py                      # Physical + 6 automated Anti-CG lint rules, DoF-safe Solo mask, 4-cam suite & SUB 3C handoff
│   └── fetch_cc0_assets.py                       # Stdlib Poly Haven CC0 on-demand PBR searcher/fetcher, HDRI downloader & verifier
└── examples/                                     # Ready-to-run material_spec.json reference examples
    ├── spec_automotive_obsidian.json             # Flagship sports car (Metallic Flake, Carbon, Tire, Headlight, Weathered Ti)
    ├── spec_horology_titanium_watch.json         # Mechanical watch (Grade-5 Ti n/k, 2.2mm Perlage, Sunburst, Sapphire AR, Leather)
    └── spec_cosmetic_glass_bottle.json           # Cosmetic/perfume bottle (Frosted Glass, Amber Liquid, Rose Gold, Foil Label, Cream SSS)
```

---

## What's New in Skill `v1.3.0`

1. **Simple-Prompt Autopilot Decision Matrix (`SKILL.md`)**: Maps casual 1-sentence prompts directly to `wear_tier (0–3)`, `studio_rig`, and production-grade physical defaults.
2. **Zero UV-Seam Cuts & Zero Flat-Wall Paint Blobs**: `ALWAYS_3D_OBJECT_BOX_SLOTS = ("edge_wear_grunge", "impact_chips_dents", "chip_breakup")` always sample in continuous 3D `OBJECT_BOX` (enforced by `WEAR_BREAKUP_UV_SEAM_RISK` ERROR), and `wear_zones` with `effect="edge_chip_metal"` automatically gate via `NG_CAD_Curvature_AO_Mask`'s new `Raw Convex Edge` output (`NODEGROUP_VERSION="1.3"`).
3. **Macro-Resolved Acid-Etched AG Glass**: `frosted_ag_glass` locks crisp crystalline micro-grain (`etch_scale=4200`, `flake_scale=6800`, `flake_strength=0.115`, `Roughness=0.25±0.025`, `Metallic=0.34`, `Coat 0.40 @ 0.16`) while clamping flagship `smudge_strength` to `0.0` (Tier 0) / `<= 0.025` (Tier 1).
4. **Authentic Dark ABS Scratches & Clean Thin Chip Lip**: Eliminates bright-grey stamped rice-grain streaks (`0.0` diffuse whitening on dark ABS & Tier 0–2; sparse edge-gated grazing roughness drop `-0.10..-0.16` + `8–20 µm` grooves) and tightens `Chip Primer Border` (`0.485..0.515` cliff + `(4*m*(1-m))^4 * 0.35`, `0.82`/`0.72` multiplier — zero wide charcoal soot bands!).
5. **6-Band Physical Cauchy Diamond + `jewelry_caustics` Rig**: `NG_Dispersion_Glass_RGB` uses 6 unity-sum `ShaderNodeBsdfGlass` (`MULTI_GGX`) wavelength bands (`656–420 nm`, `n_d=2.4175`, `V_d=55.3`, default `dispersion_boost=1.0`, linter warning `DIAMOND_DISPERSION_BOOST_HIGH` if `> 1.35`) paired with `studio_rig="jewelry_caustics"` (`blur_glossy=0.05`, `sample_clamp_indirect=0.0`, pinpoint sparkle keys over satin `Roughness=0.42` table).
6. **Crisp Sandy Raw-Clay Stoneware + Lifted `34°` Raking Rig**: `_build_wabi_sabi_stoneware_nodes` always layers 2-octave `0.15–0.55 mm` sandy clay tooth (`2000`/`5400`, `0.00028 m`, `strength=0.75–0.82`) + warm Shigaraki kiln mottling + warped/clustered flecks, paired with `textile_raking`'s lifted **`34°`** key + new **`45°`** `Calib_Textile_HighMicroRim`.

---

## Specialized Commercial Lookdev Calibration Rigs (`SUB 3A` `studio_rig`)

`pbr_calib_studio.activate_calib_studio(..., studio_rig="standard"|"metal_darkroom"|"jewelry_caustics"|"textile_raking"|"beverage_backlit", enable_caustics=False)` ships 5 lookdev modes built strictly for Blender 5.2.1 (`AgX`, bounded shadow-only HDRI contrast + `<30.0` soft highlight shoulder, zero `.use_nodes` access, 8-corner 4-camera suite, 1-click `restore_original_scene()`):

| `studio_rig` | Lighting Architecture | Ideal Subject Archetypes |
|---|---|---|
| **`standard`** *(default)* | Unobstructed Poly Haven HDRI (`neutral` floor `0.10`/bg `0.07`, or `luxury_dark` floor `0.018`/bg `0.018`) + optional `add_commercial_key_rim` | General color-accurate calibration & minimalist industrial design |
| **`metal_darkroom`** | `0.18×` ambient HDRI (`contrast=1.45`) + **2 V-Gradient Strip Area Lights** + overhead hairline strip + 3 matte-black negative-fill cards (optional `enable_caustics=True`) | Watches, fountain pens, smartphones, cameras, drill presses, field radios, PC chassis |
| **`jewelry_caustics`** *(v1.3)* | `max_bounces=24`, `transmission=16`, `glossy=12`, **`blur_glossy=0.05`, `sample_clamp_indirect=0.0`** + **2 pinpoint `0.032–0.06 m` sparkle disk lights** (`28°–32°` spread) + V-grad fill + 2 dark cards over **`Roughness=0.42` satin dark table** | Diamonds, high-dispersion crystal prisms, luxury gemstone rings & necklaces |
| **`textile_raking`** *(v1.3)* | `0.35×` ambient HDRI (`contrast=1.18`) + **lifted `34°` raking key softbox** (`spread=60°`) + `1:5` cool-neutral shadow fill + back sheen + **`45°` `Calib_Textile_HighMicroRim`** | Woven linen, velvet, acoustic mesh, full-grain leather, walnut wood, raw stoneware |
| **`beverage_backlit`** | `0.16×` ambient HDRI (`contrast=1.35`, auto `optics_glass`) + **narrow backlit rear translucent scrim** + **2 tall `1:9` vertical rim strips** + **front-center matte-black dark flag** | Wine, champagne, spirits & luxury glass perfume bottles (ZERO center glare blowout!) |

---

## Quickstart (CLI & Blender MCP)

### Interactive Mode (Blender MCP — Simple-Prompt Autopilot!)
Open any clay `.blend` scene with Blender MCP connected and just prompt naturally in one sentence, e.g.:
> *"帮我给这台复古旁轴相机做写实商业材质，稍微带一点日常使用痕迹，出高清渲染图看看。"*

The Skill's **Simple-Prompt Autopilot** automatically runs Phase 0 audit → maps `"日常使用痕迹"` to `wear_tier=2` → selects `studio_rig="metal_darkroom"` → researches optics & fetches any needed Poly Haven CC0 photogrammetry maps → builds 3D-space convexity-gated shaders → passes all automated Anti-CG lint & Solo mask checks → renders calibrated lookdev stills!

### Headless CLI Mode (Blender 5.2+)
```bash
# 1. Phase 0: Audit scene scale, part adjacency, UV stretch (>3.5), custom normals & shading hygiene
blender --background hero.blend --python scripts/pbr_scene_audit.py -- --output specs/material_scene_audit.json

# 2. Phase 2: Search & auto-fetch real Poly Haven CC0 photogrammetry base sets into gitignored assets/textures/cache/
python scripts/fetch_cc0_assets.py --search "walnut wood"
python scripts/fetch_cc0_assets.py --fetch-pbr smoked_walnut_veneer --res 2k

# 3. Phase 3 (SUB 3A): Activate specialized commercial calibration studio rig (pass --save-blend to persist!)
blender --background hero.blend --python scripts/pbr_calib_studio.py -- activate --preset neutral_softbox --studio-mood luxury_dark --studio-rig metal_darkroom --save-blend hero_calib.blend
blender --background hero.blend --python scripts/pbr_calib_studio.py -- activate --preset high_contrast_strip --studio-mood luxury_dark --studio-rig jewelry_caustics --save-blend hero_calib.blend
blender --background hero.blend --python scripts/pbr_calib_studio.py -- activate --preset soft_wrap --studio-rig textile_raking --save-blend hero_calib.blend
blender --background hero.blend --python scripts/pbr_calib_studio.py -- activate --preset high_contrast_strip --studio-mood luxury_dark --studio-rig beverage_backlit --save-blend hero_calib.blend

# 4. Phase 4 (SUB 3B): Build materials from a material_spec.json (with optional global wear-tier override)
blender --background hero_calib.blend --python scripts/pbr_builders.py -- --spec examples/spec_horology_titanium_watch.json --wear-tier 2 --save-blend hero_lookdev.blend

# 5. Phase 5: Automated physical + Anti-CG linter, Dual Solo masks, 4-cam renders & SUB 3C handoff
blender --background hero_lookdev.blend --python scripts/pbr_lint_and_solo.py -- lint
blender --background hero_lookdev.blend --python scripts/pbr_lint_and_solo.py -- solo --material M_Chassis_PowderCoat_Olive --mask "Convex Wear Mask" --output renders/solo_convex.png
blender --background hero_lookdev.blend --python scripts/pbr_lint_and_solo.py -- solo --material M_Chassis_PowderCoat_Olive --mask "Wear_Zones_Mask" --output renders/solo_zones.png
blender --background hero_lookdev.blend --python scripts/pbr_lint_and_solo.py -- calib --output renders/calib_suite --samples 64
blender --background hero_lookdev.blend --python scripts/pbr_lint_and_solo.py -- handoff --spec examples/spec_horology_titanium_watch.json --output specs/material_handoff.md

# 6. V3 Lock: Restore scene, save clean .blend, pack assets, and run strict packed lint (--check-packed)
blender --background hero_lookdev.blend --python scripts/pbr_calib_studio.py -- restore --save-blend hero_v3_clean.blend
blender --background hero_v3_clean.blend --python scripts/pbr_lint_and_solo.py -- lint --check-packed
```

---

## Requirements & License

- **Blender**: `5.2.0+ LTS` with Cycles (`OPTIX` / `CUDA` / `CPU`). Built strictly for Blender 5.2+ APIs (zero deprecated `.use_nodes`, zero removed `ShaderNodeBsdfGlossy`, zero Cycles-broken `ShaderNodeShaderToRGB`).
- **Python**: Blender's bundled Python (with `bmesh` + `numpy`) for all shader & Auto-UV scripts; standard Python 3.10+ (stdlib only) for `scripts/fetch_cc0_assets.py`.
- **Skill Original Code, Docs & Workflow License (`CC BY-NC-SA 4.0` — Strictly Non-Commercial / No Resale)**:
  - Authored and freely open-sourced by **栗子老师（抖音：`是栗子老师呀`）** at **[https://github.com/Dalizi2026/lizi-pbr-skill](https://github.com/Dalizi2026/lizi-pbr-skill)**.
  - Free for personal learning, research, and attributed non-commercial sharing. **Strictly prohibited from paid resale, repackaging, stripping attribution, or distribution in paid groups/courses.** See [LICENSE](./LICENSE).
- **Upstream Public-Domain Assets (`CC0 1.0 Universal`)**: All 4 bundled Poly Haven studio HDRIs (`assets/hdri/`), 25 bundled universal CC0 micro-defect maps (`assets/textures/imperfections/`), and on-demand cached Poly Haven photogrammetry sets (`assets/textures/cache/`) remain under their upstream **CC0 1.0 Universal** license.
