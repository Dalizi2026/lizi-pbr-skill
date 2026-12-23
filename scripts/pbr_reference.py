"""Single photo -> reusable lookdev spec and same-view measurements. No network."""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np

# Family, variant, roughness seed, use diffuse midtone, reflection test.
PRESETS = {
    "pmma": ("optical_glass_liquid","pmma",.03,False,"Use a thickness step and backlit edges. Verify the grade and index."),
    "architectural_glass": ("optical_glass_liquid","clear_glass",.03,False,"Check reflections on both sides and thickness at an edge."),
    "plaster": ("architecture_mineral_wood","plaster",.76,True,"Test across wall modules and inspect grazing light at a reveal."),
    "concrete": ("architecture_mineral_wood","concrete",.66,True,"Check panel scale, formwork direction and pores in daylight."),
    "brick": ("architecture_mineral_wood","brick",.71,True,"Check bond, mortar depth and joints against a real module."),
    "metallic_paint": ("automotive_paint","metallic",.28,False,"Compare facing and grazing paint under a strip and diffuse sky."),
    "leather": ("leather_fabric", "leather", .43, True, "Broad raking key across the folds. Keep a narrow seam shadow."),
    "fabric": ("leather_fabric", "linen", .72, True, "Check grazing sheen and weave direction."),
    "brushed_metal": ("precision_metal", "brushed", .26, False, "Long white card, black flag and a faint lower reflection. Check tangent."),
    "polished_metal": ("precision_metal", "polished", .14, False, "Read reflected panel edges and bevels."),
    "abs": ("electronics_backplate", "abs_molded", .46, True, "Check highlight spread on a broad curved surface."),
    "rubber": ("rubber_road_water", "rubber", .59, True, "Soft side light. Separate mould grain from contact polish."),
    "glass": ("optical_glass_liquid", "clear_glass", .045, False, "Use edge reflections and transmission against a backlight."),
    "paint": ("automotive_paint", "solid", .32, True, "Compare clearcoat and substrate separately."),
    "wood": ("architecture_mineral_wood", "wood", .40, True, "Follow grain and test varnish separately."),
}


