// Anime Pilot (c) 2026 Andrew DiZenzo, MIT. See ../../LICENSE-anime-pilot.txt.
// src/player/toon.ts, port of the material, outlines and head transforms to Form3D.
export const CHEEK = `
uniform float uSide;
uniform vec3 uAhead;
uniform vec3 uMiddle;
float cheek(vec3 at, vec2 spot) {
    if (uSide == 0.0 || spot.y < 1424.0 || spot.y > 1590.0 || abs(spot.x) > 90.0) { return 0.0; }
    // Only the near cheek at first. Close to true profile the far one goes with it, or a strip of it would show past her nose.
    float x = spot.x * sign(uSide), part = abs(uSide) * (x < 0.0 ? smoothstep(0.86, 1.0, abs(uSide)) : 1.0);
    x = abs(x);
    // How far forward the side drawing has the eye, and lower down the corner of the mouth.
    float o = x - 19.4, m = x - 14.0, eye = 70.8 - (o < 0.0 ? 1.6 * o : 0.356 * o + 0.0089 * o * o), mouth = 68.7 - (m < 0.0 ? 0.98 * m : 0.45 * m + 0.0080 * m * m) + 2.0 * max(0.0, 6.0 - x);
    // Above the brows her forehead comes forward again.
    float most = mix(mouth, eye, smoothstep(1438.0, 1462.0, spot.y)) + 1.1 * max(0.0, spot.y - 1516.0), ahead = dot(at - uMiddle, uAhead) / dot(uAhead, uAhead) - 6.0;
    return part * max(0.0, ahead - most) * smoothstep(1424.0, 1431.0, spot.y);
}
/** Her far ear draws in to her head: from below its lobe would show under her jaw like a bump on it. */
float tuck(vec3 at, vec2 spot) {
    return spot.x > 200.0 && spot.y > 1400.0 ? 0.35 * smoothstep(-0.70, -0.80, dot(normalize(at - uMiddle), normalize(cameraPosition - uMiddle))) : 0.0;
}`;


