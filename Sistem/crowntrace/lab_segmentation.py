"""Local research-only instance-mask upload API; each image retains its own pixel frame."""
from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from urllib.parse import parse_qs
from uuid import uuid4
import json
import re
import shutil

from PIL import Image, ImageOps, UnidentifiedImageError
import numpy as np
from .lab_batch_map import identify, compose, compose_workspace, BATCH_FILES
from .dataset import ROOT

MAX_UPLOAD = 32 * 1024**2
WORKSPACE_PHOTO_SUFFIXES = {'.jpg', '.jpeg', '.png', '.avif'}
PROFILES = {"mopad": "MOPAD · Mahkota pilot + kategori visual",
            "mopad_hr": "MOPAD · Resolusi tinggi (lebih sensitif)",
            "roboflow_prompt": "CrownPrompt Detail · Trees v3",
            "roboflow_fast": "CrownPrompt Fast · Trees v3"}
PROFILES.update({"mopad_recall":"MOPAD multiskala — deteksi lebih peka",
                 "general_recall":"Detektor umum tiga dataset",
                 "general_v2":"Detektor umum empat dataset",
                 "scale_recall":"Detektor CrownTrace berbasis skala",
                 "close_recall":"Tajuk drone resolusi dekat",
                 "peru_recall":"Tajuk kebun jarang (Peru)"})
PROFILES.update({'sawitguard':'SawitGuard YOLO12n (eksperimen)',
                 'sawitguard_peru':'SawitGuard YOLO12n Peru (eksperimen)'})
HINTS={'auto','wide','medium','close','single','temporal','sawitguard','sawitguard_peru'}


def workspace_profile(recommended,hint,ready):
    if hint not in HINTS:raise ValueError('Jenis citra tidak dikenal.')
    explicit={'wide':'mopad_recall','medium':'roboflow_prompt','close':'close_recall','single':'peru_recall',
              'temporal':'roboflow_fast',
              'sawitguard':'sawitguard','sawitguard_peru':'sawitguard_peru'}
    automatic={'mopad':'mopad_recall','roboflow_prompt':'roboflow_prompt','close_recall':'close_recall','peru_recall':'peru_recall'}
    # Unknown RGB imagery must not silently route to the tiny-crown specialist.
    # The three-domain class-agnostic model has substantially higher cross-domain F1.
    fallback=next((key for key in ('general_v2','general_recall','scale_recall','mopad_recall','mopad_hr') if ready.get(key,{}).get('ready')), 'mopad_hr')
    preferred=explicit.get(hint,automatic.get(recommended,fallback))
    if ready.get(preferred,{}).get('ready'):return preferred
    if hint!='auto':raise ValueError('Model jenis citra ini belum tersedia.')
    return fallback


def decode_photo(data, *, workspace):
    """Read one photo at native resolution, preserving orientation and alpha."""
    formats = ['JPEG', 'PNG', 'AVIF'] if workspace else ['JPEG', 'PNG']
    limit_mpx = 25 if workspace else 9
    try:
        with Image.open(BytesIO(data), formats=formats) as handle:
            if handle.width * handle.height > limit_mpx * 1_000_000:
                raise ValueError(f"Resolusi {handle.width} × {handle.height} melebihi batas {limit_mpx} megapiksel.")
            if handle.format == 'AVIF' and handle.n_frames != 1:
                raise ValueError("AVIF beranimasi. Pilih satu foto diam.")
            return ImageOps.exif_transpose(handle), handle.format
    except Image.DecompressionBombError as error:
        raise ValueError("Resolusi foto melebihi batas analisis.") from error
    except (OSError, KeyError, SyntaxError) as error:
        supported = 'JPG, PNG, atau AVIF' if workspace else 'JPG atau PNG'
        raise ValueError(f"Foto tidak dapat dibuka. Pilih berkas {supported} yang dapat dibuka di penampil gambar.") from error


FILES = {"original.png": "image/png", "overlay.png": "image/png",
         "summary.json": "application/json", "trees.csv": "text/csv; charset=utf-8",
         "crowns.coco.json": "application/json"}


