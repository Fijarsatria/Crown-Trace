"""Scale/density-specialist routing with a conservative dense-crown guard.

Only actual detection geometry enters the gate, not filenames, user data or GPS.
The class-agnostic result never claims the source's condition-label semantics.
"""
from collections import Counter
from functools import lru_cache
from dataclasses import replace
from hashlib import file_digest
import json

from .dataset import ROOT
from .compact import CompactDetector
from .expert_router import spec,collect,features,choose
from .inference import fuse

CONFIG=ROOT/'results/scale_router_20261129/router.json'
NAMES=('mopad','trees','close','peru','general')


@lru_cache(maxsize=1)
def models():
    m,g,t,c=spec();peru=(ROOT/'results/layers_20261126/peru_transfer/detector.pth',.15)
    return tuple((CompactDetector(p),z) for p,z in (m,t,c,peru,g))


def two_pass(image,experts):return collect(image,(experts[0],experts[4]))


def route(config,f):
    # The guard is calibrated on validation, with the explicit objective of
    # preserving dense small-crown detection rather than silently switching it.
    if config.get('guard') and f[0]>=config['guard']['log_count'] and f[3]<=config['guard']['diameter']:
        return 0
    return choose(config['tree'],f)


class ScaleRouter:
    labels=('palm_crown',)
    def __init__(self):
        self.config=json.loads(CONFIG.read_text(encoding='utf8'));self.models=models()
        if [m.version for m,_ in self.models]!=self.config['expert_versions']:raise ValueError('Bobot router skala tidak sama dengan versi teruji.')
        with CONFIG.open('rb') as f:self.version='CrownScaleRouter@'+file_digest(f,'sha256').hexdigest()[:12]
        self.routes=Counter()
    def predict(self,image,size):
        passes=two_pass(image,self.models);f=features(passes,image.size);i=route(self.config,f);self.routes[NAMES[i]]+=1
        if i==0:return passes[0]
        if i==4:return passes[1]
        model,t=self.models[i];return [replace(d,label='palm_crown') for d in fuse(model.predict(image,1024),center_ratio=0) if d.score>=t]
