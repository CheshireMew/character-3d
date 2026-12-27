"""Build the draped and styled revisions and a standalone WebGL viewer."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np

from .geometry import require
from .project import Project
from .strand_cards import head_geometry, read_plan, cards


def b64(data):
    return base64.b64encode(data).decode('ascii')


def page(plan, straight, bent):
    cfg = read_plan(plan)
    _, mime, texture = head_geometry(cfg['head'], texture=True)
    model = dict(head=[], locks=[], texture='data:'+mime+';base64,'+b64(texture),
                 version=Path(cfg['head']).stem)
    count = 0
    for k, p in bent.items():
        if not k.startswith('card.'):
            continue
        o = p.origin
        center = np.array(o['center_mm'])
        model['radii'] = o['radii_mm']
        model['samples'] = o['samples']
        count += o['lines']
        model['locks'].append(dict(name=k[5:], rows=o['lines'], group=o['group'],
                                  straight=b64((straight[k].v-center).astype('<f4')),
                                  bent=b64((p.v-center).astype('<f4'))))
    for k, p in bent.items():
        if p.origin['kind'] == 'studio_head':
            model['head'].append(dict(name=k, data=b64(np.c_[p.v-center, p.shading, p.art[:, :2]].astype('<f4')),
                                      faces=b64(p.f.astype('<u4'))))
    model['lines'] = count
    template = Path(__file__).with_name('strand_preview.html').read_text(encoding='utf-8')
    return template.replace('/*MODEL*/', json.dumps(model, separators=(',', ':')).replace('</', '<\\/'))


def create(plan, db):
    db.create([dict(kind='strand_cards', plan=str(plan), curl=0)])
    straight = db.scene(0)
    bent = dict(straight)
    bent.update({p.name: p for p in cards(plan, 1) if p.origin['kind'] == 'strand_cards'})
    info = dict(op='strand_cards', label='按分区线稿卷曲', reads=[], curl=1)
    db.save(0, bent, info, activate=True)
    return straight, bent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('plan', type=Path)
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--html', required=True, type=Path)
    args = parser.parse_args()
    require(not args.html.exists() and not args.db.exists(), '为两份新文件指定未使用的路径')
    db = Project(args.db)
    try:
        straight, bent = create(args.plan, db)
        with args.html.open('x', encoding='utf-8') as out:
            out.write(page(args.plan, straight, bent))
        locks = [p for p in bent.values() if p.origin['kind'] == 'strand_cards']
        print(json.dumps(dict(db=str(args.db), html=str(args.html), head=db.head,
                              cards=len(locks), lines=sum(p.origin['lines'] for p in locks))))
    finally:
        db.close()


if __name__ == '__main__':
    main()
