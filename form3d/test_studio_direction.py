"""Exercise the same cross-process save path used by Studio and arrange.mjs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class DirectionTests(unittest.TestCase):
    def test_old_plans_and_concurrent_edits(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            notes = root / "take.acting.json"
            notes.write_text('{"lines":["旧版"]}', encoding="utf-8")
            files = [root / "take.face.json", root / "take.wav"]
            for file in files:
                file.write_bytes(b"original")
            script = """
              import {fileVersion,commitDirection} from './direction-store.mjs';
              import assert from 'node:assert/strict';
              import {appendFileSync} from 'node:fs';
              const [notes,...inputs]=process.argv.slice(1);
              const previous=[...inputs.map(fileVersion),fileVersion(notes),''];
              const save=(expected,line)=>commitDirection(process.env,{notes,inputs},expected,{lines:[line]});
              const current=save(previous,'first');
              assert.equal(current[2],fileVersion(notes));
              assert.ok(current[3]);
              assert.throws(()=>save(previous,'conflict'),/已更新/);
              const next=save(current,'新编排');
              assert.notEqual(next[3],current[3]);
              appendFileSync(inputs[1],'updated');
              assert.throws(()=>save(next,'stale take'),/已更新/);
            """
            subprocess.run(["node", "--input-type=module", "-e", script, notes, *files],
                           cwd=Path(__file__).parent / "studio", check=True,
                           env=dict(os.environ, FORM3D_PYTHON=sys.executable))
            self.assertEqual(json.loads(notes.read_text(encoding="utf-8"))["lines"], ["新编排"])
            self.assertFalse(notes.with_suffix(".pending").exists())
