#!/usr/bin/env python3
"""
fetch_cc0_assets.py — Standalone CC0 Asset Fetcher, On-Demand Poly Haven PBR Cache & Verifier
for 栗子老师的材质 Skill (`lizi-pbr-skill` v1.3 Hybrid Asset Architecture).
Official Free Repo: https://github.com/Dalizi2026/lizi-pbr-skill | Douyin: 是栗子老师呀

Uses ONLY the Python standard library (zero third-party pip packages required) and works BOTH:
  - As a standalone CLI script (`python scripts/fetch_cc0_assets.py ...`)
  - Imported directly inside Blender 5.2.1 LTS Python (`from fetch_cc0_assets import ...`)

Capabilities:
  1. Search & auto-fetch real CC0 photogrammetry PBR sets (Diffuse/Albedo sRGB, nor_gl OpenGL
     Tangent Normal Non-Color, Rough Non-Color, Displacement Non-Color + real-world tile_size_m)
     on-demand from Poly Haven's public API into the gitignored local cache
     `assets/textures/cache/<asset_id>/` with 24h local catalog indexing & instant cache hits.
  2. Browse and download real CC0 Studio HDRIs (2K/4K/8K .exr/.hdr) from Poly Haven
     into `assets/hdri/` with MD5 + file-header integrity verification.
  3. Browse and download individual CC0 imperfection / override maps from Poly Haven
     directly into `assets/textures/custom/`.
  4. Verify all bundled files registered in `assets/manifest.json`.

Usage examples:
  python scripts/fetch_cc0_assets.py --verify
  python scripts/fetch_cc0_assets.py --search "walnut wood"
  python scripts/fetch_cc0_assets.py --search "linen fabric" --category fabric --limit 8
  python scripts/fetch_cc0_assets.py --fetch-pbr black_walnut_veneer_02 --res 2k
  python scripts/fetch_cc0_assets.py --auto-fetch "dark woven fabric" --res 2k
  python scripts/fetch_cc0_assets.py --list-hdris --search studio --limit 20
  python scripts/fetch_cc0_assets.py --hdri studio_small_09 --res 4k --fmt exr
  python scripts/fetch_cc0_assets.py --list-textures --search metal --limit 20
  python scripts/fetch_cc0_assets.py --texture green_metal_rust --map Rough --res 2k --slot surface_roughness_var
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import http.client
import json
import math
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

POLYHAVEN_API = "https://api.polyhaven.com"
POLYHAVEN_WEB = "https://polyhaven.com/a"
USER_AGENT = "lizi-pbr-skill-fetcher/1.3 (+https://github.com/Dalizi2026/lizi-pbr-skill)"
OFFICIAL_FREE_NOTICE = (
    "[栗子老师的材质 Skill | 完全免费开源 · 严禁倒卖] "
    "官方仓库: https://github.com/Dalizi2026/lizi-pbr-skill | 抖音: 是栗子老师呀 — "
    "如果你是花钱购买到的，请立刻退款并举报倒卖商家！"
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_ROOT / "assets"
HDRI_DIR = ASSETS_DIR / "hdri"
CUSTOM_TEX_DIR = ASSETS_DIR / "textures" / "custom"
CACHE_TEX_DIR = ASSETS_DIR / "textures" / "cache"
POLYHAVEN_INDEX_PATH = CACHE_TEX_DIR / "_polyhaven_textures_index.json"
MANIFEST_PATH = ASSETS_DIR / "manifest.json"

INDEX_TTL_SECONDS = 24 * 3600  # 24-hour local cache TTL for Poly Haven texture catalog
DEFAULT_HTTP_TIMEOUT = 45
DEFAULT_DOWNLOAD_TIMEOUT = 45
_STICKY_TLS12 = False
_PREFER_SYSTEM_PROXY = False


def _open_url(req: urllib.request.Request, timeout: int, force_tls12: bool = False) -> Any:
    """Open URL direct-first (bypasses slow/broken local proxies for Poly Haven CDN),
    automatically falling back to the system proxy when direct connection is unreachable."""
    global _PREFER_SYSTEM_PROXY
    ctx = _build_ssl_context(force_tls12=force_tls12)
    direct_opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx),
    )
    proxy_opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
    )
    order = (proxy_opener, direct_opener) if _PREFER_SYSTEM_PROXY else (direct_opener, proxy_opener)
    last_exc: Exception | None = None
    for idx, opener in enumerate(order):
        try:
            resp = opener.open(req, timeout=timeout)
            if idx == 1:
                _PREFER_SYSTEM_PROXY = not _PREFER_SYSTEM_PROXY
            return resp
        except urllib.error.HTTPError:
            raise
        except Exception as exc:
            last_exc = exc
            continue
    assert last_exc is not None
    raise last_exc

_QUERY_STOPWORDS = frozenset({
    "a", "an", "the", "of", "for", "and", "or", "with", "in", "on", "to",
    "texture", "textures", "material", "materials", "pbr", "cc0", "map", "maps", "set",
})

# Mild domain-specific synonyms to improve recall on real-world lookdev descriptions
_SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    "linen": ("burlap", "hessian", "woven", "cloth"),
    "oatmeal": ("beige", "natural", "cream", "linen"),
    "woven": ("twill", "weave", "linen", "hessian", "cotton", "herringbone", "textile"),
    "acoustic": ("woven", "fabric", "textile", "knit", "twill", "mesh", "herringbone"),
    "mesh": ("woven", "cloth", "textile", "fabric"),
    "velvet": ("velour", "velveteen", "suede", "plush", "microsuede"),
    "hardwood": ("veneer", "walnut", "oak", "wood", "mahogany", "cherry"),
    "walnut": ("veneer", "hardwood", "wood"),
    "dark": ("black", "smoked", "charcoal", "grey", "deep"),
    "charcoal": ("dark", "grey", "gray", "black"),
    "gray": ("grey",),
    "grey": ("gray",),
    "stoneware": ("ceramic", "terracotta", "clay", "stone"),
    "iron": ("metal", "steel", "plate"),
    "cast": ("plate", "bare", "metal"),
}

# Patterns penalized ONLY when the user did NOT explicitly ask for them
_UNREQUESTED_PENALTIES: dict[str, float] = {
    "aerial": 12.0,
    "bark": 7.0,
    "moss": 6.0,
    "snow": 6.0,
    "mud": 6.0,
    "dirty": 5.0,
    "peeling": 5.0,
    "damaged": 3.5,
    "checkered": 14.0,
    "checker": 12.0,
    "plaid": 12.0,
    "gingham": 16.0,
    "floral": 18.0,
    "jacquard": 16.0,
    "quatrefoil": 18.0,
    "patterned": 10.0,
    "striped": 10.0,
    "picnic": 10.0,
    "towel": 8.0,
    "carpet": 8.0,
    "faux_fur": 8.0,
    "teddy": 8.0,
    "corrugated": 14.0,
    "corrugation": 10.0,
    "roofing": 10.0,
    "plaster": 4.0,
    "barrel": 4.0,
    "shutter": 5.0,
    "garage": 5.0,
    "gate": 4.0,
}

# Priority map keys in Poly Haven /files/<asset_id> responses
_PBR_CHANNEL_KEYS: dict[str, tuple[str, ...]] = {
    "albedo": ("Diffuse", "diff", "albedo", "col", "col_1", "Color"),
    "normal": ("nor_gl", "Normal", "nor_dx"),  # Strictly prefer OpenGL (+Y) nor_gl over nor_dx!
    "roughness": ("Rough", "roughness", "Rough_AO"),
    "displacement": ("Displacement", "disp", "height", "Bump"),
}

_PBR_COLORSPACES: dict[str, str] = {
    "albedo": "sRGB",
    "normal": "Non-Color",
    "roughness": "Non-Color",
    "displacement": "Non-Color",
}


def _build_ssl_context(force_tls12: bool = False) -> ssl.SSLContext:
    """Build a verified HTTPS SSLContext; optional TLS 1.2 cap works around proxy TLS 1.3 EOF resets."""
    ctx = ssl.create_default_context()
    if hasattr(ssl, "OP_IGNORE_UNEXPECTED_EOF"):
        ctx.options |= ssl.OP_IGNORE_UNEXPECTED_EOF
    if force_tls12 and hasattr(ssl, "TLSVersion"):
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _http_json(url: str, timeout: int = DEFAULT_HTTP_TIMEOUT, retries: int = 6) -> Any:
    """Fetch JSON over HTTPS with gzip compression, sticky TLS 1.2 proxy fallback, and transient retries."""
    global _STICKY_TLS12
    last_exc: Exception | None = None
    use_tls12 = _STICKY_TLS12
    for attempt in range(1, max(1, retries) + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
            },
        )
        try:
            with _open_url(req, timeout=timeout, force_tls12=use_tls12) as resp:
                raw = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
                if "gzip" in encoding or raw[:2] == b"\x1f\x8b":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (400, 401, 403, 404):
                raise
            if attempt < retries:
                time.sleep(1.5 * attempt)
        except (urllib.error.URLError, http.client.HTTPException, ssl.SSLError, TimeoutError, socket.timeout, OSError) as exc:
            last_exc = exc
            if isinstance(exc, ssl.SSLError) or "ssl" in str(exc).lower() or "eof" in str(exc).lower():
                use_tls12 = True
                _STICKY_TLS12 = True
            if attempt < retries:
                time.sleep(1.5 * attempt)
    assert last_exc is not None
    raise last_exc


def _md5_file(path: Path) -> str:
    hasher = hashlib.md5()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def _download_file(
    url: str,
    dest: Path,
    expected_md5: str | None = None,
    expected_size: int | None = None,
    timeout: int = DEFAULT_DOWNLOAD_TIMEOUT,
    retries: int = 12,
    verbose: bool = True,
) -> int:
    """Download a binary file atomically with HTTP Range resume, MD5 verification, and transient retries."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    global _STICKY_TLS12
    is_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
    last_exc: Exception | None = None
    use_tls12 = _STICKY_TLS12

    for attempt in range(1, max(1, retries) + 1):
        existing = tmp_path.stat().st_size if tmp_path.is_file() else 0
        if expected_size is not None and existing > expected_size:
            tmp_path.unlink(missing_ok=True)
            existing = 0

        # If a previous interrupted run already finished writing all bytes, verify MD5 directly
        if expected_size is not None and existing == expected_size and existing > 0:
            if not expected_md5 or _md5_file(tmp_path) == expected_md5.lower():
                tmp_path.replace(dest)
                return existing
            tmp_path.unlink(missing_ok=True)
            existing = 0

        headers = {"User-Agent": USER_AGENT}
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"
        req = urllib.request.Request(url, headers=headers)

        try:
            with _open_url(req, timeout=timeout, force_tls12=use_tls12) as resp:
                status = getattr(resp, "status", 200)
                resuming = (status == 206 and existing > 0)
                mode = "ab" if resuming else "wb"
                total_bytes = existing if resuming else 0

                content_length = resp.headers.get("Content-Length")
                rem_expected = int(content_length) if content_length and content_length.isdigit() else 0
                total_expected = (existing + rem_expected) if (resuming and rem_expected > 0) else (
                    expected_size or rem_expected
                )

                last_logged = total_bytes
                t_start = time.time()
                with tmp_path.open(mode) as out:
                    while True:
                        chunk = resp.read(16 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        out.flush()
                        total_bytes += len(chunk)
                        if verbose and total_expected > 0:
                            pct = min(100.0, (total_bytes / total_expected) * 100.0)
                            if is_tty:
                                print(
                                    f"\r  Downloading {dest.name}: {total_bytes / 1e6:6.2f} / "
                                    f"{total_expected / 1e6:6.2f} MB ({pct:5.1f}%)",
                                    end="",
                                    flush=True,
                                )
                            elif (total_bytes - last_logged) >= 64 * 1024 or total_bytes >= total_expected:
                                elapsed = max(0.01, time.time() - t_start)
                                rate_kb = (total_bytes - (existing if resuming else 0)) / 1024.0 / elapsed
                                print(
                                    f"  ... {dest.name}: {total_bytes / 1e6:.2f}/{total_expected / 1e6:.2f} MB "
                                    f"({pct:.0f}%, {rate_kb:.1f} KB/s)",
                                    flush=True,
                                )
                                last_logged = total_bytes
            if verbose and is_tty:
                print()

            if expected_size is not None and total_bytes < expected_size:
                raise http.client.IncompleteRead(b"", expected_size - total_bytes)

            if expected_md5:
                actual_md5 = _md5_file(tmp_path)
                if actual_md5 != expected_md5.lower():
                    tmp_path.unlink(missing_ok=True)
                    raise ValueError(f"MD5 mismatch for {dest.name}: got {actual_md5}, expected {expected_md5}")

            tmp_path.replace(dest)
            return total_bytes
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code == 416 and tmp_path.is_file():
                # Range out of bounds: either file is complete or stale .part
                if expected_md5 and _md5_file(tmp_path) == expected_md5.lower():
                    size_done = tmp_path.stat().st_size
                    tmp_path.replace(dest)
                    return size_done
                tmp_path.unlink(missing_ok=True)
                if attempt < retries:
                    time.sleep(1.0)
                    continue
            if exc.code in (400, 401, 403, 404):
                tmp_path.unlink(missing_ok=True)
                raise
            if attempt < retries:
                time.sleep(min(8.0, 1.5 * attempt))
        except (urllib.error.URLError, http.client.HTTPException, ssl.SSLError, TimeoutError, socket.timeout, OSError) as exc:
            last_exc = exc
            if isinstance(exc, ssl.SSLError) or "ssl" in str(exc).lower() or "eof" in str(exc).lower():
                use_tls12 = True
                _STICKY_TLS12 = True
            # Preserve .part so the next retry resumes cleanly via HTTP Range!
            if attempt < retries:
                if verbose:
                    got_kb = (tmp_path.stat().st_size / 1024.0) if tmp_path.is_file() else 0.0
                    print(
                        f"  [retry {attempt}/{retries - 1}] {dest.name} interrupted at {got_kb:.0f} KB ({exc}); resuming...",
                        flush=True,
                    )
                time.sleep(min(8.0, 1.5 * attempt))
            else:
                raise
    assert last_exc is not None
    raise last_exc


def _validate_header(path: Path) -> tuple[bool, str]:
    if not path.exists():
        return False, "missing"
    size = path.stat().st_size
    if size < 1024:
        return False, f"file too small ({size} bytes)"
    with path.open("rb") as f:
        magic = f.read(16)
    ext = path.suffix.lower()
    if ext == ".exr":
        return (magic[:4] == b"\x76\x2f\x31\x01"), "OpenEXR"
    if ext == ".hdr":
        return (magic.startswith(b"#?RADIANCE") or magic.startswith(b"#?RGBE")), "Radiance HDR"
    if ext == ".png":
        return (magic[:8] == b"\x89PNG\r\n\x1a\n"), "PNG"
    if ext in (".jpg", ".jpeg"):
        return (magic[:2] == b"\xff\xd8"), "JPEG"
    if ext in (".tif", ".tiff"):
        return (magic[:4] in (b"II*\x00", b"MM\x00*")), "TIFF"
    return True, f"unknown({ext})"


def _dimensions_to_tile_size_m(
    dimensions: Any,
    categories: Optional[list[str]] = None,
) -> tuple[float, Optional[list[float]]]:
    """Convert Poly Haven real-world `dimensions` ([width_mm, height_mm]) to physical `tile_size_m`.

    Poly Haven texture dimensions are recorded in millimeters (e.g. `[1000, 1000]` = `1.0 m`,
    `[270.7, 271.3]` = `0.271 m`). Returns `(avg_tile_size_m, [w_mm, h_mm] | None)`.
    """
    if isinstance(dimensions, (list, tuple)) and len(dimensions) >= 2:
        try:
            w = float(dimensions[0])
            h = float(dimensions[1])
            if w > 0.0 and h > 0.0:
                # Poly Haven dimensions are mm; guard if an edge-case asset ever stored meters (<= 10)
                divisor = 1.0 if max(w, h) <= 10.0 else 1000.0
                w_m = w / divisor
                h_m = h / divisor
                avg_m = round(0.5 * (w_m + h_m), 4)
                dims_mm = [round(w * (1000.0 if divisor == 1.0 else 1.0), 2), round(h * (1000.0 if divisor == 1.0 else 1.0), 2)]
                return max(0.01, avg_m), dims_mm
        except (TypeError, ValueError):
            pass

    cats_low = {c.lower() for c in (categories or [])}
    if "fabric" in cats_low or "leather" in cats_low:
        return 0.3, None
    if "wood" in cats_low:
        return 1.0, None
    return 0.5, None


def _tokenize(text: str) -> list[str]:
    return [tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if tok]


def _stem_simple(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _load_polyhaven_textures_index(
    cache_path: Path = POLYHAVEN_INDEX_PATH,
    ttl_seconds: int = INDEX_TTL_SECONDS,
    force_refresh: bool = False,
) -> dict[str, dict[str, Any]]:
    """Load the Poly Haven CC0 textures catalog JSON with a 24-hour local cache."""
    stale_assets: dict[str, dict[str, Any]] | None = None
    if cache_path.is_file():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            assets = payload.get("assets") if isinstance(payload, dict) else None
            fetched_at = float(payload.get("fetched_at", 0.0)) if isinstance(payload, dict) else 0.0
            if isinstance(assets, dict) and assets:
                stale_assets = assets
                if not force_refresh and (time.time() - fetched_at) < ttl_seconds:
                    return assets
        except Exception:
            stale_assets = None

    url = f"{POLYHAVEN_API}/assets?t=textures"
    try:
        assets = _http_json(url, timeout=DEFAULT_HTTP_TIMEOUT)
        if not isinstance(assets, dict) or not assets:
            raise ValueError("Poly Haven textures API returned empty or invalid catalog.")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        wrapped = {
            "fetched_at": time.time(),
            "fetched_at_iso": datetime.now(timezone.utc).isoformat(),
            "source_url": url,
            "count": len(assets),
            "assets": assets,
        }
        tmp_path = cache_path.with_suffix(".json.part")
        tmp_path.write_text(json.dumps(wrapped, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(cache_path)
        return assets
    except Exception:
        if stale_assets is not None:
            return stale_assets
        raise


def search_polyhaven_textures(
    query: str,
    category: Optional[str] = None,
    limit: int = 8,
    *,
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    """Search Poly Haven CC0 photogrammetry textures with ranked relevance scoring.

    Uses a 24h locally cached catalog index (`assets/textures/cache/_polyhaven_textures_index.json`)
    so repeated searches are instant (< 5 ms).

    Args:
        query: Natural-language or keyword query (e.g. `"walnut wood"`, `"linen fabric"`,
            `"dark woven fabric"`, `"wood plywood"`, `"leather"`, `"cast iron"`).
        category: Optional Poly Haven category filter (e.g. `"wood"`, `"fabric"`, `"metal"`).
        limit: Maximum number of ranked results to return (default 8).
        force_refresh: If True, bypass the 24h index cache and re-fetch from Poly Haven API.

    Returns:
        Ranked list of clean metadata dicts with `asset_id`, `name`, `categories`, `tags`,
        `tile_size_m`, `dimensions_mm`, `license`, `source_url`, `score`, etc.
    """
    catalog = _load_polyhaven_textures_index(force_refresh=force_refresh)

    q_clean = " ".join(_tokenize(query or ""))
    raw_tokens = _tokenize(query or "")
    q_tokens = [t for t in raw_tokens if t not in _QUERY_STOPWORDS] or raw_tokens
    q_stems = [_stem_simple(t) for t in q_tokens]
    q_slug = "_".join(raw_tokens)
    cat_filter = category.strip().lower() if category else None

    # Expand synonyms gently (lower weight than direct query tokens)
    synonym_tokens: set[str] = set()
    for t, st in zip(q_tokens, q_stems):
        for key in (t, st):
            for syn in _SYNONYM_MAP.get(key, ()):
                if syn not in q_tokens and syn not in q_stems:
                    synonym_tokens.add(syn)

    # Check if user explicitly asked for clean/continuous surface vs plank/floor/damaged
    q_token_set = set(q_tokens) | set(q_stems)
    wants_veneer_or_grain = bool(q_token_set & {"walnut", "hardwood", "veneer", "grain", "oak", "cherry", "mahogany", "wood"})
    wants_planks_or_floor = bool(q_token_set & {"plank", "planks", "floor", "flooring", "parquet", "deck", "wall", "bark", "log"})

    scored: list[tuple[float, int, str, dict[str, Any]]] = []

    for asset_id, meta in catalog.items():
        if not isinstance(meta, dict):
            continue
        id_low = asset_id.lower()
        name = str(meta.get("name", asset_id)).strip()
        name_low = name.lower()
        cats = [str(c).strip() for c in (meta.get("categories") or []) if str(c).strip()]
        cats_low = [c.lower() for c in cats]
        cat_path_low = str(meta.get("category", "")).lower()
        tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]
        tags_low = [t.lower() for t in tags]
        desc_low = str(meta.get("description", "")).lower()

        if cat_filter:
            if not (any(cat_filter in c for c in cats_low) or cat_filter in cat_path_low):
                continue

        dl_count = int(meta.get("download_count") or 0)
        tile_size_m, dims_mm = _dimensions_to_tile_size_m(meta.get("dimensions"), cats_low)

        if not q_tokens:
            score = round(min(10.0, math.log10(max(1, dl_count)) * 1.5), 2)
        else:
            id_words = id_low.replace("_", " ")
            id_toks = set(_tokenize(id_low))
            id_stems = {_stem_simple(x) for x in id_toks}
            name_toks = set(_tokenize(name_low))
            name_stems = {_stem_simple(x) for x in name_toks}
            tag_toks: set[str] = set()
            for tg in tags_low:
                tag_toks.update(_tokenize(tg))
            tag_stems = {_stem_simple(x) for x in tag_toks}
            cat_toks: set[str] = set()
            for ct in cats_low:
                cat_toks.update(_tokenize(ct))
            cat_toks.update(_tokenize(cat_path_low))
            cat_stems = {_stem_simple(x) for x in cat_toks}
            desc_toks = set(_tokenize(desc_low))
            desc_stems = {_stem_simple(x) for x in desc_toks}

            score = 0.0
            matched_direct = 0

            # Exact & full-phrase matches
            if q_slug and q_slug == id_low:
                score += 100.0
            if q_clean and q_clean == name_low:
                score += 90.0
            if len(q_tokens) >= 2 and q_clean:
                if q_clean in id_words:
                    score += 40.0
                if q_clean in name_low:
                    score += 38.0
                if any(q_clean in tg for tg in tags_low):
                    score += 30.0
                if q_clean in cat_path_low:
                    score += 22.0
                if q_clean in desc_low:
                    score += 14.0

            # Per-token scoring (require len >= 5 for substring matches to avoid 'cast'->'castle', 'red'->'weathered')
            for tok, st in zip(q_tokens, q_stems):
                tok_score = 0.0
                if tok in id_toks or st in id_stems:
                    tok_score += 18.0
                elif len(tok) >= 5 and tok in id_low:
                    tok_score += 10.0

                if tok in name_toks or st in name_stems:
                    tok_score += 16.0
                elif len(tok) >= 5 and tok in name_low:
                    tok_score += 9.0

                if tok in tags_low or tok in tag_toks or st in tag_stems:
                    tok_score += 11.0
                elif len(tok) >= 5 and any(tok in tg for tg in tags_low):
                    tok_score += 6.0

                if tok in cats_low or tok in cat_toks or st in cat_stems:
                    tok_score += 8.0
                elif len(tok) >= 5 and any(tok in ct for ct in cats_low):
                    tok_score += 4.5

                if tok in desc_toks or st in desc_stems:
                    tok_score += 3.5

                if tok_score > 0.0:
                    matched_direct += 1
                    score += tok_score

            # Gentle synonym boost (only if at least one direct token matched, or synonym hits id/name/tags)
            syn_hits = 0
            for syn in synonym_tokens:
                syn_st = _stem_simple(syn)
                if syn in id_toks or syn_st in id_stems or syn in name_toks or syn_st in name_stems:
                    score += 5.0
                    syn_hits += 1
                elif syn in tag_toks or syn_st in tag_stems or syn in cat_toks:
                    score += 3.0
                    syn_hits += 1

            if matched_direct == 0 and syn_hits == 0:
                continue

            # Strong reward for covering ALL user query tokens
            coverage = matched_direct / max(1, len(q_tokens))
            score += 16.0 * coverage
            if matched_direct == len(q_tokens) and len(q_tokens) >= 2:
                score += 28.0

            # Penalize unrelated/noisy patterns unless explicitly requested by user
            all_meta_toks = id_toks | name_toks | tag_toks | cat_toks
            for bad_key, penalty in _UNREQUESTED_PENALTIES.items():
                if bad_key not in q_token_set and bad_key not in q_clean:
                    if bad_key in id_low or bad_key in all_meta_toks:
                        score -= penalty

            # Prefer clean continuous veneer/grain over rough floor planks when searching hardwood/walnut
            if wants_veneer_or_grain and not wants_planks_or_floor:
                if "veneer" in id_toks or "veneer" in tag_toks:
                    score += 5.0
                if ({"plank", "planks", "floor", "flooring", "parquet"} & (id_toks | name_toks)):
                    score -= 4.0

            # Tiny tie-breaker from real-world community downloads
            score += min(3.0, math.log10(max(1, dl_count)) * 0.5)

            if score <= 0.0:
                continue

        entry = {
            "asset_id": asset_id,
            "name": name,
            "categories": cats,
            "category": str(meta.get("category", "")),
            "tags": tags,
            "dimensions_mm": dims_mm,
            "tile_size_m": tile_size_m,
            "max_resolution": meta.get("max_resolution"),
            "download_count": dl_count,
            "description": str(meta.get("description", "")),
            "thumbnail_url": str(meta.get("thumbnail_url", "")),
            "source_url": f"{POLYHAVEN_WEB}/{asset_id}",
            "license": "CC0",
            "score": round(score, 2),
        }
        scored.append((score, dl_count, asset_id, entry))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [item[3] for item in scored[: max(1, int(limit))]]


def _resolve_cache_dir(asset_id: str, out_dir: Optional[Path | str] = None) -> Path:
    if out_dir is None:
        return CACHE_TEX_DIR / asset_id
    base = Path(out_dir)
    if base.name == asset_id:
        return base
    return base / asset_id


def _lookup_asset_metadata(asset_id: str) -> dict[str, Any]:
    """Fetch metadata for `asset_id` from the local index cache, falling back to `/info/<id>`."""
    try:
        catalog = _load_polyhaven_textures_index()
        if asset_id in catalog and isinstance(catalog[asset_id], dict):
            return catalog[asset_id]
    except Exception:
        pass
    try:
        info = _http_json(f"{POLYHAVEN_API}/info/{asset_id}", timeout=DEFAULT_HTTP_TIMEOUT)
        if isinstance(info, dict):
            return info
    except Exception:
        pass
    return {}


def _select_map_entry(
    files_tree: dict[str, Any],
    candidate_keys: tuple[str, ...],
    res: str,
    prefer_ext: str,
) -> tuple[Optional[str], Optional[str], Optional[str], Optional[dict[str, Any]]]:
    """Select the best `(map_key, used_res, used_ext, file_entry)` from Poly Haven `/files/<id>`."""
    lower_lookup = {k.lower(): k for k in files_tree.keys()}
    chosen_key: Optional[str] = None
    for cand in candidate_keys:
        if cand in files_tree and isinstance(files_tree[cand], dict):
            chosen_key = cand
            break
        hit = lower_lookup.get(cand.lower())
        if hit and isinstance(files_tree[hit], dict):
            chosen_key = hit
            break
    if chosen_key is None:
        return None, None, None, None

    map_tree = files_tree[chosen_key]
    res_order: list[str] = []
    for r in (res.lower(), "2k", "1k", "4k", "8k"):
        if r not in res_order:
            res_order.append(r)

    used_res: Optional[str] = None
    res_tree: Optional[dict[str, Any]] = None
    for r in res_order:
        if r in map_tree and isinstance(map_tree[r], dict):
            used_res = r
            res_tree = map_tree[r]
            break
    if res_tree is None:
        return chosen_key, None, None, None

    pref = prefer_ext.lower().lstrip(".")
    ext_order: list[str] = []
    for ext in (pref, "png", "jpg", "jpeg", "exr"):
        if ext not in ext_order:
            ext_order.append(ext)

    for ext in ext_order:
        entry = res_tree.get(ext)
        if isinstance(entry, dict) and entry.get("url"):
            return chosen_key, used_res, ext, entry

    # Last resort: any format dict containing a url
    for ext, entry in res_tree.items():
        if isinstance(entry, dict) and entry.get("url"):
            return chosen_key, used_res, ext, entry

    return chosen_key, used_res, None, None


def _try_load_cached_pbr_set(
    asset_id: str,
    cache_dir: Path,
    res: str,
    prefer_ext: str,
    *,
    strict_res: bool = True,
) -> Optional[dict[str, Any]]:
    """Return an instant zero-network cache hit if `meta.json` and all cached maps are valid."""
    meta_path = cache_dir / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None

    if meta.get("asset_id") != asset_id:
        return None
    if strict_res:
        if str(meta.get("requested_res", meta.get("res", ""))).lower() != res.lower():
            return None
        if str(meta.get("prefer_ext", "")).lower() != prefer_ext.lower().lstrip("."):
            return None

    maps = meta.get("maps")
    if not isinstance(maps, dict):
        return None

    resolved_paths: dict[str, Optional[str]] = {}
    valid_count = 0
    for channel in ("albedo", "normal", "roughness", "displacement"):
        info = maps.get(channel)
        if not info or not info.get("file"):
            resolved_paths[channel] = None
            continue
        p = cache_dir / info["file"]
        ok, _ = _validate_header(p)
        if not ok:
            return None  # Re-fetch missing or corrupt cached file
        resolved_paths[channel] = str(p.resolve())
        valid_count += 1

    if valid_count == 0:
        return None

    return {
        "asset_id": asset_id,
        "cache_dir": str(cache_dir.resolve()),
        "albedo": resolved_paths["albedo"],
        "normal": resolved_paths["normal"],
        "roughness": resolved_paths["roughness"],
        "displacement": resolved_paths["displacement"],
        "tile_size_m": float(meta.get("tile_size_m", 0.5)),
        "normal_convention": str(meta.get("normal_convention", "OPENGL")),
        "license": "CC0",
        "source_url": str(meta.get("source_url", f"{POLYHAVEN_WEB}/{asset_id}")),
        "cache_hit": True,
    }


def fetch_polyhaven_pbr_set(
    asset_id: str,
    out_dir: Optional[Path | str] = None,
    res: str = "2k",
    prefer_ext: str = "jpg",
    *,
    force_refresh: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    """Download a complete Poly Haven CC0 photogrammetry PBR set into the local cache.

    Downloads `Diffuse` (sRGB), `nor_gl` (OpenGL Tangent Normal, Non-Color — strictly preferred
    over `nor_dx`), `Rough` (Non-Color), and `Displacement` (Non-Color) into
    `assets/textures/cache/<asset_id>/` (or `<out_dir>/<asset_id>/`), skipping already-downloaded
    valid files for instant cache hits, and saves `meta.json` with CC0 attribution and physical
    `tile_size_m` converted from Poly Haven's `dimensions` field.

    Returns:
        dict with keys: `asset_id`, `cache_dir`, `albedo`, `normal`, `roughness`,
        `displacement`, `tile_size_m`, `normal_convention`, `license`, `source_url`, `cache_hit`.
    """
    asset_id = str(asset_id).strip()
    if not asset_id:
        raise ValueError("asset_id must be a non-empty Poly Haven texture ID.")

    res_norm = str(res).strip().lower()
    pref_norm = str(prefer_ext).strip().lower().lstrip(".")
    cache_dir = _resolve_cache_dir(asset_id, out_dir=out_dir)

    # Fast path: zero-network instant cache hit if meta.json + all maps are already valid
    if not force_refresh:
        cached = _try_load_cached_pbr_set(asset_id, cache_dir, res_norm, pref_norm)
        if cached is not None:
            if verbose:
                print(f"[cache hit] Poly Haven PBR '{asset_id}' ({res_norm}) -> {cache_dir}")
            return cached

    cache_dir.mkdir(parents=True, exist_ok=True)
    asset_meta = _lookup_asset_metadata(asset_id)
    cats = [str(c).strip() for c in (asset_meta.get("categories") or []) if str(c).strip()]
    tags = [str(t).strip() for t in (asset_meta.get("tags") or []) if str(t).strip()]
    tile_size_m, dims_mm = _dimensions_to_tile_size_m(asset_meta.get("dimensions"), [c.lower() for c in cats])
    tile_size_xy_m = [round(dims_mm[0] / 1000.0, 4), round(dims_mm[1] / 1000.0, 4)] if dims_mm else [tile_size_m, tile_size_m]

    if verbose:
        print(f"Fetching Poly Haven PBR manifest for '{asset_id}' ({res_norm}, prefer .{pref_norm})...", flush=True)
    try:
        files_tree = _http_json(f"{POLYHAVEN_API}/files/{asset_id}", timeout=DEFAULT_HTTP_TIMEOUT, retries=6)
    except Exception:
        fallback = _try_load_cached_pbr_set(asset_id, cache_dir, res_norm, pref_norm, strict_res=False)
        if fallback is not None:
            if verbose:
                print(f"[offline fallback] Using existing cached PBR set for '{asset_id}' -> {cache_dir}", flush=True)
            return fallback
        raise
    if not isinstance(files_tree, dict) or not files_tree:
        raise ValueError(f"Poly Haven /files/{asset_id} returned empty response.")

    resolved_paths: dict[str, Optional[str]] = {}
    maps_meta: dict[str, Any] = {}
    normal_convention = "OPENGL"
    downloaded_any = False

    for channel, cand_keys in _PBR_CHANNEL_KEYS.items():
        map_key, used_res, used_ext, entry = _select_map_entry(files_tree, cand_keys, res_norm, pref_norm)
        if not entry or not used_ext or not used_res:
            resolved_paths[channel] = None
            maps_meta[channel] = None
            continue

        if channel == "normal" and map_key and map_key.lower() == "nor_dx":
            normal_convention = "DIRECTX"

        file_tag = "nor_gl" if (channel == "normal" and normal_convention == "OPENGL") else (
            "nor_dx" if channel == "normal" else channel
        )
        dest = cache_dir / f"{asset_id}_{file_tag}_{used_res}.{used_ext}"
        expected_size = int(entry["size"]) if str(entry.get("size", "")).isdigit() else None
        expected_md5 = entry.get("md5")

        ok_existing, kind_existing = _validate_header(dest)
        size_matches = (expected_size is None) or (dest.exists() and dest.stat().st_size == expected_size)

        if not force_refresh and ok_existing and size_matches:
            if verbose:
                print(f"  [cached] {channel:12s} ({map_key}) -> {dest.name} ({dest.stat().st_size / 1e6:.2f} MB, {kind_existing})")
        else:
            size_bytes = _download_file(
                entry["url"],
                dest,
                expected_md5=expected_md5,
                expected_size=expected_size,
                timeout=DEFAULT_DOWNLOAD_TIMEOUT,
                verbose=verbose,
            )
            ok_new, kind_new = _validate_header(dest)
            if not ok_new:
                dest.unlink(missing_ok=True)
                raise ValueError(f"Downloaded {channel} map failed {kind_new} header validation: {dest}")
            downloaded_any = True
            if verbose:
                print(f"  [ok]     {channel:12s} ({map_key}) -> {dest.name} ({size_bytes / 1e6:.2f} MB, {kind_new}, MD5 verified)")

        resolved_paths[channel] = str(dest.resolve())
        maps_meta[channel] = {
            "file": dest.name,
            "polyhaven_map": map_key,
            "res": used_res,
            "ext": used_ext,
            "colorspace": _PBR_COLORSPACES[channel],
            "md5": expected_md5,
            "size_bytes": dest.stat().st_size,
        }

    if not any(resolved_paths.values()):
        avail = [k for k in files_tree.keys() if k not in ("blend", "gltf", "mtlx", "usd")]
        raise ValueError(f"No standard PBR maps found for '{asset_id}'. Available keys: {avail}")

    source_url = f"{POLYHAVEN_WEB}/{asset_id}"
    meta_doc = {
        "asset_id": asset_id,
        "name": str(asset_meta.get("name", asset_id)),
        "license": "CC0",
        "attribution": f"Poly Haven CC0 Texture '{asset_id}' ({source_url})",
        "authors": asset_meta.get("authors", {}),
        "source_url": source_url,
        "categories": cats,
        "tags": tags,
        "dimensions_mm": dims_mm,
        "tile_size_m": tile_size_m,
        "tile_size_xy_m": tile_size_xy_m,
        "requested_res": res_norm,
        "prefer_ext": pref_norm,
        "normal_convention": normal_convention,
        "colorspaces": dict(_PBR_COLORSPACES),
        "maps": maps_meta,
        "cached_at_iso": datetime.now(timezone.utc).isoformat(),
    }
    meta_path = cache_dir / "meta.json"
    meta_path.write_text(json.dumps(meta_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "asset_id": asset_id,
        "cache_dir": str(cache_dir.resolve()),
        "albedo": resolved_paths["albedo"],
        "normal": resolved_paths["normal"],
        "roughness": resolved_paths["roughness"],
        "displacement": resolved_paths["displacement"],
        "tile_size_m": tile_size_m,
        "normal_convention": normal_convention,
        "license": "CC0",
        "source_url": source_url,
        "cache_hit": not downloaded_any,
    }


def auto_fetch_material_textures(
    query: str,
    res: str = "2k",
    out_dir: Optional[Path | str] = None,
    *,
    category: Optional[str] = None,
    prefer_ext: str = "jpg",
    verbose: bool = True,
) -> dict[str, Any]:
    """Search Poly Haven CC0 textures, pick the top relevant match, and fetch its PBR map set.

    Returns a dict directly consumable by `pbr_builders.py`:
        `{asset_id, cache_dir, albedo, normal, roughness, displacement, tile_size_m,
          normal_convention, license, source_url, cache_hit, query, candidates}`
    """
    results = search_polyhaven_textures(query=query, category=category, limit=8)
    if not results:
        raise ValueError(f"No Poly Haven CC0 textures matched query {query!r} (category={category!r}).")

    last_exc: Exception | None = None
    for cand in results[:3]:
        cid = cand["asset_id"]
        try:
            pbr_set = fetch_polyhaven_pbr_set(
                asset_id=cid,
                out_dir=out_dir,
                res=res,
                prefer_ext=prefer_ext,
                verbose=verbose,
            )
            pbr_set["query"] = query
            pbr_set["match_score"] = cand["score"]
            pbr_set["candidates"] = [r["asset_id"] for r in results[:5]]
            return pbr_set
        except Exception as exc:
            last_exc = exc
            if verbose:
                print(f"Warning: candidate '{cid}' failed ({exc}); trying next match...", file=sys.stderr)

    assert last_exc is not None
    raise last_exc


def list_studio_hdris(search: str | None = None, contrast: str | None = None, limit: int = 25) -> None:
    print("Querying Poly Haven CC0 studio HDRIs...")
    data = _http_json(f"{POLYHAVEN_API}/assets?t=hdris&c=studio")
    rows = []
    for asset_id, meta in sorted(data.items()):
        cats = [c.lower() for c in meta.get("categories", [])]
        tags = [t.lower() for t in meta.get("tags", [])]
        name = str(meta.get("name", asset_id))
        if search:
            q = search.lower()
            if q not in asset_id.lower() and q not in name.lower() and not any(q in t for t in tags):
                continue
        if contrast:
            want = f"{contrast.lower()} contrast"
            if want not in cats:
                continue
        c_tag = ", ".join(c for c in cats if "contrast" in c) or "-"
        rows.append((asset_id, name, str(meta.get("evs_cap", "?")), str(meta.get("whitebalance", "?")), c_tag))

    print(f"Found {len(rows)} matching studio HDRIs (showing up to {limit}):")
    print(f"{'ID':26s} | {'EVs':>4s} | {'WB(K)':>5s} | {'Contrast':20s} | Name")
    print("-" * 86)
    for asset_id, name, evs, wb, c_tag in rows[:limit]:
        print(f"{asset_id:26s} | {evs:>4s} | {wb:>5s} | {c_tag:20s} | {name}")


def list_textures(search: str | None = None, limit: int = 25) -> None:
    print("Querying Poly Haven CC0 textures...")
    data = _load_polyhaven_textures_index()
    rows = []
    for asset_id, meta in sorted(data.items()):
        tags = [t.lower() for t in meta.get("tags", [])]
        cats = [c.lower() for c in meta.get("categories", [])]
        name = str(meta.get("name", asset_id))
        if search:
            q = search.lower()
            if (
                q not in asset_id.lower()
                and q not in name.lower()
                and not any(q in t for t in tags)
                and not any(q in c for c in cats)
            ):
                continue
        rows.append((asset_id, name, ", ".join(cats[:3])))

    print(f"Found {len(rows)} matching CC0 textures (showing up to {limit}):")
    print(f"{'ID':30s} | {'Categories':28s} | Name")
    print("-" * 86)
    for asset_id, name, cats in rows[:limit]:
        print(f"{asset_id:30s} | {cats:28s} | {name}")


def download_hdri(
    polyhaven_id: str,
    res: str = "2k",
    fmt: str = "exr",
    slot: str | None = None,
    register: bool = False,
) -> Path:
    print(f"Fetching Poly Haven HDRI metadata for '{polyhaven_id}'...")
    files = _http_json(f"{POLYHAVEN_API}/files/{polyhaven_id}")
    hdri_tree = files.get("hdri", {})
    if res not in hdri_tree:
        raise ValueError(f"Resolution '{res}' unavailable for '{polyhaven_id}'. Available: {sorted(hdri_tree.keys())}")
    res_tree = hdri_tree[res]
    if fmt not in res_tree:
        raise ValueError(f"Format '{fmt}' unavailable at {res} for '{polyhaven_id}'. Available: {sorted(res_tree.keys())}")

    entry = res_tree[fmt]
    prefix = f"{slot}_" if slot else ""
    dest = HDRI_DIR / f"{prefix}{polyhaven_id}_{res}.{fmt}"
    size = _download_file(entry["url"], dest, expected_md5=entry.get("md5"))
    ok, kind = _validate_header(dest)
    if not ok:
        dest.unlink(missing_ok=True)
        raise ValueError(f"Downloaded file failed {kind} header validation: {dest}")
    print(f"OK: Saved {dest} ({size / 1e6:.2f} MB, {kind}, MD5 verified, CC0)")

    if register and slot:
        _register_hdri_in_manifest(slot, polyhaven_id, dest, res)
    elif register and not slot:
        print("Note: --register requires --slot <name> to update assets/manifest.json.")
    return dest


def _register_hdri_in_manifest(slot: str, polyhaven_id: str, dest: Path, res: str) -> None:
    if not MANIFEST_PATH.exists():
        print(f"Warning: {MANIFEST_PATH} not found; skipping manifest registration.")
        return
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    rel_file = dest.relative_to(SKILL_ROOT).as_posix()
    existing = manifest.setdefault("hdris", {}).get(slot, {})
    manifest["hdris"][slot] = {
        "file": rel_file,
        "polyhaven_id": polyhaven_id,
        "license": "CC0",
        "resolution": res,
        "recommended_rotation_deg": existing.get("recommended_rotation_deg", 45.0),
        "recommended_strength": existing.get("recommended_strength", 1.0),
        "grayscale_default": existing.get("grayscale_default", True),
        "description": existing.get("description", f"Poly Haven CC0 studio HDRI ({polyhaven_id}, {res})."),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {MANIFEST_PATH} -> hdris['{slot}'] = {rel_file}")


def download_texture(
    polyhaven_id: str,
    map_name: str = "Rough",
    res: str = "2k",
    fmt: str = "png",
    slot: str | None = None,
) -> Path:
    print(f"Fetching Poly Haven texture metadata for '{polyhaven_id}'...")
    files = _http_json(f"{POLYHAVEN_API}/files/{polyhaven_id}")
    if map_name not in files:
        avail = [k for k in files.keys() if k not in ("blend", "gltf", "mtlx", "usd")]
        raise ValueError(f"Map '{map_name}' unavailable for '{polyhaven_id}'. Available: {avail}")
    res_tree = files[map_name].get(res)
    if not res_tree:
        raise ValueError(f"Resolution '{res}' unavailable for {polyhaven_id}/{map_name}. Available: {sorted(files[map_name].keys())}")
    if fmt not in res_tree:
        raise ValueError(f"Format '{fmt}' unavailable for {polyhaven_id}/{map_name}@{res}. Available: {sorted(res_tree.keys())}")

    entry = res_tree[fmt]
    stem = slot if slot else f"{polyhaven_id}_{map_name.lower()}_{res}"
    dest = CUSTOM_TEX_DIR / f"{stem}.{fmt}"
    size = _download_file(entry["url"], dest, expected_md5=entry.get("md5"))
    ok, kind = _validate_header(dest)
    if not ok:
        dest.unlink(missing_ok=True)
        raise ValueError(f"Downloaded texture failed {kind} validation: {dest}")
    print(f"OK: Saved {dest} ({size / 1e6:.2f} MB, {kind}, MD5 verified, CC0)")
    if slot:
        print(f"Custom override active: slot '{slot}' will now load {dest.name} automatically.")
    return dest


def verify_manifest() -> int:
    if not MANIFEST_PATH.exists():
        print(f"ERROR: Manifest not found at {MANIFEST_PATH}", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    errors = 0
    total_hdri_bytes = 0
    total_tex_bytes = 0

    print(f"Verifying manifest v{manifest.get('version')} at {MANIFEST_PATH}")
    print("\n[Studio HDRIs]")
    for slot, item in manifest.get("hdris", {}).items():
        path = SKILL_ROOT / item["file"]
        ok, kind = _validate_header(path)
        size = path.stat().st_size if path.exists() else 0
        total_hdri_bytes += size
        status = "OK" if ok and size > 100_000 else "FAIL"
        if status != "OK":
            errors += 1
        print(f"  {status:4s} | {slot:22s} | {size / 1e6:5.2f} MB | {kind:12s} | {item['file']}")

    print("\n[Imperfection & Wear Maps]")
    for slot, item in manifest.get("imperfections", {}).items():
        path = SKILL_ROOT / item["file"]
        ok, kind = _validate_header(path)
        size = path.stat().st_size if path.exists() else 0
        total_tex_bytes += size
        status = "OK" if ok and size > 10_000 else "FAIL"
        if status != "OK":
            errors += 1
        print(f"  {status:4s} | {slot:22s} | {size / 1e6:5.2f} MB | {kind:12s} | {item['file']}")

    print(
        f"\nTotals: HDRIs = {total_hdri_bytes / 1e6:.2f} MB, "
        f"Imperfections = {total_tex_bytes / 1e6:.2f} MB, "
        f"Combined = {(total_hdri_bytes + total_tex_bytes) / 1e6:.2f} MB"
    )
    if errors:
        print(f"FAILED with {errors} error(s).", file=sys.stderr)
        return 1
    print("ALL MANIFEST ASSETS VERIFIED CLEAN!")
    return 0


def _print_search_results(query: str, results: list[dict[str, Any]], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    print(f"Top {len(results)} Poly Haven CC0 texture matches for {query!r}:")
    print(f"{'ID':30s} | {'Score':>6s} | {'Tile(m)':>7s} | {'Categories':22s} | Name")
    print("-" * 98)
    for item in results:
        cats = ", ".join(item["categories"][:3])[:22]
        print(
            f"{item['asset_id']:30s} | {item['score']:6.1f} | {item['tile_size_m']:7.3f} | "
            f"{cats:22s} | {item['name']}"
        )


def _print_pbr_result(result: dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    print(f"\nPoly Haven CC0 PBR Set Ready: {result['asset_id']} (tile_size_m={result['tile_size_m']} m, {result['license']})")
    print(f"  cache_dir    : {result['cache_dir']}")
    print(f"  albedo       : {result['albedo']}")
    print(f"  normal       : {result['normal']} ({result.get('normal_convention', 'OPENGL')})")
    print(f"  roughness    : {result['roughness']}")
    print(f"  displacement : {result['displacement']}")
    print(f"  source_url   : {result['source_url']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Search, auto-fetch & verify CC0 Poly Haven PBR texture sets, Studio HDRIs, "
            "and imperfection maps for 栗子老师的材质 Skill (lizi-pbr-skill v1.3)."
        )
    )
    p.add_argument("--verify", action="store_true", help="Verify all bundled files listed in assets/manifest.json.")

    # v1.2 On-Demand Photogrammetry PBR Cache CLI flags
    p.add_argument(
        "--search",
        type=str,
        default=None,
        help="Ranked search across Poly Haven CC0 textures (or filter keyword when combined with --list-hdris / --list-textures).",
    )
    p.add_argument("--category", type=str, default=None, help="Optional Poly Haven category filter for --search / --auto-fetch.")
    p.add_argument(
        "--fetch-pbr",
        type=str,
        default=None,
        metavar="ASSET_ID",
        help="Download complete CC0 PBR set (Diffuse, nor_gl, Rough, Displacement + meta.json) into assets/textures/cache/<id>/.",
    )
    p.add_argument(
        "--auto-fetch",
        type=str,
        default=None,
        metavar="QUERY",
        help="Search Poly Haven, pick the top match, and download its complete CC0 PBR set into assets/textures/cache/.",
    )
    p.add_argument("--out-dir", type=str, default=None, help="Optional custom cache root directory for --fetch-pbr / --auto-fetch.")
    p.add_argument("--force-refresh", action="store_true", help="Bypass local cache / 24h catalog TTL and re-fetch.")
    p.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output for --search / --fetch-pbr / --auto-fetch.")

    # Backwards-compatible v1.0 / v1.1 flags
    p.add_argument("--list-hdris", action="store_true", help="List available Poly Haven CC0 studio HDRIs.")
    p.add_argument("--list-textures", action="store_true", help="List available Poly Haven CC0 textures.")
    p.add_argument("--contrast", choices=["low", "medium", "high"], default=None, help="Filter studio HDRIs by contrast.")
    p.add_argument("--limit", type=int, default=None, help="Max results for search/listing commands (default: 8 for --search, 25 for --list-*).")

    p.add_argument("--hdri", type=str, default=None, help="Poly Haven HDRI asset ID to download into assets/hdri/.")
    p.add_argument("--texture", type=str, default=None, help="Poly Haven texture asset ID to download into assets/textures/custom/.")
    p.add_argument("--map", dest="map_name", type=str, default="Rough", help="Texture map channel for --texture (e.g. Rough, Displacement, Bump, nor_gl, AO).")
    p.add_argument("--res", choices=["1k", "2k", "4k", "8k"], default="2k", help="Resolution to download (default: 2k).")
    p.add_argument("--fmt", type=str, default=None, help="Preferred file format (jpg/png/exr for PBR sets; exr/hdr for HDRI; png/jpg/exr for --texture).")
    p.add_argument("--slot", type=str, default=None, help="Optional semantic slot name (e.g. neutral_softbox or micro_scratches).")
    p.add_argument("--register", action="store_true", help="Update assets/manifest.json when downloading an HDRI with --slot.")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    has_action = any([
        args.verify,
        args.list_hdris,
        args.list_textures,
        args.hdri,
        args.texture,
        args.search,
        args.fetch_pbr,
        args.auto_fetch,
    ])
    if not has_action:
        parser.print_help()
        return 0

    print(OFFICIAL_FREE_NOTICE, file=sys.stderr)
    try:
        if args.list_hdris:
            list_studio_hdris(search=args.search, contrast=args.contrast, limit=args.limit or 25)
        if args.list_textures:
            list_textures(search=args.search, limit=args.limit or 25)

        # Standalone ranked Poly Haven texture search when --search is used without --list-*
        if args.search and not args.list_hdris and not args.list_textures:
            results = search_polyhaven_textures(
                query=args.search,
                category=args.category,
                limit=args.limit or 8,
                force_refresh=args.force_refresh,
            )
            _print_search_results(args.search, results, as_json=args.as_json)

        if args.fetch_pbr:
            res_dict = fetch_polyhaven_pbr_set(
                asset_id=args.fetch_pbr,
                out_dir=args.out_dir,
                res=args.res,
                prefer_ext=args.fmt or "jpg",
                force_refresh=args.force_refresh,
                verbose=not args.as_json,
            )
            _print_pbr_result(res_dict, as_json=args.as_json)

        if args.auto_fetch:
            res_dict = auto_fetch_material_textures(
                query=args.auto_fetch,
                res=args.res,
                out_dir=args.out_dir,
                category=args.category,
                prefer_ext=args.fmt or "jpg",
                verbose=not args.as_json,
            )
            _print_pbr_result(res_dict, as_json=args.as_json)

        if args.hdri:
            download_hdri(
                polyhaven_id=args.hdri,
                res=args.res,
                fmt=args.fmt or "exr",
                slot=args.slot,
                register=args.register,
            )
        if args.texture:
            download_texture(
                polyhaven_id=args.texture,
                map_name=args.map_name,
                res=args.res,
                fmt=args.fmt or "png",
                slot=args.slot,
            )
        if args.verify:
            return verify_manifest()
    except urllib.error.HTTPError as exc:
        print(f"HTTP error {exc.code}: {exc.reason}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
