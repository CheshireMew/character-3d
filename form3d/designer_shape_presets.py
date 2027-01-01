"""Curated parameter sets, filtered against the actual model capabilities."""


_SETS = {
    "face": {
        "oval": ("鹅蛋脸", dict(lowerLength=34, cheekRound=18, jawTaper=24, chinRound=56,
                             width=-33, cheekbones=12, jawWidth=-24, chinLength=16, bridge=18)),
        "round": ("圆脸", dict(lowerLength=-61, cheekRound=81, jawTaper=-14, chinRound=98,
                             width=46, chinLength=-34, chinWidth=48, cheekDepth=24, noseDepth=-25)),
        "heart": ("心形脸", dict(cheekRound=42, jawTaper=77, chinRound=23, lowerLength=-12,
                             cheekbones=47, jawWidth=-49, chinWidth=-25, cheekDepth=17, width=12)),
        "angular": ("棱角分明", dict(lowerLength=42, cheekRound=-16, jawTaper=-68, chinRound=39,
                               width=19, jawWidth=55, cheekDepth=-35, cheekbones=42, bridge=42)),
        "fairy": ("精灵", dict(earPoint=88, lowerLength=42, cheekRound=-36, jawTaper=51, chinRound=18,
                           width=-35, chinLength=18, cheekbones=24, noseHeight=24, bridge=29)),
        "soft": ("柔和短脸", dict(lowerLength=-85, jawTaper=22, cheekRound=-13, chinRound=61,
                              chinLength=-23, noseDepth=-34, midLength=-26, width=4, jawAngle=24)),
        "slender": ("清瘦长脸", dict(lowerLength=76, cheekRound=-68, chinRound=45, width=-53,
                               jawTaper=-11, jawWidth=16, cheekDepth=-17, bridge=49)),
        "peach": ("桃心短脸", dict(lowerLength=-49, cheekRound=43, jawTaper=25, chinRound=83,
                              cheekDepth=19, width=21, chinLength=-16, noseDepth=-32, midLength=-12, jawWidth=-14)),
    },
    "eyes": {
        "doe": ("圆杏眼", dict(size=89, width=7, openness=85, opening=45, sweep=-24, upperLid=44,
                           lowerLid=-27, irisSize=47, tilt=-9, outerLift=-17, highlightSize=29, browArch=30)),
        "fox": ("细长上挑", dict(size=-19, width=68, openness=-44, sweep=63, opening=-22, tilt=28,
                            outerLift=36, innerLift=-24, lashSweep=53, lashLength=68, browTail=58,
                            browHead=-43, browArch=17, irisSize=-26)),
        "dreamy": ("微垂眼", dict(width=28, openness=-16, sweep=-73, tilt=-40, outerLift=-38,
                             upperLid=-40, browTail=-59, browHead=33, browHeight=34, browArch=39,
                             irisSize=35, lashThickness=48, opening=-15)),
        "cat": ("猫瞳", dict(catPupil=95, pupilAspect=92, pupilSize=-15, irisSize=32, tilt=23,
                          sweep=47, browAsymmetry=51, browArch=66, outerLift=36, lashExtension=64,
                          lashSweep=52, highlightSize=19)),
        "star": ("星光", dict(size=65, pupilSize=52, irisSize=54, starPupil=99, opening=34,
                           openness=68, sweep=-18, browArch=63, browHeight=56, highlightSize=49,
                           innerHighlight=59, outerHighlight=61, highlightHeight=22)),
        "calm": ("平直眉眼", dict(browStraight=92, browHeight=-37, browTail=-36, browArch=-42,
                             width=43, tilt=-18, openness=-68, upperLid=-53, opening=-25,
                             highlightSize=-49, irisSize=-15)),
        "sharp": ("利落眼线", dict(width=40, sweep=60, tilt=28, openness=-3, browHead=-64, browTail=64,
                              browArch=-41, browHeight=-34, lashSweep=81, lashThickness=57, lashLength=68,
                              lowerLash=70, lidLine=65, upperLid=-26, outerLift=40)),
        "curious": ("挑眉", dict(size=14, spacing=-17, openness=39, sweep=-29, irisSize=-28,
                              browArch=51, browAsymmetry=92, lashSweep=31, browHead=13)),
        "moon": ("月牙猫眼", dict(size=86, width=11, openness=74, opening=23, sweep=26, upperLid=38,
                             lowerLid=-23, irisSize=52, tilt=12, outerLift=21, catPupil=59, pupilAspect=62,
                             spacing=15, irisSpacing=9, lashThickness=38, lashExtension=74, lashSweep=41,
                             highlightSize=38, browHeight=-20, browAsymmetry=32, browArch=23)),
    },
    "mouth": {
        "gentle": ("轻笑", dict(curve=13, width=-6, smileArc=19, spread=7, fullness=42, lipLine=47)),
        "small": ("小巧", dict(width=-60, smileArc=6, spread=-36, height=25, depth=-23, gap=-46, fullness=-20)),
        "grin": ("俏皮", dict(curve=76, width=89, smileArc=90, spread=67, smirk=39, fangs=85,
                           gap=59, lipLine=49, fullness=38)),
        "quiet": ("沉静", dict(curve=-55, width=-6, smileArc=-67, spread=6, depth=10, height=-34, gap=-48)),
        "plush": ("饱满", dict(width=54, spread=41, smileArc=7, depth=41, gap=43, fullness=86, lipLine=92)),
        "smirk": ("嘴角轻挑", dict(curve=18, width=38, smileArc=30, smirk=-89, spread=32, lipLine=45)),
        "crescent": ("弯月微笑", dict(curve=41, width=28, smileArc=64, spread=22, smirk=21, lipLine=59,
                                fullness=44, gap=14, fangs=71)),
    },
    "body": {
        "petite": ("小巧比例", dict(height=-57, legLength=-32, headSize=48, shoulders=-35, armLength=-23,
                               handSize=-14, footSize=-21, neckLength=-16)),
        "long": ("修长比例", dict(height=68, legLength=55, headSize=-35, neckLength=39, neckWidth=-19,
                             shoulders=10, armLength=27, waist=-32, knee=16)),
        "sport": ("运动型", dict(shoulders=57, neckWidth=25, chest=38, waist=-14, upperArm=47,
                            forearm=38, thigh=43, calf=36, legLength=14, headSize=-16)),
        "light": ("纤细比例", dict(build=-48, waist=-31, shoulders=-31, neckWidth=-35, neckLength=33,
                              chest=-26, upperArm=-32, calf=-27, handSize=-21)),
        "solid": ("结实体型", dict(build=48, hips=29, shoulders=31, neckLength=-15, neckWidth=33,
                              chest=25, thigh=24, forearm=20, handSize=17)),
        "grace": ("轻盈长腿", dict(height=17, legLength=36, headSize=16, neckWidth=-38, neckLength=-8,
                              waist=-45, build=-35, shoulders=-22, handSize=-5, chest=-32, upperArm=-24,
                              forearm=-20, calf=-30)),
    },
}

