"""Calibrate a scale/density route on four source partitions, not on held-out images."""
import argparse
import json
from collections import Counter
from pathlib import Path
from random import Random
from time import perf_counter

import numpy as np
from PIL import Image
import torch

from .dataset import DATA,ROOT
from .general_recall import dataset,score
from .expert_router import collect,features
from .scale_router import NAMES,models,two_pass,route
from .router_benchmark import fit_tree
from .compact import CompactDetector
from .survey import DETECT_WEIGHTS
from .inference import fuse

DOMAINS=('mopad','trees','mendeley','peru')


def source_rows(split):
    from research.evaluate_peru_transfer import boxes
    docs=dataset(split);docs['peru']=[(r.path,[d for d,_ in r.regions]) for r in boxes(DATA/'peru_anomaly_grouped_v1','valid' if split=='val' else split)];return docs


def gather(rows,experts,training=False):
    out=[];base=CompactDetector(DETECT_WEIGHTS) if not training else None
    for k,items in rows.items():
        started=perf_counter()
        for p,refs in items:
            with Image.open(p) as f:
                im=f.convert('RGB')
                if training:
                    pred=two_pass(im,experts);out.append({'domain':k,'f':features(pred,im.size)})
                else:
                    pred=collect(im,experts);feat=features((pred[0],pred[4]),im.size);old=fuse(base.predict(im,1024),center_ratio=0)
                    out.append({'domain':k,'f':feat,'all':pred,'truth':refs,'legacy':old})
        print(k,len(items),round(perf_counter()-started,1),'s',flush=True)
    return out


def result(rows,config=None,fixed=None,legacy=False):
    d={};routes={}
    for r in rows:
        k=r['domain'];i=route(config,r['f']) if config else fixed if fixed is not None else DOMAINS.index(k)
        d.setdefault(k,[]).append((r['truth'],r['legacy'] if legacy else r['all'][i]));routes.setdefault(k,Counter())[NAMES[i]]+=1
    return {'domains':{k:score(v,.4 if legacy else 0.) for k,v in d.items()},'routes':{k:dict(v) for k,v in routes.items()}}


def quick(rows,choices,cache):
    result={};routes={}
    for k in DOMAINS:
        indices=[j for j,r in enumerate(rows) if r['domain']==k];vals=[cache[j][choices[j]] for j in indices];tp=sum(v['tp50'] for v in vals);fp=sum(v['fp50'] for v in vals);fn=sum(v['fn50'] for v in vals)
        result[k]={'f1_50':2*tp/max(1,2*tp+fp+fn),'recall50':tp/max(1,tp+fn),'point_recall':sum(v['reference']*v['point_recall'] for v in vals)/max(1,tp+fn)}
        routes[k]=dict(Counter(NAMES[choices[j]] for j in indices))
    return {'domains':result,'routes':routes,'macro_f1':float(np.mean([v['f1_50'] for v in result.values()]))}


def fit(out):
    torch.set_num_threads(4);experts=models();rng=Random(123829);train=source_rows('train')
    for k in ('mendeley','peru'):train[k]=rng.sample(train[k],120)
    training=gather(train,experts,True);val=gather(source_rows('val'),experts);x=np.stack([r['f'] for r in training]);y=np.eye(5)[[DOMAINS.index(r['domain']) for r in training]];counts=Counter(r['domain'] for r in training);weights=np.array([1/counts[r['domain']] for r in training]);cache=[[score([(r['truth'],p)],0.) for p in r['all']] for r in val]
    specialist=quick(val,[DOMAINS.index(r['domain']) for r in val],cache);candidates=[]
    for depth in range(1,5):
        tree=fit_tree(x,y,weights,depth,min_leaf=12)
        for guard in [None]+[{'log_count':float(np.log1p(n)),'diameter':d} for n in (12,20,30,40,50) for d in (.07,.10,.13,.16)]:
            cfg={'tree':tree,'guard':guard};choices=[route(cfg,r['f']) for r in val];res=quick(val,choices,cache);m=res['domains']['mopad'];b=specialist['domains']['mopad']
            eligible=m['point_recall']>=b['point_recall']-.015 and m['f1_50']>=b['f1_50']-.015
            candidates.append({'depth':depth,'tree':tree,'guard':guard,'eligible':eligible,'validation':res})
    eligible=[c for c in candidates if c['eligible']];chosen=max(eligible or candidates,key=lambda c:(c['validation']['macro_f1'],-c['depth'],c['guard'] is None));doc={**chosen,'protocol':'source classification using visual model output features; validation dense-crown preservation gate; four domains; prior tests reused','expert_versions':[m.version for m,_ in experts],'specialist_oracle_validation':specialist,'all':candidates}
    out.mkdir(parents=True,exist_ok=True);(out/'router.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print('FROZEN',chosen['depth'],chosen['guard'],chosen['eligible'],chosen['validation'],flush=True)


def test(out):
    torch.set_num_threads(4);config=json.loads((out/'router.json').read_text(encoding='utf8'));experts=models();rows=gather(source_rows('test'),experts);old=result(rows,legacy=True);routed=result(rows,config);specialist=result(rows);general=result(rows,fixed=4)
    m=routed['domains']['mopad'];old_m=old['domains']['mopad'];promote=bool(config['eligible'] and m['point_recall']>=old_m['point_recall'] and m['f1_50']>=old_m['f1_50'] and all(routed['domains'][k]['f1_50']>.3 for k in DOMAINS[1:]))
    doc={'router':routed,'legacy':old,'source_oracle':specialist,'general_only':general,'promote':promote};(out/'test.json').write_text(json.dumps(doc,indent=2),encoding='utf8');print(json.dumps(doc,indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('fit','test'),required=True);a=p.parse_args();fit(a.output) if a.phase=='fit' else test(a.output)
