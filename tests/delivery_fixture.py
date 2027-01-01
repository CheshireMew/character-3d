"""Create a tiny, disposable Blender input for testing source-path handling."""
from pathlib import Path
import sys
import bpy

folder = Path(sys.argv[-1])
lib = folder / "source.blend"
for name in ("source.blend", "embedded.blend", "external.blend", "样本.png"):
    if (folder / name).exists():
        raise FileExistsError(name)
bpy.ops.wm.read_factory_settings(use_empty=True)
mat = bpy.data.materials.new("Paint")
mat.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=str(lib), compress=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.append(directory=str(lib) + "/Material/", filename="Paint", link=False)
bpy.ops.mesh.primitive_cube_add()
cube = bpy.context.object
cube.data.materials.append(bpy.data.materials["Paint"])
cube.keyframe_insert(data_path="location", frame=1)
cube.location.z = 0.5
cube.keyframe_insert(data_path="location", frame=5)
im = bpy.data.images.new("swatch", width=4, height=4)
im.use_fake_user = True
im.filepath = str(folder / "样本.png")
im.file_format = "PNG"
im.save()
im.pack()
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "embedded.blend"), compress=True, relative_remap=False)
missing = bpy.data.images.new("unavailable", width=4, height=4)
missing.source = "FILE"
missing.filepath = "//absent.png"
missing.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "external.blend"), compress=True, relative_remap=False)
