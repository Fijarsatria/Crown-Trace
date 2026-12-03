import json
from pathlib import Path
from tempfile import TemporaryDirectory
import csv

import numpy as np
from PIL import Image, ImageFilter

from crowntrace.relative_registration import prepare, match, registered_groups
from crowntrace.lab_batch_map import compose_workspace, assemble_verified
from crowntrace.prepare_annotation_drafts import encode_rle


def make_result(root, name, image, offset=None, group=None):
    folder=root/name;folder.mkdir()
    image.save(folder/'original.png')
    w,h=image.size
    metadata={'width':w,'height':h,'source':name+'.png','source_sha256':name,
              'placement':{'kind':'audited_relative_pixels','group':group,'x':offset[0],'y':offset[1]} if group else None}
    (folder/'summary.json').write_text(json.dumps(metadata),encoding='utf-8')
    mask=np.ones((8,8),dtype=bool)
    (folder/'crowns.coco.json').write_text(json.dumps({'annotations':[{'id':1,'bbox':[40,40,8,8],'segmentation':encode_rle(mask,(40,40,48,48),(w,h))}]}),encoding='utf-8')
    with (folder/'trees.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(['id','label','score','x_px','y_px','mask_px']);writer.writerow([1,'Healthy',.8,44,44,64])
    return folder,metadata


def texture(seed):
    rng=np.random.default_rng(seed)
    a=Image.fromarray(rng.integers(0,255,(660,660,3),dtype=np.uint8),'RGB')
    return a.filter(ImageFilter.GaussianBlur(1.3))


def test_real_pixel_overlap_and_unrelated_are_separate(tmp_path):
    base=texture(21); unrelated=texture(27)
    ids=['a'*32,'b'*32,'c'*32]
    records=[make_result(tmp_path,ids[0],base.crop((0,0,512,512))),make_result(tmp_path,ids[1],base.crop((100,80,612,592))),make_result(tmp_path,ids[2],unrelated.crop((0,0,512,512)))]
    a,b,c=[prepare(folder/'original.png') for folder,_ in records]
    m=match(a,b);assert m is not None and abs(m[0]-100)<=3 and abs(m[1]-80)<=3
    assert match(a,c) is None
    result=compose_workspace(tmp_path,ids)
    assert sorted(a['images'] for a in result['areas'])==[1,2]
    assert {a['mode'] for a in result['areas']}=={'single_image','relative_mosaic'}
    assert all((tmp_path/'batch'/a['id']/'overlay.jpg').is_file() for a in result['areas'])


def test_multiple_known_frames_never_join(tmp_path):
    base=texture(8).crop((0,0,128,128))
    a=make_result(tmp_path,'a'*32,base,(0,0),'first')
    b=make_result(tmp_path,'b'*32,base,(10,0),'second')
    assert len(registered_groups([a,b]))==2


def test_unknown_crop_can_join_verified_frame_without_forced_join(tmp_path):
    base=texture(31);other=texture(33)
    anchored=make_result(tmp_path,'a'*32,base.crop((0,0,512,512)),(500,900),'audited')
    unknown=make_result(tmp_path,'b'*32,base.crop((100,80,612,592)))
    unrelated=make_result(tmp_path,'c'*32,other.crop((0,0,512,512)))
    groups=registered_groups([anchored,unknown,unrelated])
    assert sorted(len(members) for _,members in groups)==[1,2]
    kind,members=next((k,m) for k,m in groups if len(m)==2)
    assert kind=='hybrid'
    _,_,x,y=next(m for m in members if m[0].name=='b'*32)
    assert abs(x-600)<=3 and abs(y-980)<=3


def test_hundred_input_capacity_and_exact_duplicate(tmp_path):
    # Geometry-only performance test; not a trained-model test on 100 new photos.
    im=Image.new('RGB',(128,128),'#436343');ids=[]
    for i in range(101):
        name=f'{i:032x}';ids.append(name);folder,s=make_result(tmp_path,name,im,(i%10*12,i//10*12),'a')
        if i==100:
            s['source_sha256']=ids[0];(folder/'summary.json').write_text(json.dumps(s),encoding='utf-8')
    out=compose_workspace(tmp_path,ids)
    assert out['images']==101 and out['unique_images']==100 and out['duplicate_images']==1
    assert len(out['areas'])==1 and out['areas'][0]['images']==100


def test_native_canvas_preserves_valid_black_pixels_and_clears_gaps(tmp_path):
    left=make_result(tmp_path,'a'*32,Image.new('RGB',(64,64),'black'))
    right=make_result(tmp_path,'b'*32,Image.new('RGB',(64,64),'green'))
    image,valid=assemble_verified([left,right],[(0,0,64,64),(80,0,64,64)],144,64)
    assert image.getpixel((10,10))==(0,0,0) and valid[10,10]
    assert not valid[:,64:80].any() and valid[:,80:].all()


def test_mosaic_first_keeps_source_footprints_and_native_exports(tmp_path,monkeypatch):
    import crowntrace.photo as photo
    im=Image.new('RGB',(160,160),'#456345');ids=['a'*32,'b'*32]
    for ident,xy in zip(ids,((0,0),(80,60))):
        folder,s=make_result(tmp_path,ident,im,xy,'known')
        s['profile']='mopad_hr';(folder/'summary.json').write_text(json.dumps(s),encoding='utf-8')
    def infer(source,target,profile,*,large_photo,coverage):
        assert profile=='mopad_hr' and large_photo and coverage.shape==(220,240)
        assert not coverage[200,10] and coverage[50,50]
        with Image.open(source) as image:
            make_result(target.parent,target.name,image)
            image.save(target/'overlay.png')
    monkeypatch.setattr(photo,'analyze',infer)
    area=compose_workspace(tmp_path,ids,mosaic_first=True)['areas'][0]
    assert area['inference_method']=='mosaic_first' and area['images']==2 and area['displayed_candidates']==1
    assert len(area['tiles'])==2 and area['native_size']==[240,220]
    for key in ('native_overlay.png','native_original.png','trees.csv','crowns.coco.json'):
        assert key in area['files'] and (tmp_path/'batch'/area['id']/key).is_file()


def test_nodata_aware_model_excludes_centers_and_clips_mask(tmp_path,monkeypatch):
    import crowntrace.photo as photo
    from crowntrace.inference import Detection
    from crowntrace.lab_batch_map import _local_mask
    class Detector:
        version='fixture';labels=['Healthy']
        def predict(self,image,size):
            return [Detection((18,16,50,48),'Healthy',.9),Detection((85,16,115,48),'Healthy',.9)]
    class Mask:
        version='fixture'
        def masks(self,image,boxes):
            return [((18,16,50,48),np.ones((32,32),dtype=np.uint8)*255) for _ in boxes]
    monkeypatch.setattr(photo,'_models',lambda *args:(Detector(),Mask()))
    path=tmp_path/'image.png';Image.new('RGB',(128,128),'green').save(path)
    valid=np.zeros((128,128),dtype=bool);valid[:,:40]=True
    folder=tmp_path/'result';result=photo.analyze(path,folder,'mopad_hr',large_photo=True,coverage=valid)
    assert result['trees']==result['crowns']==1
    annotation=json.loads((folder/'crowns.coco.json').read_text())['annotations'][0]
    assert annotation['bbox']==[18,16,22,32] and annotation['area']==22*32
    assert np.asarray(_local_mask(annotation['segmentation'],annotation['bbox'])).all()


def test_workspace_recall_uses_known_experts_and_never_promotes_unready_router():
    import pytest
    from crowntrace.lab_segmentation import workspace_profile
    ready={key:{'ready':True} for key in ('mopad_recall','roboflow_prompt','close_recall','peru_recall')}
    ready.update(scale_recall={'ready':False},general_v2={'ready':False})
    assert workspace_profile(None,'auto',ready)=='mopad_recall'
    ready['general_recall']={'ready':True}
    assert workspace_profile(None,'auto',ready)=='general_recall'
    assert workspace_profile(None,'wide',ready)=='mopad_recall'
    assert workspace_profile('close_recall','auto',ready)=='close_recall'
    assert workspace_profile('peru_recall','auto',ready)=='peru_recall'
    assert workspace_profile('mopad','auto',ready)=='mopad_recall'
    assert workspace_profile('roboflow_prompt','auto',ready)=='roboflow_prompt'
    assert workspace_profile(None,'close',ready)=='close_recall'
    assert workspace_profile(None,'single',ready)=='peru_recall'
    ready["roboflow_fast"] = {"ready": True}
    assert workspace_profile(None, "temporal", ready) == "roboflow_fast"
    ready["roboflow_fast"]["ready"] = False
    with pytest.raises(ValueError):
        workspace_profile(None, "temporal", ready)
    ready['general_v2']['ready']=True
    assert workspace_profile(None,'auto',ready)=='general_v2'
    ready['close_recall']['ready']=False
    with pytest.raises(ValueError):workspace_profile(None,'close',ready)


def test_fine_detail_head_and_targets_use_stride_four(tmp_path):
    import torch
    from crowntrace.compact import FineCrownNet,CompactDetector,targets
    from crowntrace.inference import Detection
    torch.set_num_threads(2);model=FineCrownNet().eval()
    with torch.inference_mode():assert model(torch.zeros((1,3,128,128))).shape[-2:]==(32,32)
    heat,_,_=targets([Detection((24,24,36,36),'Healthy',1.)],128,128,128,stride=4)
    assert heat.shape==(32,32) and int(heat.sum())==1
    path=tmp_path/'p2.pth';torch.save({'weights':model.state_dict(),'input_size':128},path)
    detector=CompactDetector(path);assert detector.stride==4
    assert all(0<=d.box[0]<d.box[2]<=128 and 0<=d.box[1]<d.box[3]<=128 for d in detector.predict(Image.new('RGB',(128,128)),1024))



def test_unverified_mopad_geometry_kept_health_label_withheld(tmp_path,monkeypatch):
    import csv,json
    import numpy as np
    from PIL import Image
    import crowntrace.photo as photo
    from crowntrace.inference import Detection
    class Detector:
        labels=('Yellow','Healthy')
        version='fixture'
        def predict(self,image,size):return [Detection((8,8,56,56),'Yellow',.9)]
    class Segmenter:
        version='fixture-mask'
        def masks(self,image,boxes):
            for box in boxes:yield (8,8,56,56),np.ones((16,16),bool)
    monkeypatch.setattr(photo,'_models',lambda *args:(Detector(),Segmenter()))
    source=tmp_path/'photo.png';Image.new('RGB',(64,64),'green').save(source)
    a=photo.analyze(source,tmp_path/'unknown','mopad_recall',class_agnostic=True)
    b=photo.analyze(source,tmp_path/'known','mopad_recall')
    assert a['trees']==b['trees']==a['crowns']==b['crowns']==1
    assert a['counts']=={'palm_crown':1} and not a['condition_labels_available']
    assert b['counts']['Yellow']==1 and b['condition_labels_available']
    assert json.loads((tmp_path/'unknown/crowns.coco.json').read_text())['categories']==[{'id':1,'name':'palm_crown'}]
    with (tmp_path/'unknown/trees.csv').open() as f:assert next(csv.DictReader(f))['label']=='palm_crown'
