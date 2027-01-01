"""Record exports and detect when an exported file no longer matches the project."""
import json

from .file_info import stamp
from .serialization import encode


def record_release(project, result):
    if "out" not in result:
        return result
    data=dict(file=stamp(result["out"]),rev=result["rev"],parts=result["parts"],
              state=result.get("state",result["verification"]["state"]),lod=result.get("lod",{}),
              atlas=result.get("atlas"),scope=result["verification"].get("scope","authored"))
    data["projections"]=result["verification"].get("projections",{})
    data["animations"]=result["verification"].get("animations",{})
    data["references"]=project.design(result["rev"]).get("_files",{})
    for k in ("wardrobe","bake","budget"):
        if k in result:
            data[k]=result[k]
    if "look" in result["verification"]:
        data["look"]=result["verification"]["look"]
    if "appearance" in result["verification"]:
        data["appearance"]=result["verification"]["appearance"]
    with project.write() as sql:
        sql.execute("CREATE TABLE IF NOT EXISTS releases (id INTEGER PRIMARY KEY, data TEXT)")
        result["release"]=sql.execute("INSERT INTO releases(data) VALUES(?)",(encode(data),)).lastrowid
    return result


def releases(project, rev, *, release_id=None):
    db=project.connect()
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='releases' AND type='table'").fetchone():
        return []
    records=[]
    rows = (db.execute("SELECT id,data FROM releases ORDER BY id") if release_id is None else
            db.execute("SELECT id,data FROM releases WHERE id=?", (release_id,)))
    for i,raw in rows:
        data=json.loads(raw)
        try:
            current=stamp(data["file"]["path"])==data["file"]
        except (OSError,ValueError):
            current=False
        records.append(dict(data,id=i,current=current and data["rev"]==rev,file_unchanged=current))
    return records
