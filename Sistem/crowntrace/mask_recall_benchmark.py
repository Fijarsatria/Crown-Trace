"""Measure end-to-end mask misses at fixed, pre-existing detector/mask cutoffs."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image
import torch

from .dataset import DATA
from .train_coco_crowns import read_split,mask_pixels
from .evaluate_coco_crowns import LocalMask,bbox_window,mask_iou
from .photo import profile,_models
from .inference import fuse
from .benchmark import accept_match


def test(name,tiles):
    w,m,size,cut=profile(name);detector,segmenter=_models(w,m);tp50=tp75=pred=ref=empty=0;seconds=perf_counter()
    for tile in tiles:
        with Image.open(tile.path) as f:im=f.convert('RGB')
        truth=[]
        for box,poly in tile.regions:
            window=bbox_window(box.box,im);p=np.asarray(mask_pixels(poly,window),dtype=bool);truth.append(LocalMask(window,p,int(p.sum())))
        boxes=[d for d in fuse(detector.predict(im,size),center_ratio=0) if d.score>=cut]
        masks=[LocalMask.resized(window,p) for window,p in segmenter.masks(im,boxes)]
        overlaps=np.array([[mask_iou(a,b) for b in truth] for a in masks],dtype=float).reshape(len(masks),len(truth))
        for threshold in (.5,.75):
            available=np.ones(len(truth),dtype=bool);hits=sum(accept_match(row,available,threshold) for row in overlaps)
            if threshold==.5:tp50+=hits
            else:tp75+=hits
        ref+=len(truth);pred+=len(masks);empty+=sum(v.area==0 for v in masks)
    return {'profile':name,'threshold':cut,'references':ref,'predicted':pred,'empty_masks':empty,'mask_tp50':tp50,'mask_fn50':ref-tp50,'mask_precision50':tp50/max(1,pred),'mask_recall50':tp50/ref,'mask_f1_50':2*tp50/max(1,pred+ref),'mask_recall75':tp75/ref,'runtime_s':round(perf_counter()-seconds,2)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--profiles',nargs='+',required=True);p.add_argument('--split',choices=('val','test'),default='test');a=p.parse_args();torch.set_num_threads(4);tiles=read_split(DATA/'roboflow_crowns_grouped_v1',a.split);r={}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    for name in a.profiles:
        value=test(name,tiles);r[name]=value;a.output.write_text(json.dumps({'split':a.split,'protocol':'fixed cutoffs, one-to-one instance-mask IoU, grouped Trees data','results':r},indent=2),encoding='utf8');print(json.dumps(value),flush=True)
