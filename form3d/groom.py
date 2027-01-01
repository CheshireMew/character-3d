"""Create a project revision from material-section fitting and optional volume recovery."""
from threadpoolctl import threadpool_limits

from .groom_fit import Fitter, check, compact
from .hair.bending import basis as basis


def propose(db, q):
    from .hair.collections import collection
    from .validation import positive, Problem
    base = q["base"]
    scene = db.scene(base)
    parts,spec = collection(scene,q.get("collection"))
    preserve = "preserve" in q
    prior = db.version(base)[1] if preserve else {}
    rules = q.get("rules",prior.get("rules",[]))
    gap = positive(q.get("gap_mm",prior.get("gap_mm",.38)),"gap_mm")
    limit = positive(q.get("limit_mm",22.),"limit_mm")
    extra = {}
    with threadpool_limits(limits=1,user_api="blas"):
        f = Fitter(parts,spec,rules=rules,gap=gap,limit=min(limit,12.))
        if preserve:
            from .fullness import layers,setup
            recovery = setup(db,f,base,q["preserve"])
        before,_ = f.audit(f.original)
        trace = []
        fitted = parts
        if before["conflicts"]:
            candidates = f.arrange(lambda i,r: trace.append(dict(step=i, pairs=r[0], samples=r[1])))
            errors = []
            for fit in candidates:
                try:
                    fitted,after,checks,style = check(f,fit,db.scene(0),limit)
                    break
                except Problem as error:
                    errors.append(error)
            else:
                raise errors[0]
        if preserve:
            proposal,volume = recovery.recover(layers(fitted),db.scene(0),limit)
            extra.update(volume=volume,preserve=q["preserve"])
            if proposal is not None:
                fitted,after,checks,style = proposal
        if fitted is parts:
            return dict(rev=base,base=base,head=db.head,parts=[],unchanged=True,
                        before=compact(before),after=compact(before),**extra)
    info = dict(op="hair_groom",label=q.get("label",""),reads=sorted(parts),gap_mm=gap,
                limit_mm=limit,rules=rules,style=style,checks=checks,
                conflicts_before=before["conflicts"],conflicts_after=after["conflicts"],**extra)
    saved = db.save(base,{**scene,**fitted},info)
    return dict(**saved,before=compact(before),after=after,hairlab=checks,shape=style,passes=trace,**extra)
