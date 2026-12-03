"""Small-crown weighted fine tuning; freeze one candidate from validation only."""
import argparse
import json
import random
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from torch.nn import functional as F
from torch.utils.data import DataLoader

from .compact import MultiScaleCrownNet, CompactDetector, loss
from .dataset import DATA,ROOT,manifest,audit
from .inference import LABELS
from .train import PilotDataset
from .recall_benchmark import build,evaluate
from .recall import Pass,scan_pass
from .registered_benchmark import Frame


def fit(out,epochs=6,threads=4):
    torch.set_num_threads(threads);torch.manual_seed(9026);random.seed(9026)
    data=manifest(DATA/'mopad_site2_val_manifest.json');images=DATA/'mopad_site2_val_images'
    counts=audit(data,images)['counts']['train'];weights=torch.tensor([max(1,counts[k])**-.5 for k in LABELS]);weights/=weights.mean()
    model=MultiScaleCrownNet();model.load_state_dict(torch.load(ROOT/'results/multiscale_train/best.pth',map_location='cpu',weights_only=True));optimizer=torch.optim.AdamW(model.parameters(),lr=.00035)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,epochs,eta_min=.000035)
    loader=DataLoader(PilotDataset(data,'train',images,416,True),batch_size=6,shuffle=True)
    _,pixels,refs=build('val');h,w=pixels.shape[:2]
    report=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'));previous=report['selected']['metrics'];minimum=report['baseline']['metrics']['precision']-.02
    history=[];selected=None;out.mkdir(parents=True,exist_ok=True)
    spec=Pass('smallfit',1024)
    for epoch in range(1,epochs+1):
        start=perf_counter();model.train();total=0;n=0
        for images_t,heat,boxes,labels in loader:
            optimizer.zero_grad(set_to_none=True);pred=model(images_t)
            value=loss(pred,heat,boxes,labels,weights,.15)
            # Upweight only real annotated small positive locations; never pseudo-label gaps.
            positive=heat>0;area=(boxes[:,2]+boxes[:,3]).exp()
            if positive.any():
                cutoff=torch.quantile(area[positive],.35);small=positive & (area<=cutoff)
                logit=pred[:,0][small];p=logit.sigmoid()
                if logit.numel():value=value+.75*(F.softplus(-logit)*(1-p).square()).sum()/positive.sum()
            value.backward();optimizer.step();total+=float(value.detach())*len(images_t);n+=len(images_t)
        scheduler.step();path=out/f'epoch_{epoch}.pth';torch.save(model.state_dict(),path)
        detector=CompactDetector(path);raw,tiles=scan_pass(Frame(pixels),(w,h),detector,spec)
        cache={'scans':{'smallfit':(raw,tiles,0.)},'selected':{}};candidates=[]
        for t in (.30,.35,.40,.45,.50):
            rec,_,_=evaluate({'kind':'single','passes':['smallfit'],'threshold':t},cache,refs,pixels,report['radius_px'],report['small_cut_px2']);rec['epoch']=epoch;candidates.append(rec)
        valid=[r for r in candidates if r['metrics']['precision']>=minimum and r['metrics']['f1']>=previous['f1'] and r['metrics']['recall']>=previous['recall'] and r['metrics']['small_recall']>=previous['small_recall']]
        for r in valid:
            if selected is None or (r['metrics']['recall'],r['metrics']['small_recall'],r['metrics']['f1'])>(selected['metrics']['recall'],selected['metrics']['small_recall'],selected['metrics']['f1']):
                selected=r;torch.save(model.state_dict(),out/'best.pth')
        row={'epoch':epoch,'train_loss':total/n,'seconds':round(perf_counter()-start,2),'validation':candidates};history.append(row)
        (out/'validation.json').write_text(json.dumps({'protocol':'MOPAD train only; promotion requires validation recall, small recall, F1 >= frozen prior; precision gate unchanged','previous':previous,'selected':selected,'history':history},indent=2),encoding='utf8')
        best=max(candidates,key=lambda c:c['metrics']['f1']);print('epoch',epoch,'loss',round(total/n,4),'best F1',best['metrics']['f1'],'recall',best['metrics']['recall'],'eligible',len(valid),flush=True)


def test(out):
    v=json.loads((out/'validation.json').read_text(encoding='utf8'));candidate=v['selected']
    if candidate is None:print('No validation-qualified model; early stop before test');return
    torch.set_num_threads(4);group,pixels,refs=build('test');h,w=pixels.shape[:2]
    p=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'))
    raw,tiles=scan_pass(Frame(pixels),(w,h),CompactDetector(out/'best.pth'),Pass('smallfit',1024));cache={'scans':{'smallfit':(raw,tiles,0)},'selected':{}}
    result,_,_=evaluate(candidate['config'],cache,refs,pixels,p['radius_px'],p['small_cut_px2'])
    prior=json.loads((ROOT/'results/recall_20261129/test.json').read_text(encoding='utf8'))['results']['selected']['metrics']
    m=result['metrics'];promote=m['recall']>=prior['recall'] and m['f1']>=prior['f1'] and m['small_recall']>=prior['small_recall']
    doc={'group':group,'previous':prior,'candidate':result,'promote':promote};(out/'test.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print(json.dumps(doc),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('train','test'),required=True);p.add_argument('--epochs',type=int,default=6);a=p.parse_args()
    fit(a.output,a.epochs) if a.phase=='train' else test(a.output)
