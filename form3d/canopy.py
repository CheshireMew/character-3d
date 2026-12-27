"""Solid volume and scalp visibility from one radial sweep of the closed lofts."""
import numpy as np
from numba import njit
from scipy.spatial import cKDTree
from scipy.ndimage import distance_transform_edt
from scripts.hairlab.geometry import head_scale, length, unit
from .packing import CACHE


@njit(cache=CACHE)
def _sweep(vertices, triangles, n, scale, cap):
    """Perspective triangle scan on six faces. Sort signed crossings in each ray.
    Ray t is measured along a cube axis, not the Euclidean distance.
    """
    total = 6*n*n
    hits = np.zeros((total,cap))
    count = np.zeros(total,np.int32)
    for t in range(len(triangles)):
        x,y,z = triangles[t]
        for k in range(3):
            i,j = (k+1)%3,(k+2)%3
            ax,ay = vertices[x,i],vertices[x,j]
            bx,by = vertices[y,i],vertices[y,j]
            cx,cy = vertices[z,i],vertices[z,j]
            side = 1 if vertices[x,k]+vertices[y,k]+vertices[z,k]>0. else -1
            a,b,c = side*vertices[x,k],side*vertices[y,k],side*vertices[z,k]
            if (min(ax-a,bx-b,cx-c)>0. or max(ax+a,bx+b,cx+c)<0. or
                min(ay-a,by-b,cy-c)>0. or max(ay+a,by+b,cy+c)<0.):
                continue
            # Straddling the projection horizon is possible on coarse, very wide sections.
            # In that case use the entire face and the unprojected half-space tests.
            if min(a,b,c)>1.e-9:
                left = max(0,int(np.ceil((1.+min(ax/a,bx/b,cx/c))*n*.5-.5)))
                right = min(n-1,int(np.floor((1.+max(ax/a,bx/b,cx/c))*n*.5-.5)))
                if right<left:
                    continue
                bottom = max(0,int(np.ceil((1.+min(ay/a,by/b,cy/c))*n*.5-.5)))
                top = min(n-1,int(np.floor((1.+max(ay/a,by/b,cy/c))*n*.5-.5)))
                if top<bottom:
                    continue
            else:
                left,right,bottom,top = 0,n-1,0,n-1
            # Cofactors of [A B C]; dot with (u,v,1) gives barycentrics / depth.
            ux,uy,uz = by*c-b*cy,b*cx-bx*c,bx*cy-by*cx
            vx,vy,vz = cy*a-c*ay,c*ax-cx*a,cx*ay-cy*ax
            wx,wy,wz = ay*b-a*by,a*bx-ax*b,ax*by-ay*bx
            det = ax*ux+ay*uy+a*uz
            if abs(det)<1.e-12:
                continue
            offset = (2*k+(side>0))*n*n
            for row in range(bottom,top+1):
                v = scale[row]
                for col in range(left,right+1):
                    u = scale[col]
                    r = u*ux+v*uy+uz
                    s = u*vx+v*vy+vz
                    w = u*wx+v*wy+wz
                    if min(r*det,s*det,w*det)<0.:
                        continue
                    den = r+s+w
                    if abs(den)<1.e-16:
                        continue
                    pos = offset+row*n+col
                    m = count[pos]
                    if m>=cap:
                        return hits,True
                    h = det/den
                    value = h if side*det>0 else -h
                    while m>0 and abs(hits[pos,m-1])>h:
                        hits[pos,m] = hits[pos,m-1]
                        m -= 1
                    hits[pos,m] = value
                    count[pos] += 1
    return hits,False


@njit(cache=CACHE)
def _integrate(hits, radius, max_lift):
    # Union of the intervals, so two overlapping locks never count twice.
    volume = np.zeros(len(hits))
    outer = np.zeros(len(hits))
    unpaired = 0
    for i in range(len(hits)):
        level = 0
        start = 0.
        for event in hits[i]:
            if not event:
                break
            if level==0:
                start = abs(event)
            level += 1 if event<0. else -1
            if not level:
                end = abs(event)
                volume[i] += (end**3-start**3)/3.
                if start<=radius[i]+max_lift and end>=radius[i]:
                    outer[i] = end
        if level:
            unpaired += 1
    return volume,outer,unpaired


