"""Migrate Gold10's shoe atlas after the separate HairFlow41 shoe ornaments."""
import numpy as np


def _shoe_ranges(base_end):
    # Only the base lost vertices. Each leg's trim still follows in author order.
    ranges = {'base': [[0, base_end]]}
    cursor = base_end
    for _ in range(2):
        for name, size in (('garter-loop', 1280), ('buckle', 432), ('buckle', 272),
                           ('buckle', 272), ('prong', 220), ('buckle', 192),
                           ('buckle-star', 96), ('bound-edge', 1152), ('bound-edge', 1152)):
            ranges.setdefault(name, []).append([cursor, cursor + size])
            cursor += size
    return ranges


def repair_shoe_ranges(primitive, count, faces):
    """Only migrate the exact obsolete NX_Shoes layout, never clip unknown ranges."""
    extra = primitive.get('extras') or {}
    if (count != 25116 or 'partRanges' in extra or
            extra.get('atelierRanges') != _shoe_ranges(18194)):
        return False
    ranges = _shoe_ranges(14980)
    ends = sorted(end for spans in ranges.values() for _, end in spans)
    tags = np.searchsorted(ends, faces, side='right')
    if (faces.min() < 0 or faces.max() >= count or np.any(tags != tags[:, :1])):
        raise ValueError('NX_Shoes 三角面与 41 版鞋履分区不匹配')
    extra['atelierRanges'] = ranges
    return True
