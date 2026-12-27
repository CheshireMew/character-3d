"""Run only inside Blender's background process, without saving the source."""
import json
from pathlib import Path
import sys

import bpy


out = Path(sys.argv[sys.argv.index("--")+1])
if out.exists() or out.suffix.lower() != ".glb":
    raise ValueError("需要新的 GLB 输出路径")
result = bpy.ops.export_scene.gltf(
    filepath=str(out), export_format="GLB", use_visible=True, export_yup=True,
    export_animations=True, export_skins=True, export_morph=True,
    export_materials="EXPORT", export_extras=True, export_texcoords=True,
    export_normals=True, export_cameras=False, export_lights=False)
if "FINISHED" not in result:
    raise RuntimeError("GLB 导出失败")
print("FORM3D " + json.dumps({"runtime": str(out)}))
