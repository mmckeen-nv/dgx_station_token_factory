import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from manufacturing_mesh_history import superseded_mesh_paths, unindex_superseded


class MeshHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'freecad').mkdir()
        studio = self.root / 'manufacturing-studio'
        studio.mkdir()
        self.args = ('windows-05','job-000000',self.root)
        for version in range(1,8):
            for part in (['part'] if version == 7 else ['part','core','cavity']):
                (self.root / self.path(version,part)).write_text('mesh')
        (studio / 'index.html').write_text('viewer reads models.json')
        (studio / 'models.json').write_text(json.dumps([{'path':'../'+self.path(2)}]))
        self.manifest = self.root / 'artifact-manifest.json'
        self.manifest.write_text(json.dumps({'entrypoint':'manufacturing-studio/index.html','artifacts':[{'path':self.path(3)}]}))
        (self.root/'freecad/phone_case_tooling_v1.FCStd').write_text('source')

    def path(self,version,part='part'):
        return f'freecad/phone_case_tooling_v{version}_{part}.stl'

    def test_only_unreferenced_complete_old_versions(self):
        self.assertEqual(superseded_mesh_paths(*self.args),{self.path(1,c) for c in ('part','core','cavity')})
        self.assertFalse(superseded_mesh_paths('windows-04','job-000000',self.root))
        self.manifest.write_text('unfinished')
        self.assertFalse(superseded_mesh_paths(*self.args))

    def test_prune_only_scoped_index(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table current_artifacts(worker text,task text,path text)')
        rows=[('windows-05','job-000000',self.path(1)),('windows-05','job-000000','freecad/phone_case_tooling_v1.FCStd'),('windows-04','job-000000',self.path(1))]
        db.executemany('insert into current_artifacts values(?,?,?)',rows)
        unindex_superseded(db,*self.args[:2],{self.path(1),'freecad/phone_case_tooling_v1.FCStd'})
        self.assertEqual(db.execute('select * from current_artifacts').fetchall(),rows[1:])
        self.assertTrue((self.root/self.path(1)).is_file())


if __name__=='__main__':unittest.main()
