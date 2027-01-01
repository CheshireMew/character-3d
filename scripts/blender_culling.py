"""Preserve single-sided materials when rendering a viewport character in Cycles."""


def respect_culling(objects):
    # Cycles shades the reverse of an inverted outline shell unless the
    # shader itself handles it. Alter only active outputs in the preview copy.
    mats = {slot.material for o in objects for slot in o.material_slots}
    count = 0
    for mat in mats:
        if not mat or not mat.use_backface_culling or mat.library or not mat.node_tree:
            continue
        tree = mat.node_tree
        output = tree.get_output_node("CYCLES")
        if output is None or not output.inputs["Surface"].is_linked:
            continue
        surface = output.inputs["Surface"]
        source = surface.links[0].from_socket
        if source.node.get("single_sided_preview"):
            continue
        geometry = tree.nodes.new("ShaderNodeNewGeometry")
        clear = tree.nodes.new("ShaderNodeBsdfTransparent")
        mix = tree.nodes.new("ShaderNodeMixShader")
        mix["single_sided_preview"] = True
        x,y = output.location
        geometry.location, clear.location = (x,y-220), (x,y-560)
        mix.location, output.location = (x+230,y),(x+460,y)
        tree.links.new(geometry.outputs["Backfacing"], mix.inputs[0])
        tree.links.new(source, mix.inputs[1])
        tree.links.new(clear.outputs[0], mix.inputs[2])
        tree.links.new(mix.outputs[0], surface)
        count += 1
    return count
