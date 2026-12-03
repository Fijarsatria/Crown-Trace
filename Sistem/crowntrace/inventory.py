"""Editable census layers. Edits are attached to source pixels, not mosaic IDs."""
from csv import DictReader
import json
import math
import re
from uuid import uuid4

from pyproj import Transformer
from pyproj.exceptions import ProjError

ID = re.compile(r"[a-f0-9]{32}")
MAX_EDITS = 10000


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def contains(ring, point):
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
        cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        if abs(cross) < 1e-7 and min(ax, bx) <= x <= max(ax, bx) and min(ay, by) <= y <= max(ay, by):
            return True
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def block_at(blocks, point):
    for block in blocks:
        for outer, *holes in block["polygons"]:
            if contains(outer, point) and not any(contains(hole, point) for hole in holes):
                return block["name"]
    return None


def coordinates(value, width, height):
    if not isinstance(value, list) or len(value) != 2 or any(type(v) not in (int, float) or abs(v) > 1e12 or not math.isfinite(v) for v in value):
        raise ValueError("Posisi di peta tidak valid.")
    x, y = value
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Pilih posisi di dalam citra.")
    return x, y


class Area:
    def __init__(self, service, project, ident):
        if not ID.fullmatch(ident):
            raise FileNotFoundError()
        self.area = next((a for a in project["areas"] if a.get("id") == ident), None)
        if not self.area:
            raise FileNotFoundError()
        a = self.area
        self.width, self.height = a["width"], a["height"]
        self.points, self.blocks, self.roads = {}, [], []
        self.tiles = {}
        self.geo = None
        self.unresolved = 0
        self.added = self.removed = self.moved = 0
        self.initial_count = a["displayed_candidates"]
        if a["mode"] == "geotiff":
            root = service.surveys.root / ident / "result"
            details = read(root / "map.json")
            self.image = root / "preview.png"
            self.geo = details.get("georeference")
            self.tiles[ident] = (0, 0, self.width, self.height)
            for tree in details["trees"]:
                self.points[str(tree["id"])] = {**tree, "id": str(tree["id"]), "source": "model"}
            metadata = read(root / "summary.json").get("blocks", [])
            for index, shape in enumerate(details.get("blocks", [])):
                name = metadata[index]["block"] if index < len(metadata) else f"Blok {index + 1}"
                polygons = [shape["coordinates"]] if shape["type"] == "Polygon" else shape["coordinates"]
                self.blocks.append({"name": name, "polygons": polygons})
        elif a["mode"] == "fallback":
            root = service.segmentation.root / ident
            self.image = root / "original.png"
            self.tiles[ident] = (0, 0, self.width, self.height)
            with (root / "trees.csv").open(encoding="utf-8-sig", newline="") as source:
                for row in DictReader(source):
                    key = f'CT-{int(row["id"]):05d}'
                    self.points[key] = {"id": key, "center": [float(row["x_px"]), float(row["y_px"])],
                                        "score": float(row["score"]), "source": "model"}
        else:
            root = service.segmentation.root / "batch" / ident
            self.image = root / "original.jpg"
            details = read(root / "summary.json")
            self.tiles = {tile["id"]: tile["rect"] for tile in details["tiles"]}
            self.points = {p["id"]: {**p, "score": p.get("confidence"), "source": "model"} for p in details["objects"]}
        for change in project.get("inventory", []):
            self.apply(change)

    def anchor(self, position):
        x, y = coordinates(position, self.width, self.height)
        choices = []
        for ident, (left, top, right, bottom) in self.tiles.items():
            margin = min(x - left, y - top, right - x, bottom - y)
            if left <= x < right and top <= y < bottom:
                choices.append((margin, ident, (x - left) / (right - left), (y - top) / (bottom - top)))
        if not choices:
            raise ValueError("Posisi berada di luar cakupan foto.")
        _, ident, u, v = max(choices)
        return [ident, u, v]

    def project(self, anchor):
        ident, u, v = anchor
        if ident not in self.tiles:
            return None
        left, top, right, bottom = self.tiles[ident]
        return [left + u * (right - left), top + v * (bottom - top)]

    def resolve(self, change, position):
        key = change["target"]
        same_map = change["area"] == self.area["id"]
        if same_map or key.startswith("manual-"):
            return key if key in self.points else None
        candidates = sorted((math.dist(p["center"], position), k)
                            for k, p in self.points.items() if p["source"] == "model")
        if not candidates:
            return None
        distance, found = candidates[0]
        # Do not silently remove a neighbouring palm after mosaic recompilation.
        tolerance = max(2.0, min(9.0, change["spacing"] * .34))
        if distance <= tolerance and (len(candidates) == 1 or candidates[1][0] > tolerance or distance < candidates[1][0] * .55):
            return found
        return None

    def apply(self, change):
        if change["kind"] == "road":
            road = [self.project(anchor) for anchor in change["anchors"]]
            if all(p is not None for p in road):
                self.roads.append({"id": change["id"], "path": road})
            elif any(p is not None for p in road):
                self.unresolved += 1
            return
        if change["kind"] == "blocks":
            if change["area"] == self.area["id"]:
                self.blocks = change["blocks"]
            return
        if change["anchor"][0] not in self.tiles:
            return
        position = self.project(change["anchor"])
        operation = change["kind"]
        if operation == "add":
            # If the newly composed mosaic detects the manually added palm, retain one record.
            if change["area"] != self.area["id"]:
                close = [(math.dist(p["center"], position), key) for key, p in self.points.items() if p["source"] == "model"]
                if close and min(close)[0] <= change["merge_radius"]:
                    self.points.pop(min(close)[1])
            self.points[change["id"]] = {"id": change["id"], "center": position, "source": "manual"}
            self.added += 1
            return
        key = self.resolve(change, position)
        moved = self.project(change["destination"]) if operation == "move" else None
        if key is None or (operation == "move" and moved is None):
            self.unresolved += 1
            return
        if operation == "remove":
            self.points.pop(key)
            self.removed += 1
        else:
            self.points[key] = {"id": key, "center": moved, "source": "manual"}
            self.moved += 1

    def view(self, project):
        result = []
        for item in self.points.values():
            row = dict(item)
            row["block"] = block_at(self.blocks, row["center"]) if self.blocks else row.get("block")
            result.append(row)
        return {"id": self.area["id"], "width": self.width, "height": self.height, "points": result,
                "roads": self.roads, "blocks": self.blocks, "geographic": bool(self.geo),
                "original_count": self.initial_count, "added": self.added, "removed": self.removed,
                "moved": self.moved, "unresolved": self.unresolved, "revision": project.get("inventory_revision", 0),
                "can_undo": any(self.applies(change) for change in project.get("inventory", [])),
                "mask_current": not (self.removed or self.moved)}

    def applies(self, change):
        if change["kind"] == "road":
            return any(anchor[0] in self.tiles for anchor in change["anchors"])
        if change["kind"] == "blocks":
            return change["area"] == self.area["id"]
        return change["anchor"][0] in self.tiles


