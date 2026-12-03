"""Four-domain general detector with real-box mosaic augmentation for tiny crowns."""
import argparse
from dataclasses import replace
from pathlib import Path
from random import Random
from time import perf_counter
import json

import numpy as np
from PIL import Image
import torch

from .compact import MultiScaleCrownNet,CompactDetector,loss,targets
from .dataset import ROOT
from .train_coco_crowns import turn_batch
from .scale_router_benchmark import source_rows,DOMAINS
from .general_recall import score,infer,CLASS
from .survey import DETECT_WEIGHTS

SIZE=416
WARM=ROOT/'results/general_recall_20261129/best.pth'


def pack(rows,domain,augment):
    rng=Random(29112026);images=[];encoded=[];mopad=[]
    def add(im,boxes):
        # Retain native reference geometry before network resizing.
        boxes=[replace(d,label=CLASS[0]) for d in boxes]
        images.append(torch.from_numpy(np.array(im.resize((SIZE,SIZE),Image.Resampling.BILINEAR),dtype=np.uint8)).permute(2,0,1));encoded.append(targets(boxes,*im.size,SIZE,CLASS))
    for p,boxes in rows:
        with Image.open(p) as f:im=f.convert('RGB')
        add(im,boxes)
        if augment and domain=='mopad':
            # Two complementary scales: a zoom-in real crop and a zoom-out
            # mosaic of four training photos with all boxes transformed.
            mopad.append((im.resize((SIZE//2,SIZE//2),Image.Resampling.BILINEAR),boxes,im.size))
            side=768;x=rng.randrange(im.width-side+1);y=rng.randrange(im.height-side+1);sub=[]
            for d in boxes:
                cx,cy=d.center; a,b,c,e=d.box
                if x<=cx<x+side and y<=cy<y+side:sub.append(replace(d,box=(max(0,a-x),max(0,b-y),min(side,c-x),min(side,e-y))))
            add(im.crop((x,y,x+side,y+side)),sub)
    for _ in range(len(mopad)):
        canvas=Image.new('RGB',(SIZE,SIZE));combined=[]
        for i,(im,boxes,(w,h)) in enumerate(rng.sample(mopad,4)):
            dx=(i%2)*(SIZE//2);dy=(i//2)*(SIZE//2);canvas.paste(im,(dx,dy));sx=(SIZE//2)/w;sy=(SIZE//2)/h
            for d in boxes:
                a,b,c,e=d.box;combined.append(replace(d,box=(dx+a*sx,dy+b*sy,dx+c*sx,dy+e*sy)))
        add(canvas,combined)
    return (torch.stack(images),*(torch.stack(v) for v in zip(*encoded,strict=True)))


def train(out,epochs):
    torch.set_num_threads(4);torch.manual_seed(29112026);rng=Random(29112026);train_rows=source_rows('train');val_rows=source_rows('val')
    print('Packing four datasets and small-crown training mosaics',flush=True);training={k:pack(v,k,True) for k,v in train_rows.items()};validation={k:pack(v,k,False) for k,v in val_rows.items()}
    model=MultiScaleCrownNet(1).to(memory_format=torch.channels_last);model.load_state_dict(torch.load(WARM,weights_only=True,map_location='cpu')['weights']);optim=torch.optim.AdamW(model.parameters(),lr=.0006);scheduler=torch.optim.lr_scheduler.CosineAnnealingLR(optim,epochs,eta_min=.00005)
    orders={k:list(range(len(v[0]))) for k,v in training.items()};cursor={k:0 for k in DOMAINS};num=180
    for v in orders.values():rng.shuffle(v)
    history=[];best=float('inf');out.mkdir(parents=True,exist_ok=True)
    for ep in range(1,epochs+1):
        start=perf_counter();model.train();chosen={};total=n=0
        for k in DOMAINS:
            amount=[]
            while len(amount)<num:
                take=min(num-len(amount),len(orders[k])-cursor[k]);amount+=orders[k][cursor[k]:cursor[k]+take];cursor[k]+=take
                if cursor[k]==len(orders[k]):rng.shuffle(orders[k]);cursor[k]=0
            chosen[k]=amount
        for start_row in range(0,num,2):
            image,heat,box,lab=[torch.cat([training[k][j][chosen[k][start_row:start_row+2]] for k in DOMAINS]) for j in range(4)]
            image,heat,box,lab=turn_batch(image.float()/255,heat,box,lab,rng.randrange(4),rng.random()<.5);image=(image*rng.uniform(.82,1.18)).clamp(0,1).contiguous(memory_format=torch.channels_last)
            optim.zero_grad(set_to_none=True);v=loss(model(image),heat,box,lab,torch.ones(1),.25);v.backward();optim.step();total+=float(v.detach())*len(image);n+=len(image)
        scheduler.step();model.eval();vals={}
        with torch.inference_mode():
            for k,ds in validation.items():
                running=0.
                for j in range(0,len(ds[0]),8):
                    im,heat,box,lab=[x[j:j+8] for x in ds];v=loss(model((im.float()/255).contiguous(memory_format=torch.channels_last)),heat,box,lab,torch.ones(1),.25);running+=float(v)*len(im)
                vals[k]=running/len(ds[0])
        macro=float(np.mean(list(vals.values())));row={'epoch':ep,'train_loss':total/n,'macro_val_loss':macro,'domains':vals,'seconds':round(perf_counter()-start,2)};history.append(row)
        if macro<best:best=macro;torch.save({'weights':model.state_dict(),'class_names':list(CLASS),'input_size':SIZE,'epoch':ep},out/'best.pth')
        (out/'training.json').write_text(json.dumps({'source_train_counts':{k:len(v) for k,v in train_rows.items()},'augmented_samples':{k:len(v[0]) for k,v in training.items()},'source_val_counts':{k:len(v) for k,v in val_rows.items()},'seed':29112026,'history':history,'warm_start':str(WARM)},indent=2),encoding='utf8');print(json.dumps(row),flush=True)


def calibration(out):
    torch.set_num_threads(4);rows=source_rows('val');base=CompactDetector(DETECT_WEIGHTS);legacy={k:score(infer(v,base),.4) for k,v in rows.items()};model=CompactDetector(out/'best.pth');records=[]
    for size in (320,416,512,640):
        model.input_size=size;pred={k:infer(v,model) for k,v in rows.items()}
        for t in (.20,.25,.30,.35,.40,.45,.50):
            vals={k:score(v,t) for k,v in pred.items()};m=vals['mopad'];old=legacy['mopad'];eligible=m['point_recall']>=old['point_recall']-.015 and m['f1_50']>=old['f1_50']-.015 and all(vals[k]['f1_50']>.3 for k in DOMAINS[1:]);records.append({'size':size,'threshold':t,'domains':vals,'macro_f1':float(np.mean([v['f1_50'] for v in vals.values()])),'eligible':eligible})
        print('calibrated resolution',size,flush=True)
    chosen=max([r for r in records if r['eligible']] or records,key=lambda r:r['macro_f1']);doc={'legacy':legacy,'selected':chosen,'all':records};(out/'val.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print('FROZEN',json.dumps(chosen),flush=True)


def heldout(out):
    torch.set_num_threads(4);val=json.loads((out/'val.json').read_text(encoding='utf8'));c=val['selected'];model=CompactDetector(out/'best.pth');model.input_size=c['size'];rows=source_rows('test');base=CompactDetector(DETECT_WEIGHTS)
    old={k:score(infer(v,base),.4) for k,v in rows.items()};new={k:score(infer(v,model),c['threshold']) for k,v in rows.items()};a,b=old['mopad'],new['mopad'];promote=c['eligible'] and b['point_recall']>=a['point_recall'] and b['f1_50']>=a['f1_50'] and all(new[k]['f1_50']>.3 for k in DOMAINS[1:]);doc={'legacy':old,'candidate':new,'config':{'size':c['size'],'threshold':c['threshold']},'promote':bool(promote)}
    (out/'test.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print(json.dumps(doc,indent=2),flush=True)
    if promote:
        candidate=torch.load(out/'best.pth',weights_only=True);candidate['input_size']=c['size'];torch.save(candidate,out/'deployed.pth')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('train','val','test'),required=True);p.add_argument('--epochs',default=8,type=int);a=p.parse_args();train(a.output,a.epochs) if a.phase=='train' else calibration(a.output) if a.phase=='val' else heldout(a.output)
