"""Sample static review images and compare registered observations."""

import numpy as np
from PIL import Image, ImageOps

from .review_layers import paper
from .validation import fields, require


def selection(q, field, available, default=()):
    names = q.get(field, list(default))
    require(
        isinstance(names, list)
        and all(type(n) is str for n in names)
        and len(set(names)) == len(names)
        and set(names) <= available,
        f"{field} 需要不重复的可见部件 ID",
        field=field,
    )
    return set(names)


def sample(mask):
    # Choose a point in the middle of a horizontal run, not on a shared edge.
    rows = np.count_nonzero(mask, axis=1)
    if not rows.any():
        return None
    y = int(np.argmax(rows))
    ends = np.flatnonzero(np.diff(np.r_[False, mask[y], False])).reshape(-1, 2)
    lo, hi = ends[np.argmax(ends[:, 1] - ends[:, 0])]
    return [int((lo + hi - 1) // 2), y]


def difference(first, second):
    lost, gained = first & ~second, second & ~first
    return dict(
        lost_px=int(lost.sum()), gained_px=int(gained.sum()), lost_at=sample(lost), gained_at=sample(gained)
    )


def reference(item, cam, spec):
    """An illustration is display-only. Only a registered binary mask is measurable."""
    if item is None:
        return None, None
    if isinstance(item, str):
        item = dict(image=item)
    fields(item, "image crop_px image_anchors mask lineart anchors opacity")
    if "image_anchors" in item:
        require(
            "image" in item
            and not {"crop_px", "mask", "lineart"}.intersection(item)
            and {"size", "center_mm", "width_mm"} <= spec.keys(),
            "原画对齐需要固定机位和原图，不混用裁框、遮罩和线稿",
        )
    if "crop_px" in item:
        require(
            "image" in item and "mask" not in item and "lineart" not in item,
            "crop_px 仅用于展示原画，不裁切已配准的遮罩或线稿",
        )
    require({"image", "mask", "lineart"} & item.keys(), "参考项需要 image、mask 或 lineart")
    require("lineart" in item or not {"anchors", "opacity"} & item.keys(), "anchors 和 opacity 仅用于线稿")
    illustration = mask = None
    if "mask" in item:
        require({"size", "center_mm", "width_mm"} <= spec.keys(), "使用遮罩要固定相机尺寸、中心和宽度")
        with Image.open(item["mask"]) as src:
            require(src.size == cam.size and src.mode in ("L", "1"), "遮罩需与相机等大且为单通道黑白图")
            pixels = np.asarray(src.convert("L"))
            require(np.all((pixels == 0) | (pixels == 255)), "遮罩仅接受黑色背景、白色可见区域")
            mask = pixels == 255
            illustration = src.convert("RGB")
    if "image" in item:
        with Image.open(item["image"]) as src:
            if mask is not None:
                require(src.size == cam.size, "带遮罩的原画必须与机位对齐")
            if "crop_px" in item:
                box = item["crop_px"]
                require(
                    isinstance(box, list)
                    and len(box) == 4
                    and all(type(n) is int for n in box)
                    and 0 <= box[0] < box[2] <= src.width
                    and 0 <= box[1] < box[3] <= src.height,
                    "原画裁框超出范围",
                )
                src = src.crop(tuple(box))
            if "image_anchors" in item:
                from .review_layers import align_image

                illustration = align_image(src, cam, item["image_anchors"])
            else:
                illustration = ImageOps.pad(paper(src), cam.size, color="#f7f8fb")
    return illustration, mask


def painted_eyes(renderer, parts, cam):
    # Depth-tested shader channels, including obstruction by the rest of the scene.
    rgb = np.asarray(renderer.image(parts, cam, "anime", eye_layers=True))
    opening, iris, lashes = (rgb >= 128).transpose(2, 0, 1)
    return dict(opening=opening, iris=iris, sclera=opening & ~iris, lashes=lashes)