export const FACE_FINISH = `
float gDrawn;
vec3 decorate(vec3 base, float kind, out float drawn) { vec3 c = drawFace(base, vArt, drawn); gDrawn = drawn; return c; }
vec3 finish(vec3 c, vec3 base, float kind, float lit, vec3 n, vec3 v) {
    // The shade under her jaw and beside her fringe, as models/head.ts painted it into the tone, with a clear edge. Eyes and brows stay clear of it.
    float under = (0.80 - 4.0 * vPaint.a) / 0.03;
    // Flat colour: neither being lit a little less nor the rim of light may draw a faint edge across her cheek.
    c = c * (1.0 + (1.0 - lit) * vec3(0.14, 0.31, 0.34)) - base * (0.02 + 0.06 * lit) * smoothstep(0.60, 0.80, 1.0 - max(0.0, dot(n, v)));
    return c * mix(vec3(1.0), vec3(0.80, 0.65, 0.65), (1.0 - gDrawn) * clamp((under - 0.5) / max(fwidth(under), 1.0e-4) + 0.5, 0.0, 1.0));
}`;
export const OUTLINE = `    if (uFace > 0.5) {
        // Nose and lips, known by their place on her face in millimetres, have a line only when she is seen from the side: from the front one that comes and
        // goes there reads as dirt. The tip of her nose gets it first, bridge and lips when she is nearly in profile.
        float nose = smoothstep(1420.0, 1425.0, uv.y) * smoothstep(1487.0, 1480.0, uv.y) * smoothstep(20.0, 15.0, abs(uv.x)), tip = smoothstep(17.0, 7.0, abs(uv.y - 1460.0));
        vShown = mix(1.0, smoothstep(mix(0.80, 0.22, tip), mix(1.0, 0.42, tip), uTurned), nose);
        // The middle of the cheek toward the viewer needs none. It is pressed back, and from afar, where the outline is thick, that would come through as a
        // line under her eye. From well to the side the hollow beside her nose is part of it. The edge of her jaw keeps its line.
        float x = uv.x * sign(uSide), above = smoothstep(1410.0, 1413.0, uv.y - 0.6 * x), aside = abs(uSide);
        float hollow = smoothstep(6.0, 8.0, x) * smoothstep(1478.0, 1475.0, uv.y) * smoothstep(0.88, 0.97, aside), middle = smoothstep(13.0, 16.0, x) * smoothstep(1524.0, 1518.0, uv.y) * smoothstep(0.02, 0.15, aside);
        vShown *= 1.0 - smoothstep(66.0, 60.0, x) * above * max(hollow, middle);
        // Where her ear grows out of her head it has none, in front and behind.
        if (uv.x > 200.0 && uv.y > 1400.0) { float across = uv.x - 300.0; vShown *= across > -22.0 ? smoothstep(9.0, 4.0, across) : smoothstep(-53.0, -48.0, across); }
        // The outline goes back with her cheeks, or it would stand out past them.
        at.xyz -= uAhead * cheek(at.xyz, uv);
        at.xyz = mix(at.xyz, uMiddle, tuck(at.xyz, uv));
    }
`;
export const LIGHT = `    float code = clamp(vPaint.a, 0.0, 0.999) * 4.0, kind = floor(code), open = code - kind;
    float skin = step(kind, 0.5), gear = step(1.5, kind) * step(kind, 2.5), hair = step(2.5, kind), cloth = 1.0 - skin - gear - hair;
    float drawn;
    gBright = 0.0;
    vec3 paint = decorate(vPaint.rgb, kind, drawn), n = normalize(vN), v = normalize(cameraPosition - vWorld);
    // One tone of shade. The world's shadows join it instead of darkening it twice.
    float turned = dot(n, uKey) * 0.5 + 0.5 + (open - 0.5) * mix(0.9, 0.45, cloth);
    // Where things lie close together the model is painted less open (\`models/shade.ts\`): that shade stays, whichever way the light falls.
    float deep = smoothstep(0.50, 0.08, open);
    float lit = smoothstep(mix(0.47, 0.495, cloth), mix(0.57, 0.525, cloth), turned) * mix(1.0, smoothstep(0.15, 0.85, sun()), mix(0.75, 0.90, cloth));
    lit *= 1.0 - 0.75 * deep * cloth;
    // White cloth is shaded in lavender, black things in deep blue.
    float dark = smoothstep(0.30, 0.10, dot(paint, vec3(0.2126, 0.7152, 0.0722)));
    // Her face, painted with the most open tone, is lit from wherever it is seen.
    lit = mix(lit, max(lit, 0.92), skin * step(0.76, open));
    vec3 shade = skin * vec3(0.93, 0.76, 0.73) + cloth * mix(vec3(0.640, 0.620, 0.780), vec3(0.50, 0.50, 0.62), dark) + gear * vec3(0.52, 0.52, 0.64) + hair * vec3(0.60, 0.60, 0.74);
    // Painted eyes and lips stay clear when her face turns from the light.
    shade = mix(shade, vec3(0.97, 0.93, 0.94), skin * drawn * 0.8);
    // Shaded cloth is lighter where it faces the viewer and darker round the sides, so that it never goes flat.
    shade *= mix(1.0, mix(0.90, 1.12, smoothstep(0.45, 0.90, dot(n, v))), cloth);
    shade *= 0.92 + 0.12 * n.y;
    vec3 c = paint * mix(shade, uKeyTint, lit) * mix(vec3(1.0), mix(vec3(1.14, 1.17, 1.19), vec3(1.24, 1.22, 1.24), step(0.76, open)), skin * (1.0 - 0.7 * drawn));
    // Shade between things that touch: warm and faint on skin.
    c *= mix(vec3(1.0), cloth * vec3(0.66, 0.64, 0.74) + skin * vec3(0.90, 0.80, 0.77) + gear * vec3(0.66, 0.66, 0.72) + hair * vec3(0.80, 0.80, 0.86), deep);
    float facing = max(0.0, dot(n, v)), edge = smoothstep(0.60, 0.80, 1.0 - facing);
    // A thin rim of light keeps black things clear of a dark room.
    c += (paint * (0.10 + 0.30 * lit) + vec3(0.020, 0.024, 0.036) * dark) * edge * (1.0 - 0.80 * skin);
    // Hard things catch a crisp band of light.
    float shine = dot(n, normalize(v + uKey));
    c += gear * (paint * 0.9 + 0.035) * smoothstep(0.90, 0.95, shine) * (0.35 + 0.65 * lit);
    c = finish(c, paint, kind, lit, n, v);
    // The room's own light. Her skin takes on less of it and stays warm.
    vec3 air = mix(uDusk, uAir, lit);
    c *= mix(air, mix(vec3(1.0), vec3(1.05, 1.0, 0.95) * dot(air, vec3(0.333)), 0.6), skin);
    // Paint stays below the brightness where things start to glow (a bloom pass from 0.92 up).
    float most = mix(0.87, 0.88, skin);
    c *= most / max(most, dot(c, vec3(0.2126, 0.7152, 0.0722)));
    // Coloured light tints white cloth; it never pushes it past white, where it would start to glow.
    float ceiling_ = max(0.93, max(c.r, max(c.g, c.b)));
    c += paint * vLamp * (0.22 + 0.75 * edge) + uAura * (0.30 + 0.70 * edge) * mix(vec3(1.0), paint, 0.5);
    c *= min(1.0, ceiling_ / max(0.001, max(c.r, max(c.g, c.b))));
    // No light may push her skin over that brightness.
    c *= mix(1.0, 0.89 / max(0.89, dot(c, vec3(0.2126, 0.7152, 0.0722))), skin);
    c *= 1.0 + gBright;
`;
/**
 * Finer drawing on her coat. See `toon` in ../toon.ts for what the two functions get.
 *
 * Its sheet (`tools/coat_prints.py`) holds no picture but three soft fields, so that every edge stays sharp however near one looks: red is where a fold is
 * drawn in shade, green how deep that shade is, blue the seams and, on black cloth, the white print. An edge lies where a field passes one half.
 */
