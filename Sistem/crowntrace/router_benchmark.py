"""Train an evidence router from training images; freeze tree depth on validation."""
import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random
from time import perf_counter

import numpy as np
from PIL import Image
import torch

from .dataset import ROOT,DATA
from .compact import CompactDetector
from .expert_router import NAMES,experts,collect,features,choose
from .general_recall import dataset,score
from .inference import fuse
from .survey import DETECT_WEIGHTS


def records(rows,models,base=None):
    output=[]
    for domain,tiles in rows.items():
        start=perf_counter()
        for path,refs in tiles:
            with Image.open(path) as source:
                im=source.convert('RGB');p=collect(im,models);x=features(p,im.size)
                old=fuse(base.predict(im,1024),center_ratio=0) if base else None
            output.append({'domain':domain,'features':x,'truth':refs,'passes':p,'legacy':old})
        print(domain,len(tiles),'images',round(perf_counter()-start,2),'s',flush=True)
    return output


def utility(ref,pred):
    v=score([(ref,pred)],0.)
    pr,rc=v['point_precision'],v['point_recall'];pf=2*pr*rc/max(1e-6,pr+rc)
    return .60*v['f1_50']+.40*pf-.05*min(1,abs(v['count_bias'])/max(1,v['reference']))


def fit_tree(x,y,weights,depth,min_leaf=12):
    def fit(ix,left):
        total=(y[ix]*weights[ix,None]).sum(0);expert=int(total.argmax());best=float(total[expert]);leaf={'expert':expert,'samples':len(ix)}
        if not left or len(ix)<2*min_leaf:return leaf
        choice=None
        for j in range(x.shape[1]):
            values=x[ix,j]
            for cut in np.unique(np.quantile(values,np.linspace(.1,.9,13))):
                a=ix[values<=cut];b=ix[values>cut]
                if min(len(a),len(b))<min_leaf:continue
                value=float((y[a]*weights[a,None]).sum(0).max()+(y[b]*weights[b,None]).sum(0).max())
                if value>best+1e-5:best=value;choice=(j,float(cut),a,b)
        if choice is None:return leaf
        j,cut,a,b=choice;return {'feature':j,'cut':cut,'left':fit(a,left-1),'right':fit(b,left-1)}
    return fit(np.arange(len(x)),depth)


def evaluate(rows,tree=None,expert=None,legacy=False):
    domains={};routes={}
    for r in rows:
        k=r['domain'];i=choose(tree,r['features']) if tree else expert
        p=r['legacy'] if legacy else r['passes'][i];domains.setdefault(k,[]).append((r['truth'],p))
        if not legacy:routes.setdefault(k,Counter())[NAMES[i]]+=1
    return {'domains':{k:score(v,.4 if legacy else 0.) for k,v in domains.items()},'routes':{k:dict(v) for k,v in routes.items()}}


def mean_f1(doc):return float(np.mean([v['f1_50'] for v in doc['domains'].values()]))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=('fit','test'),required=True);a=p.parse_args();out=a.output;out.mkdir(parents=True,exist_ok=True);torch.set_num_threads(4);models=experts()
    if a.phase=='fit':
        train=dataset('train');rng=Random(8122026);train['mendeley']=rng.sample(train['mendeley'],176)
        fitted=records(train,models);valid=records(dataset('val'),models)
        x=np.stack([r['features'] for r in fitted]);y=np.asarray([[utility(r['truth'],p) for p in r['passes']] for r in fitted]);counts=Counter(r['domain'] for r in fitted);weights=np.array([1/counts[r['domain']] for r in fitted]);sweep=[]
        for depth in range(5):
            tree=fit_tree(x,y,weights,depth);result=evaluate(valid,tree);sweep.append({'depth':depth,'tree':tree,'metrics':result,'macro_f1':mean_f1(result)})
        selected=max(sweep,key=lambda r:(r['macro_f1'],-r['depth']));fixed={name:evaluate(valid,expert=i) for i,name in enumerate(NAMES)}
        config={'protocol':'per-image utility on training images, depth by validation macro IoU50 F1; no image filename or dataset label as routing feature','names':NAMES,'tree':selected['tree'],'depth':selected['depth'],'expert_versions':[m.version for m,_ in models],'selected_metrics':selected['metrics'],'validation':sweep,'fixed_experts':fixed}
        (out/'router.json').write_text(json.dumps(config,indent=2),encoding='utf8');print('FROZEN',selected['depth'],selected['macro_f1'],selected['metrics']['routes'],flush=True)
    else:
        config=json.loads((out/'router.json').read_text(encoding='utf8'));base=CompactDetector(DETECT_WEIGHTS);test=dataset('test')
        from research.evaluate_peru_transfer import boxes
        test['peru_unseen']=[(r.path,[d for d,_ in r.regions]) for r in boxes(DATA/'peru_anomaly_grouped_v1','test')]
        rows=records(test,models,base);report={'frozen_depth':config['depth'],'legacy':evaluate(rows,legacy=True),'router':evaluate(rows,config['tree']),'fixed_experts':{name:evaluate(rows,expert=i) for i,name in enumerate(NAMES)}}
        (out/'test.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        print(json.dumps({k:{domain:{'recall50':v['recall50'],'precision50':v['precision50'],'f1_50':v['f1_50'],'point_recall':v['point_recall'],'fn50':v['fn50']} for domain,v in report[k]['domains'].items()} for k in ('legacy','router')},indent=2),flush=True)
        print('ROUTES',report['router']['routes'],flush=True)


if __name__=='__main__':main()
