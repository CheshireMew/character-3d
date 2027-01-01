"""Form3D hair module. UI loads only on registration."""
bl_info = {"name":"Form3D · 发束设计","author":"Character 3D","version":(1,0,0),
           "blender":(5,2,0),"location":"View3D > Sidebar > Form3D","category":"Object"}


def register():
    from . import panel
    panel.register()


def unregister():
    from . import panel
    panel.unregister()