def load_srgb(path):
    """8-bit sRGB input. Use Blender's own loader when running bundled Python."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        import bpy
        im = bpy.data.images.load(str(Path(path).resolve()), check_existing=False)
        try:
            if Path(path).suffix.lower() in (".exr", ".hdr"):
                raise ValueError("Export the reference as a display sRGB PNG or JPEG.")
            im.colorspace_settings.name = "Non-Color"
            w, h = im.size
            data = np.empty(w*h*4, dtype=np.float32)
            im.pixels.foreach_get(data)
            return np.rint(data.reshape(h, w, 4)[::-1].clip(0, 1)*255).astype(np.uint8)
        finally:
            bpy.data.images.remove(im)
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGBA"))


def measure(image, box):
    x0, y0, x1, y1 = map(float, box)
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError(f"Invalid normalized top-left box: {box}")
    h, w = image.shape[:2]
    patch = image[round(y0*h):round(y1*h), round(x0*w):round(x1*w)]
    if min(patch.shape[:2]) < 8:
        raise ValueError("Sample region needs at least 8 pixels per side.")
    rgb = patch[:,:,:3].astype(np.float32)
    visible = patch[:,:,3] >= 250
    y = rgb @ np.array([.2126,.7152,.0722], np.float32)
    if visible.sum() < 32:
        return {"usable": False, "reason": "transparent or too small"}
    lo, mid, hi = np.percentile(y[visible], [10,50,90])
    # Do not use a specular peak or crushed shadow as a diffuse colour.
    ok = visible & (y >= 12) & (rgb.max(2) < 249)
    sample = ok & (y >= (lo+mid)/2) & (y <= (hi+mid)/2)
    valid = sample.sum() >= 32 and sample.sum() >= visible.sum()*.10
    med = np.median(rgb[sample], axis=0) if valid else None
    # Orientation of image features, not a 3D tangent or calibrated physical grain size.
    gy, gx = np.gradient(y)
    inside = visible[1:-1,1:-1] & visible[:-2,1:-1] & visible[2:,1:-1] & visible[1:-1,:-2] & visible[1:-1,2:]
    a, b = gx[1:-1,1:-1][inside], gy[1:-1,1:-1][inside]
    xx, xy, yy = (float(np.mean(t)) for t in (a*a, a*b, b*b)) if len(a) else (0,0,0)
    coh = math.hypot(xx-yy, 2*xy) / (xx+yy+1e-8)
    angle = (90 + math.degrees(math.atan2(2*xy, xx-yy))/2) % 180
    return {
        "usable": bool(valid), "opaque_fraction": round(float(visible.mean()), 4),
        "y10_50_90": [round(float(v),2) for v in (lo,mid,hi)],
        "shadow_fraction": round(float((y[visible]<12).mean()),4),
        "clipped_fraction": round(float((rgb[visible].max(1)>=249).mean()),4),
        "midtone_srgb": ("#%02x%02x%02x" % tuple(np.rint(med).astype(int))) if valid else None,
        "gradient_p75": round(float(np.percentile(np.hypot(a,b),75)), 3) if len(a) else None,
        "orientation_confidence": round(coh,3),
        "image_axis_deg": round(angle,1) if coh >= .40 and xx+yy >= 1 else None,
    }


def survey(image, limit=9):
    """Find repeatable *display* tones on separate small interiors, even on thin parts.
    Return positions, not material IDs. Background and reflected objects can appear.
    """
    if type(limit)!=int or not 1<=limit<=20:raise ValueError("Check palette size")
    h,w=image.shape[:2]
    if min(h,w)<24:return []
    # Use a sparse grid of small patches so a border or horizon cannot fill every
    # sample on a narrow part. Bound total work independently of source resolution.
    step=max(12.,max(h,w)/29.)
    samples=[]
    for r in np.arange(step/2,h,step):
        for c in np.arange(step/2,w,step):
            radius=min(.34*step,60.,c,w-c,r,h-r)
            if radius<4:continue
            b=[float(v) for v in ((c-radius)/w,(r-radius)/h,(c+radius)/w,(r+radius)/h)]
            rec=measure(image,b)
            if not rec.get("usable") or rec["opaque_fraction"]<.98:continue
            y=rec["y10_50_90"]
            if rec["clipped_fraction"]>.04 or rec["shadow_fraction"]>.045 or y[2]-y[0]>54:continue
            color=bytes.fromhex(rec["midtone_srgb"][1:])
            row=dict(box=b,midtone_srgb=rec["midtone_srgb"],span=round(y[2]-y[0],2),
                     gradient=rec["gradient_p75"],image_axis_deg=rec["image_axis_deg"])
            samples.append((np.array(list(color),dtype=float),row))
    if not samples:return []
    # Greedy support in display RGB. No connection to shader families or BRDF values.
    rgb=np.array([p for p,_ in samples])
    span=np.array([p["span"] for _,p in samples])
    order=np.argsort(span,kind="stable")
    ranges=np.sum((rgb[:,None,:]-rgb[None,:,:])**2,axis=-1)
    remaining=np.ones(len(samples),dtype=bool)
    groups=[]
    for _ in range(limit):
        near=(ranges<23**2)&remaining[None,:]&remaining[:,None]
        i=int(order[np.argmax(near.sum(axis=1)[order])])
        ids=np.flatnonzero(near[i])
        if len(ids)<2:break
        j=max(ids,key=lambda j:sum((u-v)**2 for u,v in zip(samples[i][1]["box"],samples[j][1]["box"])))
        groups.append(dict(hits=len(ids),examples=[samples[k][1] for k in (i,j)]))
        remaining[ids]=False
    return groups


def candidates(im):
    """Rank patches, preserving alternatives for a scene with more than one material."""
    boxes = []
    n = min(5, min(im.shape[:2]) // 12)
    if not n:
        raise ValueError("Reference too small")
    for i in range(n):
        for j in range(n):
            box = [(j+.10)/n, (i+.10)/n, (j+.90)/n, (i+.90)/n]
            m = measure(im, box)
            if not m["usable"]:
                continue
            lo, mid, hi = m["y10_50_90"]
            score = (m["opaque_fraction"] - m["shadow_fraction"] - m["clipped_fraction"]
                     - abs(mid-125)/500 - max(0,hi-lo-60)/120
                     + min(m["gradient_p75"] or 0,6)/14 - .05*(abs(i-n//2)+abs(j-n//2)))
            boxes.append((score, dict(box=box, measurement=m)))
    return [item for _,item in sorted(boxes, key=lambda row: -row[0])]


def compare(reference, test):
    if not (reference["usable"] and test["usable"]):
        return {"status":"check sampling or exposure"}
    d = [round(b-a,2) for a,b in zip(reference["y10_50_90"], test["y10_50_90"])]
    g0, g1 = reference["gradient_p75"], test["gradient_p75"]
    ratio = round(g1/g0,3) if g0 and g0 >= 1 and g1 is not None else None
    # These are inspection triggers only. Never tune albedo or damage automatically.
    if abs(d[1]) > 12 or abs(d[2]-d[0]) > 18:
        check = "camera, exposure and reflection cards first"
    elif ratio is not None and abs(ratio-1) > .25:
        check = "focus, denoising, grain scale, then normal strength"
    else:
        check = "review hue, highlight shape and full product by eye"
    return dict(delta_y10_50_90=d, gradient_ratio=ratio, inspect=check)


def check_registration(reference, render):
    """Report mask mismatch when comparable alpha silhouettes are available.

    A strong overlap cannot establish that two internal parts line up.
    Never warp an image or move a sampling box to improve the score.
    """
    def mask_info(im):
        mask = im[:, :, 3] >= 128
        rows = np.flatnonzero(mask.any(axis=1))
        cols = np.flatnonzero(mask.any(axis=0))
        if not len(cols) or mask.mean() > .995:
            return None
        return mask, [int(cols[0]), int(rows[0]), int(cols[-1]+1), int(rows[-1]+1)]
    if reference.shape != render.shape:
        raise ValueError("Registration needs equal image dimensions")
    a, b = mask_info(reference), mask_info(render)
    if a is None or b is None:
        return dict(status="manual", reason="Verify framing and landmarks manually. No paired alpha masks.")
    h,w = reference.shape[:2]
    iou = float(np.count_nonzero(a[0] & b[0]) / np.count_nonzero(a[0] | b[0]))
    shift = max(abs(x-y)/span for x,y,span in zip(a[1],b[1],[w,h,w,h]))
    status = "review_alignment" if iou < .94 or shift > .015 else "check_local_landmarks"
    return dict(status=status, alpha_iou=round(iou,5), max_edge_shift=round(shift,5),
                reference_bounds=a[1], render_bounds=b[1],
                reason="Check pose, silhouette and local ROI before interpreting differences.")


def pattern_hints(im, box):
    """Find up to two non-parallel periodic line families in image pixels.
    A peak may be a harmonic, illumination or alias. Never infer weave geometry from it alone.
    """
    h,w=im.shape[:2]
    x,y,r,b=[round(v*n) for v,n in zip(box,(w,h,w,h))]
    patch=im[y:b,x:r]
    if min(patch.shape[:2])<48 or (patch[:,:,3]<250).mean()>.02:
        return {"status":"choose a larger opaque patch without edges","peaks":[]}
    if max(patch.shape[:2])>1024:
        # Crop the centre to bound work. Do not rescale and invent a period.
        j,i=[max(0,(v-1024)//2) for v in patch.shape[:2]]
        patch=patch[j:j+1024,i:i+1024]
    v=patch[:,:,:3].astype(np.float32) @ np.array([.2126,.7152,.0722],np.float32)
    h,w=v.shape
    v-=v.mean()
    amp=np.abs(np.fft.rfft2(v*np.outer(np.hanning(h),np.hanning(w))))
    fx=np.fft.rfftfreq(w)[None,:]
    fy=np.fft.fftfreq(h)[:,None]
    rad=np.hypot(fx,fy)
    valid=(rad>=max(.024,4/min(w,h))) & (rad<=.456)
    a=np.where(valid,amp,0.)
    med=max(float(np.median(a[valid])),.0001)
    peaks=[]
    for _ in range(32):
        j,i=np.unravel_index(np.argmax(a),a.shape)
        z=float(a[j,i])
        if z < max(med*10,h*w*.011):break
        direction=(90+math.degrees(math.atan2(float(fy[j,0]),float(fx[0,i]))))%180
        if not any(abs((p['axis_deg']-direction+90)%180-90)<17 for p in peaks):
            peaks.append(dict(axis_deg=round(direction,1),period_px=round(float(1/rad[j,i]),2),peak_to_median=round(z/med,1)))
            if len(peaks)==2:break
        a[(fx-fx[0,i])**2+(fy-fy[j,0])**2 < (2.5/min(w,h))**2]=0
    return {"status":"inspect crop for repeated rows and aliasing" if peaks else "no robust periodic direction","peaks":peaks}


def profile_check(im,box):
    """Three bands per axis. For locating misplaced lighting only; never a BSDF fit."""
    h,w=im.shape[:2]
    x,y,r,b=[round(v*n) for v,n in zip(box,(w,h,w,h))]
    patch=im[y:b,x:r]
    out={}
    for key,axis in (("horizontal",1),("vertical",0)):
        def band(arr):
            pix=arr[arr[:,:,3]>=250,:3]
            return round(float(np.median(pix @ np.array([.2126,.7152,.0722],dtype=np.float32))),2) if len(pix)>=16 else None
        out[key]=[band(a) for a in np.array_split(patch,3,axis=axis)]
    return out


def profile_difference(ref,trial):
    out={}
    for k in ref:
        a=ref[k];b=trial[k]
        if None in a+b:continue
        offsets=[round(y-x,2) for x,y in zip(a,b)]
        out[k]={"delta":offsets,"spread":round(max(offsets)-min(offsets),2)}
    return out


def review_regions(report):
    """Separate cross-surface conflicts from uniform shifts. No perceptual score."""
    bright=[];dim=[];vary=[];skipped=[];texture=[];hue=[]
    for p in report['regions']:
        name=p['name']
        delta=p['difference'].get('delta_y10_50_90')
        if p.get('unaligned') or min(p['sample'].get('opaque_fraction',0),p['render'].get('opaque_fraction',0))<.80:
            skipped.append(name);continue
        if not delta:
            # Mirror facets can have two modes and no representative base colour.
            skipped.append(name)
            if any(a["spread"]>=18 for a in p['bands'].values()):vary.append(name)
            continue
        if delta[1]>=10:bright.append(name)
        if delta[1]<=-10:dim.append(name)
        if any(a["spread"]>=18 for a in p['bands'].values()) or abs(delta[2]-delta[0])>=18:vary.append(name)
        ratio=p['difference'].get("gradient_ratio")
        if ratio is not None and abs(ratio-1)>.35 and p['sample'].get('gradient_p75',0)>=2:texture.append(name)
        a,b=[q.get('midtone_srgb') for q in (p['sample'],p['render'])]
        if a and b:
            delta_rgb=[x-y for x,y in zip(bytes.fromhex(b[1:]),bytes.fromhex(a[1:]))]
            p["midtone_rgb_delta"]=delta_rgb
            if max(delta_rgb)-min(delta_rgb)>=12:hue.append(name)
    return dict(brighter=bright,darker=dim,opposite_errors=bool(bright and dim),
        inspect_reflections=vary,inspect_colour=hue,inspect_focus_and_texture=texture,
        verify_crop_or_alpha=skipped,registration=report["registration"]["status"],
        caution="Use only after checking the same surface and landmarks. Compare one factor at a time. Opposite signs argue against a global exposure fix. Never use as a realism score.")


def run(image, out_dir, regions=None, preset=None, render=None):
    im = load_srgb(image)
    test = load_srgb(render) if render else None
    cross_size=test is not None and test.shape != im.shape
    if cross_size and (not isinstance(regions,list) or not regions or not all("render_box" in r for r in regions)):
        raise ValueError("Different dimensions: verify landmarks then specify render_box for every region, or use the same crop and pixel dimensions.")
    report = dict(image=Path(image).name, size=[im.shape[1],im.shape[0]], regions=[],
                  caveat="Displayed RGB and gradients. Family, roughness, scale and illumination require visual confirmation.")
    if test is not None:
        report["render_size"]=[test.shape[1],test.shape[0]]
        report["registration"] = (dict(status="manual_pairs",reason="Different sizes. Matched boxes supplied, verify pose by eye. No automatic mask alignment or gradient ratio.") if cross_size else check_registration(im,test))
    if regions is None:
        report["candidates"] = candidates(im)
        report["palette"] = survey(im)
        report["palette_scope"] = "Small interior pairs. Confirm part and illumination in the image first. Background may be included."
        if not report["candidates"]:
            raise ValueError("No usable midtones. Select a surface or use an unclipped reference.")
        box = report["candidates"][0]["box"]
        # Unbound candidates only. No material guessing from colour or auto-assigning to a mesh.
        regions = [dict(name="Study_"+preset, box=box, preset=preset)] if preset else []
        report["unconfirmed_candidates"] = True
    if not isinstance(regions, list) or (not regions and not report.get("unconfirmed_candidates")):
        raise ValueError("Provide a nonempty array of regions")
    doc = dict(schema_version="1.0.0", project_name="Reference_study", default_wear_tier=0, wear_mode="contact", materials=[])
    used = set()
    for item in regions:
        name = item["name"].strip()
        if not name or name in used:
            raise ValueError("Use unique non-empty region names")
        used.add(name)
        key = item.get("preset")
        custom = item.get("material", {})
        if item.get("measure_only") is True:
            light="Verification only. Never create or assign an extra material here."
        elif key:
            family, variant, rough, diffuse, light = PRESETS[key]
        elif custom.get("family"):
            family, variant, rough = custom["family"], custom.get("variant",""), custom.get("roughness")
            diffuse, light = False, item.get("reflection_test","Check highlight footprint and grain at the target camera.")
        else:
            raise ValueError(f"Select a preset or provide material.family for {name}")
        sample = measure(im, item["box"])
        result = dict(name=name, preset=key, box=item["box"], sample=sample, reflection_test=light)
        if test is not None:
            m = measure(test, item.get("render_box",item["box"]))
            result.update(render=m, difference=compare(sample,m))
            result["render_box"]=item.get("render_box",item["box"])
            if cross_size or result["render_box"]!=item["box"]:
                result["difference"]["gradient_ratio"]=None
                result["difference"]["inspect"]="manually paired areas: compare tone and highlight placement, not pixel frequency"
            result["bands"]=profile_difference(profile_check(im,item["box"]),profile_check(test,result["render_box"]))
            if report["registration"]["status"]=="review_alignment" and "render_box" not in item:
                result["unaligned"]=True
                result["difference"]["inspect"]="align landmarks first; colour and contrast deltas are provisional"
        if item.get("periodic") is True or key=="fabric":
            result["pattern"]=pattern_hints(im,item["box"])
            if test is not None:
                result["render_pattern"]=pattern_hints(test,result["render_box"])
        report["regions"].append(result)
        if item.get("measure_only") is True:
            result["measure_only"]=True
            continue
        mat = dict(material_name=name, family=family, variant=variant, roughness=rough, wear_tier=0)
        if rough is None:
            mat.pop("roughness")
        if key == "polished_metal":
            mat["anisotropy"] = 0.0
        if key == "leather":
            mat.update(leather_pore_ao=.30,leather_rough_mix=.30,leather_bump_strength=.20,leather_bump_m=.00008,normal_strength=.55)
        mat.update(custom)
        mat["material_name"]=name
        if any(x.get("field")=="roughness" and x.get("apply") is True for x in (custom.get("research") or {}).get("parameters",[])) and "roughness" not in custom:
            mat.pop("roughness",None)
        for field in ("domain","target_objects","target_assignments","target_slots","part_size_m","tile_size_m","tile_size_xy_m","coord_mode"):
            if field in item:
                mat[field] = item[field]
        if item.get("sample_color",diffuse) and sample["usable"] and not any(k in mat for k in ("base_color_linear","base_color_srgb")):
            mat["base_color_srgb"] = sample["midtone_srgb"]
            result["color_source"] = "provisional diffuse midtone, review lighting"
        else:
            result["color_source"] = "family prior, do not bake reflection or clipping"
        doc["materials"].append(mat)
    if test is not None:
        report["review"]=review_regions(report)
    dest = Path(out_dir)
    dest.mkdir(parents=True,exist_ok=True)
    outputs = [(dest/"reference_report.json",report)]
    if doc["materials"]:
        outputs.append((dest/"material_spec.json",doc))
    if any(p.exists() for p,_ in outputs):
        raise FileExistsError("Use a new output directory. Previous calibration retained.")
    for path, data in outputs:
        with path.open("x",encoding="utf8") as f:
            json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)
    return report,doc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--out-dir", required=True)
    opt = parser.add_mutually_exclusive_group()
    opt.add_argument("--regions", help="Agent-generated JSON list of local surface samples")
    opt.add_argument("--preset", choices=PRESETS)
    parser.add_argument("--render", help="Matched sRGB test frame")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    regions = json.loads(Path(args.regions).read_text(encoding="utf-8-sig")) if args.regions else None
    report, doc = run(args.image,args.out_dir,regions,args.preset,args.render)
    print("Reference analysis",report["size"],len(doc["materials"]),"material studies",args.out_dir)
