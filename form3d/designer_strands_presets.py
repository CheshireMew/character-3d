"""Original editable hairstyle recipes, in a shared Z-up / -Y-front head frame."""
from copy import deepcopy
import json
import math
from pathlib import Path

import numpy as np

from .designer_hair import _parting, _shell, _smooth
from .validation import require


REGIONS = {"front": "刘海", "side": "鬓发", "back": "后发", "crown": "头顶", "tail": "发尾"}
PROFILES = {"leaf": "叶片", "ribbon": "扁带", "round": "圆束", "ridge": "双棱"}
KINDS = {"lock": "发束", "wisp": "碎发", "ahoge": "呆毛", "streak": "挑染"}
STYLES = {"original": "原发型", "nocturne": "夜蓝波波头", "softBob": "轻盈短发", "long": "披肩长发",
          "princess": "姬发式", "twin": "双马尾", "pony": "高马尾", "crop": "层次短发"}
GROUP = dict(region="front", visible=True, locked=False, layer=0., width=100, length=100,
             twist=0, curl=0, color="#584b7d", tipColor="#9582c3", dynamic=False,
             bones=3, stiffness=2.6, drag=.53, gravity=.055,
             dyeStart=16., sheen=100., sheenColor="#ffffff", shineHeight=55., smooth=0., faceFit=0.,
             guide=None, guideFollow=True, guideRadius=52.,
             illustrated=False, relief=22., ink=58., grain=52., shineWidth=13., broken=67.,
             shade=42., sharedMotion=False, shadeColor="#332545")
STRAND = dict(kind="lock", profile="leaf", visible=True, mirror=False, width=19., thickness=4.,
              rootWidth=24., tipWidth=3., taper=66., roll=0., twist=0., curl=0., layer=0.,
              bend=28., length=100., highlight=0., highlightColor="#ffd1dd",
              sections=None, spans=None, split=0., division=34., splay=28., stagger=26., lift=1.4)

CAP = dict(hem=-73., forehead=38., temple=.51, side=1.33, drop=1.4)
CAPS = {"crop": dict(hem=-54., forehead=55.), "long": dict(hem=-106.),
        "princess": dict(hem=-108.), "softBob": dict(hem=-101.)}
STYLEDIR = Path(__file__).with_name("designer") / "styles"


def group(key, label, region, **kwargs):
    return dict({**GROUP, **kwargs}, id=key, name=label, region=region)


def strand(key, label, owner, points, **kwargs):
    return dict({**STRAND, **kwargs}, id=key, name=label, group=owner,
                points=np.round(np.asarray(points, float), 2).tolist())


def guides():
    """Head-local drawing surfaces, each made of seven editable rows and columns."""
    templates = {}
    for key, (start, end, lower) in {
            "front": (-55, 55, -18), "side": (40, 119, -111),
            "back": (87, 273, -125), "crown": (-65, 65, 44),
            "tail": (140, 220, -139)}.items():
        a = np.linspace(start, end, 7)
        z = np.array([121., 108., 83., *np.linspace(66., lower, 5)[1:]])
        theta, z = np.meshgrid(np.deg2rad(a), z)
        pts = _shell(theta, z, 6. * (1. - _smooth(z, 85., 124.)))
        if key == "tail":
            pts[..., 1] += np.linspace(0., 68., len(pts))[:, None]
            pts[..., 2] -= np.linspace(0., 67., len(pts))[:, None]
        templates[key] = pts.round(2).tolist()
    return templates


def _fall(angle, tip, end, bias=0., spread=0.):
    """Drape from a common crown. Long side sections fall in front of the shoulder."""
    root = 123.8 - .13 * math.cos(math.radians(angle * 7.))
    z = np.array([v for v in (root, 121., 111., 90., 60., 25., -15., -55., -84., -114.)
                  if v > end + 10.] + [end])
    phase = np.clip((root - z) / (root - end), 0., 1.)
    theta = angle + bias * (1. - _smooth(phase, 0., .72))
    # Swept roots meet at a part rather than a circle cut out of the crown.
    theta += (12. if abs(angle) < 50. else 5. * math.sin(math.radians(angle))) * _smooth(z, 75., 124.)
    theta += (tip - angle) * (.58 * _smooth(phase, .40, 1.) + .42 * phase**4)
    theta = np.deg2rad(theta)
    points = _shell(theta, np.maximum(z, -141.), np.zeros_like(z))
    points[:, 2] = z
    points = _parting(points, theta, z)
    if end < -148.:
        # Distribute the rear fan across an arc behind the shoulders.
        a = math.radians(angle)
        side = abs(angle) < 75
        x = math.sin(a) * (99. if side else 117.)
        y = -94. if side else 68. - 49. * math.cos(a)
        lower = np.array([x, y])
        drop = _smooth(-z, 20., 159.)
        points[:, :2] += drop[:, None] * (lower - points[:, :2])
        points[-1, :2] = lower + [spread, 5. if side else -6.]
        points = np.insert(points, len(points) - 1, [*lower, -151.], axis=0)
    return points


