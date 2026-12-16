"""The real CAD of job 881309 (sample/real_cad_881309, not in git) landing in the project."""
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from roomplan.storage import load_project, save_project
from test_demo_project import ACCEPT_M, ROOT, SAMPLE, app_placement, tool, to_project

CAD=SAMPLE/'real_cad_881309'
VOCAB={'shelf':'bookshelf','trash can':'garbagebin','kitchen counter':'counter'}

class RealCadTests(unittest.TestCase):
    def test_real_cad_881309(self):
        if not (CAD/'cad_objects.json').is_file():
            if os.environ.get('DEMO_REQUIRE_SAMPLE'): self.fail('sample/real_cad_881309 отсутствует')
            self.skipTest('нет sample/real_cad_881309')
        project,report=tool().build(SAMPLE/'result.json',CAD,SAMPLE/'video_ls1280_fps30.mp4','https://example.com/room','Демо',SAMPLE/'cloud.ply')
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'ROOMPLAN_DATA_DIR':tmp}):
            p,_=load_project(base64.b64encode(save_project(project)).decode())
        cad={o['idx']:o for o in json.loads((CAD/'cad_objects.json').read_text(encoding='utf-8'))['objects']}
        result={o['id']:o for o in json.loads((SAMPLE/'result.json').read_text(encoding='utf-8'))['objects']}
        placed=[o for o in p['objects'] if o.get('assetId')]
        al=p['provenance']['alignment'];got=app_placement(p);worst=0.;mismatches=[]
        self.assertEqual(len({o['cad']['idx'] for o in placed}),len(placed),'one project object per CAD object')
        for o in placed:
            item=cad[o['cad']['idx']];want=VOCAB.get(item['category'].strip().lower(),item['category'].strip().lower())
            model=np.array(got[o['id']]['model']);world=(np.array(item['T'])@np.c_[model,np.ones(len(model))].T).T[:,:3]
            worst=max(worst,float(np.linalg.norm(np.array(got[o['id']]['placed'])-to_project(al,world),axis=1).max()))
            if o['cad'].get('added'): continue
            pair=result.get(o['detection'].get('sourceId'))
            if pair is None or pair['class']!=want: mismatches.append((o['cad']['idx'],item['category'],None if pair is None else pair['class']));continue
            c=np.array(item['T'])@np.append((np.array(got[o['id']]['model']).min(0)+np.array(got[o['id']]['model']).max(0))/2,1.)
            self.assertLessEqual(float(np.hypot(*(c[:2]-np.array(pair['center'][:2])))),.5,f'object {o["cad"]["idx"]} far from its pair')
        self.assertEqual(mismatches,[],f'class mismatch: {mismatches}')
        self.assertLessEqual(worst,ACCEPT_M,f'placement error {worst:.4f} m')
        self.assertGreaterEqual(len(placed),18,f'models placed: {len(placed)}; report {report["refused"]}')
        print(f'REAL_CAD models={len(placed)} worst_mm={worst*1000:.3f} refused={len(report["refused"])} added={report["added"]} belowFloor={report["belowFloor"]}')

if __name__=='__main__': unittest.main()
