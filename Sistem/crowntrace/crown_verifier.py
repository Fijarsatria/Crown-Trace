"""Small visual verifier for actual low-score detector candidates (no grid guesses)."""
from dataclasses import replace
from functools import lru_cache
from math import log

import numpy as np
from PIL import Image
import torch
from torch import nn

from .inference import duplicate, fuse
from .segment import crop_box
from .dataset import ROOT

WEIGHTS=ROOT/'results/verifier_recall_20261129/best.pth'


class CrownVerifier(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=nn.Sequential(nn.Conv2d(3,12,3,2,1,bias=False),nn.BatchNorm2d(12),nn.SiLU(),nn.Conv2d(12,24,3,2,1,bias=False),nn.BatchNorm2d(24),nn.SiLU(),nn.Conv2d(24,40,3,2,1,bias=False),nn.BatchNorm2d(40),nn.SiLU(),nn.Conv2d(40,48,3,2,1,bias=False),nn.BatchNorm2d(48),nn.SiLU(),nn.AdaptiveAvgPool2d(1))
        self.classifier=nn.Sequential(nn.Linear(51,24),nn.SiLU(),nn.Linear(24,1))
    def forward(self,x,meta):return self.classifier(torch.cat([self.net(x).flatten(1),meta],1)).squeeze(1)


def patches(image,detections):
    rgb=[];meta=[]
    for d in detections:
        a,b,c,e=d.box;w=max(1,c-a);h=max(1,e-b);rect=crop_box(d.box,*image.size,padding=.35)
        rgb.append(np.asarray(image.crop(rect).resize((64,64),Image.Resampling.BILINEAR),dtype=np.uint8))
        meta.append([float(d.score),log((w*h)**.5/80),log(w/h)])
    if not rgb:return torch.zeros((0,3,64,64),dtype=torch.uint8),torch.zeros((0,3))
    return torch.from_numpy(np.stack(rgb)).permute(0,3,1,2),torch.tensor(meta,dtype=torch.float32)


@torch.inference_mode()
def verify(model,image,detections):
    result=[]
    for start in range(0,len(detections),192):
        x,m=patches(image,detections[start:start+192]);result.extend(model(x.float()/255,m).sigmoid().cpu().tolist())
    return result


@lru_cache(maxsize=1)
def load():
    model=CrownVerifier();model.load_state_dict(torch.load(WEIGHTS,map_location='cpu',weights_only=True));return model.eval()


def recover(raw,tiles,quality,*,anchor,minimum,verification):
    """A high-confidence pass is retained; only directly observed new boxes may be added.

    quality maps stable Detection values to visual-verifier scores. Never lower the
    anchor's ranking just because an alternative crop has a higher verifier score.
    """
    from .recall import selected,rescue
    anchors=selected(raw,tiles,anchor)
    low=selected([d for d in raw if minimum<=d.score<anchor],tiles,minimum)
    proposals=[d for d in low if quality.get(d,0)>=verification]
    return rescue(anchors,[proposals],support_score=0.,solo_score=0.,minimum=1,overlap=.50,center_ratio=.27)
