"""Two pinned bind poses, identical scale and camera for each pair."""
from pathlib import Path

from PIL import Image, ImageDraw

from ..validation import require
from ..portrait import studio_parts
from ..review_layers import paper
from ..review_samples import reference as illustration
from ..review_layers import font
from ..view import Renderer
from ..camera import Camera, shared_cameras


def _view(value):
    """Resolve named and numeric views through the same camera as static_review."""
    from ..geometry import basis
    names = {'front': '正面', 'side': '侧面', 'back': '背面', 'three': '斜前方', 'left': '另一侧'}
    if isinstance(value, str):
        if value in names:
            return value, names[value]
        aliases = {'left-three': (-45, 0), 'above': (0, 30), 'below': (0, -30)}
        if value in aliases:
            yaw, elevation = aliases[value]
        else:
            try:
                yaw, elevation = map(float, value.split(','))
            except ValueError as exc:
                raise ValueError('请选择命名机位或提供水平角,仰角，如 45,-30') from exc
        value = dict(yaw_deg=yaw, elevation_deg=elevation)
    require(isinstance(value, dict) and set(value) == {'yaw_deg', 'elevation_deg'}, '请提供水平角和仰角')
    basis(value)
    yaw, elevation = value["yaw_deg"], value["elevation_deg"]
    return value, f'水平 {yaw:g}°  仰角 {elevation:g}°'


def sheet(items, out=None, views=None, mode=None, size=None, focus=None, isolate=False, reference=None):
    require(out, '请指定对比图的 --out 路径')
    path = Path(out).resolve()
    require(path.suffix.lower() == '.png' and path.parent.is_dir() and not path.exists(), '请指定新的 PNG 文件路径')
    mode = mode or 'material'
    require(mode in ('material', 'clay', 'checker', 'wireframe'), '请选择材质、白模、棋盘格或线框')
    views = views if views is not None else (['front'] if reference else ['front', 'side', 'back'])
    require(isinstance(views, list) and 1 <= len(views) <= 8, '请选择 1 至 8 个对比机位')
    require(not reference or views == ['front'], '原画列只能与正面机位一起使用')
    cameras_and_titles = [_view(v) for v in views]
    views = [v for v, _ in cameras_and_titles]
    require(not focus or isinstance(focus, list) and all(isinstance(n, str) for n in focus), 'focus 需要网格名列表')
    require(type(isolate) is bool and (not isolate or focus), '单独查看时请指定 --focus')
    w, h = size or ([960, 960] if focus else [720, 1280])
    require(all(type(k) is int and 128 <= k <= 4096 for k in (w, h)), '单格边长应为 128 至 4096 像素')
    horizontal = len(views) == 1
    cols, rows = (2+bool(reference), 1) if horizontal else (len(views), 2)
    require(w*h*cols*rows <= 64000000, '对比图过大，请减小单格尺寸或减少机位')
    frames, subjects = [], []
    for item in items:
        source = dict(kind='studio', character=item['character'], version=item['version'])
        if isolate:
            source['meshes'] = focus
        parts = {p.name: p for p in studio_parts(source, historical_view=True)}
        require(set(focus or []) <= parts.keys(), '两版均需包含指定的取景部件')
        frames.append(parts)
        subjects.append({k: parts[k] for k in focus} if focus else parts)
    # Use the selected parts to frame the shot, the complete scene for depth.
    all_parts = {(i, n): p for i, frame in enumerate(frames) for n, p in frame.items()}
    cameras = [Camera(c.as_dict(), all_parts) for c in shared_cameras(subjects, dict(size=[w, h]), views)]
    gap, bar = 6, max(36, min(72, w//15))
    image = Image.new('RGB', (cols*(w+gap)-gap, rows*(h+bar+gap)-gap), 'white')
    draw = ImageDraw.Draw(image)
    face = font()
    if hasattr(face, 'font_variant'):
        face = face.font_variant(size=bar//2)

    def cell(col, row, label, pic):
        x, y = col*(w+gap), row*(h+bar+gap)
        f = face
        if hasattr(f, 'font_variant') and draw.textlength(label, font=f) > w-12:
            f = f.font_variant(size=max(9, int(f.size*(w-12)/draw.textlength(label, font=f))))
        draw.text((x+w//2, y+bar//2), label, font=f, anchor='mm', fill='#302940')
        image.paste(paper(pic), (x, y+bar))

    if reference:
        cell(0, 0, '正面原画', illustration(reference, cameras[0], {})[0])
    renderer = Renderer()
    try:
        for i, frame in enumerate(frames):
            for j, cam in enumerate(cameras):
                col, row = (i+bool(reference), 0) if horizontal else (j, i)
                cell(col, row, items[i]['version']+'  /  '+cameras_and_titles[j][1], renderer.image(frame, cam, mode))
    finally:
        renderer.close()
    from .compare_inputs import check_inputs
    check_inputs(items)
    with path.open('xb') as fp:
        image.save(fp, 'PNG')
    return dict(path=str(path), size=list(image.size), mode=mode, cameras=[c.as_dict() for c in cameras],
                pose='bind', focus=focus, isolated=isolate, reference=reference)
