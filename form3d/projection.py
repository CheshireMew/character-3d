"""Depth-tested projection of editable geometry. No hidden wires or material edges."""
import numpy as np
from PIL import Image


class Surface:
    def __init__(self, names, data, pitch):
        self.names = [None, *names]
        self.labels = data[..., 0].astype(np.int32)
        self.depth = data[..., 1]
        self.normal_xy = data[..., 2:]
        self.pitch = pitch

    def mask(self, names):
        include = np.array([name in names for name in self.names])
        return include[self.labels]

    def lines(self):
        """Mark one foreground pixel per silhouette, seam or sharp fold."""
        lab, z, xy = self.labels, self.depth, self.normal_xy
        nz = np.sqrt(np.maximum(0, 1 - (xy*xy).sum(axis=2)))
        ink = np.full(lab.shape, 255, np.uint8)
        for axis, (a, b) in enumerate(((np.s_[:, :-1], np.s_[:, 1:]),
                                       (np.s_[:-1, :], np.s_[1:, :]))):
            dz = z[b] - z[a]
            # Neighbouring samples on the same sloping plane can be far apart
            # in depth. Measure their separation normal to BOTH planes.
            step = self.pitch * (1 if axis == 0 else -1)
            residual = np.minimum(abs(dz*nz[a] + step*xy[a][..., axis]),
                                  abs(dz*nz[b] + step*xy[b][..., axis]))
            cosine = (xy[a]*xy[b]).sum(axis=2) + nz[a]*nz[b]
            different = lab[a] != lab[b]
            edge = different | (cosine < .72) | (residual > 1.4*self.pitch)
            front = (lab[b] == 0) | ((lab[a] != 0) & (dz <= 0))
            tone = np.where(different, 28, 94).astype(np.uint8)
            for side, nearer in ((a, front), (b, ~front)):
                np.minimum(ink[side], tone, out=ink[side], where=edge & nearer & (lab[side] != 0))
        return Image.fromarray(ink).convert("RGB")
