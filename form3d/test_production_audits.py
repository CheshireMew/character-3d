"""Regression cases from control coverage, UV repair, selective merge and frame tracing."""
from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

import numpy as np

from scripts.uv_atlas import report
from . import control_audit, uv
from .geometry import Part
from .studio import evidence, reconcile, registry
from .test_studio_compare import model


class Surfaces(unittest.TestCase):
    def test_islands_share_a_vertex_but_no_edge(self):
        v = np.array([[.5,.5,0],[0,0,0],[.5,0,0],[1,.5,0],[1,1,0],[.5,1,0]])
        f = np.array([[0,1,2],[0,3,4],[0,4,5]])
        p = Part('cloth', v, f, art=np.c_[v[:,:2], np.ones((len(v),4))])
        metrics = uv.inspect(p, {}, size=32)
        atlas = report({'cloth':(v[f,:2],f,np.arange(3),np.ones(3),np.ones(3))},
                       dict(pixels=[32,32],tiles=[1001],padding=1,reuse=[]),1.)
        self.assertEqual(metrics['islands'], 2)
        self.assertEqual(metrics['fragmentation'], atlas['fragmentation']['cloth'])
        bins = metrics['fragmentation']['at_most']
        self.assertAlmostEqual(bins['1']['surface_fraction'], 1/3)
        self.assertEqual(bins['3']['triangles'], 3)

    def test_invalid_uv_cannot_hide_in_valid_area(self):
        v = np.eye(3)
        p = Part('cap',v,np.array([[0,1,2]]),art=np.zeros((3,6)))
        result = uv.inspect(p,{},size=32)
        self.assertEqual(result['degenerate_faces'],[0])
        self.assertIsNone(result['fragmentation']['at_most']['6']['surface_fraction'])

    def test_uncovered_palm_when_every_vertex_is_close_to_a_patch(self):
        v = np.array([[0.,0,0],[30.,0,0],[0,30.,0]])
        f = np.array([[0,1,2]])
        cage = np.vstack([v*.02 + point for point in v])
        parts = dict(hand=Part('hand',v,f), ctrl=Part('ctrl',cage,np.arange(9).reshape(-1,3)))
        r = control_audit.audit(parts,'ctrl',{'hand':{'mesh':'hand'}},1,1)
        self.assertEqual(r['control']['components'],3)
        self.assertEqual(r['surfaces']['hand']['vertices']['over'],0)
        self.assertEqual(r['surfaces']['hand']['centers']['over'],1)
        self.assertEqual(r['missing_bindings'],['hand'])
        self.assertNotIn('unused_vertices',r['control'])

    def test_coincident_surface_cannot_stand_in_for_a_valid_binding(self):
        p = Part('hand',np.eye(3),np.array([[0,1,2]]))
        with patch.object(control_audit.np,'load') as load:
            load.return_value.__enter__.return_value = dict(ix=np.array([[0],[1],[2]]),w=np.array([[1],[1],[0]]))
            r = control_audit.audit({'hand':p},'hand',{'hand':dict(mesh='hand',binding='mapping.npz')},.1)
        self.assertEqual(r['surfaces']['hand']['binding']['invalid_vertices'],1)
        self.assertEqual(r['control']['example_unused'],[2])


class Transfers(unittest.TestCase):
    def test_batch_does_not_run_next_step_after_missing_blink(self):
        from .__main__ import run
        from .session import Session
        assets = {'base':model(), 'new':model(), 'source':model(blink=.7)}
        def item(character, version):
            return dict(character=character,version=version,active=False,adapter='native',changed=[],files={},currentHead=None)
        job = [dict(op='studio_reconcile',character='demo',against='base',version='new',
                    take=[['source','face','morph']]),dict(op='schema')]
        with (patch.object(reconcile.reg,'selection',side_effect=item), patch.object(reconcile.reg,'status',side_effect=item),
              patch.object(reconcile.compare,'opened',side_effect=lambda i:nullcontext(assets[i['version']])),
              Session() as session, redirect_stdout(StringIO()) as buf):
            self.assertFalse(run(session,json.dumps(job)))
        result = json.loads(buf.getvalue())
        self.assertEqual(result['remaining'],1)
        self.assertEqual(result['state'],'fail')

    def test_blink_without_video_color_and_existing_shape(self):
        rules = reconcile.requests([['take','face','morph'], ['base','face','shape']])
        sources = {'take':model(texture=b'ink',blink=.7),'base':model()}
        result = reconcile.evaluate(model(),model(blink=.7),sources,rules)
        self.assertTrue(result['passed'])
        self.assertEqual([v['state'] for v in result['checks']],['adopted','already_present'])
        self.assertEqual(result['retest_expressions'],['face'])
        bad = reconcile.evaluate(model(),model(blink=.7,texture=b'ink'),sources,rules)
        self.assertFalse(bad['passed'])
        self.assertTrue(bad['unexpected']['face'][0].startswith('texture/'))

    def test_missing_diverged_and_unknown_channel(self):
        plan = reconcile.requests([['blink','face','morph']])
        for new, state in [(model(),'missing'),(model(blink=.5),'diverged')]:
            r = reconcile.evaluate(model(),new,{'blink':model(blink=.6)},plan)
            self.assertEqual(r['checks'][0]['state'], state)
            self.assertFalse(r['passed'])
        with self.assertRaises(ValueError):
            reconcile.evaluate(model(),model(),{'blink':model()},reconcile.requests([['blink','pin','morph']]))

    def test_guarded_switch_stops_before_writing(self):
        with (patch.object(registry,'status',return_value=dict(changed=[])),
              patch.object(registry,'active',return_value='from'),
              patch.object(reconcile,'reconcile',return_value=dict(passed=False,blockers=['unplanned'])),
              patch.object(registry.os,'replace') as write):
            with self.assertRaisesRegex(ValueError,'unplanned'):
                registry.activate('demo','to','from',take=[['blink','face','morph']])
            write.assert_not_called()


class Measurements(unittest.TestCase):
    def test_input_stall_does_not_imply_preview_stall_or_equal_physics(self):
        def case(read,mode='correct'):
            stats = dict(selection=dict(character='m',version='1'), meshContacts=mode,
                         workload=dict(kind='capture60',size=[1920,1080]),
                         encode=dict(frames=2,seconds=1.,cuts=[dict(first=1,frames=2,code='bend')],
                           physics=dict(mesh=dict(computed=2-read,reused=read),
                                        audit=dict(frames=2,checked=1,pairs=[dict(frame=2,peak=6)])),
                           capture=dict(submitted=2,presented=2,encoded=2,sent=2,profile=dict(
                             preview=dict(fps=60),rows=[dict(frame=1,inputGap=0,previewGap=0),
                                                        dict(frame=2,inputGap=61,previewGap=17)]))))
            info=evidence.summarize(stats)
            return evidence.signature(stats, info),info
        first,replay = case(0),case(2)
        self.assertEqual(first[1]['slow']['previewGap']['over25ms'],0)
        self.assertEqual(first[1]['slow']['inputGap']['over25ms'],1)
        self.assertEqual(first[1]['physics']['audit']['peakPairs'][0]['action'],'bend')
        self.assertTrue(evidence.comparison(first,replay)['sameRecordedLoad'])
        self.assertNotIn('exportTimeRatio',evidence.comparison(first,replay))
        self.assertFalse(evidence.comparison(first,case(0,'off'))['sameRecordedLoad'])

    def test_incomplete_trace_fails(self):
        with self.assertRaisesRegex(ValueError,'帧号'):
            evidence.summarize(dict(playback=dict(frames=2,rows=[dict(frame=1),dict(frame=3)])))
