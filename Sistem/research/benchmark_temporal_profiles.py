"""Compare deployed survey profiles and measure sensitivity to exposure changes."""

import argparse
from base64 import b64decode
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from PIL import Image, ImageEnhance
import torch

from crowntrace.benchmark import ranked_ap
from crowntrace.dataset import ROOT
from crowntrace.evaluate_coco_crowns import IOU_THRESHOLDS, LocalMask, bbox_window
from crowntrace.photo import _models, profile, survey_tile_size
from crowntrace.survey import candidates, encode_objects, grid, select
from crowntrace.train_coco_crowns import mask_pixels, read_split
from research.contour_refit import overlap_matrix


PROFILES = ("roboflow_prompt", "roboflow_fast", "general_recall", "mopad_recall")


class ImageRaster:
    def __init__(self, image):
        self.pixels = np.asarray(image.convert("RGBA"))

    def window(self, rect, **_):
        left, top, right, bottom = rect
        return self.pixels[top:bottom, left:right].tobytes()


def infer(image, detector, segmenter, tile_size, threshold):
    raster = ImageRaster(image)
    tiles = list(grid(*image.size, tile_size, .20))
    progress = lambda *_: None
    proposals, _ = candidates(raster, detector, threshold, tiles, progress, tile_size)
    objects = encode_objects(raster, select(proposals, tiles), tiles, segmenter, progress)
    masks, scores = [], []
    for obj in objects:
        if "mask" not in obj:
            continue
        height, width = obj["mask_shape"]
        bits = np.frombuffer(b64decode(obj["mask"]), dtype=np.uint8)
        pixels = np.unpackbits(bits, count=height * width).reshape(height, width).astype(bool)
        masks.append(LocalMask.resized(tuple(obj["crop"]), pixels))
        scores.append(obj["score"])
    return masks, scores


def area_changes(first, second):
    overlaps = overlap_matrix(first, second)
    pairs = np.argwhere(overlaps >= .5)
    ranked = sorted(pairs, key=lambda pair: -overlaps[tuple(pair)])
    used_a, used_b, changes = set(), set(), []
    for i, j in ranked:
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        changes.append(abs(second[j].area - first[i].area) / first[i].area)
    return changes


def measure(name, tiles, mask_checkpoint=None):
    weights, mask, _, cutoff = profile(name)
    detector, segmenter = _models(weights, mask_checkpoint or mask)
    tile_size = survey_tile_size(name)
    matrices, scores, changes = {}, {}, []
    ref_count = before_count = after_count = 0
    started = perf_counter()
    for index, tile in enumerate(tiles):
        with Image.open(tile.path) as source:
            image = source.convert("RGB")
        reference = []
        for box, polygon in tile.regions:
            window = bbox_window(box.box, image)
            pixels = np.asarray(mask_pixels(polygon, window)) > 0
            reference.append(LocalMask(window, pixels, int(pixels.sum())))
        original, scores[index] = infer(image, detector, segmenter, tile_size, cutoff)
        altered = ImageEnhance.Brightness(image).enhance(1.12)
        second, _ = infer(altered, detector, segmenter, tile_size, cutoff)
        matrices[index] = overlap_matrix(original, reference)
        changes.extend(area_changes(original, second))
        ref_count += len(reference)
        before_count += len(original)
        after_count += len(second)
    ap = ranked_ap(matrices, scores, IOU_THRESHOLDS)
    return {
        "detector": detector.version, "segmenter": segmenter.version, "tile_size": tile_size, "threshold": cutoff,
        "images": len(tiles), "reference_masks": ref_count, "operating_ap50": float(ap[0]),
        "operating_ap75": float(ap[5]), "operating_ap50_95": float(np.mean(ap)),
        "repeat_pairs": len(changes), "repeat_mask_f1": 2 * len(changes) / max(1, before_count + after_count),
        "predictions_original": before_count, "predictions_brighter": after_count,
        "median_abs_area_change": median(changes) if changes else None,
        "pairs_above_change_threshold": sum(value >= .25 for value in changes),
        "seconds": round(perf_counter() - started, 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contour160", type=Path, help="Evaluate the existing 160 px mask with the same Fast detector.")
    parser.add_argument("--reuse", type=Path, help="Reuse measurements from this benchmark on the same splits.")
    args = parser.parse_args()
    torch.set_num_threads(4)
    dataset = ROOT / "data/roboflow_crowns_grouped_v1"
    validation = read_split(dataset, "val")
    test = read_split(dataset, "test")
    if {tile.group for tile in validation} & {tile.group for tile in test}:
        raise ValueError("Validation and test groups overlap.")
    previous = json.loads(args.reuse.read_text("utf-8")) if args.reuse else {}
    development = previous.get("validation", {})
    configurations = {name: (name, None) for name in PROFILES}
    if args.contour160:
        configurations["contour160"] = ("roboflow_fast", args.contour160.resolve(strict=True))
    for name, configuration in configurations.items():
        if name in development:
            continue
        model, mask = configuration
        development[name] = measure(model, validation, mask)
        print("Validation", name, development[name], flush=True)
    selected = max(configurations, key=lambda name: (
        development[name]["operating_ap75"], development[name]["repeat_mask_f1"]
    ))
    results = {}
    for name in dict.fromkeys((selected, "general_recall")):
        model, mask = configurations[name]
        results[name] = previous.get("test", {}).get(name) or measure(model, test, mask)
        print("Test", name, results[name], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump({"dataset": "Trees v3 grouped native masks", "selection": "validation AP75, then repeat mask F1",
                   "repeat_exposure": 1.12, "selected": selected, "validation": development,
                   "test": results, "scope": "Exploratory tiles with synthetic exposure change, not repeat flights."},
                  handle, indent=2)


if __name__ == "__main__":
    main()