export const COAT = `
vec3 gSheet;
float crisp(float field) { float w = max(0.03, fwidth(field) * 0.7); return smoothstep(0.5 - w, 0.5 + w, field); }
vec3 decorate(vec3 base, float kind, out float drawn) {
    gSheet = texture(uMap, vArt).rgb * step(-0.5, vArt.x);
    drawn = crisp(gSheet.b);
    float dark = 1.0 - smoothstep(0.08, 0.16, dot(base, vec3(0.2126, 0.7152, 0.0722)));
    return mix(base, mix(base * vec3(0.33, 0.33, 0.42), vec3(0.80, 0.81, 0.86), dark), drawn);
}
vec3 finish(vec3 c, vec3 base, float kind, float lit, vec3 n, vec3 v) {
    if (kind != 1.0) { return c; }
    // In the drawings the coat is lit from the viewer's side whichever way she stands. Part of that is kept, so that her back is white and not one tone of shade.
    vec3 l = normalize(uKey * 0.80 + normalize(vec3(v.x, 0.30, v.z)));
    // The lining has its own part of the sheet, or no part at all. It is never lit.
    float lining = max(step(vArt.y, -2.0), step(0.507, vArt.x) * step(0.187, vArt.y) * step(vArt.y, 0.3047));
    float day = smoothstep(0.605, 0.630, dot(n, l) * 0.5 + 0.5) * (1.0 - lining);
    // Shadows of other things count where the key light would reach. Not on the skirt, or the points of her hair would lie on it like icicles: nothing but
    // she herself casts any in this room.
    float skirt = step(0.0, vArt.x) * step(0.4376, vArt.y) * smoothstep(0.852, 0.836, vArt.y);
    day *= mix(1.0, smoothstep(0.15, 0.85, getShadowMask()), 0.9 * smoothstep(0.10, 0.35, dot(n, uKey)) * (1.0 - skirt));
    vec3 pale = vec3(0.820, 0.838, 0.862), deep = vec3(0.655, 0.662, 0.750);
    float fold = crisp(gSheet.r);
    vec3 tone = mix(uKeyTint, mix(pale, deep, gSheet.g), fold);
    // The room's light, which \`toon\` lays over this, has that shadow in it as well.
    vec3 room = mix(uDusk, uAir, smoothstep(0.495, 0.525, dot(n, uKey) * 0.5 + 0.5)) / mix(uDusk, uAir, lit);
    return base * mix(deep * mix(1.0, 0.90, fold), tone, day) * mix(vec3(1.0), room, skirt);
}
`;

