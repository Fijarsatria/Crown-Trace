"""Re-run map composition on saved audited MOPAD workspaces; compare point matches."""
import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch

from .dataset import ROOT, annotations
from .lab_batch_map import PACK_INDEX, compose_workspace, assemble_verified
from .registered_count import registered
from .registered_benchmark import centers, measure, near_seam
from .inference import fuse


def evaluate(path,profile=None):
    old=json.loads(path.read_text(encoding='utf-8'))
    root=path.parent.parent.parent
    ids=[item['id'] for item in old['tiles']]
    samples=json.loads((ROOT/'data/mopad_site2_val_manifest.json').read_text(encoding='utf-8'))
    rows={r['file_name']:r for r in samples['samples']}
    with PACK_INDEX.open(encoding='utf-8-sig') as file:
        catalog={r['sha256']:Path(r['original']).name for r in csv.DictReader(file)}
    items=[];placements=[];ref=[]
    for ident in ids:
        folder=root/ident;s=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
        p=s['placement'];items.append((folder,s));placements.append((p['x'],p['y'],s['width'],s['height']))
        row=rows[catalog[s['source_sha256']]]
        ref.extend(registered(d,row,len(items)) for d in annotations(row,samples['categories'],(s['width'],s['height'])))
    x0=min(x for x,y,w,h in placements);y0=min(y for x,y,w,h in placements)
    rects=[(x-x0,y-y0,w,h) for x,y,w,h in placements]
    width=max(x+w for x,y,w,h in rects);height=max(y+h for x,y,w,h in rects)
    # Ground truth points are deduplicated source annotation boxes, not field census.
    ref=centers(fuse(ref,center_ratio=.28))-np.array([x0,y0])
    _,valid=assemble_verified(items,rects,width,height)
    ref=np.asarray([(x,y) for x,y in ref if 0<=x<width and 0<=y<height and valid[int(y),int(x)]]).reshape(-1,2)
    del valid
    radius=json.loads((ROOT/'results/registered_point_pilot/summary.json').read_text())['match_radius_px']
    seams=near_seam(ref,width,height)
    def score(area):
        scale=min(1,3200/max(width,height))
        pred=np.asarray([o['center'] for o in area['objects']],dtype=float).reshape(-1,2)/scale
        return measure(ref,pred,radius,seams)[0]
    start=perf_counter();areas=compose_workspace(root,ids,mosaic_first=True,analysis_profile=profile)['areas']
    if len(areas)!=1:raise ValueError('Benchmark expects one verified source frame')
    new=areas[0]
    if new['inference_method']!='mosaic_first':raise ValueError('Mosaic-first was not actually executed')
    return {'old_id':old['id'],'new_id':new['id'],'photos':len(ids),'native_size':[width,height],
            'radius_px':radius,'coverage_pct':new['relative_coverage_pct'],'masks':new['displayed_masks'],
            'mosaic_first_compute_s':round(perf_counter()-start,2),'old_method':old.get('inference_method','photo_fusion'),'new_profile':new.get('profile'),'photo_fusion':score(old),'mosaic_first':score(new)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old_summaries',nargs='+',type=Path);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--profile',choices=('mopad_hr','mopad_recall','scale_recall'),default=None)
    args=parser.parse_args();torch.set_num_threads(4)
    report={'protocol':'Reused MOPAD test crops, fixed point radius from validation; not independent field or mask validation.','cases':[]}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    for path in args.old_summaries:
        case=evaluate(path,args.profile);report['cases'].append(case)
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(case),flush=True)


if __name__=='__main__':main()