def geo_transform(area, inverse=False):
    if not area.geo:
        raise ValueError("Impor perlu hasil GeoTIFF dengan referensi koordinat. Analisis ulang GeoTIFF lama bila diperlukan.")
    origin_x, a, b, origin_y, d, e = area.geo["affine"]
    if inverse:
        project = Transformer.from_crs("EPSG:4326", area.geo["crs"], always_xy=True)
        determinant = a * e - b * d

        def transform(lon, lat):
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("Koordinat GeoJSON harus berupa bujur dan lintang WGS84.")
            try:
                x, y = project.transform(lon, lat, errcheck=True)
            except ProjError as error:
                raise ValueError("Koordinat GeoJSON tidak dapat diproyeksikan ke citra.") from error
            x, y = x - origin_x, y - origin_y
            return [(x * e - y * b) / determinant, (a * y - d * x) / determinant]
    else:
        project = Transformer.from_crs(area.geo["crs"], "EPSG:4326", always_xy=True)

        def transform(x, y):
            return list(project.transform(origin_x + a * x + b * y, origin_y + d * x + e * y, errcheck=True))
    return transform


def import_layers(area, collection, mode):
    if not isinstance(collection, dict) or collection.get("type") != "FeatureCollection" or collection.get("crs"):
        raise ValueError("Pilih FeatureCollection GeoJSON WGS84.")
    features = collection.get("features")
    if not isinstance(features, list) or not 1 <= len(features) <= 200:
        raise ValueError("Pilih GeoJSON berisi 1-200 fitur.")
    transform = geo_transform(area, inverse=True)
    limit = 0

    def path(values, minimum):
        nonlocal limit
        if not isinstance(values, list) or len(values) < minimum:
            raise ValueError("Garis atau poligon tidak lengkap.")
        limit += len(values)
        if limit > 10000:
            raise ValueError("Sederhanakan GeoJSON hingga maksimal 10.000 vertex.")
        points = []
        for value in values:
            if not isinstance(value, list) or len(value) < 2 or any(type(v) not in (int, float) or not math.isfinite(v) for v in value[:2]):
                raise ValueError("Koordinat GeoJSON tidak valid.")
            points.append(transform(*value[:2]))
        return points

    records = []
    for feature in features:
        if not isinstance(feature, dict) or not isinstance(feature.get("geometry"), dict):
            raise ValueError("Fitur GeoJSON tidak valid.")
        g = feature["geometry"]
        props = feature.get("properties") or {}
        if not isinstance(props, dict) or g.get("type") not in (("LineString", "MultiLineString") if mode == "roads" else ("Polygon", "MultiPolygon")):
            raise ValueError("Layer harus berupa garis untuk jalur atau poligon untuk batas blok.")
        data = g.get("coordinates")
        if not isinstance(data, list) or not data:
            raise ValueError("Geometri GeoJSON kosong.")
        parts = data if g["type"].startswith("Multi") else [data]
        if mode == "roads":
            for line in parts:
                # GeoTIFF area IDs remain stable as additional photos are appended.
                anchors = [[area.area["id"], x / area.width, y / area.height] for x, y in path(line, 2)]
                records.append({"kind": "road", "id": uuid4().hex, "anchors": anchors})
        else:
            name = str(props.get("block") or props.get("name") or f"Blok {len(records) + 1}")[:80]
            polygons = [[path(ring, 4) for ring in poly] for poly in parts]
            if not all(poly and all(ring[0] == ring[-1] for ring in poly) for poly in polygons):
                raise ValueError("Batas blok harus berupa poligon tertutup.")
            records.append({"name": name, "polygons": polygons})
    return records if mode == "roads" else [{"kind": "blocks", "area": area.area["id"], "blocks": records}]


