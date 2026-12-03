"""Balanced three-source class-agnostic palm detector, validation-only checkpoint/threshold.

Previously trained MOPAD weights remain untouched. Disease classes are deliberately
collapsed: this model locates crowns, not disease or field-confirmed condition.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter
from random import Random

import numpy as np
from PIL import Image
import torch

from .compact import MultiScaleCrownNet, CompactDetector, loss, targets
from .dataset import ROOT, DATA, manifest, annotations
from .inference import fuse, Detection
from .train_coco_crowns import read_split, turn_batch
from .benchmark import operating_matches
from .registered_benchmark import point_matches, centers
from .survey import DETECT_WEIGHTS

DOMAINS=('mopad','trees','mendeley')
SIZE=320
CLASS=('palm_crown',)
MENDELEY=DATA/'external/mendeley_ganoderma_v2/Ganoderma_UAV_RGB_Dataset_v2'
WARM=ROOT/'results/deep_20261126/ganoderma_detector/detector.pth'


def dataset(split):
    from research.ganoderma_crowns import load_tiles
    man=manifest(DATA/'mopad_site2_val_manifest.json')
    m=[(DATA/'mopad_site2_val_images'/r['file_name'],list(annotations(r,man['categories'],(1024,1024)))) for r in man['samples'] if r['split']==split]
    t=[(x.path,[d for d,_ in x.regions]) for x in read_split(DATA/'roboflow_crowns_grouped_v1',split)]
    g=[(x.path,[d for d,_ in x.regions]) for x in load_tiles(MENDELEY,'validation' if split=='val' else split)]
    return {k:[(p,[replace(d,label=CLASS[0]) for d in ds]) for p,ds in rows] for k,rows in zip(DOMAINS,(m,t,g))}


def pack(rows,domain,augment=False):
    rgb=[];encoded=[];rng=Random(314)
    def add(im,ds):
        rgb.append(torch.from_numpy(np.array(im.resize((SIZE,SIZE),Image.Resampling.BILINEAR),dtype=np.uint8)).permute(2,0,1))
        encoded.append(targets(ds,*im.size,SIZE,CLASS))
    for p,ds in rows:
        with Image.open(p) as handle:im=handle.convert('RGB')
        add(im,ds)
        if augment and domain=='mopad':
            side=768;x=rng.randrange(im.width-side+1);y=rng.randrange(im.height-side+1)
            sub=[]
            for d in ds:
                cx,cy=d.center
                if x<=cx<x+side and y<=cy<y+side:
                    a,b,c,e=d.box;sub.append(replace(d,box=(max(0,a-x),max(0,b-y),min(side,c-x),min(side,e-y))))
            add(im.crop((x,y,x+side,y+side)),sub)
    return (torch.stack(rgb),*(torch.stack(x) for x in zip(*encoded,strict=True)))


def train(out,epochs,threads):
    torch.set_num_threads(threads);torch.manual_seed(42026);rng=Random(42026)
    train_rows=dataset('train');val_rows=dataset('val')
    print('Preparing balanced train / geographically grouped validation',flush=True)
    train_data={k:pack(v,k,True) for k,v in train_rows.items()}
    val_data={k:pack(v,k) for k,v in val_rows.items()}
    model=MultiScaleCrownNet(1).to(memory_format=torch.channels_last)
    model.load_state_dict(torch.load(WARM,weights_only=True,map_location='cpu')['weights']);optimizer=torch.optim.AdamW(model.parameters(),lr=.0007)
    scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optimizer,epochs,eta_min=.00008)
    best=float('inf');history=[];num=180;orders={k:list(range(len(v[0]))) for k,v in train_data.items()};positions={k:0 for k in DOMAINS}
    for order in orders.values():rng.shuffle(order)
    out.mkdir(parents=True,exist_ok=True)
    for epoch in range(1,epochs+1):
        t=perf_counter();model.train();total=0.;n=0;selected={}
        for k in DOMAINS:
            ids=[]
            while len(ids)<num:
                take=min(num-len(ids),len(orders[k])-positions[k]);ids+=orders[k][positions[k]:positions[k]+take];positions[k]+=take
                if positions[k]==len(orders[k]):rng.shuffle(orders[k]);positions[k]=0
            selected[k]=ids
        # Each mini-batch contains all domains (two images per domain) to reduce domain bias.
        for start in range(0,num,2):
            mixed=[torch.cat([train_data[k][i][selected[k][start:start+2]] for k in DOMAINS]) for i in range(4)]
            images,heat,boxes,labels=mixed;images=images.float()/255
            images,heat,boxes,labels=turn_batch(images,heat,boxes,labels,rng.randrange(4),rng.random()<.5)
            images=(images*rng.uniform(.82,1.18)).clamp_(0,1).contiguous(memory_format=torch.channels_last)
            optimizer.zero_grad(set_to_none=True);value=loss(model(images),heat,boxes,labels,torch.ones(1),.15)
            value.backward();optimizer.step();total+=float(value.detach())*len(images);n+=len(images)
        scheduler.step();model.eval();vals={}
        with torch.inference_mode():
            for k,data in val_data.items():
                accum=0.
                for start in range(0,len(data[0]),8):
                    images,heat,boxes,labels=[x[start:start+8] for x in data]
                    value=loss(model((images.float()/255).contiguous(memory_format=torch.channels_last)),heat,boxes,labels,torch.ones(1),.15)
                    accum+=float(value)*len(images)
                vals[k]=accum/len(data[0])
        mean=float(np.mean(list(vals.values())));record={'epoch':epoch,'train_loss':total/n,'validation_by_domain':vals,'macro_val_loss':mean,'seconds':round(perf_counter()-t,2)};history.append(record)
        if mean<best:
            best=mean;torch.save({'weights':model.state_dict(),'class_names':list(CLASS),'input_size':SIZE,'epoch':epoch},out/'best.pth')
        (out/'training.json').write_text(json.dumps({'seed':42026,'sample_per_domain_per_epoch':num,'train_images':{k:len(v) for k,v in train_rows.items()},'val_images':{k:len(v) for k,v in val_rows.items()},'warm_start':str(WARM),'history':history},indent=2),encoding='utf8');print(json.dumps(record),flush=True)


def score(rows,cutoff):
    tp=fp=fn=ptp=0;bias=mae=0
    for refs,proposals in rows:
        pred=[d for d in proposals if d.score>=cutoff];a,b,c=operating_matches(refs,pred);tp+=a;fp+=b;fn+=c
        bias+=len(pred)-len(refs);mae+=abs(len(pred)-len(refs))
        # Fixed per-image point tolerance based on reference median crown width.
        if refs:
            radius=.25*float(np.median([min(d.box[2]-d.box[0],d.box[3]-d.box[1]) for d in refs]));matched,_=point_matches(centers(refs),centers(pred),radius);ptp+=len(matched)
    return {'images':len(rows),'reference':tp+fn,'predicted':tp+fp,'tp50':tp,'fp50':fp,'fn50':fn,'precision50':tp/max(1,tp+fp),'recall50':tp/max(1,tp+fn),'f1_50':2*tp/max(1,2*tp+fp+fn),'point_recall':ptp/max(1,tp+fn),'point_precision':ptp/max(1,tp+fp),'count_mae':mae/len(rows),'count_bias':bias}


def infer(rows,model):
    output=[]
    for path,refs in rows:
        with Image.open(path) as im:proposals=fuse(model.predict(im.convert('RGB'),1024),center_ratio=0)
        output.append((refs,proposals))
    return output


def evaluate(out,split):
    torch.set_num_threads(4);rows=dataset(split);general=CompactDetector(out/'best.pth');base=CompactDetector(DETECT_WEIGHTS)
    results={k:{'general':infer(v,general),'legacy':infer(v,base)} for k,v in rows.items()}
    baseline={k:score(v['legacy'],.40) for k,v in results.items()}
    if split=='val':
        sweep=[]
        for t in (.20,.25,.30,.35,.40,.45,.50,.55,.60,.65):
            scores={k:score(v['general'],t) for k,v in results.items()};sweep.append({'threshold':t,'domains':scores,'macro_f1':float(np.mean([v['f1_50'] for v in scores.values()])),'macro_recall':float(np.mean([v['recall50'] for v in scores.values()]))})
        chosen=max(sweep,key=lambda r:(r['macro_f1'],r['macro_recall']));doc={'baseline':baseline,'selected':chosen,'sweep':sweep,'model':general.version}
    else:
        t=json.loads((out/'val.json').read_text())['selected']['threshold'];doc={'baseline':baseline,'selected':{'threshold':t,'domains':{k:score(v['general'],t) for k,v in results.items()}},'model':general.version}
    (out/f'{split}.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print(json.dumps({'baseline':doc['baseline'],'selected':doc['selected']},indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--epochs',type=int,default=7);p.add_argument('--threads',type=int,default=4);p.add_argument('--phase',choices=['train','val','test'],required=True);a=p.parse_args()
    if a.phase=='train':train(a.output,a.epochs,a.threads)
    else:evaluate(a.output,a.phase)
