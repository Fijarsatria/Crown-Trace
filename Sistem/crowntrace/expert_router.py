"""Vision-evidence routing between fixed-size palm-crown detection experts.

The router selects predictions; it does not invent crowns or infer disease.
Only statistics of actual model boxes are used (not filenames, GPS or dataset IDs).
"""
from collections import Counter
from dataclasses import replace
from functools import lru_cache
from hashlib import file_digest
import json

import numpy as np

from .compact import CompactDetector
from .dataset import ROOT
from .inference import fuse
from .benchmark import iou_matrix

ROUTER=ROOT/'results/routing_recall_20261129/router.json'
GENERAL=ROOT/'results/general_recall_20261129/best.pth'
NAMES=('mopad','general','trees','close')


def spec():
    run=ROOT/'results/iteration_20261126/selected_detail'
    config=json.loads((run/'training.json').read_text(encoding='utf8'))
    return ((ROOT/'results/multiscale_train/best.pth',.35),
            (GENERAL,.30),(run/config['detector']['checkpoint'],config['selection']['selected']['count_cutoff']),
            (ROOT/'results/deep_20261126/ganoderma_detector/detector.pth',.35))


@lru_cache(maxsize=1)
def experts():return tuple((CompactDetector(path),threshold) for path,threshold in spec())


def collect(image,models):
    return [[replace(d,label='palm_crown') for d in fuse(model.predict(image,1024),center_ratio=0) if d.score>=threshold] for model,threshold in models]


def features(passes,size):
    w,h=size;data=[]
    for ds in passes:
        if not ds:
            data.extend([0.]*9);continue
        wh=np.array([((d.box[2]-d.box[0])/w,(d.box[3]-d.box[1])/h) for d in ds]);sc=np.array([d.score for d in ds]);diam=np.sqrt(wh.prod(1))
        data.extend([np.log1p(len(ds)),float(np.median(sc)),float(np.quantile(sc,.9)),float(np.median(diam)),float(np.quantile(diam,.25)),float(np.quantile(diam,.75)),float(wh.prod(1).sum()),float(np.median(wh[:,0]/np.maximum(wh[:,1],1e-6))),float(np.mean(sc>=.5))])
    for i in range(len(passes)):
        for j in range(i+1,len(passes)):
            a,b=passes[i],passes[j]
            if a and b:
                overlap=iou_matrix(a,b);data.extend([float(np.mean(overlap.max(1)>=.35)),float(np.mean(overlap.max(0)>=.35))])
            else:data.extend([0.,0.])
    return np.asarray(data,dtype=float)


def choose(tree,features):
    while 'expert' not in tree:
        tree=tree['left'] if features[tree['feature']]<=tree['cut'] else tree['right']
    return int(tree['expert'])


class CrownRouter:
    labels=('palm_crown',)
    def __init__(self,config=ROUTER):
        self.config=json.loads(config.read_text(encoding='utf8'));self.models=experts()
        versions=[m.version for m,_ in self.models]
        if versions!=self.config['expert_versions']:raise ValueError('Bobot deteksi berbeda dari bobot router teruji.')
        with config.open('rb') as f:self.version='CrownRouter@'+file_digest(f,'sha256').hexdigest()[:12]
        self.routes=Counter()
    def predict(self,image,size):
        passes=collect(image,self.models);index=choose(self.config['tree'],features(passes,image.size))
        self.routes[NAMES[index]]+=1
        return passes[index]
