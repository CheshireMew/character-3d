"""Shape parameters and the target bob silhouette."""

import numpy as np

from .hair.geometry import smoother


class Shape:
    """Length below the eyes, extra width outside the cheek, roll at the ends."""

    def __init__(self, spec):
        self.family = spec.get("shape")
        self.fan = {"airy": 1, "layered": 0.68, "sleek": 0.22, None: 0}[self.family]
        self.air = spec.get("air", 0)
        self.sweep = spec.get("sweepBack", 0)
        self.hem_round = spec.get("roundHem", 0)
        self.stagger = spec.get("stagger", 0)
        self.hand = spec["direction"]
        self.bias = spec.get("bias", 0) * spec["direction"]
        self.stretch = 49 * spec["length"]
        self.flare = spec["flare"]
        self.graduation = spec["nape"]
        self.roll = 0.45 + 0.23 * spec["curl"]
        if self.family:
            # Bound the height difference between tips at different depths.
            self.roll = min(self.roll, 0.27 / max(0.01, spec["length"]))
        self.spread = 17 * spec["volume"]
        self.bend = -10 * spec["curl"]
        self.levels = np.linspace(-190, 250, 881)
        self.mapped = self.height(self.levels)
        self.patches = []

    def height(self, z, depth=None):
        # Grow the middle course. The lower quarter translates as a whole,
        # so length never stretches a tapered pole into a thin needle.
        # Shoulder-length adjustment reaches full strength at the shortest
        # cheek return. Do not drag the crossed bangs down with the hem.
        fall = np.clip((-z - 16) / 69, 0, 1)
        # The rear layers follow the neck instead of forming a second
        # pointed fringe below the chin. One slope across the entire back.
        gain = 1 if depth is None else 1 - self.roll * smoother((depth - 11) / 118)
        d = np.maximum(-z - 20, 0)
        straight = 0.88 / 49 * np.where(d < 24, d * d / 48, d - 12)
        rounded = fall**2 * (3 - 2 * fall) * gain
        below_eye = smoother((-z - 29) / 22)
        return z - self.stretch * below_eye * ((1 - self.graduation) * straight + self.graduation * rounded)

    def across(self, x, z, depth=None):
        a = np.abs(x)
        side = smoother((a - 56) / 58)
        roll = smoother((-z - 48) / 58)
        # A single, monotone crown-to-cheek span. Move the maximum
        # volume down by delaying the expansion, never by first pulling
        # the temple back inside the neutral curve.
        t = smoother((92 - 30 * self.flare - z) / (144 - 12 * self.flare))
        free = smoother((a - 89 + 19 * smoother((z - 27) / 58)) / 52)
        drift = 3 * self.flare * free * t
        # The rear course swells above the face-framing return. Gradually
        # hand off the outline from one to the other instead of applying one
        # radius to the whole head at each height. Keep the base seated.
        if self.fan and depth is not None:
            rear = np.exp(-0.5 * ((depth - 56) / 34) ** 2)
            rise = np.exp(-0.5 * ((z - 6) / 39) ** 2)
            drift += max(0.68, self.fan) * free * rear * rise * 6
        return x + np.sign(x) * (self.spread * t * side + self.bend * roll * smoother((a - 22) / 73) + drift)

    def part_shift(self, y, z):
        # Bend the part from front to back instead of mirroring every
        # transverse cut about the same vertical line.
        bank = self.bias * (0.6 - 0.05 * y) * smoother((z - 44) / 69)
        arc = np.exp(-0.5 * ((z + 8) / 52) ** 2) - 0.64 * np.exp(-0.5 * ((z + 98) / 48) ** 2)
        return bank + self.sweep * self.hand * 10 * smoother((y - 71) / 53) * arc

    @staticmethod
    def ramp(x, gain, radius, undo):
        """Smooth one-sided scale, with an analytic inverse."""
        if undo:
            x = x - gain * (x + np.hypot(x, radius * np.sqrt(1 + gain))) / (2 * (1 + gain))
        else:
            x = x + gain * (x + np.hypot(x, radius)) * 0.5
        return x

    def comb(self, x, y, z, undo=False):
        """Carry both skins and every daughter around the back of the ear.

        A soft roll below the hairline lifts the lateral nape while leaving
        the central ends lower. Reverse each operation in opposite order.
        """
        if not self.sweep:
            return y, z

        def under(z):
            # Compress the free strip below the coverage region as a unit.
            # Both sides of an overlap use exactly the same depth map.
            edge = -80 - self.stretch
            gain = -0.39 * self.sweep * self.fan * self.hem_round * smoother((abs(x) - 42) / 48)
            # Exact identity above the free ends. Match the slopes of the
            # quadratic transition with the two straight courses.
            fall = np.maximum(0.0, edge - z)
            band = 16.0
            if undo:
                inside = 2 * fall / (1 + np.sqrt(np.maximum(0.0, 1 + 2 * gain * fall / band)))
                beyond = (fall + 0.5 * gain * band) / (1 + gain)
                return z + fall - np.where(fall < band * (1 + 0.5 * gain), inside, beyond)
            return z - gain * np.where(fall < band, 0.5 * fall**2 / band, fall - 0.5 * band)

        def hem(y, z):
            back = smoother((y - 50) / 64)
            center = smoother((y - 40) / 37) * (1 - smoother((abs(x) - 8) / 67))
            ear = np.exp(-0.5 * ((y - 64) / 27) ** 2) * smoother((abs(x) - 31) / 38)
            rate = self.sweep * (0.26 * back - 0.37 * center + 0.055 * self.fan * ear)
            # Fill the centre underneath the crossed rear panels without
            # stretching their lateral branch junctions.
            rate -= self.sweep * self.fan * 0.18 * self.hem_round * center
            # A deeper graduation beneath the ear carries the ends over the
            # inner rim before the lift at the occiput takes over.
            side = smoother((abs(x) - 45) / 32) * (1 - smoother((y - 68) / 34))
            rate -= self.fan * self.sweep * 0.13 * side
            return -63 - self.ramp(-z - 63, -rate, 16, undo)

        def crest(z):
            # Let the part roll over the top instead of letting the two
            # rounded shoulders stand above the inlet at the centre.
            gain = 0.062 * self.sweep * np.exp(-0.5 * (x / 32) ** 2)
            return 85 + self.ramp(z - 85, gain, 6, undo)

        def shoulder(y, z):
            # Move the turn over the ear above the jaw and the nape.
            # Limit the slope to keep the height map strictly increasing.
            height = 13 * self.fan * self.stagger * self.sweep * smoother((abs(x) - 101) / 33)
            height *= np.exp(-0.5 * ((y - 42) / 26) ** 2)

            def bump(h):
                return height * np.exp(-0.5 * ((h + 29 + 0.48 * self.stretch) / 27) ** 2)

            if not undo:
                return z + bump(z)
            base = z
            for _ in range(9):
                base = z - bump(base)
            return base

        def turn(y, z):
            # Under the occiput, a turn that only reads in the back view
            # looks like a downward spike in profile. Sweep the terminal
            # region forward, keeping the eye, cheek and neckline clear.
            tip = np.maximum(0.0, -z - 79 - 0.64 * self.stretch)
            travel = self.sweep * self.fan * 11 * tip**3 / (tip**3 + 18**3)
            return y - travel * smoother((y + 5) / 50) * smoother((abs(x) - 47) / 37)

        if undo:
            z = under(z)
            # Maximum slope of the offset is below .42.
            at = y
            for _ in range(15):
                y = at + y - turn(y, z)
            z = shoulder(y, hem(y, crest(z)))
        side = smoother((abs(x) - 96 - max(0, self.spread - 8)) / 40)
        bow = 6 * np.exp(-0.5 * ((z + 25) / 88) ** 2)
        shift = self.sweep * side * bow
        gain = self.sweep * 0.34 * np.exp(-0.5 * ((z - 8) / 73) ** 2)
        back = self.ramp(y - 33 - (shift if undo else 0), gain, 10, undo)
        y = 33 + back + (0 if undo else shift)
        if undo:
            return y, z
        z = crest(hem(y, shoulder(y, z)))
        return turn(y, z), under(z)

    def original(self, points):
        # Pull the actual measurement back to the reference chart before
        # subtracting temple curvature. Screen-space edges stay in world space.
        x, y, z = points.T
        y, z = self.comb(x, y, z, undo=True)
        if self.family:
            x = x - self.part_shift(y, z)
        lo, hi = z, z + self.stretch
        for _ in range(18):
            mid = (lo + hi) * 0.5
            smaller = self.height(mid, y) < z
            lo, hi = np.where(smaller, mid, lo), np.where(smaller, hi, mid)
        h = (lo + hi) * 0.5
        lo, hi = x - 60, x + 60
        for _ in range(17):
            test = (lo + hi) * 0.5
            smaller = self.across(test, h, y) < x
            lo, hi = np.where(smaller, test, lo), np.where(smaller, hi, test)
        return np.column_stack(((lo + hi) * 0.5, y, h))

    def points(self, points, *, lining=False, panel=None):
        x, y, z = np.asarray(points).T
        moved = self.across(x, z, y)
        height = self.height(z, y)
        if self.family:
            moved += self.part_shift(y, height)
        back, height = self.comb(moved, y, height)
        xyz = np.column_stack((moved, back, height))
        # Seat first, then carry both edges around the ear with the same
        # depth offset at a given elevation. This shear preserves thickness
        # and leaves the crown and the returned ends attached.
        group = panel.removesuffix(".mirror") if panel else None
        if group in ("sidesweep", "backsweep"):
            far = group == "backsweep"
            peak, bottom, start = (-20, -70, 68) if far else (-32, -72, 69)
            bulge = smoother((z - bottom) / (peak - bottom)) * smoother((start - z) / (start - peak))
            lift = self.sweep * bulge
            upper = smoother((z - 7) / 43) * smoother((96 - z) / 47)
            xyz[:, 0] += np.sign(x) * (
                lift * (7 if far else 12) + (2.25 if far else -0.95) * self.sweep * upper
            )
            if not far:
                xyz[:, 0] -= (
                    np.sign(x) * self.sweep * 0.35 * smoother((z - 62) / 19) * smoother((104 - z) / 16)
                )
                # Clear the neighbouring shoulder as a broad arch. A local
                # tangent repair here can notch a narrow diagonal strip.
                xyz[:, 0] += np.sign(x) * self.sweep * 3.9 * smoother((z - 11) / 36) * smoother((80 - z) / 29)
            xyz[:, 1] += lift * (5 if far else 4) - self.sweep * upper * (4 if far else 6)
            if far:
                # Sweep the rear arc outward and let it return diagonally.
                # A pole moving only in depth reads as a square cut in back.
                lower = smoother((-z - 12) / 51) * smoother((y - 43) / 16)
                xyz[:, 0] += np.sign(x) * self.sweep * 0.46 * (y - 105) * lower
                xyz[:, 1] += self.sweep * 11 * lower

        if lining:
            # Length is a cut control. Do not pull the tucked inner edge
            # under the chin when the outer locks are lengthened.
            fixed = smoother((93 - np.hypot(x, y)) / 38) * smoother((-z - 40) / 30)
            xyz += fixed[:, None] * (np.asarray(points) - xyz)
        for pivot, value, gradient, radius in self.patches:
            delta = points - pivot
            distance = np.linalg.norm(delta, axis=1)
            nearby = distance < radius * 2
            if not nearby.any():
                continue
            target = value + delta[nearby] @ gradient
            if group in ("sidesweep", "backsweep") and pivot[2] < 88:
                # In profile preserve the guide's two screen coordinates.
                # The underlying temple needs clearance in depth alone.
                target[:, 1:] = xyz[nearby, 1:]
            weight = smoother(2 - distance[nearby] / radius)
            xyz[nearby] += weight[:, None] * (target - xyz[nearby])
        return xyz

    def straighten(self, location, radius):
        # Although a continuous map preserves layer order, two different
        # triangulations approximate it by different chords. Give both sides
        # the exact same local affine map around a contact, then blend out.
        pivot = self.original(np.array([location]))[0]
        value = self.points(pivot[None, :])[0]
        gradient = (self.points(pivot + 0.01 * np.eye(3)) - value) / 0.01
        if pivot[2] > 70:
            # Flatten deviations on both banks about the same tangent;
            # do not extend a steep lip into the scalp on the opposite bank.
            gradient[0, 2] = 0
            radius = max(radius, 15.0)
        self.patches.append((pivot, value, gradient, radius))

    def release(self, amount, side, rank):
        # Alternate the fuller arc without disturbing the shared junction.
        return amount * self.fan * (1 - 0.32 * max(0, self.bias * side * (-1) ** rank))

    def guides(self, curves):
        # Independent tips already have their air and section roll on the
        # continuous course. Apply the common outline exactly once.
        for curve in curves:
            for key in ("controls", "samples"):
                path = self.points(curve[key], panel=curve["id"])
                curve[key] = path.round(5).tolist()
            curve["length"] = round(float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum()), 3)


class Outline:
    """Specify the edge of the layered style independently of the underlayer."""

    def __init__(self, src, shape):
        self.src, self.shape = src, shape
        self.peak, self.hem = shape.height(src.peak), shape.height(src.hem)
        self.width = float(shape.across(src.width, src.peak))
        self.top, self.tolerance = src.top, src.tolerance
        self.levels = np.linspace(src.hem, src.top, 257)
        self.mapped = shape.height(self.levels)

    def target(self, z):
        h = np.interp(z, self.mapped, self.levels)
        rim = self.src.target(h)
        if self.shape.family:
            # The foundation is fitted to the head, whereas the outer edge
            # includes a raised shoulder and a rounded cut-back at the ends.
            span = self.src.top - self.src.hem
            shoulder = smoother((h - self.src.peak) / (0.53 * span))
            roll = smoother((self.src.peak - h) / (self.src.peak - self.src.hem))
            rim += self.src.width * (0.032 * shoulder - 0.044 * roll)
            rim += self.shape.fan * 3 * np.exp(-0.5 * ((h - 6) / 39) ** 2)
        return self.shape.across(rim, h)
