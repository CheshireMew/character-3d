"""Blender native Geometry Nodes. No evaluation handlers or clip-specific data."""
from collections import defaultdict

import bpy


class Graph:
    """Small typed socket helpers with a left-to-right layout in the node editor."""

    def __init__(self, name, strength):
        g = self.tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
        g.is_modifier = True
        g.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        slider = g.interface.new_socket(name="Strength", in_out="INPUT", socket_type="NodeSocketFloat")
        slider.min_value, slider.max_value, slider.default_value = 0., 1., strength
        g.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        self.rows = defaultdict(int)
        self.inputs = self.node("NodeGroupInput")
        self.position = self.node("GeometryNodeInputPosition")[0]

    def node(self, kind, links=None, **properties):
        n = self.tree.nodes.new(kind)
        for key, value in properties.items():
            setattr(n, key, value)
        x = 0
        for key, value in (links or {}).items():
            slot = n.inputs[key]
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, slot)
                x = max(x, int(value.node.location.x)+225)
            else:
                slot.default_value = value
        n.location = (x, -self.rows[x])
        self.rows[x] += 220 + 24*(len(n.inputs)+len(n.outputs))
        return n.outputs

    def math(self, op, a, b):
        return self.node("ShaderNodeMath", {0: a, 1: b}, operation=op)[0]

    def vector(self, op, a, b=None):
        links = {0: a}
        if b is not None:
            links[3 if op == "SCALE" else 1] = b
        result = self.node("ShaderNodeVectorMath", links, operation=op)
        return result["Value" if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else "Vector"]

    def equal(self, a, b):
        return self.node("FunctionNodeCompare", {0: a, 1: b}, data_type="INT", operation="EQUAL")[0]

    def both(self, a, b):
        return self.node("FunctionNodeBooleanMath", {0: a, 1: b}, operation="AND")[0]

    def attr(self, name, kind="FLOAT_VECTOR"):
        return self.node("GeometryNodeInputNamedAttribute", {"Name": name}, data_type=kind)

    def split(self, name):
        return self.node("ShaderNodeSeparateXYZ", {0: self.attr("f3d.bind."+name)[0]})

    def axis(self, direction, transform):
        return self.vector("NORMALIZE", self.node("FunctionNodeTransformDirection", {0: direction, 1: transform})[0])

    def clearance(self, surface, p, direction, gap, reach):
        v, m = self.vector, self.math
        start = v("ADD", p, v("SCALE", direction, reach))
        ray = self.node("GeometryNodeRaycast", {"Target Geometry": surface, "Source Position": start,
                        "Ray Direction": v("SCALE", direction, -1.), "Ray Length": 2*reach})
        return direction, m("SUBTRACT", reach+gap, ray["Hit Distance"]), ray["Is Hit"]

    def project(self, surface, p, transform, rule, units):
        v, m, n = self.vector, self.math, self.node
        gap, reach = rule["gap_mm"]/units, rule["search_mm"]/units
        axis = self.axis(rule["axis"], transform)
        if "radius_mm" not in rule:
            return self.clearance(surface, p, axis, gap, reach)
        # Near an opening a centre ray may miss while a neighbouring
        # triangle clips the rim. Probe a cross in the current view plane.
        up = v("NORMALIZE", v("CROSS_PRODUCT", axis, self.axis(rule["right"], transform)))
        right = v("CROSS_PRODUCT", up, axis)
        radius = rule["radius_mm"]/units
        samples = [p] + [v("ADD", p, v("SCALE", side, offset))
                         for side in (right, up) for offset in (radius, -radius)]
        peak = 0.
        for point in samples:
            _, lift, hit = self.clearance(surface, point, axis, gap, reach)
            peak = m("MAXIMUM", peak, n("GeometryNodeSwitch", {0: hit, 1: 0., 2: lift}, input_type="FLOAT")[0])
        return axis, peak, True

    def patch(self, lift, p, radius):
        # Keep the immediate contact area coherent across unwelded edges and
        # separate islands. Fade to the original animation over the next radius.
        n, m = self.node, self.math
        geometry = self.inputs["Geometry"]
        peak = n("GeometryNodeAttributeStatistic", {0: geometry, "Attribute": lift},
                 domain="POINT", data_type="FLOAT")["Max"]
        if not radius:
            return peak, True
        active = m("GREATER_THAN", lift, 0.)
        cluster = n("GeometryNodeSeparateGeometry", {0: geometry, 1: active}, domain="POINT")[0]
        points = n("GeometryNodeSetPosition", {0: cluster, "Position": p})[0]
        near = n("GeometryNodeProximity", {"Geometry": points, "Sample Position": p}, target_element="POINTS")
        t = m("SUBTRACT", 2., m("DIVIDE", near["Distance"], radius))
        t = m("MINIMUM", 1., m("MAXIMUM", 0., t))
        fade = m("MULTIPLY", m("MULTIPLY", t, t), m("SUBTRACT", 3., m("MULTIPLY", 2., t)))
        return m("MULTIPLY", peak, fade), near["Is Valid"]

    def normal(self, surface, p, gap, reach, transform):
        v, m = self.vector, self.math
        nearest = self.node("GeometryNodeProximity", {"Geometry": surface, "Sample Position": p},
                            target_element="FACES")
        normal = self.node("GeometryNodeInputNormal")["Normal"]
        sampled = self.node("GeometryNodeSampleNearestSurface", {"Mesh": surface, "Value": normal,
                            "Sample Position": p}, data_type="FLOAT_VECTOR")
        axis = v("NORMALIZE", sampled["Value"])
        determinant = self.node("FunctionNodeMatrixDeterminant", {0: transform})[0]
        sign = self.node("ShaderNodeMath", {0: determinant}, operation="SIGN")[0]
        axis = v("SCALE", axis, sign)
        signed = v("DOT_PRODUCT", v("SUBTRACT", p, nearest["Position"]), axis)
        valid = self.both(sampled["Is Valid"], m("LESS_THAN", nearest["Distance"], reach))
        return axis, m("SUBTRACT", gap, signed), valid

    def attach(self, surface, p, counts):
        # Corner-to-point identity must still agree at evaluation time. In
        # particular, do not attach to a new polygon after a topology change.
        v, m = self.vector, self.math
        size = self.node("GeometryNodeAttributeDomainSize", {0: surface})
        valid = self.equal(size["Point Count"], counts[0])
        valid = self.both(valid, self.equal(size["Face Corner Count"], counts[1]))
        valid = self.both(valid, self.attr("f3d.bind.active", "BOOLEAN")[0])
        stamp = self.attr("f3d.bind.id", "INT")
        index = self.node("GeometryNodeInputIndex")[0]
        valid = self.both(valid, self.both(stamp["Exists"], self.equal(stamp[0], index)))
        ids, corners = self.split("points"), self.split("corners")
        corner_point = self.node("GeometryNodeVertexOfCorner", {0: index})[0]
        tri = []
        for i in range(3):
            vertex = self.node("GeometryNodeSampleIndex", {0: surface, 1: corner_point, 2: corners[i]},
                               domain="CORNER", data_type="INT")[0]
            valid = self.both(valid, self.equal(vertex, ids[i]))
            tri.append(self.node("GeometryNodeSampleIndex", {0: surface, 1: self.position, 2: ids[i]},
                                 domain="POINT", data_type="FLOAT_VECTOR")[0])
        ab, ac = v("SUBTRACT", tri[1], tri[0]), v("SUBTRACT", tri[2], tri[0])
        tangent = v("NORMALIZE", ab)
        cross = v("CROSS_PRODUCT", tangent, ac)
        valid = self.both(valid, m("GREATER_THAN", v("LENGTH", cross), 1.e-10))
        normal = v("NORMALIZE", cross)
        frame = (tangent, v("CROSS_PRODUCT", normal, tangent), normal)
        weights, local = self.split("weights"), self.split("offset")
        target = tri[0]
        for axis, weight in [(ab, weights[1]), (ac, weights[2]), *zip(frame, local)]:
            target = v("ADD", target, v("SCALE", axis, weight))
        delta = v("SUBTRACT", target, p)
        return v("NORMALIZE", delta), v("LENGTH", delta), valid

    def build(self, rule, target, units, counts):
        n, v, m = self.node, self.vector, self.math
        mode = rule["method"]
        # Use evaluated world transforms on both objects. Even an animated,
        # nonuniform object scale must not change a gap specified in mm.
        me = n("GeometryNodeObjectInfo", {0: n("GeometryNodeSelfObject")[0]}, transform_space="ORIGINAL")
        info = n("GeometryNodeObjectInfo", {0: target}, transform_space="ORIGINAL")
        inverse = n("FunctionNodeInvertMatrix", {0: me["Transform"]})
        p = n("FunctionNodeTransformPoint", {0: self.position, 1: me["Transform"]})[0]
        world = n("FunctionNodeTransformPoint", {0: self.position, 1: info["Transform"]})[0]
        surface = n("GeometryNodeSetPosition", {0: info["Geometry"], "Position": world})[0]
        if mode == "attach":
            axis, amount, valid = self.attach(surface, p, counts)
        else:
            if "material" in rule:
                mask = self.equal(n("GeometryNodeInputMaterialIndex")[0], rule["material"])
                surface = n("GeometryNodeSeparateGeometry", {0: surface, 1: mask}, domain="FACE")[0]
            gap, reach = rule["gap_mm"]/units, rule["search_mm"]/units
            if mode == "clearance":
                transform = info["Transform"]
                if "anchor" in rule:
                    ref = bpy.context.view_layer.objects[rule["anchor"]]
                    transform = n("GeometryNodeObjectInfo", {0: ref}, transform_space="ORIGINAL")["Transform"]
                axis, amount, valid = self.project(surface, p, transform, rule, units)
            else:
                axis, amount, valid = self.normal(surface, p, gap, reach, info["Transform"])
                if "cushion_mm" in rule:
                    # C1 transition into contact keeps adjacent fabric layers
                    # from all collapsing to the same signed distance.
                    selection = valid
                    if "group" in rule:
                        selection = self.both(valid, m("GREATER_THAN", self.attr(rule["group"], "FLOAT")[0], 0.))
                    peak = n("GeometryNodeAttributeStatistic", {0: self.inputs["Geometry"],
                             "Selection": selection, "Attribute": amount}, domain="POINT", data_type="FLOAT")["Max"]
                    w = m("MINIMUM", rule["cushion_mm"]/units, m("MULTIPLY", m("MAXIMUM", peak, 0.), 2.5))
                    shoulder = m("MAXIMUM", 0., m("SUBTRACT", w, n("ShaderNodeMath", {0: amount}, operation="ABSOLUTE")[0]))
                    amount = m("ADD", m("MAXIMUM", amount, 0.),
                               m("DIVIDE", m("MULTIPLY", shoulder, shoulder), m("MAXIMUM", 1.e-20, m("MULTIPLY", w, 4.))))
        lift = m("MINIMUM", rule["limit_mm"]/units, m("MAXIMUM", 0., amount))
        lift = n("GeometryNodeSwitch", {0: valid, 1: 0., 2: lift}, input_type="FLOAT")[0]
        if rule.get("rigid") or "patch_mm" in rule:
            lift, valid = self.patch(lift, p, rule.get("patch_mm", 0.)/units)
        delta = v("SCALE", axis, lift)
        if rule.get("smooth"):
            # A power mean spreads the displacement around contact peaks.
            # Smooth the vectors, then restore any missing normal component.
            limit = rule["limit_mm"]/units
            power = m("POWER", m("DIVIDE", lift, limit), 8.)
            mean = n("GeometryNodeBlurAttribute", {0: power, 1: rule["smooth"]}, data_type="FLOAT")[0]
            spread = m("MULTIPLY", m("POWER", mean, .125), limit)
            delta = v("SCALE", axis, m("MAXIMUM", lift, spread))
            mean = n("GeometryNodeBlurAttribute", {0: delta, 1: 2}, data_type="FLOAT_VECTOR")[0]
            deficit = m("SUBTRACT", lift, v("DOT_PRODUCT", mean, axis))
            delta = v("ADD", mean, v("SCALE", axis, m("MAXIMUM", 0., deficit)))
            length = v("LENGTH", delta)
            delta = v("SCALE", v("NORMALIZE", delta), m("MINIMUM", length, rule["limit_mm"]/units))
        weight = self.inputs["Strength"]
        if "group" in rule:
            group = self.attr(rule["group"], "FLOAT")
            weight = m("MULTIPLY", weight, m("MINIMUM", 1., m("MAXIMUM", 0., group["Attribute"])))
        delta = v("SCALE", delta, weight)
        offset = n("FunctionNodeTransformDirection", {0: delta, 1: inverse["Matrix"]})[0]
        geometry = n("GeometryNodeSetPosition", {0: self.inputs["Geometry"],
                     1: self.both(valid, inverse["Invertible"]), "Offset": offset})[0]
        n("NodeGroupOutput", {0: geometry})
        return self.tree
