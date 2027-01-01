"""Verification shared by authored exports, preserved scenes and file readback."""
from .validation import require


def assess_appearance(report, doc, q, renderer, source, parts, design, raw, *, path=None):
    """Only a file readback can compare against an external Blender rendering."""
    from .appearance import assess

    report["look"] = assess(doc, q.get("look"))
    options = q.get("appearance")
    if not options or report["look"]["state"] == "fail":
        return
    from .baking import compare
    appearance = report["appearance"] = compare(renderer, source, parts, design, raw, options)
    if path is not None and isinstance(options, dict) and options.get("blender_out"):
        from .baking import blender_comparison
        appearance["blender"] = blender_comparison(renderer, source, design, path, options)


def compare_views(renderer,cameras,source,actual,d,roles,mapping):
    """Compare the actual playback silhouette in a common camera, including occluders."""
    from scipy.ndimage import distance_transform_edt

    from .camera import Camera
    from .pose_metrics import seams
    from .reference_metrics import masks, region
    from .review_samples import difference
    measurements=[]
    with renderer.batch([source,actual]):
        for spec in cameras:
            if isinstance(spec,str):
                ref=d["references"][spec]
                require(ref.get("usage")!="display","展示图不能用于投影误差")
                cam=Camera(ref["camera"],source)
                valid,_=masks(cam,ref)
                a=region(renderer,source,d,ref,cam)[0]&valid
                b=region(renderer,actual,dict(d,roles=roles),ref,cam)[0]&valid
            else:
                cam=Camera(spec,source)
                a=renderer.surface(source,cam).labels>0
                b=renderer.surface(actual,cam).labels>0
            diff=difference(a,b)
            delta=None
            if a.any() and b.any():
                delta=max([0.]+[float(distance_transform_edt(~y)[x&~y].max()) for x,y in ((a,b),(b,a))
                                if (x&~y).any()])*2*cam.half[0]/cam.size[0]
            measurements.append(dict(reference=spec if isinstance(spec,str) else None,camera=cam.as_dict(),
                peak_mm=delta,source_px=int(a.sum()),output_px=int(b.sum()),**diff))
    # Edges on UV islands may have several playback vertices. All must agree
    # with the same original point; the vertex readback tests this separately.
    lines=seams(actual,d,mapping)
    changed=any(r["lost_px"] or r["gained_px"] or r["peak_mm"] is None for r in measurements)
    return dict(views=measurements,seams=lines,state="review" if changed or any(
        r["state"]=="fail" or r.get("weight_mismatches") for r in lines.values()) else "measured")


def finalize(result, out=None, raw=None):
    """Preserve the detailed readback but use one decision for all consumers."""
    report = result["verification"]
    appearance = report.get("appearance", {})
    checks = [report.get("look", {}), appearance, appearance.get("blender", {}),
              *report.get("projections", {}).values()]
    states = [c.get("state") for c in checks] + [report.get("state")]
    if "fail" in states:
        result["state"] = report["state"] = "fail"
        return result
    if "review" in states or "not_run" in states:
        result["state"] = "review"
    if out is not None:
        from .rig import output
        result["out"] = output(out, raw)
    return result
