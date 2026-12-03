"""Count and delineate individual oil palms in one overhead RGB photo."""

import argparse
from collections import Counter
from dataclasses import replace
from functools import lru_cache
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageOps
import torch

from .compact import CompactDetector
from .dataset import ROOT
from .inference import fuse, windows
from .prepare_annotation_drafts import encode_rle
from .segment import CrownMaskPredictor
from .pretrained import WEIGHTS as PRETRAINED_WEIGHTS
from .survey import DETECT_WEIGHTS, SEGMENT_WEIGHTS

CROWN_RUN = ROOT / "results/contour_20261125/selected"
RESEARCH_PROFILES = {"roboflow_prompt": ROOT / "results/iteration_20261126/selected_detail",
                     "roboflow_fast": ROOT / "results/iteration_20261126/selected_fast"}
RECALL_WEIGHTS=ROOT/'results/multiscale_train/best.pth'
GENERAL_WEIGHTS=ROOT/'results/general_recall_20261129/best.pth'
GENERAL_V2=ROOT/'results/general_v2_20261129'
SCALE_CONFIG=ROOT/'results/scale_router_20261129/router.json'
COLORS = {"Healthy": (93, 232, 150), "Yellow": (255, 213, 109), "Dead": (255, 135, 133),
          "Small": (155, 207, 252), "palm_crown": (86, 247, 190)}


def profile(name):
    if name in PRETRAINED_WEIGHTS:
        cutoff = .15 if name == 'sawitguard' else .35
        return PRETRAINED_WEIGHTS[name], profile('roboflow_prompt')[1], 640, cutoff
    if name in {"mopad", "mopad_hr"}:
        return DETECT_WEIGHTS, SEGMENT_WEIGHTS, 1024 if name == "mopad_hr" else 640, .40
    if name=='mopad_recall':return RECALL_WEIGHTS,SEGMENT_WEIGHTS,1024,.35
    if name in {'general_recall','general_v2','scale_recall','close_recall','peru_recall'}:
        _,mask,_,_=profile('roboflow_prompt')
        if name=='general_recall':return GENERAL_WEIGHTS,mask,1024,.30
        if name=='general_v2':
            report=GENERAL_V2/'test.json'
            if not report.is_file():raise ValueError('Generalis empat sumber belum selesai diuji.')
            evidence=json.loads(report.read_text(encoding='utf8'))
            if not evidence.get('promote'):raise ValueError('Kandidat generalis tidak lolos pengujian.')
            return GENERAL_V2/'deployed.pth',mask,1024,evidence['config']['threshold']
        if name=='close_recall':return ROOT/'results/deep_20261126/ganoderma_detector/detector.pth',mask,1024,.35
        if name=='peru_recall':return ROOT/'results/layers_20261126/peru_transfer/detector.pth',mask,1024,.15
        return SCALE_CONFIG,mask,1024,.05  # Each expert applies its own frozen cutoff.
    run = RESEARCH_PROFILES.get(name, CROWN_RUN)
    if name != "roboflow" and name not in RESEARCH_PROFILES:
        raise ValueError("Unknown photo model profile.")
    if not (run / "training.json").is_file():
        raise ValueError("Research model is not available.")
    training = json.loads((run / "training.json").read_text(encoding="utf-8"))
    return (run / training["detector"]["checkpoint"], run / training["mask"]["checkpoint"],
            1024, training["selection"]["selected"]["count_cutoff"])


def survey_tile_size(name):
    return 640 if name in {"close_recall", "roboflow_prompt", "roboflow_fast"} else 1024


@lru_cache(maxsize=4)
def _models(weights, mask_weights):
    if weights in PRETRAINED_WEIGHTS.values():
        from .pretrained import SawitGuardDetector
        return SawitGuardDetector(weights), CrownMaskPredictor(mask_weights)
    if weights==SCALE_CONFIG:
        from .scale_router import ScaleRouter
        return ScaleRouter(),CrownMaskPredictor(mask_weights)
    return CompactDetector(weights), CrownMaskPredictor(mask_weights)


