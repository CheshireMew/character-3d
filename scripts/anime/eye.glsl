// Anime Pilot, Andrew DiZenzo (c) 2026, MIT. See ../../LICENSE-anime-pilot.txt.
// Adapted from anime-character-in-code/references/face.md and src/player/face.ts.
// eyeShape = (outer tilt in degrees, opening scale, iris scale, pupil scale)
// eyeLight = (strength, brow lift in mm, turn correction, brow visibility)
uniform vec4 eyeShape, eyeLight;
uniform vec3 eyeHue;
uniform vec2 gaze;
uniform vec2 lidBend;
float fill(float mm) { return clamp(0.5 - mm / max(fwidth(mm), 1.0e-4), 0.0, 1.0); }
float oval(vec2 p, vec2 size) { float k = length(p / size); return k < 0.01 ? -min(size.x, size.y) : k * (k - 1.0) / length(p / (size * size)); }

// p: millimetres from the middle of the iris, x toward the outer corner, y up. side: 1 if the outer corner is on the right of the screen, else -1.
// slant: which way the viewer is from the face, right and up, about -1 to 1. closed: 0 open, 1 shut. Colours are as seen on the screen (sRGB).
vec3 drawEye(vec3 skin, vec2 p, float side, vec2 slant, float closed) {
    float aside = eyeLight.z * smoothstep(0.31, 1.0, slant.x * side);
    float tilt = tan(radians(eyeShape.x))*p.x + aside*0.014*pow(abs(p.x-4.0),2.0);
    float t = (p.x + 14.8) / 34.5, k = clamp(t, 0.0, 1.0), corner = mix(-2.2, 3.5, t) + tilt, seam = -7.6 + 0.018 * p.x * p.x + tilt;
    float bow = 4.0*k*(1.0-k);
    float upper = mix(corner + 18.3 * eyeShape.y * sqrt(k) * pow(1.0 - k, 0.8) + bow*lidBend.x, seam, closed);
    float lower = mix(corner - 24.4 * eyeShape.y * sqrt(k * (1.0 - k)) + bow*lidBend.y, seam, closed);
    float opening = max(max(p.y - upper, lower - p.y), max(-14.8 - p.x, p.x - 19.7));

    // White, with the shade of the lid on it.
    float brim = 1.4 - 0.0095 * p.x * p.x - 12.0 * closed;
    vec3 ball = mix(vec3(0.985, 0.992, 1.0), vec3(0.725, 0.722, 0.784), smoothstep(-0.3, 0.3, p.y - brim));

    // The iris drifts toward the viewer, the lights on the dome run the other way.
    vec2 deep = (vec2(p.x * side / mix(1.0,0.61,aside), p.y) - gaze - slant * vec2(1.1, 0.9))/eyeShape.z, front = deep - slant * vec2(3.2, 2.4);
    float rim = oval(deep - vec2(0.0, 1.4), vec2(10.4, 13.1));
    vec3 iris = mix(vec3(0.263, 0.329, 0.624), vec3(0.188, 0.247, 0.549), smoothstep(1.0, 8.0, deep.y));
    iris = mix(iris, vec3(0.384, 0.561, 0.886), smoothstep(-0.4, 0.4, 0.1 - 0.018 * deep.x * deep.x - deep.y));
    iris = mix(iris, vec3(0.549, 0.776, 0.961), smoothstep(-0.4, 0.4, -4.2 - 0.010 * deep.x * deep.x - deep.y));
    iris = mix(iris, vec3(0.060, 0.110, 0.210), smoothstep(-1.6, -0.9, rim));
    iris = mix(iris, vec3(0.110, 0.130, 0.250), fill(oval(deep + vec2(0.0, 0.6), vec2(2.8, 3.6)*eyeShape.w)));
    // Preserve the hand-painted band values under a new iris palette.
    float value = dot(iris, vec3(.24,.60,.16));
    iris = mix(iris, eyeHue * value * 1.65 + vec3(0.085,0.045,0.085)*value
        + vec3(0.40,0.26,0.10)*smoothstep(0.53,0.85,value), step(0.0, eyeHue.r));
    ball = mix(ball, iris, fill(rim));
    ball *= mix(vec3(1.0), vec3(0.70, 0.69, 0.76), (1.0-smoothstep(0.0, 3.0, upper - p.y)));

    // One large light, and a small one that flares up as the view moves.
    float flare = 0.5 + 0.5 * sin(slant.x * 5.2 + slant.y * 3.1 + 0.6);
    float light = max(fill(oval(front - vec2(-6.3, 2.2), vec2(2.25, 1.85))), fill(length(deep - vec2(5.6, -5.2)) - 1.15) * fill(rim) * (0.2 + 0.8 * flare * flare));
    float spark = fill(length(deep - vec2(-4.7,-6.1)) - 0.85)*fill(rim);
    ball = mix(ball, vec3(1.0), clamp((light+0.62*spark)*eyeLight.x,0.0,1.0));
    vec3 c = mix(skin, ball, fill(opening) * (1.0-smoothstep(0.86, 1.0, closed)));

    // Lower lid, then the lashes over everything.
    float under = fill(abs(p.y - lower) - 0.35) * step(-14.8, p.x) * step(p.x, 19.7) * mix(0.25, 0.8, (1.0-smoothstep(5.0, 9.0, abs(p.x))));
    c = mix(c, vec3(0.435, 0.318, 0.282), under * (1.0 - closed));
    float thick = 5.5 * clamp((p.x + 17.5) / 30.0, 0.0, 1.0) * clamp((26.0 - p.x) / 9.0, 0.0, 1.0) * mix(1.0, 0.6, closed);   // widest outside, then a point
    float lash = max(p.y - upper - thick, upper - 0.3 - p.y);
    float ink = fill(max(lash, max(-17.5 - p.x, p.x - 26.0)));
    float outer = mix(3.5+tilt,-7.6+0.018*19.7*19.7+tilt,closed);
    float wing = fill(abs(p.y - (outer+1.3+0.62*(p.x-17.0))) - max(0.0,1.6-abs(p.x-17.0)*0.17));
    ink = max(ink, wing*smoothstep(15.0,18.0,p.x)*(1.0-smoothstep(23.0,26.0,p.x)));
    c = mix(c, vec3(0.090, 0.055, 0.082), ink);
    float brow = 21.0+eyeLight.y-closed*1.2 - .007*(p.x-1.5)*(p.x-1.5);
    float browLine = fill(abs(p.y-brow) - max(0.0,1.15-0.0028*p.x*p.x));
    c = mix(c, vec3(.18,.10,.14), browLine*eyeLight.w*(1.0-smoothstep(16.0,21.0,abs(p.x))));
    float away = eyeLight.z * smoothstep(.63,.95,-slant.x*side);
    return mix(c,skin,away);
}
