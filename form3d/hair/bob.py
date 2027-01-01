"""Layered cuts in a common three-dimensional scalp chart.

The coordinates of every bank (including its depth) are fixed before any
faces are made. Changing a slider reruns the plan from its seed.
"""
from dataclasses import dataclass
from random import Random
import numpy as np

from ..geometry import Part
from ..validation import fields, require
from ..hair_flow import volume
from .growth import Fork, SEED_MAX, lane_geometry, rail_limits, stitch, opening

PI = np.pi
EQUATOR = PI / 2
CONTROLS = ("length", "volume", "curl", "layers", "detail", "asymmetry")
FRINGES = ("sweep", "curtain", "cross")
CUTS = ("crop", "flip", "long")


@dataclass(frozen=True)
class Cut:
    # Length budget below the equator, radial profile coefficients, lift
    # and distribution of the hem, from the cheek to the nape.
    low: float
    high: float
    radius2: float
    radius4: float
    lift: float
    side: float
    nape: float
    graduation: float
    hook: float
    fringe: str


PROFILES = {
    "crop":  Cut(84, 106, .17, -.245, .132, .76, 1., .28, .66, "sweep"),
    "flip":  Cut(132, 183, -.165, .66, .025, .91, 1., .12, -.22, "cross"),
    "long":  Cut(317, 421, .105, -.075, .014, .86, 1., .15, .11, "curtain"),
}


def settings(seed, overrides):
    fields(overrides, " ".join(CONTROLS) + " fringe cut")
    require(type(seed) is int and 0 <= seed <= SEED_MAX, "种子需要 0 到 2147483647 的整数")
    rng = Random(seed)
    p = dict(length=rng.uniform(.12,.94), volume=rng.uniform(.08,.93),
             curl=rng.uniform(.1,.95), layers=rng.uniform(.22,.95),
             detail=rng.uniform(.22,.94), asymmetry=rng.uniform(.23,.93),
             fringe=rng.choice(FRINGES))
    # Keep legacy seed-only projects reproducible. In auto mode each block
    # of seed values spans the complete range of new silhouettes.
    cut = overrides.get("cut", "bob")
    require(cut in (*CUTS, "bob", "auto"), "未知的发型轮廓")
    if cut == "auto":
        cut = CUTS[seed % len(CUTS)]
    if cut in PROFILES:
        p["fringe"] = PROFILES[cut].fringe if rng.random() < .76 else p["fringe"]
    p.update(overrides)
    p["cut"] = cut
    for name in CONTROLS:
        require(type(p[name]) in (int, float) and 0 <= p[name] <= 1, f"{name} 需要在 0 到 1 之间")
    require(p["fringe"] in FRINGES, "刘海可选 sweep、curtain、cross")
    return p


@dataclass(frozen=True)
class Lane:
    name: str
    level: int
    start: float
    stop: float
    hem: float
    taper: float
    forks: tuple
    thickness: float
    sweep: float


def smooth(t):
    x = np.clip(t, 0., 1.)
    return x*x*x*(10+x*(-15+6*x))