def analyze(path, destination, profile_name, *, large_photo=False, coverage=None, class_agnostic=False):
    weights, mask_weights, input_mode, threshold = profile(profile_name)
    detector, segmenter = _models(weights, mask_weights)
    with Image.open(path) as handle:
        if handle.format not in ("JPEG", "PNG") or handle.width * handle.height > (25_000_000 if large_photo else 9_000_000):
            raise ValueError("Gunakan foto udara JPEG/PNG dalam batas ukuran halaman.")
        image = ImageOps.exif_transpose(handle).convert("RGB")
    tiled=coverage is not None or (large_photo and profile_name in {'mopad_recall','general_recall','general_v2','scale_recall','close_recall','peru_recall','roboflow_prompt','roboflow_fast',*PRETRAINED_WEIGHTS} and max(image.size)>1536)
    if hasattr(detector,'routes'):detector.routes.clear()
    if tiled:
        # Same tile selection and edge-aware fusion as the registered benchmark.
        # Coverage is independent of pixel color: black pixels can be valid data.
        from .survey import grid, candidates as scan, select
        if coverage is not None:coverage=np.asarray(coverage,dtype=bool)
        if coverage is not None and coverage.shape != (image.height, image.width):
            raise ValueError("Mask cakupan tidak sesuai ukuran mosaik.")
        rgb = np.asarray(image)

        class Raster:
            def window(self, rect, **_):
                x, y, r, b = rect
                valid=np.full((b-y,r-x),255,dtype=np.uint8) if coverage is None else coverage[y:b,x:r].astype(np.uint8)*255
                return np.dstack((rgb[y:b, x:r],valid)).tobytes()

        tile_size=640 if profile_name in {'close_recall','roboflow_prompt','roboflow_fast'} else 1024
        tiles = list(grid(image.width, image.height, tile_size, .20))
        raw, _ = scan(Raster(), detector, threshold, tiles, lambda *_: None, tile_size)
        candidates = select(raw, tiles)
    elif large_photo and profile_name.startswith("mopad") and max(image.size)>1536:
        detections=[]
        for view, rect in enumerate(windows(*image.size,1024,.20),1):
            x,y,_,_=rect
            for d in detector.predict(image.crop(rect),1024):
                if d.score >= threshold:
                    a,b,c,e=d.box
                    detections.append(replace(d,box=(a+x,b+y,c+x,e+y),view=view))
        candidates=fuse(detections, center_ratio=.28)
    else:
        candidates = fuse(detector.predict(image, input_mode), center_ratio=0)
    boxes = [d for d in candidates if d.score >= threshold]
    if class_agnostic:
        boxes=[replace(d,label="palm_crown") for d in boxes]
    output_labels=("palm_crown",) if class_agnostic else detector.labels
    annotated = image.copy()
    draw = ImageDraw.Draw(annotated)
    rows, annotations = [], []
    palette = {label: index + 1 for index, label in enumerate(output_labels)}
    for index, (det, (window, predicted)) in enumerate(zip(boxes, segmenter.masks(image, boxes), strict=True), 1):
        x, y, right, bottom = window
        mask = Image.fromarray(predicted).resize((right - x, bottom - y), Image.Resampling.NEAREST)
        binary = np.asarray(mask, dtype=bool)
        if coverage is not None:
            binary = binary & coverage[y:bottom, x:right]
        area = int(binary.sum())
        color = COLORS[det.label]
        if area:
            annotated.paste(color, window, Image.fromarray(binary.astype(np.uint8) * 112))
            ys, xs = np.nonzero(binary)
            left, top = int(xs.min()), int(ys.min())
            coco_bbox = [x + left, y + top, int(xs.max()) + 1 - left, int(ys.max()) + 1 - top]
            annotations.append({"id": index, "image_id": 1, "category_id": palette[det.label],
                                "segmentation": encode_rle(binary, window, image.size), "area": area,
                                "bbox": coco_bbox, "iscrowd": 0, "score": det.score})
        cx, cy = det.center
        draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=color, outline="#133323")
        rows.append({"id": index, "label": det.label, "score": round(det.score, 5),
                     "x_px": round(cx, 2), "y_px": round(cy, 2), "mask_px": area})
    counts = Counter(row["label"] for row in rows)
    result = {"source": path.name, "coordinate_unit": "pixel", "width": image.width, "height": image.height,
              "profile": profile_name, "detector": detector.version, "segmenter": segmenter.version,
              "score_threshold": threshold, "trees": len(rows), "crowns": len(annotations),
              "counts": {label: counts[label] for label in output_labels}, "condition_labels_available": not class_agnostic and set(output_labels)!={"palm_crown"}}
    if hasattr(detector,'routes'):result['detector_routes']=dict(detector.routes)
    if profile_name=='mopad_recall':result['review_candidates']=sum(.35<=row['score']<.40 for row in rows)
    coco = {"images": [{"id": 1, "file_name": path.name, "width": image.width, "height": image.height}],
            "categories": [{"id": i, "name": name} for name, i in palette.items()], "annotations": annotations}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as stage:
        folder = Path(stage) / "result"
        folder.mkdir()
        annotated.save(folder / "overlay.png")
        (folder / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        (folder / "crowns.coco.json").write_text(json.dumps(coco) + "\n", encoding="utf-8")
        with (folder / "trees.csv").open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=("id", "label", "score", "x_px", "y_px", "mask_px"))
            writer.writeheader()
            writer.writerows(rows)
        if destination.exists():
            raise FileExistsError(destination)
        folder.rename(destination)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("mopad", "mopad_hr", "mopad_recall", "general_recall", "general_v2", "scale_recall", "close_recall", "peru_recall", "roboflow", "roboflow_prompt", "roboflow_fast", *PRETRAINED_WEIGHTS), default="mopad")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Pilih folder keluaran baru.")
    torch.set_num_threads(4)
    result = analyze(args.image, args.output, args.profile)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
