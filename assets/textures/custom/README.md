# Custom Imperfection & Wear Texture Overrides (`assets/textures/custom/`)

Drop your own high-resolution (4K / 8K / 16-bit PNG or 32-bit EXR) surface imperfection, scratch, smudge, grunge, weave, or micro-defect maps into this folder to **automatically override** any bundled CC0 slot without editing scripts or `assets/manifest.json`.

## Automatic Override Precedence

When **栗子老师的材质 Skill (`lizi-pbr-skill`)** loads an imperfection slot `<slot_name>`, it resolves textures in this exact order:

1. **User Custom Override** (highest priority): `assets/textures/custom/<slot_name>.<ext>`
   - Supported extensions checked in order: `.exr`, `.png`, `.tif`, `.tiff`, `.jpg`, `.jpeg`
   - Example: dropping `micro_scratches.exr` or `edge_wear_grunge.png` here immediately overrides the bundled 2K CC0 map across all builders.
2. **Bundled CC0 Pack (25 Maps)**: `assets/textures/imperfections/<slot_name>.png` (registered in `assets/manifest.json`).
3. **100% Procedural Fallback**: Cycles 5.2.1 native procedural node graphs if a file is missing.

## Supported Semantic Slots (25 Maps — v1.1 Multi-Layer Imperfection Library)

| Slot Filename Stem | Map Type | Color Space | Convention / Notes |
| --- | --- | --- | --- |
| `micro_scratches` | `height` | `Non-Color` | Pure `0.0` black base + crisp `0.6–2.0 px` multi-weight hairlines; `invert_for_inward_scratch: true`. |
| `heavy_wear_scratches` | `height` | `Non-Color` | Pure `0.0` black base + localized `1.0–3.5 px` abrasion gouges & scuff bundles; `invert_for_inward_scratch: true`. |
| `scratch_plastic_scuffs` | `height` | `Non-Color` | Pure `0.0` black base + wider cloudy polymer drag-scuff bands & rub patches; `invert_for_inward_scratch: true`. |
| `scratch_glass_sleeks` | `height` | `Non-Color` | Pure `0.0` black base + ultra-sparse hair-thin straight optical crystal sleeks; `invert_for_inward_scratch: true`. |
| `scratch_leather_creases` | `height` | `Non-Color` | Pure `0.0` black base + organic branching flex-crease veins & pull-up leather trails; `invert_for_inward_scratch: false`. |
| `pitting_micro_dents` | `height` | `Non-Color` | Pure `0.0` black base + pinpoint cast/molded concave micro-dents (坑点凹坑); `invert_for_inward_scratch: true`. |
| `impact_chips_dents` | `height` | `Non-Color` | Pure `0.0` black base + sparse localized impact nicks, edge dings & gouged craters; `invert_for_inward_scratch: true`. |
| `fingerprints_smudges` | `roughness` | `Non-Color` | Seamless organic greasy oil/fingerprint ridge clusters for grazing-angle roughness breakup. |
| `wipe_marks_directional` | `roughness` | `Non-Color` | Pure `0.0` black base + soft directional microfiber cloth wiping haze ribbons (screens, lacquer, dark plastic, lenses). |
| `water_spots_mineral` | `roughness` | `Non-Color` | Pure `0.0` black base + dried capillary coffee-ring water spots & mineral residue (glass, chrome, car paint, ceramic). |
| `oil_grime_streaks` | `roughness` | `Non-Color` | Pure `0.0` black base + directional contact grease streaks & gravity drip runs (industrial props, painted metal, rubber). |
| `edge_wear_grunge` | `mask` | `Non-Color` | Coherent multi-scale chipped-paint & flaked-enamel islands with jagged fractured coastlines (zero salt-and-pepper static). |
| `oxidized_patina_mottle` | `mask` | `Non-Color` | Seamless organic tarnish & oxidation variation clouds (aged brass, bronze, copper, weathered steel). |
| `dust_speckle` | `mask` | `Non-Color` | Pure `0.0` black base + crisp micro-dust specks and fibrous lint flecks for zero-specular dust layers. |
| `surface_roughness_var` | `roughness` | `Non-Color` | Broad low-frequency subtle studio mottle/cloudiness so surfaces never look uniformly CG-flat. |
| `swirl_marks_normal` | `normal` | `Non-Color` | Seamless OpenGL tangent-space RGB normal map (`+Y` up): dense hair-thin concentric rotary-buffer swirls for `Coat Normal`. |
| `brushed_linear` | `height` | `Non-Color` | Ultra-fine high-frequency horizontal brushed metal hairlines. |
| `perlage_rotation` | `rotation` | `Non-Color` | Overlapping circular engine-turned Swiss horology Perlage angle map (`0..1` -> `0..360°`) for `Anisotropic Rotation`. |
| `carbon_twill_mask` | `mask` | `Non-Color` | Seamless 2x2 3K twill carbon weave warp/weft mask (`0` = weft, `1` = warp). |
| `carbon_twill_normal` | `normal` | `Non-Color` | Seamless OpenGL tangent-space RGB normal map (`+Y` up) matching `carbon_twill_mask`. |
| `leather_pores` | `height` | `Non-Color` | Seamless organic photogrammetry pebble grain + fine skin pore height map for full-grain leather. |
| `fabric_weave_height` | `height` | `Non-Color` | Seamless 3D spun-yarn plain-weave Belgian linen & upholstery textile height map (`tile_size_m: 0.04`). |
| `fabric_weave_normal` | `normal` | `Non-Color` | Seamless OpenGL tangent-space RGB normal map (`+Y` up) matched 1:1 to `fabric_weave_height`. |
| `fabric_pilling_fuzz` | `roughness` | `Non-Color` | Organic textile nap-wear sheen breakup & subtle clustered wool pilling tufts (zero hard scratches). |
| `wood_grain_pores` | `height` | `Non-Color` | Seamless open-pore architectural wood veneer grain & elongated vessel pores + subtle varnish drag lines. |

## Important Conventions

- **Seamless Tiling**: All maps should tile seamlessly on both U and V axes.
- **Pure `0.0` Background for Defect Maps**: Scratch, dent, scuff, water-spot, wipe-mark, and dust masks should sit on a pure `0.0` black background so downstream `scratch_contrast`, `scratch_strength`, and `pitting_strength` controls never fog clean areas.
- **Normal Map Convention**: Use **OpenGL (`+Y` Green Up)** tangent-space normal maps (Blender / Cycles standard). If importing DirectX normal maps, invert the Green channel before saving.
- **Glossiness Maps**: If your custom map is a Glossiness (`GLOSS`) map rather than Roughness (`ROUGH`), invert it (`1.0 - gloss`) or set `textures.gloss` in `material_spec.json` for automatic inversion.
- **Downloading More CC0 Assets**: Use `scripts/fetch_cc0_assets.py` to fetch additional Poly Haven CC0 studio HDRIs (2K/4K/8K) or CC0 texture maps directly into `assets/hdri/` or this `custom/` directory.
