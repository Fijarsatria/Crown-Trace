"""Read-only readiness check: no ML imports, training or network requests."""
from importlib.util import find_spec
from pathlib import Path
import hashlib
import json
import sys

SYSTEM = Path(__file__).resolve().parents[1]
PROJECT = SYSTEM.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    errors = []
    required = [
        PROJECT / "Riset.ipynb",
        PROJECT / "Buka.cmd",
        SYSTEM / "buka.py",
        SYSTEM / "crowntrace/server.py",
        SYSTEM / "web/inventory_home.html",
        SYSTEM / "web/inventory.html",
        SYSTEM / "web/inventory.js",
        SYSTEM / "web/inventory.css",
        SYSTEM / "web/workspace.html",
        SYSTEM / "web/workspace.js",
        SYSTEM / "web/field_plan.html",
        SYSTEM / "web/field_plan.js",
        SYSTEM / "web/field_work.js",
        SYSTEM / "web/field_plan.css",
        SYSTEM / "results/expanded_train/best.pth",
        SYSTEM / "results/multiscale_train/best.pth",
        SYSTEM / "results/segment_pilot/best.pth",
        SYSTEM / "results/quality_recheck_20261129/audit.json",
    ]
    for path in required:
        if not path.is_file() or not path.stat().st_size:
            errors.append(str(path.relative_to(PROJECT)))
    dataset = SYSTEM / "data/roboflow_crowns_grouped_v1"
    print("DATASET SEGMENTASI:")
    for split, expected in [("train", (91, 2619)), ("val", (20, 451)), ("test", (20, 668))]:
        try:
            doc = json.loads((dataset / split / "_annotations.coco.json").read_text(encoding="utf-8-sig"))
            counts = (len(doc["images"]), len(doc["annotations"]))
            missing = [r["file_name"] for r in doc["images"] if not (dataset / split / r["file_name"]).is_file()]
            if counts != expected or missing:
                errors.append(f"Dataset {split}: counts {counts}, missing {len(missing)}")
            print(f"  {split.upper():5s}: {counts[0]} gambar, {counts[1]} mask")
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"Dataset {split}: {e}")
    test = SYSTEM / "data/contoh_webgis"
    sources = SYSTEM / "data/UJI_SENDIRI"
    cases = {
        "Satu-foto": (1, ["02_TREES_SEGMENTASI_DETAIL_FAST"]),
        "Foto-beririsan": (24, ["07_MOPAD_MOSAIC_BERDEKATAN"]),
        "Dua-lokasi": (2, ["01_MOPAD_HITUNG_DAN_MASK", "04_PALANGKA_UJI_EKSTERNAL"]),
        "GeoTIFF": (1, ["06_PETA_GEOTIFF"]),
    }
    print("\nFOTO UJI:")
    for case, (expected, dirs) in cases.items():
        files = sorted(p for p in (test / case).glob("*") if p.is_file())
        print(f"  {case}: {len(files)} file")
        if len(files) != expected:
            errors.append(f"{case}: expected {expected}, found {len(files)}")
        for file in files:
            matches = [sources / d / file.name for d in dirs]
            if not any(source.is_file() and digest(source) == digest(file) for source in matches):
                errors.append(f"Sample changed: {case}/{file.name}")
    for directory in ["siit_detection_v1", "roboflow_crowns_yolo_v1"]:
        try:
            cfg = json.loads((SYSTEM / "data" / directory / "data.yaml").read_text(encoding="utf-8-sig"))
            if not Path(cfg["path"]).is_dir():
                errors.append(f"data.yaml path invalid: {directory}")
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"data.yaml {directory}: {e}")
    aug = SYSTEM / "data/roboflow_crowns_multiscale_v2"
    if (aug / "manifest.json").is_file():
        try:
            m = json.loads((aug / "manifest.json").read_text(encoding="utf-8"))
            for split in ("train", "val", "test"):
                if digest(dataset / split / "_annotations.coco.json") != m["source_split_sha256"][split]:
                    errors.append("Multiscale source split changed: " + split)
            for row in m["mosaics"]:
                path = aug / "images/train" / row["file"]
                if not path.is_file() or digest(path) != row["sha256"]:
                    errors.append("Multiscale image missing/changed: " + row["file"])
            print(f"\nVARIANT MULTISCALE: {m['total_training_images']} train images; {m['combined']['occurrences']} mask occurrences; val/test unchanged.")
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"Multiscale: {e}")
    review = SYSTEM / "data/mopad_small_crown_review_v1"
    if (review / "scope.json").is_file():
        try:
            m=json.loads((review/"scope.json").read_text(encoding="utf-8"))
            if len(list((review/"images").glob("*.png"))) != m["tiles"] or not (review/"Review_Annotations.html").is_file():
                errors.append("Train review pack incomplete.")
            print(f"REVIEW TRAIN: {m['tiles']} tiles, {m['source_small_box_centers']} small box candidates; {m['reviewed_tiles']} reviewed (not gold).")
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"Train review: {e}")
    registry = SYSTEM / "research/dataset_registry_20261129.json"
    if registry.is_file():
        try:
            rows = json.loads(registry.read_text(encoding="utf-8"))["items"]
            if len({r["id"] for r in rows}) != len(rows) or not (SYSTEM/"research/DATASET_CATALOG_20261129.html").is_file():
                errors.append("Dataset catalog incomplete or duplicate IDs.")
            if any(not r["source_url"].startswith("https://") for r in rows):
                errors.append("Dataset catalog source URL invalid.")
            print(f"KATALOG DATA: {len(rows)} source entries/leads (not all downloaded).")
        except (OSError, ValueError, KeyError) as e:
            errors.append(f"Dataset catalog: {e}")
    try:
        nb = json.loads((PROJECT / "Riset.ipynb").read_text(encoding="utf-8"))
        for i, cell in enumerate(nb["cells"]):
            if cell["cell_type"] == "code":
                compile("".join(cell["source"]), f"notebook-cell-{i}", "exec")
    except (OSError, ValueError, SyntaxError, KeyError) as e:
        errors.append(f"Notebook: {e}")
    web_missing = [p for p in ["numpy", "PIL", "pyproj", "torch"] if find_spec(p) is None]
    research_missing = [p for p in ["ipykernel", "ultralytics", "torchvision", "pycocotools"] if find_spec(p) is None]
    print("\nPYTHON:", sys.executable)
    print("WebGIS dependency metadata:", "TERSEDIA" if not web_missing else ", ".join(web_missing))
    print("Training notebook dependency metadata:", "TERSEDIA" if not research_missing else "BELUM LENGKAP: " + ", ".join(research_missing))
    print("Catatan: metadata bukan bukti runtime ML atau kompatibilitas GPU.")
    if errors:
        print("\nPERIKSA:")
        for err in errors:
            print(" -", err)
        return 1
    print("\nPASS: tata letak, dataset, bobot, 28 contoh uji, dan sintaks notebook ditemukan.")
    print("Klik dua kali Buka.cmd untuk membuka beranda CrownTrace.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
