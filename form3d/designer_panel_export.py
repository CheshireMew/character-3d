"""Export the control cage and preview mesh without requiring a desktop session."""

from .designer_hair_cage import faces
from .glb_space import meters


def obj(cages):
    lines = ["# Form3D quad control cages, local millimetres, Z up"]
    start = 1
    for name, net in cages.items():
        lines.append("o " + name)
        lines.extend(f"v {x:.7f} {y:.7f} {z:.7f}" for x, y, z in net.vertices)
        from .hair_flow import volume

        flip = volume(net.vertices, faces(net)) < 0
        for batch in [net.quads, net.triangles]:
            for face in batch[:, ::-1] if flip else batch:
                lines.append("f " + " ".join(map(str, start + face)))
        start += len(net.vertices)
    return ("\n".join(lines) + "\n").encode("utf8")


def glb(model):
    from io import BytesIO

    import trimesh
    from PIL import Image

    scene = trimesh.Scene()
    for key, p in model.items():
        v = meters(p.v)
        mesh = trimesh.Trimesh(vertices=v, faces=p.f, process=False)
        if p.texture is not None and p.has_uv:
            uv = p.art[:, :2].copy()
            uv[:, 1] = 1 - uv[:, 1]
            mesh.visual = trimesh.visual.TextureVisuals(
                uv=uv, image=Image.open(BytesIO(p.texture.tobytes())).copy()
            )
        scene.add_geometry(mesh, geom_name=key, node_name=key)
    return scene.export(file_type="glb", include_normals=True)