/**
 * Finer drawing on her legs, from the sheet `assets/textures/legs.png` (`tools/legs_prints.py`), which also serves the pistol. See `toon` in ../toon.ts for what
 * the two functions get. A uv inside the sheet shows it; u above 2 is a spot that glows, by as much as it is above 2.
 */
export const LEGS = `
vec3 decorate(vec3 base, float kind, out float drawn) {
    drawn = 0.0;
    if (vArt.x > 2.0) { gBright = vArt.x - 2.0; }
    if (vArt.x < 0.0 || vArt.x > 1.5) { return base; }
    vec4 t = texture(uMap, vArt);
    drawn = t.a;
    return mix(base, t.rgb, t.a);
}
vec3 finish(vec3 c, vec3 base, float kind, float lit, vec3 n, vec3 v) {
    if (vArt.x > 2.0) { return base; }
    float facing = max(0.0, dot(n, v)), leather = step(0.565, vArt.x) * step(0.38, vArt.y), gear = step(1.5, kind);
    // Leather has its lights on the sheet, and pale steel is bright enough: both lose most of the band of light that hard things catch.
    float pale = smoothstep(0.12, 0.30, dot(base, vec3(0.2126, 0.7152, 0.0722)));
    c -= gear * max(0.80 * leather, 0.75 * pale) * (base * 0.9 + 0.035) * smoothstep(0.90, 0.95, dot(n, normalize(v + uKey))) * (0.35 + 0.65 * lit);
    // A dark band with a clear edge where cloth and leather turn away, broader on the outside of the leg, and a faint light at the very rim.
    float round_ = max(1.0 - gear, leather), outer = mix(sin((vArt.x * 2048.0 - 576.0) / 1088.0 * 6.2832), sin((vArt.x * 2048.0 - 1600.0) / 832.0 * 6.2832), leather);
    float limit = 0.50 + 0.10 * outer, band = round_ * step(0.0, vArt.x) * smoothstep(limit + 0.03, limit - 0.03, facing);
    vec3 dark = base * mix(vec3(0.56, 0.56, 0.70), vec3(0.62, 0.62, 0.72), leather);
    return mix(c, min(c, dark) + (base * 0.25 + vec3(0.004, 0.005, 0.009)) * smoothstep(0.24, 0.16, facing), band);
}
`;

/**
 * Finer drawing on her upper body: folds and seams of the top, her midriff, the webbing of the harness, the seams of her gloves. See `toon` in ../toon.ts for what
 * the two functions get. `models/seams.ts` numbers the sheets: u is the sheet's number plus metres across, v metres up (on a strap or a glove: along it).
 *   0 and 1 front and back of the top, 2 and 3 of her skin, 4 back of a glove, 5 its palm, 6 shoulder straps, 7 belt
 * On her body a place is given in millimetres to her left and above her soles, in the pose she is built in.
 */