_CHARACTERS = {
    "stargazer": ("观星者", "round", "star", "gentle", "petite"),
    "archer": ("林间弓手", "fairy", "fox", "quiet", "long"),
    "ranger": ("巡游骑士", "angular", "sharp", "grin", "sport"),
    "familiar": ("猫系旅人", "heart", "cat", "grin", "light"),
    "poet": ("吟游诗人", "oval", "dreamy", "gentle", "long"),
    "gardener": ("园艺师", "soft", "doe", "small", "solid"),
    "keeper": ("图书管理员", "oval", "calm", "quiet", "light"),
    "nocturne": ("夜曲", "peach", "moon", "crescent", "grace"),
}


def library(controls):
    supported = {c["id"]: c for c in controls}
    lookup = {}
    result = []
    for group, entries in _SETS.items():
        # Two consecutive choices should reproduce the second look on its own.
        # Restore just the controlled region, keeping imported extras intact.
        defaults = {key: c["default"] for key, c in supported.items()
                    if c["group"] == group and key != "body.scale" and not key.startswith(group + ".custom")}
        for name, (label, changes) in entries.items():
            if name == "grace" and "eyes.opening" in supported:
                # The native adult body starts at 7.44 heads versus Sick's 5.96.
                changes = dict(changes, height=-85, headSize=98, legLength=31, shoulders=-39,
                               neckLength=-14, handSize=-49, armLength=-49, footWidth=-36)
            values = {}
            for param, value in changes.items():
                key = group + "." + param
                c = supported.get(key)
                if c and c["min"] <= value <= c["max"]:
                    values[key] = value
            if len(values) >= 2:
                patch = {**defaults, **values}
                lookup[group, name] = patch
                result.append(dict(id=group + name.capitalize(), label=label, group=group, values=patch))
    for key, (label, *names) in _CHARACTERS.items():
        groups = [lookup[group, name] for group, name in zip(_SETS, names) if (group, name) in lookup]
        if len(groups) >= 3:
            values = {k: v for group in groups for k, v in group.items()}
            result.append(dict(id=key, label=label, group="character", values=values))
    return result
