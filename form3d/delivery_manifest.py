"""Map protected face selections and source vertices into the exported scene."""
import numpy as np

from .character_regions import indices, selections
from .validation import require


def ranges_for(p,old,ix,ranges):
    if ix is None or (len(p.f)==len(old.f) and np.array_equal(ix[p.f],old.f)):
        return ranges
    # Preserve exact named triangles even when other faces in the mesh collapse.
    idx=indices(old,ranges)
    lookup={tuple(face):i for i,face in enumerate(ix[p.f])}
    found=[]
    for a,b,c in old.f[idx]:
        i=lookup.get((a,b,c),lookup.get((b,c,a),lookup.get((c,a,b))))
        require(i is not None,"受保护的分区三角面被改动","protected",part=p.name)
        found.append(i)
    found=np.sort(found)
    breaks=np.flatnonzero(np.diff(found)!=1)+1
    return [[int(ids[0]),int(ids[-1]+1)] for ids in np.split(found,breaks)]


def role_ranges(parts,source,design,mapping):
    roles={}
    for k,rule in design.get("roles",{}).items():
        members=[n if r is None else dict(part=n,faces=ranges_for(parts[n],source[n],mapping.get(n),r))
                 for n,r in selections(rule)]
        roles[k]=dict(rule,parts=members)
    return roles


def manifest(buf,parts,source,design,mapping,rev):
    roles=role_ranges(parts,source,design,mapping)
    result=dict(revision=rev,space="m +Y glTF",roles=roles,bones=design.get("bones",{}),
                expressions=design.get("expressions",{}),controls={},references=list(design.get("references",{})))
    if design.get("lighting"):
        result["lighting"]=design["lighting"]
    for p in parts.values():
        control=dict(source=p.name,vertices=len(source[p.name].v),triangles=len(source[p.name].f))
        if p.name in mapping:
            control["verticesAccessor"]=buf.array(mapping[p.name],"SCALAR","<u4")
        if p.source_ids is not None and source[p.name].source_ids is not None:
            control["originalAccessor"]=buf.array(p.source_ids,"SCALAR","<u4")
        for key in ("kind","parent","collection","span","lock","mesh","version","character"):
            if key in (p.origin or {}):
                control[key]=p.origin[key]
        result["controls"][p.name]=control
    return result