class Bob:
    def __init__(self, seed, **overrides):
        self.seed = seed
        p = self.p = settings(seed, overrides)
        r = Random(seed ^ 0x4053)
        self.sign = r.choice((-1, 1))
        self.shift = self.sign * (3 + 13*p["asymmetry"])
        self.height = 117 + p["volume"] * 5
        self.rx = 94 + 13*p["volume"]
        self.ry = 93 + 6*p["volume"]
        self.drop = 108 + p["length"]*63
        self.profile = spec = PROFILES.get(p["cut"])
        if spec:
            self.drop = spec.low + (spec.high-spec.low)*p["length"]
            if p["cut"] == "crop":
                self.shift *= 1.55
        self.fringe = p["fringe"]
        self.breeze = self.sign * (.04 + p["asymmetry"]*.16)

    def surface(self, t, a, d):
        # Each half of the crown starts at a line. Moving down from that
        # line continuously opens the chart into a full ring at the temples.
        ct = np.cos(np.minimum(t, EQUATOR))
        st = np.sin(np.minimum(t, EQUATOR))
        x = st*np.sin(a)
        y = -(st + .52*ct**3)*np.cos(a)
        norm = np.sqrt(x*x+y*y+ct*ct)
        x, y, z = x/norm, y/norm, ct/norm
        drop = np.maximum(t-EQUATOR, 0) * self.height
        h = drop/self.drop
        flare = .23+.45*self.p["volume"]
        turn = flare+.07+.045*self.p["curl"]
        lift = .15+.105*self.p["curl"]
        if self.profile:
            spec = self.profile
            flare = spec.radius2
            turn = -spec.radius4 * (.78+.4*self.p["curl"])
            lift = spec.lift
        radial = 1 + flare*h*h - turn*h**4
        # Roll the section normal with the meridian as the hem turns under.
        pitch = np.arctan2((4*turn*h**3-2*flare*h)*self.rx,
                           (1-5*lift*h**4)*self.drop)
        outer = d*np.cos(pitch)
        return np.stack([self.shift*z*z + x*(self.rx*radial+outer),
                         y*(self.ry*radial+outer),
                         9+z*(self.height+d)-drop*(1-lift*h**4)-d*np.sin(pitch)],axis=-1)

    def flow(self, t, a, level):
        # All neighbours in a layer see the same field, even if one is shorter.
        # Bias the fringe across the brow while reserving room at the temples.
        a = np.asarray(a)
        hairline = np.exp(-(1-np.cos(a))/.143)
        f = t/EQUATOR
        wave = np.sin(np.minimum(f,1.)*PI)**2
        h = np.maximum(t-EQUATOR, 0)*self.height/self.drop
        sweep = {"curtain":.018, "sweep":.29, "cross":.12}[self.fringe]
        front = self.sign * (-sweep*smooth(f/1.2) + (.08 if level%2 else -.042)*wave)
        back = (self.breeze + .12*np.sin(2*a+level))*(.48*wave+.65*h*h)
        back += self.sign*(level-1)*(.12+.26*self.p["layers"])*np.sin(1.08*t)**2
        az = a + back*(1-hairline) + front*hairline*np.exp(-h*h*6)
        if level == 3:
            # Accent locks follow their neighbour over the crown, separate
            # through the cheek and then sweep back towards the main contour.
            az = a + self.sign*.035*wave
            az += .10*np.sin(1.7*a)*np.sin(1.32*t)**2
            az -= self.sign*(.215+.12*self.p["layers"])*smooth(f/1.5)*(.43+.57*hairline)
        # Positive scale of the lateral coordinate preserves angular order.
        # Neighbouring lanes can curl into the cheek or nape without crossing.
        curl = (.51 + .44*self.p["curl"])*h**3
        if self.profile:
            curl = self.profile.hook * (.65+.60*self.p["curl"])*h**3
        opening = (.11 + min(level,2)*.049)*np.sin(np.minimum(f*2.42,PI))**2
        opening += (.10 + min(level,2)*.053)*smooth(f/.95)
        return np.arctan2(np.sin(az)*np.exp(opening-curl),np.cos(az))

    def layout(self):
        p, r = self.p, Random(self.seed ^ 0x4053)
        r.choice((-1,1))
        lanes = []
        # Hemisphere intervals are in degrees. The two long groups are
        # interleaved, so short tips fall over the middle of a deeper lock.
        def add(name, level, lo, hi, hem, fork, sweep=0):
            width = np.radians(hi-lo)
            branches = []
            if fork:
                for j in range(fork):
                    side = (1 if sweep >= 0 else -1) * (-1)**j
                    a = r.uniform(.54,.71) + .105*j
                    end = a+(1-a)*r.uniform(.61,.84)
                    branches.append((side,a,end,r.uniform(.20,.31)))
            thick = (3.6, 4.2, 4.4, 2.6)[level]
            lanes.append(Lane(name, level, np.radians(lo), np.radians(hi), hem,
                              r.uniform(.44,.61), tuple(branches), thick, sweep))

        for level, bounds in enumerate([[35,57,82,108,132,156,180],
                                        [32,49,70,98,126,151,180],
                                        [33,58,91,121,148,180]]):
            for sign in (-1,1):
                cuts = np.asarray(bounds,dtype=float)
                cuts[1:-1] += [r.uniform(-4,4) for _ in cuts[1:-1]]
                for j,(a,b) in enumerate(zip(cuts,cuts[1:])):
                    face = j == 0
                    name = ("inner","body","veil")[level] + (".l." if sign<0 else ".r.") + str(j)
                    length = self.drop - (14,0,19+21*p["layers"])[level]
                    if face:
                        length -= (12,9,7)[level]
                    if level==2 and j>=2:
                        length -= 11*(j%2) + 5*(j-2)
                    if self.profile:
                        spec = self.profile
                        along = smooth(((a+b)*.5-40)/122)
                        end = self.drop*(spec.side + (spec.nape-spec.side)*along)
                        graduation = spec.graduation*(.74+.45*p["layers"])
                        length = end*(.90, 1., 1.-graduation)[level]
                    length += r.uniform(-5,5)*(1+p["asymmetry"])
                    amount = 0
                    if level and r.random() < (.42+.57*p["detail"]):
                        amount = 2 if level==2 and j>0 and r.random()<p["detail"]*.30 else 1
                    add(name, level, *sorted((a*sign,b*sign)), length, amount,
                        -sign*r.uniform(.04,.12)*(1 if j<2 else -1))
        # Overlapping bangs intentionally have unequal weights and lengths.
        if self.fringe == "curtain":
            rows = [[(-39,-10,19),(-10,14,4),(14,40,21)],
                    [(-38,-2,29),(-2,38,26)], [(-37,-13,44),(10,37,39)]]
        elif self.fringe == "cross":
            rows = [[(-43,-17,21),(-17,12,34),(12,40,16)],
                    [(-39,-6,25),(-6,18,35),(18,39,24)],
                    [(-34,-12,29),(-11,18,38),(18,35,28)]]
        else:
            rows = [[(-41,-13,15),(-13,19,24),(19,41,22)],
                    [(-40,-6,24),(-6,27,33),(27,41,28)],
                    [(-39,-22,32),(-20,15,21),(16,39,28)]]
        for level, row in enumerate(rows):
            for j,(a,b,hem) in enumerate(row):
                lo,hi = sorted((a*self.sign,b*self.sign))
                # Shared layer boundaries reserve the sideburns.
                lim = (35,32,33)[level]
                lo,hi = max(-lim,lo),min(lim,hi)
                tip = hem+r.uniform(-4,4)
                if p["cut"] == "crop":
                    tip -= 17
                elif p["cut"] == "long":
                    tip -= 7 if abs(a+b)>24 else 1
                wiggle = np.sign(a+b)*self.sign*.20 if self.fringe=="curtain" else -self.sign*.11
                add(f"bangs.{level}.{j}",level,lo,hi,tip,
                    int(level>0 and hi-lo>15 and r.random()<.75), wiggle)
        accent = Random(self.seed ^ 0x148c2)
        # The outer tier is deliberately sparse. Lengths, spacing and counts
        # vary together instead of cloning one half around the head.
        for sign in (-1,1):
            for j,center in enumerate([40,78,116,157]):
                if j == 2 and accent.random() > p["detail"]+.12:
                    continue
                half = accent.uniform(1.8,3.1) if j==1 else accent.uniform(2.6,6.1)
                a = sign*(center+accent.uniform(-4.,4.))
                hem = self.drop*(.50+.40*accent.random())
                if j == 0:
                    hem = self.drop*(.72+.18*accent.random())
                if self.profile:
                    spec = self.profile
                    hem *= (spec.side + (spec.nape-spec.side)*smooth((center-40)/122))
                    hem *= 1-.56*spec.graduation
                add("accent."+("l" if sign<0 else "r")+str(j),3,a-half,a+half,hem,
                    int(j!=1 and accent.random()<p["detail"]*.75),-sign*.07)
        sign = self.sign
        a = sign*accent.uniform(5.,12.)
        add("accent.brow",3,a-2.,a+2.,accent.uniform(7.,23.),0,-sign*.022)
        return lanes

    def draft(self, lane):
        # Use the single-lock generator's material lanes in chart coordinates.
        # There is one time parameter per row, including both split banks.
        l = lane
        stop = EQUATOR + l.hem/self.height
        steps = 112 if not self.profile else 144 + int(max(0, l.hem-145)*.38)
        u = np.linspace(0,1,steps+1)
        # Allocate more stations to the return arc before sampling any rail.
        travel = u if l.hem < 60 else u+.37*(u-u**3)
        if self.profile:
            travel = u+.14*(u-u**3)
        t = stop*travel
        p = self.p
        width = (l.stop-l.start)*.986
        center = (l.start+l.stop)*.5
        factor = np.maximum((u-l.taper)/(1-l.taper),0)
        if self.profile and l.hem > 60:
            # Broad lower panels keep a continuous silhouette until the tips.
            taper_at = .60+.24*l.taper
            factor = np.maximum((u-taper_at)/(1-taper_at),0)
        taper = 1-factor**2
        end_width = taper*(.24+.28*taper+.48*taper**2)
        shape = (1 - np.maximum(1-u/.22,0)**3) * end_width
        depth = (2.7, 7.55, 12.6, 17.15)[l.level]
        # The centre can drift only within the space released by taper.
        sweep = np.clip(l.sweep,-.26*width,.26*width)*(1-end_width)
        radius = np.full_like(t,depth)
        if l.level == 3 and l.hem > 50:
            lift = (2+8*p["detail"])*np.sin(center)**4
            radius += lift*np.sin(PI*np.clip((u-.36)/.64,0,1))**2
        shaft = np.column_stack((t,center+sweep,radius))
        w = np.broadcast_to([0.,1.,0.],shaft.shape)
        n = np.broadcast_to([0.,0.,1.],shaft.shape)
        forks = []
        for side, at, end, share in l.forks:
            a,e = round(at*steps),round(end*steps)
            # Budget the entire separation curve, including the length
            # already consumed by the main lock's lateral sweep.
            g = opening(np.arange(1,e-a+1)/(e-a))
            free = .5*width*(1-shape[a+1:e+1])-side*sweep[a+1:e+1]
            free += .5*width*share*shape[a+1:e+1]*(np.arange(1,e-a+1)/(e-a))**3
            gap = max(0.,min(width*(.15+.08*p["detail"]),.00016*(e-a)**2,np.min(free/g)))
            forks.append(Fork(side,a,e,share,gap*steps/(e-a),0))
        params = dict(length=1.,width=width,thickness=l.thickness)
        sections, spans, axes, cuts = lane_geometry(params,forks,shaft,w,n,profile=shape,columns=11)

        def world(pts, shift=0.):
            tt,aa,dd = np.moveaxis(pts,-1,0)
            # Layer clearances and thickness grow together from the part.
            sep = .08 + .92 * smooth(tt/1.05)
            return self.surface(tt,self.flow(tt,aa,l.level),(dd+shift)*sep)

        resolved = [(world(c), h, world(c,1.)-world(c)) for c,h,_ in sections]
        guides = [world(c) for c in axes]
        return resolved,spans,guides

    def lining(self):
        # A closed underlayer. The opposite sides share one sagittal seam.
        n,m = 128,46
        a = np.arange(n)*2*PI/n
        az = np.arccos(np.cos(a))
        # The inner cut follows the narrowing neck instead of spanning the
        # empty volume between the nape and the wide ends of the bob.
        hem = -53 + 122*smooth((az-.32)/.94)
        hem += 35*smooth((az-1.46)/.86) + 5*np.cos(14*a)*smooth((az-.42)/.30)
        if self.p["cut"] == "crop":
            hem = np.minimum(hem, 36+43*smooth((az-1.23)/.95))
        t = np.linspace(0,1,m+1)[:,None]*(EQUATOR+hem/self.height)
        drop = np.maximum(t-EQUATOR,0)*self.height
        fit = smooth((t-1.26)/.52)*smooth((az-.86)/.61)
        back = smooth((az-1.47)/.55)
        lower = 92 - (20+49*back)*(drop/110)**2.05
        layers = []
        for depth in (-.3,-2.6):
            crown = self.surface(t, a, depth)
            z = np.where(t<EQUATOR,crown[...,2],9-drop)
            collar = np.stack([(lower+depth)*np.sin(a),-(lower+depth)*np.cos(a),z],axis=-1)
            layers.append(crown+fit[...,None]*(collar-crown))
        ids = np.arange(2*(m+1)*n).reshape(2,m+1,n)
        ids[:,0,n//2+1:] = ids[:,0,1:n//2][:,::-1]
        grid = np.concatenate([ids[0],ids[1,::-1]])
        i,j = grid[:-1].ravel(), grid[1:].ravel()
        k,l = np.roll(grid[1:],-1,axis=1).ravel(), np.roll(grid[:-1],-1,axis=1).ravel()
        faces = np.vstack([np.c_[i,j,k],np.c_[i,k,l]])
        used,inv = np.unique(faces,return_inverse=True)
        return np.stack(layers).reshape(-1,3)[used],inv.reshape(-1,3)

    def make(self, *, level=3):
        lanes = [l for l in self.layout() if l.level<=level]
        plans = [(l,*self.draft(l)) for l in lanes]
        limits = {l.name:rail_limits(rows,spans,axes) for l,rows,spans,axes in plans}
        groups = {}
        guides = {}
        def store(name,v,f,level):
            if volume(v,f)<0:
                f=f[:,::-1]
            key = "hair."+name
            part = Part(key,v,f,origin=dict(kind="grown_bob",level=level))
            part.v.setflags(write=False)
            part.f.setflags(write=False)
            groups[key] = part

        store("lining",*self.lining(),-1)
        for l,rows,spans,axes in plans:
            v,f,edges,junctions = stitch(rows,spans)
            store(l.name,v,f,l.level)
            guides["hair."+l.name] = axes
        return groups, guides, limits
