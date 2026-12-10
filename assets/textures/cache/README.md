# On-Demand Poly Haven CC0 PBR Cache (`assets/textures/cache/`)

> **Gitignored Local Cache** — This directory is ignored by Git (only this `README.md` is tracked) so the **栗子老师的材质 Skill (`lizi-pbr-skill`)** repository stays lean (`~73 MB` with the 4 bundled Studio HDRIs + 25 universal CC0 micro-defect maps) while agents and artists can pull real 2K/4K photogrammetry base PBR sets on demand.

## How the Hybrid Asset Architecture Works (Skill v1.2)

- **Always Offline & Bundled (~73 MB)**:
  - `assets/hdri/` — 4 CC0 Poly Haven Studio HDRIs (`2K` EXR/HDR).
  - `assets/textures/imperfections/` — 25 universal CC0 micro-defect, scratch, grime, weave, pore, and rotation maps.
- **On-Demand Local Cache (This Folder)**:
  - For real organic and photogrammetry substrates (walnut/oak hardwood, plywood, Belgian linen, woven acoustic fabric, velvet, full-grain leather, ceramic, stoneware, concrete, cast metal), `scripts/fetch_cc0_assets.py` queries Poly Haven's public CC0 API at runtime during Phase 2 and caches downloaded PBR sets locally here so subsequent builds reuse them instantaneously without re-downloading or bloating GitHub.

## Directory Layout

```text
assets/textures/cache/
├── README.md                          # Tracked documentation (this file)
├── _polyhaven_textures_index.json     # Lightweight Poly Haven catalog cache (24h TTL)
└── <asset_id>/                        # One folder per fetched Poly Haven CC0 texture set
    ├── <asset_id>_albedo_2k.jpg       # Diffuse / Albedo (Color Space: sRGB)
    ├── <asset_id>_nor_gl_2k.jpg       # OpenGL (+Y Up) Tangent Normal (Color Space: Non-Color)
    ├── <asset_id>_roughness_2k.jpg    # Roughness (Color Space: Non-Color)
    ├── <asset_id>_displacement_2k.jpg # Displacement / Height (Color Space: Non-Color)
    └── meta.json                      # CC0 license, source URL, real-world tile_size_m, MD5s
```

## Quick Usage

### CLI

```bash
# Ranked search across Poly Haven's CC0 texture catalog (uses 24h local index)
python scripts/fetch_cc0_assets.py --search "walnut wood"
python scripts/fetch_cc0_assets.py --search "linen fabric" --category fabric --limit 8

# Fetch a specific CC0 PBR set at 2K into assets/textures/cache/<asset_id>/
python scripts/fetch_cc0_assets.py --fetch-pbr black_walnut_veneer_02 --res 2k

# Search + auto-fetch top matching CC0 PBR set in one command
python scripts/fetch_cc0_assets.py --auto-fetch "dark woven fabric" --res 2k
```

### Python / Blender 5.2.1 LTS Import

```python
from fetch_cc0_assets import (
    search_polyhaven_textures,
    fetch_polyhaven_pbr_set,
    auto_fetch_material_textures,
)

# Direct lookup or one-call auto-fetch (instant zero-network cache hit once downloaded)
pbr = fetch_polyhaven_pbr_set("black_walnut_veneer_02", res="2k")
# Returns:
# {
#   "asset_id": "black_walnut_veneer_02",
#   "cache_dir": ".../assets/textures/cache/black_walnut_veneer_02",
#   "albedo": ".../black_walnut_veneer_02_albedo_2k.jpg",          # sRGB
#   "normal": ".../black_walnut_veneer_02_nor_gl_2k.jpg",          # Non-Color (OpenGL +Y)
#   "roughness": ".../black_walnut_veneer_02_roughness_2k.jpg",    # Non-Color
#   "displacement": ".../black_walnut_veneer_02_displacement_2k.jpg",  # Non-Color
#   "tile_size_m": 1.0,
#   "normal_convention": "OPENGL",
#   "license": "CC0",
#   "source_url": "https://polyhaven.com/a/black_walnut_veneer_02",
#   "cache_hit": True,
# }
```

## Conventions & Maintenance

- **Normal Map Convention**: `fetch_polyhaven_pbr_set()` strictly prefers `nor_gl` (OpenGL `+Y` Green Up, Blender/Cycles standard) over `nor_dx`.
- **Real-World Physical Scale**: `tile_size_m` is automatically converted from Poly Haven's real-world photogrammetry `dimensions` (millimeters -> meters) and saved into `meta.json`.
- **Integrity & Cache Hits**: Every downloaded map is MD5-verified and file-header validated. Re-running with the same `asset_id` and `res` returns an instant zero-network cache hit.
- **License**: All textures fetched from Poly Haven are **CC0 (Public Domain)** — free for commercial and offline packed `.blend` delivery.
- **Clearing the Cache**: Safe to delete any `<asset_id>/` subfolder or `_polyhaven_textures_index.json` at any time; they will be transparently re-fetched on demand.
