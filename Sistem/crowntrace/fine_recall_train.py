"""P2/stride-4 palm data experiment; preserve the previous operating point unless qualified."""
import argparse
import json
from pathlib import Path
from time import perf_counter
import random

import torch
from torch.utils.data import DataLoader

from .compact import FineCrownNet,CompactDetector,loss
from .dataset import DATA,ROOT,manifest,audit
from .inference import LABELS
from .train import PilotDataset
from .recall import Pass,scan_pass
from .recall_benchmark import build,evaluate
from .registered_benchmark import Frame


def fit(out,epochs):
    torch.set_num_threads(4);torch.manual_seed(1232911);random.seed(1232911)
    data=manifest(DATA/'mopad_site2_val_manifest.json');images=DATA/'mopad_site2_val_images';statistics=audit(data,images)['counts']['train'];weights=torch.tensor([max(1,statistics[k])**-.5 for k in LABELS]);weights/=weights.mean()
    model=FineCrownNet().to(memory_format=torch.channels_last);state=torch.load(ROOT/'results/multiscale_train/best.pth',weights_only=True,map_location='cpu');model.backbone.load_state_dict({k.removeprefix('backbone.'):v for k,v in state.items() if k.startswith('backbone.')})
    optim=torch.optim.AdamW([{'params':model.backbone.parameters(),'lr':.0005},{'params':[p for key,p in model.named_parameters() if not key.startswith('backbone.')],'lr':.0015}]);scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optim,epochs,eta_min=.00005)
    train=DataLoader(PilotDataset(data,'train',images,416,True,stride=4),batch_size=6,shuffle=True);_,pixels,refs=build('val');h,w=pixels.shape[:2]
    p=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'));prior=p['selected']['metrics'];history=[];best=None;out.mkdir(parents=True,exist_ok=True)
    for ep in range(1,epochs+1):
        started=perf_counter();model.train();total=n=0
        for x,heat,box,y in train:
            optim.zero_grad(set_to_none=True);value=loss(model(x.contiguous(memory_format=torch.channels_last)),heat,box,y,weights,.20);value.backward();optim.step();total+=float(value.detach())*len(x);n+=len(x)
        scheduler.step();record={'epoch':ep,'train_loss':total/n,'seconds':round(perf_counter()-started,2)}
        if ep%2==0 or ep==epochs:
            ckpt=out/f'epoch_{ep}.pth';torch.save(model.state_dict(),ckpt);raw,tiles=scan_pass(Frame(pixels),(w,h),CompactDetector(ckpt),Pass('fine',1024),.10);cache={'scans':{'fine':(raw,tiles,0.)},'selected':{}};results=[]
            for threshold in (.15,.20,.25,.30,.35,.40,.45,.50):
                r,_,_=evaluate({'kind':'single','passes':['fine'],'threshold':threshold},cache,refs,pixels,p['radius_px'],p['small_cut_px2']);r['epoch']=ep;results.append(r)
            for r in results:
                m=r['metrics'];eligible=m['precision']>=p['baseline']['metrics']['precision']-.02 and m['f1']>=prior['f1'] and m['recall']>=prior['recall']-.005 and m['small_recall']>=prior['small_recall']+.005
                if eligible and (best is None or (m['small_recall'],m['recall'],m['f1'])>(best['metrics']['small_recall'],best['metrics']['recall'],best['metrics']['f1'])):best=r;torch.save(model.state_dict(),out/'best.pth')
            record['validation']=results;strong=max(results,key=lambda x:x['metrics']['f1']);print('epoch',ep,'best F1',strong['metrics']['f1'],'small recall',strong['metrics']['small_recall'],'qualified',bool(best),flush=True)
        else:print('epoch',ep,'loss',round(total/n,4),flush=True)
        history.append(record);(out/'validation.json').write_text(json.dumps({'model':'FineCrownNet stride4','trained_only':'MOPAD train group, backbone warm start from multiscale','protocol':'validation small recall +0.5pp, overall recall within 0.5pp and F1 no drop; frozen one checkpoint','previous':prior,'selected':best,'history':history},indent=2),encoding='utf8')


def test(out):
    chosen=json.loads((out/'validation.json').read_text(encoding='utf8'))['selected']
    if chosen is None:print('No validation-qualified P2 candidate; preserve previous model.');return
    torch.set_num_threads(4);_,pixels,refs=build('test');h,w=pixels.shape[:2];p=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'));raw,tiles=scan_pass(Frame(pixels),(w,h),CompactDetector(out/'best.pth'),Pass('fine',1024),.10);cache={'scans':{'fine':(raw,tiles,0.)},'selected':{}};r,_,_=evaluate(chosen['config'],cache,refs,pixels,p['radius_px'],p['small_cut_px2']);old=json.loads((ROOT/'results/recall_20261129/test.json').read_text(encoding='utf8'))['results']['selected']['metrics'];m=r['metrics'];promote=m['recall']>=old['recall'] and m['small_recall']>=old['small_recall'] and m['f1']>=old['f1'];record={'candidate':r,'previous':old,'promote':promote};(out/'test.json').write_text(json.dumps(record,indent=2),encoding='utf8');print(json.dumps(record),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('train','test'),required=True);p.add_argument('--epochs',type=int,default=10);a=p.parse_args();fit(a.output,a.epochs) if a.phase=='train' else test(a.output)