def area_view(service, project, ident):
    return Area(service, project, ident).view(project)


def project_counts(service, project):
    areas = [record for record in project["areas"] if ID.fullmatch(record.get("id", ""))]
    if not project.get("inventory"):
        return {record["id"]: record["displayed_candidates"] for record in areas}
    return {record["id"]: len(Area(service, project, record["id"]).points) for record in areas}


def edit(service, project, payload):
    if not isinstance(payload, dict):
        raise ValueError("Koreksi tidak valid.")
    if project["status"] in {"queued", "running", "mapping", "pausing"}:
        raise ValueError("Tunggu pemetaan selesai sebelum mengoreksi hasil.")
    revision = project.get("inventory_revision", 0)
    if payload.get("revision") != revision:
        raise ValueError("Hasil sudah berubah. Buka kembali area sebelum mengoreksi.")
    ident = payload.get("area")
    if not isinstance(ident, str):
        raise ValueError("Pilih area untuk dikoreksi.")
    area = Area(service, project, ident)
    history = project.setdefault("inventory", [])
    kind = payload.get("kind")
    change_id = uuid4().hex
    if kind == "undo":
        index = next((i for i in range(len(history) - 1, -1, -1) if area.applies(history[i])), None)
        if index is None:
            raise ValueError("Belum ada koreksi di area ini.")
        transaction = history[index].get("transaction")
        if transaction:
            history[:] = [record for record in history if record.get("transaction") != transaction]
        else:
            history.pop(index)
    else:
        if kind in ("import_roads", "import_blocks"):
            records = import_layers(area, payload.get("geojson"), kind.split("_")[1])
        elif kind == "road":
            values = payload.get("points")
            if not isinstance(values, list) or not 2 <= len(values) <= 500:
                raise ValueError("Gambar jalur dengan 2-500 titik.")
            records = [{"kind": kind, "id": change_id, "anchors": [area.anchor(p) for p in values]}]
        elif kind == "add":
            position = payload.get("point")
            anchor = area.anchor(position)
            distance = min((math.dist(item["center"], position) for item in area.points.values()), default=math.inf)
            if distance <= 2:
                raise ValueError("Sudah ada marker yang sangat dekat dengan posisi ini.")
            records = [{"kind": kind, "id": "manual-" + change_id, "area": ident, "anchor": anchor,
                        "merge_radius": min(6.0, distance * .45)}]
        elif kind in ("remove", "move"):
            key = payload.get("marker")
            if not isinstance(key, str) or key not in area.points:
                raise ValueError("Pilih marker yang masih aktif.")
            center = area.points[key]["center"]
            spacing = min((math.dist(p["center"], center) for k, p in area.points.items() if k != key), default=25.0)
            record = {"kind": kind, "area": ident, "target": key, "anchor": area.anchor(center), "spacing": spacing}
            if kind == "move":
                record["destination"] = area.anchor(payload.get("point"))
            records = [record]
        else:
            raise ValueError("Jenis koreksi tidak dikenal.")
        if len(history) + len(records) > MAX_EDITS:
            raise ValueError("Batas koreksi proyek tercapai.")
        history.extend({**record, "transaction": change_id} for record in records)
    project["inventory_revision"] = revision + 1
    return area_view(service, project, ident)


def export(service, project, fmt):
    from .inventory_reports import build
    areas = [Area(service, project, record["id"]) for record in project["areas"] if record.get("id")]
    if not areas:
        raise ValueError("Selesaikan analisis sebelum mengunduh hasil.")
    return build(project, areas, fmt)