@njit(cache=CACHE)
def _roof(vertices, triangles, grid, max_height):
    """Orthographic occlusion from above. Ignore lower hair and distant overhangs."""
    n = len(grid)
    pitch = grid[1]-grid[0]
    visible = np.zeros((n,n),np.bool_)
    for t in range(len(triangles)):
        i,j,k = triangles[t]
        z0,z1,z2 = vertices[i,2],vertices[j,2],vertices[k,2]
        if max(z0,z1,z2)<0. or min(z0,z1,z2)>max_height:
            continue
        x0,x1,x2 = vertices[i,0],vertices[j,0],vertices[k,0]
        y0,y1,y2 = vertices[i,1],vertices[j,1],vertices[k,1]
        x = max(0,int(np.ceil((min(x0,x1,x2)-grid[0])/pitch)))
        r = min(n-1,int(np.floor((max(x0,x1,x2)-grid[0])/pitch)))
        y = max(0,int(np.ceil((min(y0,y1,y2)-grid[0])/pitch)))
        s = min(n-1,int(np.floor((max(y0,y1,y2)-grid[0])/pitch)))
        det = (x1-x0)*(y2-y0)-(x2-x0)*(y1-y0)
        if abs(det)<1.e-12:
            continue
        for row in range(y,s+1):
            for col in range(x,r+1):
                if visible[row,col]:
                    continue
                u,v = grid[col]-x0,grid[row]-y0
                a = (u*(y2-y0)-v*(x2-x0))/det
                b = (v*(x1-x0)-u*(y1-y0))/det
                if a>=0. and b>=0. and a+b<=1.:
                    h = z0+a*(z1-z0)+b*(z2-z0)
                    visible[row,col] = 0.<h<max_height
    return visible


class Canopy:
    """A fixed set of rays for all poses. Upper-scalp coverage excludes distant flyaways."""
    def __init__(self, head, n=192):
        self.n = n
        self.center = np.array(head["center"])
        radii = np.asarray(head["radii"])
        self.lift = .60*float(np.mean(radii))
        pitch = 1.6*radii[:2].max()/(2*n)
        self.roof_grid = (np.arange(2*n)+.5-n)*pitch
        self.pitch = pitch
        self.max_height = radii[2]+self.lift
        u,v = np.meshgrid(self.roof_grid,self.roof_grid)
        self.roof_dome = (u/radii[0])**2+(v/radii[1])**2 <= .72**2
        self.grid = (np.arange(n)+.5)*2/n-1.
        x,y = np.meshgrid(self.grid,self.grid)
        uv = np.c_[x.ravel(),y.ravel()]
        self.directions = np.vstack([np.roll(np.c_[np.full(n*n,side),uv],k,axis=1)
                                     for k in range(3) for side in (-1.,1.)])
        mag = length(self.directions)
        self.solid = (2./n)**2/mag**3
        self.solid *= 4.*np.pi/self.solid.sum()
        self.directions /= mag[:,None]
        self.upper = self.directions[:,2]>0.
        d = unit(self.directions/radii)
        self.radius = length(d*radii)*head_scale(head,d)
        self.mag = mag

    def protect(self, reference, close_mm):
        """Only close small enclosed openings in the reference, preserving the cut line.
        Distances across cube seams are measured in 3D, on the mean-radius sphere.
        """
        self.reference = reference
        self.dome = self.directions[:,2] >= np.sin(np.radians(20.))
        covered = reference["outer"]>0.
        self.target = self.dome & covered
        top = reference["roof"]
        if close_mm>0 and top.any():
            near = distance_transform_edt(~top)*self.pitch<=close_mm
            top = top | (distance_transform_edt(near)*self.pitch>close_mm)
        self.roof_target = self.roof_dome & top
        if close_mm>0 and covered.any() and not covered.all():
            sphere = self.directions*np.mean(self.radius)
            candidates = np.flatnonzero(~covered)
            dist = cKDTree(sphere[covered]).query(sphere[candidates])[0]
            outside = candidates[dist>close_mm]
            if len(outside):
                ids = candidates[(dist<=close_mm)&self.dome[candidates]]
                dist = cKDTree(sphere[outside]).query(sphere[ids])[0]
                self.target[ids[dist>close_mm]] = True
            else:
                self.target = self.dome.copy()

    def report(self, result):
        r,b = self.reference["outer"],result["outer"]
        missing = self.target & (b==0.)
        mask = self.dome & (r>0.) & (b>0.)
        top = self.roof_target & ~result["roof"]
        return dict(volume_cm3=round(result["volume_mm3"]*.001,3),
                    volume_ratio=round(result["volume_mm3"]/self.reference["volume_mm3"],6),
                    protected_rays=int(self.target.sum()), missed_rays=int(missing.sum()),
                    newly_bare_rays=int((missing & (r>0.)).sum()),
                    crown_gap_mm2=round(float(top.sum()*self.pitch**2),3),
                    new_crown_gap_mm2=round(float((top & self.reference["roof"]).sum()*self.pitch**2),3),
                    outer_mae_mm=round(float(np.average(abs(b[mask]-r[mask]),weights=self.solid[mask])),4)
                       if np.any(mask) else None, open_rays=result["open_rays"])

    def sample(self, parts):
        offsets = np.cumsum([0]+[len(p.v) for p in parts.values()])
        vertices = np.vstack([p.v for p in parts.values()])-self.center
        triangles = np.vstack([p.f+offsets[i] for i,p in enumerate(parts.values())])
        cap = 16
        while True:
            hits,overflow = _sweep(vertices,triangles,self.n,self.grid,cap)
            if not overflow:
                break
            cap *= 2
        hits *= self.mag[:,None]
        volume,outer,unpaired = _integrate(hits,self.radius,self.lift)
        roof = _roof(vertices,triangles,self.roof_grid,self.max_height)
        return dict(volume_mm3=float(volume@self.solid), outer=outer, roof=roof, open_rays=unpaired)
