"""Learn a hard-negative visual verifier, then calibrate recovery on validation."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image
import torch
from torch.nn import functional as F

from .dataset import ROOT
from .compact import CompactDetector
from .recall import Pass,scan_pass
from .recall_benchmark import build
from .registered_benchmark import Frame,centers,measure,near_seam
from .benchmark import iou_matrix
from .crown_verifier import CrownVerifier,patches,verify,recover


def prepare(split):
    group,pixels,refs=build(split);h,w=pixels.shape[:2]
    raw,tiles=scan_pass(Frame(pixels),(w,h),CompactDetector(ROOT/'results/multiscale_train/best.pth'),Pass('multi',1024),.10)
    image=Image.fromarray(pixels[:,:,:3]);return group,pixels,image,refs,raw,tiles


def labelled(image,refs,raw,radius):
    # Use directly annotated centers and box overlap. Near-but-ambiguous candidates
    # are excluded from classifier training, rather than treated as negatives.
    kept=[];ys=[];ref=centers(refs)
    for start in range(0,len(raw),128):
        values=raw[start:start+128];points=centers(values);d2=np.square(points[:,None,:]-ref[None,:,:]).sum(2);nearest=d2.argmin(1)
        iou=iou_matrix(values,refs);overlap=iou[np.arange(len(values)),nearest]
        positive=(d2.min(1)<=radius**2)&(overlap>=.15)
        negative=(d2.min(1)>(1.35*radius)**2)&(iou.max(1)<.15)
        for d,pos,neg in zip(values,positive,negative):
            if pos or neg:kept.append(d);ys.append(float(pos))
    x,m=patches(image,kept);y=torch.tensor(ys);return x,m,y


def metric(refs,pixels,pred,radius,small_cut):
    ref=centers(refs);h,w=pixels.shape[:2];m,pairs=measure(ref,centers(pred),radius,near_seam(ref,w,h))
    small=[i for i,d in enumerate(refs) if (d.box[2]-d.box[0])*(d.box[3]-d.box[1])<=small_cut]
    m['small_recall']=sum(i in pairs for i in small)/max(1,len(small));return m


def train(out):
    torch.set_num_threads(4);torch.manual_seed(9182);rng=torch.Generator().manual_seed(9182)
    prior=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'));radius=prior['radius_px'];small=prior['small_cut_px2']
    tr=prepare('train');va=prepare('val');x,m,y=labelled(tr[2],tr[3],tr[4],radius);vx,vm,vy=labelled(va[2],va[3],va[4],radius)
    print('train visual patches',len(x),'positives',int(y.sum()),'validation',len(vx),'positives',int(vy.sum()),flush=True)
    model=CrownVerifier();optimizer=torch.optim.AdamW(model.parameters(),lr=.002);best=float('inf');history=[];out.mkdir(parents=True,exist_ok=True)
    posweight=(len(y)-y.sum())/y.sum().clamp(min=1);vweight=(len(vy)-vy.sum())/vy.sum().clamp(min=1)
    for ep in range(1,9):
        started=perf_counter();model.train();indices=torch.randperm(len(x),generator=rng);total=0.
        for start in range(0,len(indices),96):
            ids=indices[start:start+96];batch=x[ids].float()/255
            if ep%2:batch=batch.flip(-1)
            optimizer.zero_grad();value=F.binary_cross_entropy_with_logits(model(batch,m[ids]),y[ids],pos_weight=posweight);value.backward();optimizer.step();total+=float(value.detach())*len(ids)
        model.eval();accum=0.
        with torch.inference_mode():
            for start in range(0,len(vx),192):
                t=slice(start,start+192);value=F.binary_cross_entropy_with_logits(model(vx[t].float()/255,vm[t]),vy[t],pos_weight=vweight);accum+=float(value)*len(vx[t])
        val=accum/len(vx);history.append({'epoch':ep,'loss':total/len(x),'val_loss':val,'seconds':round(perf_counter()-started,2)})
        if val<best:best=val;torch.save(model.state_dict(),out/'best.pth')
        print('epoch',ep,'val loss',round(val,4),flush=True)
    model.load_state_dict(torch.load(out/'best.pth',weights_only=True));model.eval()
    quality=dict(zip(va[4],verify(model,va[2],va[4]),strict=True));records=[];old=prior['selected']['metrics']
    for anchor in (.35,.40,.45):
        for minimum in (.15,.20,.25,.30):
            if minimum>=anchor:continue
            for verification in (.50,.65,.80,.90):
                cfg={'anchor':anchor,'minimum':minimum,'verification':verification};pred=recover(va[4],va[5],quality,**cfg);met=metric(va[3],va[1],pred,radius,small);records.append({'config':cfg,'metrics':met})
    eligible=[r for r in records if r['metrics']['precision']>=prior['baseline']['metrics']['precision']-.02 and r['metrics']['f1']>=old['f1'] and r['metrics']['recall']>=old['recall'] and r['metrics']['small_recall']>=old['small_recall']]
    best=max(eligible,key=lambda r:(r['metrics']['recall'],r['metrics']['small_recall'],r['metrics']['f1'])) if eligible else None
    result={'protocol':'trained only MOPAD train candidate crops; threshold calibration val; frozen test promotion gate','train_patches':len(x),'train_positives':int(y.sum()),'val_patches':len(vx),'history':history,'previous':old,'selected':best,'all':records}
    (out/'validation.json').write_text(json.dumps(result,indent=2),encoding='utf8');print('FROZEN',best,flush=True)


def test(out):
    v=json.loads((out/'validation.json').read_text(encoding='utf8'));c=v['selected']
    if c is None:print('No candidate passed validation; no test evaluation.');return
    torch.set_num_threads(4);prior=json.loads((ROOT/'results/recall_20261129/validation.json').read_text(encoding='utf8'));t=prepare('test');model=CrownVerifier();model.load_state_dict(torch.load(out/'best.pth',weights_only=True));model.eval()
    quality=dict(zip(t[4],verify(model,t[2],t[4]),strict=True));pred=recover(t[4],t[5],quality,**c['config']);m=metric(t[3],t[1],pred,prior['radius_px'],prior['small_cut_px2']);old=json.loads((ROOT/'results/recall_20261129/test.json').read_text(encoding='utf8'))['results']['selected']['metrics']
    promote=m['recall']>=old['recall'] and m['small_recall']>=old['small_recall'] and m['f1']>=old['f1']
    result={'config':c['config'],'previous':old,'metrics':m,'promote':promote};(out/'test.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('train','test'),required=True);a=p.parse_args();train(a.output) if a.phase=='train' else test(a.output)
