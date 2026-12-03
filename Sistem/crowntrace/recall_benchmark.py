"""Validation-first calibration of multi-view recall on registered MOPAD frames."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
import torch

from .compact import CompactDetector
from .dataset import DATA, ROOT, manifest
from .inference import Detection
from .recall import PASSES, scan_pass, selected, union_passes, rescue
from .registered_benchmark import Frame, assemble, build_reference_boxes, centers, measure, near_seam, spacing
from .survey import DETECT_WEIGHTS


def build(split):
    d=manifest(DATA/'mopad_site2_val_manifest.json')
    rows=sorted((r for r in d['samples'] if r['split']==split),key=lambda r:r['file_name'])
    group,={r['group'] for r in rows}
    audit=json.loads((ROOT/'results/overlap_screen.json').read_text(encoding='utf8'))['alignment'][group]
    assert audit['sampled_pairs'] and audit['median_gray_mad_xy']<.20*audit['median_gray_mad_offset_control']
    pixels=assemble(rows,DATA/'mopad_site2_val_images')
    boxes=build_reference_boxes(rows,d['categories'],pixels)
    return group,pixels,boxes


def scan_all(pixels,out):
    if out.exists():
        data=json.loads(out.read_text(encoding='utf8'))
        return {name:([Detection(tuple(a['box']),a['label'],a['score'],a['view']) for a in rec['raw']],rec['tiles'],rec['seconds']) for name,rec in data.items()}
    models={'base':CompactDetector(DETECT_WEIGHTS),'multi':CompactDetector(ROOT/'results/multiscale_train/best.pth')}
    data={};h,w=pixels.shape[:2]
    for spec in PASSES:
        start=perf_counter();raw,tiles=scan_pass(Frame(pixels),(w,h),models[spec.model],spec)
        data[spec.name]={'raw':[asdict(a) for a in raw],'tiles':tiles,'seconds':round(perf_counter()-start,3)}
        print(spec.name,len(raw),data[spec.name]['seconds'],flush=True)
    out.write_text(json.dumps(data),encoding='utf8')
    return {name:([Detection(tuple(a['box']),a['label'],a['score'],a['view']) for a in rec['raw']],rec['tiles'],rec['seconds']) for name,rec in data.items()}


THRESHOLDS=(.20,.25,.30,.35,.40,.45,.50,.55)
BASE={'kind':'single','passes':['base1024'],'threshold':.40}


def search_configs():
    for spec in PASSES:
        for t in THRESHOLDS:yield {'kind':'single','passes':[spec.name],'threshold':t}
    for names in (('base1024','shift1024'),('base1024','small768'),('base1024','large1280'),('base1024','mirror1024'),('base1024','multi1024'),('base1024','multi768'),('base1024','multi1280'),('base1024','shift1024','small768'),('base1024','shift1024','large1280'),('base1024','shift1024','mirror1024'),('base1024','shift1024','multi1024'),('base1024','small768','large1280'),('base1024','multi1024','multi768'),('base1024','shift1024','small768','large1280'),('base1024','shift1024','multi1024','multi768')):
        for t in (.35,.40,.45,.50,.55):yield {'kind':'union','passes':list(names),'threshold':t}
        if len(names)>=3:
            for s in (.25,.35):
                for solo in (.5,.65,.9):yield {'kind':'rescue','passes':list(names),'threshold':.40,'support':s,'solo':solo}


def predictions(config,cache):
    def get(name,t):
        key=(name,t)
        if key not in cache['selected']:
            raw,tiles,_=cache['scans'][name];cache['selected'][key]=selected(raw,tiles,t)
        return cache['selected'][key]
    names=config['passes'];t=config['threshold']
    if config['kind']=='single':return get(names[0],t)
    if config['kind']=='union':return union_passes([get(name,t) for name in names])
    return rescue(get(names[0],t),[get(name,config['support']) for name in names[1:]],support_score=config['support'],solo_score=config['solo'])


def evaluate(config,cache,refs,pixels,radius,small_cut):
    values=predictions(config,cache);points=centers(refs);h,w=pixels.shape[:2]
    metric,matched=measure(points,centers(values),radius,near_seam(points,w,h))
    small=[i for i,d in enumerate(refs) if (d.box[2]-d.box[0])*(d.box[3]-d.box[1])<=small_cut]
    metric['small_reference']=len(small);metric['small_recall']=sum(i in matched for i in small)/max(1,len(small))
    metric['compute_s']=round(sum(cache['scans'][n][2] for n in config['passes']),3)
    return {'config':config,'metrics':metric},values,matched


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--phase',choices=['validation','test'],required=True);p.add_argument('--threads',type=int,default=4);args=p.parse_args()
    out=args.output;out.mkdir(parents=True,exist_ok=True);torch.set_num_threads(args.threads)
    if args.phase=='validation':
        group,pixels,refs=build('val');radius=round(.25*spacing(centers(refs)),3)
        small_cut=float(np.quantile([(d.box[2]-d.box[0])*(d.box[3]-d.box[1]) for d in refs],.25))
        cache={'scans':scan_all(pixels,out/'val_scans.json'),'selected':{}}
        base,*_=evaluate(BASE,cache,refs,pixels,radius,small_cut);print('BASE',base,flush=True)
        records=[]
        for i,c in enumerate(search_configs()):
            result,*_=evaluate(c,cache,refs,pixels,radius,small_cut);records.append(result)
            if i%30==0:print('calibrated',i,flush=True)
        # A recall-sensitive gate, fixed before looking at test: do not sacrifice >2pp precision or F1.
        bm=base['metrics'];eligible=[r for r in records if r['metrics']['precision']>=bm['precision']-.02 and r['metrics']['f1']>=bm['f1']]
        ranked=sorted(eligible,key=lambda r:(r['metrics']['recall'],r['metrics']['f1'],-len(r['config']['passes'])),reverse=True)
        chosen=ranked[0] if ranked else base
        report={'protocol':'validation-only selection; reused test checked once after freeze; point matches, not masks','group':group,'radius_px':radius,'small_cut_px2':small_cut,'baseline':base,'selected':chosen,'eligible':len(eligible),'top10':ranked[:10],'all':records}
        (out/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        print('SELECTED',json.dumps(chosen),flush=True)
    else:
        val=json.loads((out/'validation.json').read_text(encoding='utf8'));group,pixels,refs=build('test')
        # The test inference pass set is frozen; no alternative configuration is selected on test.
        configs=[BASE,val['selected']['config']]
        names={n for c in configs for n in c['passes']};models={'base':CompactDetector(DETECT_WEIGHTS),'multi':CompactDetector(ROOT/'results/multiscale_train/best.pth')};scans={};h,w=pixels.shape[:2]
        for spec in PASSES:
            if spec.name not in names:continue
            start=perf_counter();raw,tiles=scan_pass(Frame(pixels),(w,h),models[spec.model],spec);scans[spec.name]=(raw,tiles,perf_counter()-start);print('test',spec.name,len(raw),round(scans[spec.name][2],2),flush=True)
        cache={'scans':scans,'selected':{}};report={'group':group,'radius_px':val['radius_px'],'small_cut_px2':val['small_cut_px2'],'results':{}}
        for name,c in zip(('baseline','selected'),configs):
            r,values,matched=evaluate(c,cache,refs,pixels,val['radius_px'],val['small_cut_px2']);report['results'][name]=r
            (out/f'{name}_test_points.json').write_text(json.dumps({'reference':[asdict(d) for d in refs],'predictions':[asdict(d) for d in values],'matched':matched}),encoding='utf8')
            print(name,json.dumps(r),flush=True)
        (out/'test.json').write_text(json.dumps(report,indent=2),encoding='utf8')


if __name__=='__main__':main()