def stamps():
    return [
        strand("lock", "鬓发", "sides", _fall(53, 47, -118, 6), width=22, mirror=True, layer=7),
        strand("wisp", "碎发", "sides", _fall(75, 81, -91, 4), kind="wisp",
               width=4.6, thickness=1.6, layer=10, taper=51, curl=48, mirror=True),
        strand("ahoge", "呆毛", "crown", [[0, 0, 123], [5, -6, 141], [24, -10, 156],
                                              [43, -16, 154], [55, -18, 142]],
               kind="ahoge", width=8., thickness=2.4, taper=37, rootWidth=52, bend=40),
        strand("streak", "挑染", "sides", _fall(41, 49, -74, 6), kind="streak", width=7.,
               thickness=1.6, layer=9., highlight=78., color="#ad7093", tipColor="#ffb4bf"),
    ]


def preset(name):
    require(isinstance(name, str) and name in STYLES, "未知发型预设", "mapping")
    asset = STYLEDIR / (name + ".json")
    if asset.is_file():
        data = json.loads(asset.read_text(encoding="utf8"))
        data["groups"] = [{**GROUP, **g} for g in data["groups"]]
        data["strands"] = [{**STRAND, **s} for s in data["strands"]]
        return data
    base = name == "original"
    root, tip = {
        "original": ("#584b7d", "#9582c3"), "softBob": ("#574572", "#a288bc"),
        "long": ("#292846", "#716497"), "princess": ("#281e37", "#71415f"),
        "twin": ("#764052", "#d57f90"), "pony": ("#503329", "#b56c56"),
        "crop": ("#254155", "#52989e")
    }[name]
    groups = [group(key, label, region, color=root, tipColor=tip, **attrs) for key, label, region, attrs in (
        ("bangs", "前帘", "front", dict(layer=2.5)),
        ("sides", "两鬓", "side", dict(layer=2.)),
        ("back", "后脑", "back", dict(layer=1.)),
        ("crown", "顶发", "crown", dict(layer=2.)),
    )]
    locks = []
    recipe = dict(preset=name, base=dict(front=base, back=base), foundation=not base, cap={**CAP, **CAPS.get(name, {})},
                  protectEyes=True, groups=groups, strands=locks)
    if base:
        return recipe

    def fall(key, region, angle, tip_angle, end, width, **kwargs):
        path = _fall(angle, tip_angle, end, kwargs.pop("bias", 5), kwargs.pop("spread", 0.))
        labels = {"bangs": "刘海", "sides": "鬓发", "back": "后发"}
        locks.append(strand(key, labels[region] + " " + key[1:], region, path,
                            **{"width": width, "mirror": True, "rootWidth": 12.,
                               "thickness": 5.6 if region == "bangs" else 6.2, **kwargs}))

    if name == "princess":
        for i, a in enumerate([0., 11., 22., 33., 43.]):
            fall("F" + str(i + 1), "bangs", a, a + (1 if i else 0), -3. + i % 2 * 2., 24.,
                 profile="ribbon", taper=91, tipWidth=63., mirror=i != 0, bias=0, layer=(i % 2) * 1.8)
    else:
        short = name == "crop"
        for i, (a, b, end, width) in enumerate([
                (-42, -44, -36, 23), (-28, -40, -11, 32), (-15, -25, 5, 30),
                (-4, 6, -18, 32), (9, 14, -8, 25), (23, 38, -6, 34), (39, 46, -47, 27)]):
            fall("F" + str(i + 1), "bangs", a, b, end + (18 if short else 0), width, mirror=False,
                 taper=56. + i % 3 * 7., tipWidth=10. + (i % 3) * 4.,
                 layer=(i % 2) * 2.2, bias=8 if name != "pony" else -7)
        fall("F8", "bangs", -8, -16, 5 if short else -4, 8., kind="wisp", layer=6.5,
             thickness=2., mirror=False, taper=51.)
        fall("F9", "bangs", 28, 41, -10 if short else -24, 7., kind="wisp", layer=6.,
             thickness=1.8, mirror=False, taper=57.)

    long = name in ("long", "princess")
    tied = name in ("twin", "pony")
    short = name == "crop"
    fall("S1", "sides", 52., 46., -59 if short else (-80 if name == "princess" else -119), 26.,
         taper=88 if name == "princess" else 61, tipWidth=68. if name == "princess" else 4., layer=3.)
    fall("S2", "sides", 64., 55., -195 if long else (-83 if short else -108), 30.,
         layer=1., curl=10 if short else -8, spread=-9., twist=21. if long else 0.)
    fall("S3", "sides", 60., 55., -105 if short else -143, 5., thickness=1.7, layer=6.,
         kind="streak" if name == "twin" else "wisp", highlight=85 if name == "twin" else 18, curl=24)
    for i, a in enumerate([79., 94., 110., 126., 143., 161., 180.]):
        end = (-85 if short else -94 if tied else -122) + (i % 3) * 5.
        if short:
            end += 14. * math.sin(i)
        if long:
            end = [-184., -207., -198., -219., -210., -222., -205.][i]
        fall("B" + str(i + 1), "back", a, a - (4 if i % 2 else -2), end, 42. if long else 37.,
             layer=(i % 2) * 2., mirror=i != 6, spread=10. * math.sin(1.8 * i),
             taper=57. if short else 67. + 6. * (i % 4), tipWidth=8. + 6 * (i % 3),
             curl=29. if short else -9., bias=0.)
    # A staggered lower layer fills the nape and the gaps between long locks.
    # Start below the crown so the added volume does not change the part.
    groups.append(group("inner", "后发内层", "back", layer=-4., color=root, tipColor=tip))
    for i, a in enumerate([89., 104., 119., 136., 153., 172.]):
        if (short or tied) and i % 2:
            continue
        end = ([-178., -196., -204., -191., -211., -199.][i] if long else
               (-64. if short else -84. if tied else -108.) - [7., 0., 8., 3., 2., 10.][i])
        path = _fall(a, a + (4 if i % 2 else -5), end, spread=6. * math.cos(2.4 * i))[4:]
        path[0, :2] *= .95
        locks.append(strand("I" + str(i + 1), "内层 " + str(i + 1), "inner", path,
                            width=28. if long else 23., mirror=True, thickness=4.5,
                            taper=70. + i % 3 * 6., tipWidth=12., curl=-13., rootWidth=45.))
    if tied:
        groups.append(group("tails", "双马尾" if name == "twin" else "高马尾", "tail",
                            color=root, tipColor=tip, dynamic=True, bones=4, stiffness=1.9))
        for i, (shift, end) in enumerate([(-21., -173), (-10., -217), (6., -201), (20., -155)]):
            if name == "twin":
                path = [[62, 33, 76], [88, 44 + shift * .25, 90], [119 + shift * .36, 50, 89],
                        [143 + shift * .7, 59, 40], [150 + shift, 76, -35],
                        [141 + shift, 91, -111], [124 + shift * 1.3, 97, end]]
            else:
                path = [[0, 67, 81], [shift * .2, 103, 109], [shift * .55, 147, 103], [shift * .8, 181, 52],
                        [shift, 188, -35], [shift * 1.3 - 11, 171, -114], [shift * 1.2 - 23, 153, end]]
            locks.append(strand("P" + str(i + 1), "马尾 " + str(i + 1), "tails", path,
                                mirror=name == "twin", width=28., thickness=21., rootWidth=92.,
                                layer=i % 2 * 4., taper=60., profile="ridge", twist=(i - 2) * 9.,
                                highlight=35. if i == 2 else 0.))
    if name in ("crop", "softBob"):
        locks.append(deepcopy(stamps()[2]))
    return recipe