export const TORSO = `
/** How much of a spot the drawing puts in shade, whatever the light does. */
float gShade;
/** Which sheet a spot is on, below 0 for a plain one, the place on it in millimetres, and how many of them a pixel covers. */
float gSheet;
vec2 gAt;
float gPixel;

float inside(float edge) { return clamp(0.5 - edge / gPixel, 0.0, 1.0); }
/** A pen line, thinning to nothing at both ends. */
float stroke(vec2 a, vec2 b, float wide) {
    vec2 d = b - a; float t = clamp(dot(gAt - a, d) / dot(d, d), 0.0, 1.0), w = wide * 0.5 * sqrt(max(0.0, 4.0 * t * (1.0 - t)));
    return inside(distance(gAt, a + d * t) - w) * min(1.0, 2.0 * w / gPixel);
}
/** The same bent through a third point. */
float bow(vec2 a, vec2 m, vec2 b, float wide) {
    // Close enough for the shallow curves drawn here: how far off the chord the middle lies, spread as a parabola.
    vec2 d = b - a; float t = clamp(dot(gAt - a, d) / dot(d, d), 0.0, 1.0), w = wide * 0.5 * sqrt(max(0.0, 4.0 * t * (1.0 - t)));
    vec2 off = m - (a + b) * 0.5;
    off -= d * dot(off, d) / dot(d, d);
    return inside(distance(gAt, a + d * t + off * 4.0 * t * (1.0 - t)) - w) * min(1.0, 2.0 * w / gPixel);
}
float corner(vec2 a, vec2 b) { return (b.x - a.x) * (gAt.y - a.y) - (b.y - a.y) * (gAt.x - a.x); }
/** A patch with three straight sides, its corners given against the clock. */
float patch3(vec2 a, vec2 b, vec2 c) { return inside(-min(min(corner(a, b) / distance(a, b), corner(b, c) / distance(b, c)), corner(c, a) / distance(c, a))); }
float line(float d, float wide) { return inside(abs(d) - wide * 0.5) * min(1.0, wide / gPixel); }

vec3 drawTop(vec3 base) {
    float x = abs(gAt.x), behind = step(0.5, gSheet);
    // The yoke above her collar bones lies in the shade of her chin, and behind in that of her hair.
    float bones = 1375.0 + 5.0 * smoothstep(0.0, 12.0, x) + 7.0 * smoothstep(10.0, 26.0, x) + 5.0 * smoothstep(24.0, 66.0, x);
    gShade = max(gShade, inside(mix(bones, 1392.0 - 22.0 * smoothstep(105.0, 40.0, x), behind) - gAt.y));
    // Under the bust, in a slow wave that runs out toward her back.
    float wave = 1252.0 + 8.0 * exp(-pow((x - 45.0) / 26.0, 2.0)) - 10.0 * smoothstep(70.0, 98.0, x);
    gShade = max(gShade, inside(gAt.y - mix(wave, 1242.0 - 80.0 * smoothstep(96.0, 50.0, x), behind)));
    if (behind > 0.5) { return base; }
    // Pulled cloth: a dart on her breastbone, a flat fold across the bust.
    gShade = max(gShade, 0.70 * inside(max(gAt.y - 1321.5, 1310.0 + 0.55 * abs(gAt.x) - gAt.y)));
    gShade = max(gShade, 0.70 * bow(vec2(-38.0, 1264.5), vec2(-2.0, 1262.2), vec2(32.0, 1262.0), 6.0));
    float pen = max(bow(vec2(0.0, 1224.0), vec2(20.0, 1214.5), vec2(43.0, 1209.0), 1.5), bow(vec2(-14.0, 1231.0), vec2(4.0, 1225.5), vec2(20.0, 1222.0), 1.1));
    pen = max(pen, bow(vec2(-104.0, 1224.0), vec2(-6.0, 1200.0), vec2(106.0, 1226.0), 1.7));
    pen = max(pen, max(bow(vec2(-62.0, 1392.5), vec2(-38.0, 1392.0), vec2(-17.0, 1385.5), 1.3), bow(vec2(62.0, 1392.5), vec2(38.0, 1392.0), vec2(17.0, 1385.5), 1.3)));
    return mix(base, vec3(0.006, 0.007, 0.012), 0.9 * pen);
}

vec3 drawSkin(vec3 base) {
    if (gSheet > 2.5 || abs(gAt.x) > 150.0) { return base; }
    float x = gAt.x, y = gAt.y, ax = abs(x);
    vec3 warm = vec3(0.93, 0.76, 0.72), c = base;
    if (y < 1200.0 && ax < 130.0) {
        // Ribs under the belt, the line down her middle, and the folds where her legs begin.
        float ribs = max(patch3(vec2(-78.0, 1172.0), vec2(-64.0, 1126.0), vec2(-42.0, 1172.0)), patch3(vec2(34.0, 1172.0), vec2(74.0, 1130.0), vec2(70.0, 1172.0)));
        c *= mix(vec3(1.0), warm, 0.30 * ribs);
        c *= mix(vec3(1.0), warm, 0.55 * line(x + 1.0 + 0.8 * sin(y * 0.05), 2.4) * smoothstep(1134.0, 1158.0, y));
        float hip = inside(max(abs(ax - 72.0 + (y - 1020.0) * 0.26) - 7.0 * smoothstep(1046.0, 1016.0, y), y - 1046.0));
        c *= mix(vec3(1.0), warm, 0.50 * hip);
        // Navel: a slit, its left wall in shade.
        c *= mix(vec3(1.0), vec3(0.84, 0.60, 0.54), bow(vec2(-1.2, 1087.0), vec2(-1.4, 1074.0), vec2(-1.2, 1063.0), 4.6));
        c = mix(c, vec3(0.120, 0.040, 0.034), 0.90 * bow(vec2(-1.2, 1088.5), vec2(1.3, 1074.0), vec2(-1.4, 1061.5), 1.7));
        // The shade of the belt, following its edge round her.
        float deep = 31.0 + 77.0 * sqrt(max(0.0, 1.0 - (x * x) / 7750.0)), edge = 1168.5 - (108.0 - deep) * 0.065;
        gShade = max(gShade, inside(edge - 6.0 - 3.0 * smoothstep(20.0, 80.0, ax) - y));
    }
    // The light on the round of her shoulder.
    vec2 spot = vec2(ax, y) - vec2(136.5, 1378.0);
    spot = vec2(spot.x * 0.80 + spot.y * 0.60, -spot.x * 0.60 + spot.y * 0.80);
    float glint = max(inside(length(spot / vec2(1.0, 1.7)) - 2.3), inside(length(vec2(ax, y) - vec2(140.0, 1371.0)) - 1.0));
    gBright = max(gBright, 0.12 * glint);
    return mix(c, vec3(1.0), glint);
}

vec3 drawGlove(vec3 base) {
    // Across, first finger's side up, and out along the fingers.
    float z = gAt.x, x = gAt.y, pen = 0.0;
    if (gSheet < 4.5) {
        // Three darts on the back of the hand run out from between the knuckles.
        pen = max(pen, stroke(vec2(12.0, 34.0), vec2(14.2, 62.0), 1.1)); pen = max(pen, stroke(vec2(0.2, 32.0), vec2(0.0, 62.0), 1.1)); pen = max(pen, stroke(vec2(-11.4, 32.0), vec2(-13.6, 58.0), 1.1));
        pen = max(pen, line(x + 6.0, 0.9)); pen = max(pen, 0.7 * line(x + 9.0, 0.6));
    }
    return mix(base, base * 0.22, 0.85 * pen);
}

vec3 drawStrap(vec3 base) {
    float x = abs(gAt.x), y = gAt.y;
    // Woven ribs, which fade before they could flicker, and a seam along both edges.
    float weave = (0.5 + 0.5 * sin(y * 1.90)) * clamp(1.6 - gPixel * 1.6, 0.0, 1.0);
    vec3 c = base * mix(1.0, 0.80, weave * step(x, 7.6));
    return mix(c, base * 0.25, 0.8 * line(x - 8.3, 0.8));
}

vec3 drawBelt(vec3 base) {
    float x = gAt.x, y = gAt.y, pen = max(line(abs(y) - 11.6, 0.8), 0.0);
    // The long flap in the middle with its stitching, and the turned ends beside it.
    float flap = max(line(x + 49.0, 1.0), max(line(x + 53.0, 0.7), max(line(x - 14.0, 0.8), line(x - 34.0, 1.0)))) * step(abs(y), 11.6);
    float stitch = line(abs(y) - 8.8, 0.7) * step(-46.0, x) * step(x, 31.0) * step(0.45, fract(x / 3.4));
    vec3 c = base * mix(1.0, 1.13, step(-49.0, x) * step(x, 34.0) * step(abs(y), 11.6));
    return mix(mix(c, base * 0.22, 0.85 * max(pen, flap)), base * 2.2, 0.45 * stitch);
}

vec3 decorate(vec3 base, float kind, out float drawn) {
    drawn = 0.0; gShade = 0.0;
    gSheet = vArt.x < -0.5 ? -1.0 : floor(vArt.x + 0.5);
    gAt = vec2(vArt.x - gSheet, vArt.y) * 1000.0;
    gPixel = max(0.02, 0.7 * length(fwidth(vArt)) * 1000.0);
    if (gSheet < -0.5) { return base; }
    if (gSheet < 1.5) { return drawTop(base); }
    if (gSheet < 3.5) { return drawSkin(base); }
    if (gSheet < 5.5) { return drawGlove(base); }
    return gSheet < 6.5 ? drawStrap(base) : drawBelt(base);
}

vec3 finish(vec3 c, vec3 base, float kind, float lit, vec3 n, vec3 v) {
    float facing = max(0.0, dot(n, v));
    if (kind < 0.5) {
        // Cooler and a little darker than the paint, as she was drawn. Her waist is shaded along both sides, wherever she is seen from.
        float side = gSheet > 1.5 && abs(gAt.x) < 150.0 && gAt.y < 1200.0 ? 1.0 - smoothstep(0.46, 0.50, facing) : 0.0;
        c *= mix(vec3(0.80, 0.83, 0.89), vec3(0.956, 0.941, 0.979), lit);
        return c * mix(vec3(1.0), vec3(0.80, 0.65, 0.65), max(side, gShade) * lit);
    }
    float edge = smoothstep(0.60, 0.80, 1.0 - facing);
    if (gSheet > -0.5 && gSheet < 1.5) {
        // The top: one deep tone of shade, whether the light or the drawing puts it there, and a soft sheen where the cloth is lit and faces the viewer. It has less
        // of the thin rim of light than other black things: on cloth this tight that would ring every curve.
        float on = lit * (1.0 - gShade), open = fract(vPaint.a * 4.0);
        vec3 dim = vec3(0.40, 0.40, 0.46) * (0.90 + 0.14 * facing) * mix(1.0, 0.80, smoothstep(0.50, 0.08, open));
        return base * mix(dim, uKeyTint * (1.0 + 0.22 * smoothstep(0.55, 0.95, facing)), on) + edge * 0.25 * (base * (0.10 + 0.30 * on) + vec3(0.020, 0.024, 0.036));
    }
    // Other black cloth is shaded deeper than the coat and the trousers too.
    return c * mix(vec3(0.84, 0.82, 0.78), vec3(1.0), lit);
}
`;