class SegmentationLab:
    def __init__(self, store):
        self.root = Path(store) / "segmentation"
        self.lock = Lock()

    def examples(self):
        root=ROOT/'data/UJI_SENDIRI'
        mosaic=sorted((root/'07_MOPAD_MOSAIC_BERDEKATAN').glob('*.jpg'))
        large=sorted((root/'08_MOPAD_120_FOTO').glob('*.jpg'))
        separate=sorted((root/'01_MOPAD_HITUNG_DAN_MASK').glob('*.jpg'))[:1]+sorted((root/'04_PALANGKA_UJI_EKSTERNAL').glob('*.png'))[:1]
        maps=sorted((root/'06_PETA_GEOTIFF').glob('02_*.tif'))
        flight=ROOT/'results/mapping_20261126/palangka_mosaic_unique/Palangka_Mosaik_Relatif.png'
        full_map = root / '06_PETA_GEOTIFF'
        return {'mosaic':mosaic,'separate':separate,'map':maps,'large':large,'flight':[flight] if flight.is_file() else [],
                'orthomosaic':sorted(full_map.glob('01_*.tif')), 'blocks':sorted(full_map.glob('01_*.geojson'))}

    def status(self):
        from .photo import profile
        output = {}
        for key, label in PROFILES.items():
            try:
                detector, mask, _, _ = profile(key)
                ready = detector.is_file() and mask.is_file()
                if key in {'sawitguard','sawitguard_peru'} and ready:
                    from .pretrained import available
                    ready=available(detector)
                if key=='general_recall' and ready:
                    from hashlib import file_digest
                    proof=detector.parent/'test.json'
                    with detector.open('rb') as f: version=detector.name+'@'+file_digest(f,'sha256').hexdigest()[:12]
                    ready=proof.is_file() and json.loads(proof.read_text(encoding='utf8')).get('model')==version
                if key=='scale_recall' and ready:
                    from .scale_router import CONFIG
                    from .expert_router import spec
                    proof=CONFIG.parent/'test.json'
                    ready=proof.is_file() and json.loads(proof.read_text(encoding='utf8')).get('promote') is True and all(p.is_file() for p,_ in spec()) and (ROOT/'results/layers_20261126/peru_transfer/detector.pth').is_file()
            except (ValueError, OSError, KeyError):
                ready = False
            output[key] = {"name": label, "ready": ready}
        return {"profiles": output, "max_bytes": MAX_UPLOAD, "coordinate_mode": "pixel", "batch_maps": True,
                "workspace": 5, "photo_extensions": sorted(WORKSPACE_PHOTO_SUFFIXES)}

    def get(self, handler, path):
        if path == '/api/segmentation/examples':
            handler.send_json(200,{key:[{'name':f.name,'url':f'/api/segmentation/example/{key}/{i}'} for i,f in enumerate(files)] for key,files in self.examples().items()})
            return
        example=re.fullmatch(r'/api/segmentation/example/(mosaic|separate|map|large|flight|orthomosaic|blocks)/(\d{1,3})',path)
        if example:
            files=self.examples()[example[1]];i=int(example[2])
            if i<len(files):
                f=files[i]
                content_type = {'.jpg':'image/jpeg','.png':'image/png','.tif':'image/tiff','.geojson':'application/geo+json'}[f.suffix.lower()]
                handler.send_path(f,content_type);return
            handler.send_json(404,{'detail':'Contoh tidak tersedia.'});return
        if path == "/api/segmentation/status":
            handler.send_json(200, self.status())
            return
        batch = re.fullmatch(r"/api/segmentation/batch/([a-f0-9]{32})/([a-z_.]+)", path)
        if batch and batch[2] in BATCH_FILES:
            file = self.root / "batch" / batch[1] / batch[2]
            if file.is_file():
                handler.send_path(file, BATCH_FILES[batch[2]])
                return
        match = re.fullmatch(r"/api/segmentation/([a-f0-9]{32})/([a-z.]+)", path)
        if not match or match[2] not in FILES:
            handler.send_json(404, {"detail": "Berkas hasil tidak ditemukan."})
            return
        file = self.root / match[1] / match[2]
        if not file.is_file():
            handler.send_json(404, {"detail": "Berkas hasil tidak ditemukan."})
            return
        handler.send_path(file, FILES[match[2]], match[2] if match[2].endswith((".csv", ".json")) else None)

    def post(self, handler, query):
        params = parse_qs(query)
        model = params.get("profile", ["auto"])[0]
        if model not in {"auto", "workspace"} and model not in PROFILES:
            handler.send_json(400, {"detail": "Profil segmentasi tidak dikenal."})
            return
        try:
            length = int(handler.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_UPLOAD:
                handler.send_json(413, {"detail": "Gunakan satu JPEG/PNG hingga 32 MiB."})
                return
            if handler.headers.get_content_type() not in {"image/jpeg", "image/png", "application/octet-stream"}:
                raise ValueError("Gunakan JPEG atau PNG.")
            handler.connection.settimeout(60)
            data = handler.rfile.read(length)
            if len(data) != length:
                raise ValueError("Unggahan belum lengkap.")
            result = self.analyze_bytes(data, params.get("filename", ["foto"])[0], model)
            handler.send_json(201, result)
        except (ValueError, UnidentifiedImageError, Image.DecompressionBombError, TimeoutError) as error:
            handler.send_json(422, {"detail": str(error) or "Citra tidak dapat dibaca."})
        except OSError:
            handler.send_json(503, {"detail": "Citra, bobot atau penyimpanan lokal tidak dapat diproses."})

    def analyze_bytes(self, data, name, model="workspace", *, hint='auto'):
        """Shared local engine for direct technical tests and durable projects."""
        if not 0 < len(data) <= MAX_UPLOAD:
            raise ValueError("Batas satu foto adalah 32 MiB.")
        workspace = model == "workspace"
        oriented, input_format = decode_photo(data, workspace=workspace)
        coverage=None
        if workspace and ('A' in oriented.getbands() or 'transparency' in oriented.info):
            alpha=np.asarray(oriented.convert('RGBA').getchannel('A'))
            if (alpha==0).all():raise ValueError('Foto transparan dan tidak memiliki piksel yang terlihat.')
            if (alpha==0).any():coverage=alpha>0
        provenance = identify(data, oriented=oriented)
        profiles = self.status()['profiles']
        routing_basis='explicit_profile'
        if workspace:
            model=workspace_profile(provenance['recommended'],hint,profiles)
            routing_basis=('user_image_type' if hint!='auto' else provenance['identification_basis']
                           if provenance['recommended'] else 'unverified_auto_fallback'
                           if model.startswith('mopad') else 'unverified_auto_estimate')
        if model == "auto":
            model = provenance["recommended"]
            routing_basis=provenance['identification_basis']
            if model is None:
                raise ValueError("Citra tidak dikenali. Pilih profil model secara manual.")
        unverified_domain=bool(provenance.get('unverified_domain') or provenance['recommended'] is None)
        if model not in PROFILES or not profiles[model]["ready"]:
            raise ValueError("Bobot profil belum tersedia.")
        image=oriented.convert('RGB')
        if coverage is not None:
            image.paste((0,0,0),mask=Image.fromarray((~coverage).astype(np.uint8)*255))
        name = name.replace("\\", "/").split("/")[-1][:160]
        identifier = uuid4().hex
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free < image.width*image.height*9 + 64*1024**2:
            raise ValueError("Ruang penyimpanan kurang untuk menyimpan hasil.")
        target = self.root / identifier
        from .photo import analyze
        import torch
        with self.lock, TemporaryDirectory(dir=self.root) as tmp:
            torch.set_num_threads(4)
            source = Path(tmp) / "input.png"
            image.save(source)
            started = perf_counter()
            result = analyze(source, target, model, large_photo=workspace, **({'coverage':coverage} if coverage is not None else {}), **({'class_agnostic':True} if workspace and unverified_domain and model.startswith('mopad') else {}))
            image.save(target / "original.png")
            result.update(source=name, id=identifier, profile_label=PROFILES[model], input_format=input_format,
                          placement=provenance["placement"], reference_count=provenance["reference_count"],
                          recommended_profile=provenance["recommended"], source_sha256=provenance["sha256"],
                          source_pixel_sha256=provenance['pixel_sha256'],
                          identification_basis=provenance['identification_basis'],routing_basis=routing_basis,
                          unverified_domain=unverified_domain,
                          elapsed_seconds=round(perf_counter()-started, 3),
                          note="Koordinat piksel per foto, bukan orthomosaic geografis. Kategori visual bukan diagnosis.",
                          files={key: f"/api/segmentation/{identifier}/{key}" for key in FILES})
            if coverage is not None:
                result.update(input_has_nodata=True,input_valid_pct=round(100*float(coverage.mean()),2))
            coco_path = target / "crowns.coco.json"
            coco = json.loads(coco_path.read_text(encoding="utf-8"))
            coco["images"][0]["file_name"] = name
            coco_path.write_text(json.dumps(coco, ensure_ascii=False), encoding="utf-8")
            (target / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    def batch(self, handler, *, workspace=False):
        try:
            size = int(handler.headers.get("Content-Length", "0"))
            if not 0 < size <= 32768 or handler.headers.get_content_type() != "application/json":
                raise ValueError("Kirim daftar hasil analisis dalam JSON.")
            handler.connection.settimeout(30)
            payload = json.loads(handler.rfile.read(size))
            with self.lock:
                make = compose_workspace if workspace else compose
                result = make(self.root, payload.get("ids") if isinstance(payload, dict) else None, **({"mosaic_first":True} if workspace else {}))
            handler.send_json(201, result)
        except (ValueError, OSError, TypeError, KeyError) as error:
            handler.send_json(422, {"detail": str(error) or "Peta gabungan tidak dapat dibuat."})
