from pathlib import Path
from io import BytesIO
import hashlib
import json
import csv

import numpy as np
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from crowntrace.lab_batch_map import compose, _local_mask, identify
from crowntrace.prepare_annotation_drafts import encode_rle


def sample(root, ident, x, relative=True):
    folder=root/ident
    folder.mkdir()
    Image.new("RGB", (32,32), (30,90,40)).save(folder/"original.png")
    s={"source":ident+".png","width":32,"height":32,"placement":{"kind":"audited_relative_pixels","group":"test","x":x,"y":0} if relative else None}
    (folder/"summary.json").write_text(json.dumps(s),encoding="utf-8")
    rect=(10-x,10,16-x,16)
    mask=np.ones((6,6),dtype=bool)
    ann={"id":1,"bbox":[rect[0],rect[1],6,6],"segmentation":encode_rle(mask,rect,(32,32))}
    (folder/"crowns.coco.json").write_text(json.dumps({"annotations":[ann]}),encoding="utf-8")
    with (folder/"trees.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=["id","label","score","x_px","y_px","mask_px"]);writer.writeheader();writer.writerow({"id":1,"label":"Healthy","score":.9,"x_px":13-x,"y_px":13,"mask_px":36})


def test_relative_map_deduplicates_and_exports_layers(tmp_path):
    ids=["a"*32,"b"*32]
    sample(tmp_path,ids[0],0);sample(tmp_path,ids[1],4)
    report=compose(tmp_path,ids)
    assert report["mode"]=="relative_mosaic" and report["raw_occurrences"]==2
    assert report["displayed_candidates"]==1 and report["displayed_masks"]==1
    folder=tmp_path/"batch"/report["id"]
    for file in ("original.jpg","crowns.png","points.png","coverage.png"):
        with Image.open(folder/file) as im:assert im.size==(report["width"],report["height"])
    with Image.open(folder/"crowns.png") as im:assert im.mode=="RGBA" and im.getchannel("A").getbbox() is not None


def test_independent_grid_does_not_claim_unique_count(tmp_path):
    ids=["a"*32,"b"*32]
    sample(tmp_path,ids[0],0,False);sample(tmp_path,ids[1],4,False)
    report=compose(tmp_path,ids)
    assert report["mode"]=="image_grid" and report["coordinate_mode"]=="independent_display_grid"
    assert report["raw_occurrences"]==report["displayed_candidates"]==2


def test_mask_window_decoding_agrees_with_original():
    mask=np.zeros((7,9),dtype=bool);mask[1:5,2:7]=True;mask[2,3]=False
    rle=encode_rle(mask,(3,5,12,12),(30,31))
    assert np.array_equal(np.asarray(_local_mask(rle,[3,5,9,7]))>0,mask)


def test_auto_profile_unknown_bytes_not_guessed():
    assert identify(b"not a curated image")["recommended"] is None


def test_exact_pixels_preserve_model_route_but_not_lossy_or_edited(tmp_path,monkeypatch):
    from crowntrace import lab_batch_map as mod
    folder=tmp_path/'04_PALANGKA_UJI_EKSTERNAL';folder.mkdir()
    image=Image.new('RGB',(8,9),(30,90,40));path=folder/'PLK.png';image.save(path)
    raw=path.read_bytes();index=tmp_path/'INDEX_CITRA.csv'
    with index.open('w',encoding='utf8',newline='') as h:
        writer=csv.DictWriter(h,fieldnames=['file','source','original','split','reference','recommended_mode','sha256'])
        writer.writeheader();writer.writerow(dict(file='04_PALANGKA_UJI_EKSTERNAL/PLK.png',source='Palangka',original='p.png',split='external',reference='unknown',recommended_mode='close',sha256=hashlib.sha256(raw).hexdigest()))
    monkeypatch.setattr(mod,'PACK_INDEX',index)
    meta=PngInfo();meta.add_text('description','new container metadata')
    other=BytesIO();image.save(other,format='PNG',pnginfo=meta)
    exact=mod.identify(raw);equiv=mod.identify(other.getvalue())
    assert exact['sha256']!=equiv['sha256'] and exact['pixel_sha256']==equiv['pixel_sha256']
    assert exact['identification_basis']=='exact_file' and equiv['identification_basis']=='exact_pixels'
    assert equiv['recommended']=='close_recall' and equiv['unverified_domain']
    image.putpixel((2,2),(31,90,40));edited=BytesIO();image.save(edited,format='PNG')
    assert mod.identify(edited.getvalue())['recommended'] is None
    rgba=image.convert('RGBA');rgba.putalpha(128);transparent=BytesIO();rgba.save(transparent,format='PNG')
    assert mod.identify(transparent.getvalue())['pixel_sha256']!=mod.identify(edited.getvalue())['pixel_sha256']


def test_pixel_duplicate_is_not_counted_twice(tmp_path):
    from crowntrace.lab_batch_map import compose_workspace
    ids=['a'*32,'b'*32]
    for i,ident in enumerate(ids):
        sample(tmp_path,ident,i*4,False)
        p=tmp_path/ident/'summary.json';s=json.loads(p.read_text())
        s.update(source_sha256=f'filebytes{i}',source_pixel_sha256='equaldecodedpixels')
        p.write_text(json.dumps(s),encoding='utf8')
    result=compose_workspace(tmp_path,ids)
    assert result['images']==2 and result['unique_images']==1 and result['duplicate_images']==1
    assert len(result['areas'])==1 and result['areas'][0]['displayed_candidates']==1
