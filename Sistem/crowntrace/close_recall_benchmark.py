"""Calibrate close-range specialist input resolution and recall cutoff on official validation."""
import argparse
import json
from pathlib import Path

import torch

from .compact import CompactDetector
from .dataset import ROOT
from .general_recall import dataset,infer,score

SOURCE=ROOT/'results/deep_20261126/ganoderma_detector/detector.pth'


def fit(out):
    torch.set_num_threads(4);rows=dataset('val')['mendeley'];det=CompactDetector(SOURCE);base=score(infer(rows,det),.35);records=[]
    for size in (192,256,320,384,416):
        det.input_size=size;pred=infer(rows,det)
        for t in (.15,.20,.25,.30,.35,.40,.45,.50):
            m=score(pred,t);records.append({'size':size,'threshold':t,'metrics':m,'qualified':m['precision50']>=base['precision50']-.02 and m['f1_50']>=base['f1_50']})
        print('calibrated',size,flush=True)
    selected=max([r for r in records if r['qualified']],key=lambda r:(r['metrics']['recall50'],r['metrics']['f1_50'],r['metrics']['point_recall']));out.mkdir(parents=True,exist_ok=True);doc={'baseline':base,'selected':selected,'all':records};(out/'val.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print('FROZEN',json.dumps(selected),flush=True)


def heldout(out):
    torch.set_num_threads(4);val=json.loads((out/'val.json').read_text(encoding='utf8'));c=val['selected'];rows=dataset('test')['mendeley'];det=CompactDetector(SOURCE);base=score(infer(rows,det),.35);det.input_size=c['size'];m=score(infer(rows,det),c['threshold']);promote=m['recall50']>=base['recall50'] and m['f1_50']>=base['f1_50'] and m['point_recall']>=base['point_recall']
    doc={'legacy':base,'candidate':m,'config':{'size':c['size'],'threshold':c['threshold']},'promote':promote};(out/'test.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print(json.dumps(doc),flush=True)
    if promote:
        ckpt=torch.load(SOURCE,weights_only=True);ckpt['input_size']=c['size'];torch.save(ckpt,out/'deployed.pth')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('val','test'),required=True);a=p.parse_args();fit(a.output) if a.phase=='val' else heldout(a.output)
