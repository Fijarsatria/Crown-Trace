from io import BytesIO
import json
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from docx import Document
from openpyxl import load_workbook
from PIL import Image
import pytest

from crowntrace import inventory
from crowntrace.workspace_projects import WorkspaceProjects
from test_workspace_projects import wait


def test_append_remaps_correction_and_exports(tmp_path):
    segmentation = SimpleNamespace(root=tmp_path / "segmentation")
    calls = []

    def analyze(path, name, progress):
        ident = uuid4().hex
        calls.append((ident, name))
        return {"id": ident, "source": name, "trees": 2, "crowns": 0}

    def compose(ids):
        ident = uuid4().hex
        folder = segmentation.root / "batch" / ident
        folder.mkdir(parents=True)
        inset = 18 if len(ids) > 1 else 0
        base = [
            {"id": "CT-3" if inset else "CT-1", "center": [30 + inset, 30]},
            {"id": "CT-2", "center": [65 + inset, 65]},
        ]
        if inset:
            base.insert(0, {"id": "CT-1", "center": [12, 90]})
        tiles = [{"id": ids[0], "rect": [inset, 0, 100 + inset, 100]}]
        if inset:
            tiles.append({"id": ids[1], "rect": [0, 65, 80, 100]})
        Image.new("RGB", (120, 100), "#36604a").save(folder / "original.jpg")
        (folder / "summary.json").write_text(json.dumps({"tiles": tiles, "objects": base}), encoding="utf-8")
        return {"areas": [{"id": ident, "mode": "relative_mosaic", "width": 120, "height": 100,
                           "images": len(ids), "source_files": [name for _, name in calls],
                           "displayed_candidates": len(base), "files": {"summary.json": "/result"}}]}

    service = WorkspaceProjects(tmp_path, segmentation, photo_runner=analyze, composer=compose)
    p = service.create({"name": "Kebun uji", "files": [{"name": "A.jpg", "size": 1}]})
    pid = p["id"]

    def upload(p, content):
        service.upload(pid, p["files"][-1]["id"], 1, BytesIO(content))
        service.start(pid)
        wait(service, pid, {"done"})

    def change(kind, **params):
        p = service._load(pid)
        area = p["areas"][0]["id"]
        result = inventory.edit(service, p, {"area": area, "revision": p.get("inventory_revision", 0),
                                             "kind": kind, **params})
        service._save(p)
        return result

    upload(p, b"a")
    change("remove", marker="CT-1")
    change("add", point=[45, 48])
    change("road", points=[[20, 15], [85, 25]])
    change("move", marker="CT-2", point=[73, 71])
    pending = service.append(pid, {"files": [{"name": "B.jpg", "size": 1}]})
    assert pending["succeeded"] == 1 and pending["waiting"] == 1
    upload(pending, b"b")
    assert [name for _, name in calls] == ["A.jpg", "B.jpg"]

    p = service._load(pid)
    area = p["areas"][0]["id"]
    result = inventory.area_view(service, p, area)
    assert result["unresolved"] == 0
    assert len(result["points"]) == 3
    assert next(point for point in result["points"] if point["id"] == "CT-2")["center"] == [91, 71]
    assert result["roads"][0]["path"][0] == [38, 15]
    assert not any(point["id"] == "CT-3" for point in result["points"])
    assert inventory.project_counts(service, p) == {area: 3}

    with pytest.raises(ValueError, match="sudah berubah"):
        inventory.edit(service, p, {"area": area, "kind": "undo", "revision": 0})

    wb = load_workbook(BytesIO(inventory.export(service, p, "xlsx")[0]))
    assert wb["Titik pohon"].max_row == 4
    assert wb["Rekap sensus"]["D5"].value == 3
    word = Document(BytesIO(inventory.export(service, p, "docx")[0]))
    assert word.tables[0].rows[1].cells[3].text == "3"
    assert inventory.export(service, p, "pdf")[0].startswith(b"%PDF-")
    with ZipFile(BytesIO(inventory.export(service, p, "layers")[0])) as archive:
        data = json.loads(archive.read("Area-1/layer-piksel.json"))
    assert len(data["points"]) == 3 and len(data["roads"]) == 1


def test_geotiff_import_and_geographic_export(tmp_path):
    ident = uuid4().hex
    root = tmp_path / ident / "result"
    root.mkdir(parents=True)
    Image.new("RGB", (100, 100), "#36604a").save(root / "preview.png")
    details = {"georeference": {"affine": [110, .00001, 0, 0, 0, -.00001], "crs": "EPSG:4326"},
               "trees": [{"id": "CT-1", "center": [50, 50], "score": .9}]}
    (root / "map.json").write_text(json.dumps(details), encoding="utf-8")
    (root / "summary.json").write_text('{"blocks":[]}', encoding="utf-8")
    project = {"name": "Geo test", "status": "done", "files": [],
               "areas": [{"id": ident, "mode": "geotiff", "name": "Area 1",
                          "width": 100, "height": 100, "displayed_candidates": 1}]}
    service = SimpleNamespace(surveys=SimpleNamespace(root=tmp_path))
    outer = [[110, 0], [110.001, 0], [110.001, -.001], [110, -.001], [110, 0]]
    geo = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [outer]}, "properties": {"name": "Blok B"}}]}
    view = inventory.edit(service, project, {"kind": "import_blocks", "area": ident, "revision": 0, "geojson": geo})
    assert view["points"][0]["block"] == "Blok B"
    with ZipFile(BytesIO(inventory.export(service, project, "layers")[0])) as archive:
        result = json.loads(archive.read("Area-1/pohon.geojson"))
    assert result["features"][0]["geometry"]["coordinates"] == [110.0005, -.0005]
