"""Playback changes that a front-view screenshot cannot reliably reveal."""
import unittest
from unittest.mock import patch

import numpy as np

from .studio import compare as diff, registry


def model(pad=0, texture=b'ABC', displacement=0., blink=.2, pin=0., red=.7, alpha=1.):
    # Interleaved position, sparse single-point blink, two unrelated bones.
    data = bytearray(pad)
    views, accessors = [], []

    def view(raw, **props):
        views.append(dict(buffer=0, byteOffset=len(data), byteLength=len(raw), **props))
        data.extend(raw)
        return len(views)-1

    def attribute(typ, values):
        accessors.append(dict(type='VEC4', componentType=typ, count=3, bufferView=view(values.tobytes())))
        return len(accessors)-1

    data0 = np.array([[0, 0, 0, 1], [1, 0, 0, 1], [0, 1, displacement, 1]], '<f4')
    accessors.append(dict(type='VEC3', componentType=5126, count=3, bufferView=view(data0.tobytes(), byteStride=16)))
    ix = dict(bufferView=view(bytes([1])), componentType=5121)
    val = dict(bufferView=view(np.array([blink, 0, 0], '<f4').tobytes()))
    accessors.append(dict(type='VEC3', componentType=5126, count=3, sparse=dict(count=1, indices=ix, values=val)))
    weights = attribute(5126, np.array([[1,0,0,0]]*3, '<f4'))
    meshes = []
    for i, name in enumerate(['face', 'pin']):
        joints = attribute(5121, np.array([[i,1,0,0]]*3, 'u1'))
        prim = dict(attributes=dict(POSITION=0, JOINTS_0=joints, WEIGHTS_0=weights))
        if not i:
            prim.update(material=0, targets=[dict(POSITION=1)])
        else:
            prim["attributes"]["COLOR_0"] = attribute(5126, np.array([[red,.5,.15,alpha]]*3, '<f4'))
            prim["extras"] = dict(partRanges=dict(loop=[[0,3]]))
        meshes.append(dict(name=name, primitives=[prim]))
    image = view(texture)
    doc = dict(meshes=meshes, nodes=[dict(mesh=0,skin=0),dict(mesh=1,skin=0),dict(name='root'),
                                    dict(name='jewel',translation=[pin,0,0])],
               skins=[dict(joints=[2,3])], scenes=[dict(nodes=[0,1,2,3])], buffers=[dict(byteLength=len(data))],
               bufferViews=views, accessors=accessors, textures=[dict(source=0)], images=[dict(bufferView=image)],
               materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))])
    return diff.Asset(doc, data)


class StudioCompare(unittest.TestCase):
    def test_finish_preserves_alpha_and_all_geometry(self):
        a, b = model(), model(red=.9)
        self.assertEqual(diff.compare(a, b, appearance_only=True)['violations'], {})
        for flags in [dict(materials_only=True),dict(appearance_only=True,protect=['pin'])]:
            self.assertEqual(diff.compare(a,b,**flags)['violations'], {'pin':['COLOR_0']})
        self.assertIn('pin',diff.compare(a,model(alpha=.2),appearance_only=True)['violations'])
        self.assertIn('face',diff.compare(a,model(displacement=.1),appearance_only=True)['violations'])

    def test_required_loop_must_have_a_whole_face_and_be_instanced(self):
        a=model()
        def check(count):
            return next(diff.group_checks(a.totals()['parts'], {'pin':{'loop':count}}))['passed']
        self.assertTrue(check(1))
        self.assertFalse(check(2))
        a.scene['nodes'].remove(1)
        self.assertFalse(check(1))
        a.scene['nodes'].append(1)
        a.meshes['pin']['primitives'][0]['extras']['partRanges']['loop']=[[0,2]]
        self.assertFalse(check(1))
        self.assertIn('partRanges',diff.compare(model(),a,appearance_only=True)['violations']['pin'])

    def test_repacking_does_not_change_geometry_or_texels(self):
        self.assertEqual(diff.compare(model(), model(pad=96))['changed'], {})

    def test_material_only_and_frozen_mesh_are_independent(self):
        a, b = model(), model(texture=b'ABD')
        self.assertEqual(diff.compare(a, b, materials_only=True)['violations'], {})
        self.assertIn('face', diff.compare(a, b, protect=['face'])['violations'])
        with self.assertRaisesRegex(ValueError, '基准版'):
            diff.compare(a, b, protect=['typo'])

    def test_edited_point_and_expression_survive_a_similar_silhouette(self):
        r = diff.compare(model(), model(displacement=.002, blink=.3), materials_only=True)
        self.assertEqual(r['violations']['face'], ['morph', 'position'])
        point = r['changed']['face']['positions'][0]
        self.assertEqual(point['moved'], 1)
        self.assertAlmostEqual(point['max_mm'], 2, places=5)

    def test_shared_skin_only_reports_nonzero_influences(self):
        r = diff.compare(model(), model(pin=.01), protect=['face'])
        self.assertEqual(r['unchanged'], ['face'])
        self.assertEqual(r['changed']['pin']['joints'], ['jewel'])

    def test_failed_guard_never_writes_the_active_pointer(self):
        with (patch.object(registry, 'status', return_value=dict(changed=[])),
              patch.object(registry, 'active', return_value='old'),
              patch.object(diff, 'versions', return_value={'passed':False, 'blockers':['face']}),
              patch.object(registry.os, 'replace') as write):
            with self.assertRaisesRegex(ValueError, 'face'):
                registry.activate('demo', 'new', 'old', ['face'])
            write.assert_not_called()
