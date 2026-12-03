"""Compare two georeferenced crown surveys and plan a timed walking inspection."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from heapq import heappop, heappush
from itertools import pairwise
from math import floor, hypot, isfinite

from pyproj import CRS, Transformer

MAX_REQUEST = 24 * 1024**2


def collection(features):
    return {"type": "FeatureCollection", "features": features}


def feature(kind, coordinates, **properties):
    return {"type": "Feature", "geometry": {"type": kind, "coordinates": coordinates},
            "properties": properties}


def features(source, label, limit, minimum=1):
    if (not isinstance(source, dict) or source.get("type") != "FeatureCollection"
            or source.get("crs") or not isinstance(source.get("features"), list)
            or not minimum <= len(source["features"]) <= limit):
        raise ValueError(f"{label} harus berupa GeoJSON WGS84 dengan {minimum}-{limit} fitur.")
    for row in source["features"]:
        if not isinstance(row, dict) or not isinstance(row.get("geometry"), dict):
            raise ValueError(f"Geometri {label} tidak valid.")
    return source["features"]


def lonlat(value):
    if (not isinstance(value, (list, tuple)) or len(value) < 2
            or any(type(v) not in (int, float) or not isfinite(v) for v in value[:2])):
        raise ValueError("Koordinat tidak valid.")
    x, y = value[:2]
    if not -180 <= x <= 180 or not -89 <= y <= 89:
        raise ValueError("Gunakan koordinat GeoJSON WGS84 dalam urutan bujur, lintang.")
    return x, y


def polygons(geometry, project):
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "Polygon":
        coordinates = [coordinates]
    elif kind != "MultiPolygon":
        raise ValueError("Tajuk dan cakupan harus Polygon atau MultiPolygon.")
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("Poligon kosong.")
    for polygon in coordinates:
        if not isinstance(polygon, list) or not polygon:
            raise ValueError("Poligon kosong.")
        rings = []
        for ring in polygon:
            if not isinstance(ring, list) or not 4 <= len(ring) <= 30000 or ring[0] != ring[-1]:
                raise ValueError("Cincin poligon harus tertutup dan berisi minimal empat koordinat.")
            rings.append([project(point) for point in ring])
        yield rings


def ring_info(ring):
    # Area and centroid relative to a local origin for stable numeric precision.
    ox, oy = ring[0]
    vertices = [(x-ox, y-oy) for x, y in ring]
    area2 = sx = sy = 0.0
    for (ax, ay), (bx, by) in pairwise(vertices):
        cross = ax*by-ay*bx
        area2 += cross
        sx += (ax+bx)*cross
        sy += (ay+by)*cross
    if abs(area2) < .001:
        raise ValueError("Ditemukan poligon dengan luas nol.")
    return abs(area2)/2, ox+sx/(3*area2), oy+sy/(3*area2)


def contains(point, ring):
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in pairwise(ring):
        if (ay > y) != (by > y) and x < ax+(y-ay)*(bx-ax)/(by-ay):
            inside = not inside
    return inside


@dataclass(frozen=True)
class Crown:
    id: str
    xy: tuple
    area: float
    block: str


def crowns(source, project):
    records = []
    ids = set()
    for row in features(source, "Tajuk", 16000, minimum=0):
        props = row.get("properties") or {}
        if not isinstance(props, dict):
            raise ValueError("Properti tajuk harus berupa objek.")
        ident = str(props.get("id", row.get("id", len(records)+1)))[:100]
        if not ident or ident in ids:
            raise ValueError("Setiap GeoJSON tajuk memerlukan ID unik.")
        ids.add(ident)
        area = sx = sy = 0.0
        for rings in polygons(row["geometry"], project):
            for index, ring in enumerate(rings):
                weight, x, y = ring_info(ring)
                weight *= 1 if index == 0 else -1
                area += weight
                sx += weight*x
                sy += weight*y
        if area <= .001:
            raise ValueError("Luas tajuk tidak valid.")
        records.append(Crown(ident, (sx/area, sy/area), area, str(props.get("block") or "")[:100]))
    return records


def coverage(source, project):
    areas = []
    for row in features(source, "Cakupan layak", 5000, minimum=0):
        props = row.get("properties")
        # CrownTrace's grid includes partial cells. Only fully valid cells qualify.
        if isinstance(props, dict) and "missing_pixels" in props and props["missing_pixels"] != 0:
            continue
        for rings in polygons(row["geometry"], project):
            xs, ys = zip(*rings[0])
            areas.append(((min(xs), min(ys), max(xs), max(ys)), rings))

    def visible(point):
        x, y = point
        return any(a <= x <= c and b <= y <= d and contains(point, rings[0])
                   and not any(contains(point, hole) for hole in rings[1:])
                   for (a, b, c, d), rings in areas)
    return visible


def compare(before, after, visible_before, visible_after, radius, cutoff):
    """Accept only unique mutual candidates. Keep ambiguous identities explicit."""
    grid = defaultdict(list)
    for j, crown in enumerate(after):
        x, y = crown.xy
        grid[floor(x/radius), floor(y/radius)].append(j)
    forward, backward = {}, defaultdict(list)
    for i, crown in enumerate(before):
        x, y = crown.xy
        cx, cy = floor(x/radius), floor(y/radius)
        options = [j for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   for j in grid[cx+dx, cy+dy]
                   if hypot(x-after[j].xy[0], y-after[j].xy[1]) <= radius]
        forward[i] = options
        for j in options:
            backward[j].append(i)
    rows = []
    for i, crown in enumerate(before):
        options = forward[i]
        pair = None
        if len(options) == 1 and len(backward[options[0]]) == 1:
            pair = after[options[0]]
        xy = pair.xy if pair else crown.xy
        assessable = all(visible_before(point) and visible_after(point) for point in (crown.xy, xy))
        change = (pair.area-crown.area)/crown.area if pair else None
        if options and pair is None:
            status = "ambiguous"
        elif pair is None:
            status = "missing"
        elif abs(change) >= cutoff:
            status = "changed"
        else:
            status = "stable"
        rows.append({"id": crown.id, "after_id": pair.id if pair else None,
                     "block": crown.block, "xy": xy,
                     "status": status if assessable else "coverage",
                     "status_without_coverage": status,
                     "area_before_m2": round(crown.area, 2),
                     "area_after_m2": round(pair.area, 2) if pair else None,
                     "change_pct": round(100*change, 1) if change is not None else None,
                     "priority": min(1.0, abs(change)) if change is not None else 1.0})
    new_rows = []
    for j, crown in enumerate(after):
        if backward[j]:
            continue
        jointly_visible = visible_before(crown.xy) and visible_after(crown.xy)
        new_rows.append({"id": crown.id, "after_id": crown.id, "block": crown.block, "xy": crown.xy,
                         "status": "new" if jointly_visible else "coverage", "status_without_coverage": "new",
                         "area_before_m2": None, "area_after_m2": round(crown.area, 2),
                         "change_pct": None, "priority": None})
    return rows, new_rows


def roads(source, project):
    graph = defaultdict(dict)
    walks = []
    vertices = set()
    for row in source:
        geo = row["geometry"]
        kind = geo.get("type")
        if kind == "Point":
            continue
        coords = geo.get("coordinates")
        if kind not in {"LineString", "MultiLineString"} or not isinstance(coords, list) or not coords:
            raise ValueError("Jalur harus LineString atau MultiLineString. Tambahkan satu Point sebagai pos.")
        for line in [coords] if kind == "LineString" else coords:
            if not isinstance(line, list) or not 2 <= len(line) <= 15000:
                raise ValueError("Setiap jalur memerlukan 2–15.000 koordinat.")
            nodes = [tuple(round(v, 2) for v in project(p)) for p in line]
            vertices.update(nodes)
            if len(vertices) > 15000:
                raise ValueError("Maksimum 15.000 simpul jalur per rencana.")
            walks.append({"type": "LineString", "coordinates": line})
            for a, b in pairwise(nodes):
                if a != b:
                    length = hypot(a[0]-b[0], a[1]-b[1])
                    graph[a][b] = graph[b][a] = length
    if not graph:
        raise ValueError("Jaringan jalur tidak mempunyai ruas yang bisa digunakan.")
    return graph, walks


def shortest(graph, origin):
    times, prev = {origin: 0.0}, {}
    queue = [(0.0, origin)]
    while queue:
        cost, node = heappop(queue)
        if cost != times[node]:
            continue
        for nxt, dist in graph[node].items():
            total = cost + dist
            if total < times.get(nxt, float("inf")):
                times[nxt], prev[nxt] = total, node
                heappush(queue, (total, nxt))
    return times, prev


def snap_candidates(graph, reachable, rows, limit):
    """Project crowns onto connected road segments and split edges at access points."""
    edges = []
    for a in reachable:
        for b, length in graph[a].items():
            if a < b:
                dx, dy = b[0]-a[0], b[1]-a[1]
                edges.append((a, b, dx, dy, length**2))
    splits = defaultdict(set)
    candidates = []
    for row in rows:
        x, y = row["xy"]
        best = None
        for a, b, dx, dy, length2 in edges:
            if abs(x-a[0]) > abs(dx)+limit or abs(y-a[1]) > abs(dy)+limit:
                continue
            t = ((x-a[0])*dx+(y-a[1])*dy)/length2
            node = a if t <= 0 else b if t >= 1 else (a[0]+dx*t, a[1]+dy*t)
            distance = hypot(node[0]-x, node[1]-y)
            if distance <= limit and (best is None or distance < best[0]):
                best = (distance, node, a, b)
        row["reachable"] = best is not None
        if best is not None:
            distance, node, a, b = best
            if node not in (a, b):
                splits[a, b].add(node)
            candidates.append((row, node, distance))
    for (a, b), nodes in splits.items():
        del graph[a][b], graph[b][a]
        chain = [a, *sorted(nodes, key=lambda p: hypot(p[0]-a[0], p[1]-a[1])), b]
        for left, right in pairwise(chain):
            length = hypot(left[0]-right[0], left[1]-right[1])
            graph[left][right] = graph[right][left] = length
    return candidates


def route(graph, start, candidates, home, project_back, budget, speed, visit, strategy, required):
    chosen, path = [], [start]
    current, seconds, walked = start, 0.0, 0.0
    remaining = candidates[:]
    while remaining:
        dist, prev = shortest(graph, current)
        feasible = []
        for row, node, access in remaining:
            move = dist[node] + 2*access
            cost = move/speed + visit
            if seconds+cost+home[node]/speed <= budget:
                marginal = (move + home[node] - home[current])/speed + visit
                key = row["priority"]/marginal if strategy == "time_aware" else row["priority"]
                feasible.append((key, cost, move, row, node, access))
        if not feasible:
            break
        _, cost, move, row, node, access = min(
            feasible, key=lambda item: (item[3]["id"] not in required, -item[0], item[1], item[3]["id"])
        )
        backwards = [node]
        while backwards[-1] != current:
            backwards.append(prev[backwards[-1]])
        path.extend(reversed(backwards[:-1]))
        path.extend((row["xy"], node))
        seconds += cost
        walked += move
        chosen.append({"id": row["id"], "block": row["block"],
                       "arrival_minutes": round((seconds-visit-access/speed)/60, 2),
                       "access_m": round(access, 1)})
        required = required - {row["id"]}
        current = node
        remaining.remove((row, node, access))
    if chosen:
        return_distance = home[current]
        _, back = shortest(graph, start)
        while current != start:
            current = back[current]
            path.append(current)
        seconds += return_distance/speed
        walked += return_distance
    return {"visits": chosen, "minutes": round(seconds/60, 2), "walking_m": round(walked, 1),
            "required_unvisited": sorted(required),
            "geometry": {"type": "LineString", "coordinates": [project_back(*p) for p in path]} if chosen else None}


def number(payload, key, default, low, high):
    value = payload.get(key, default)
    if type(value) not in (float, int) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f"Nilai {key} harus antara {low} dan {high}.")
    return value


def reference_point(payload):
    for name in ("before", "after", "coverage_before", "coverage_after"):
        rows = features(payload.get(name), "Survei", 16000, minimum=0)
        if rows:
            return next(polygons(rows[0]["geometry"], lonlat))[0][0]
    raise ValueError("Masukkan poligon tajuk atau cakupan untuk menentukan lokasi rencana.")


def required_cases(payload):
    requested = payload.get("required_ids", [])
    if (not isinstance(requested, list) or len(requested) > 20
            or any(not isinstance(value, str) or not value for value in requested)):
        raise ValueError("Masukkan maksimal 20 ID tajuk wajib.")
    return set(requested)


def make_routes(network, project, inverse, actionable, required, budget, speed, visit, access_limit):
    graph, walks = roads(network, project)
    start = min(graph, key=lambda p: hypot(*p))
    if hypot(*start) > .5:
        raise ValueError("Pos awal harus tepat pada simpul jalur. Snap Point ke jalur di QGIS.")
    home, _ = shortest(graph, start)
    candidates = snap_candidates(graph, home, actionable, access_limit)
    home, _ = shortest(graph, start)
    eligible = [item for item in candidates if item[0]["status"] != "coverage"]
    if required - {row["id"] for row in actionable if row["status"] != "coverage"}:
        raise ValueError("ID wajib harus cocok dengan kandidat perubahan yang teramati.")
    variants = {"priority_only": (eligible, "priority_only"), "time_aware": (eligible, "time_aware"),
                "without_coverage": (candidates, "time_aware")}
    plans = {name: route(graph, start, pool, home, inverse, budget*60, speed, visit, strategy, required)
             for name, (pool, strategy) in variants.items()}
    return plans, walks


def block_plan(actionable, required):
    eligible = [row for row in actionable if row["status"] != "coverage"]
    if required - {row["id"] for row in eligible}:
        raise ValueError("ID wajib harus cocok dengan kandidat perubahan yang teramati.")
    ranked = sorted(eligible, key=lambda row: (row["block"], row["id"] not in required, -row["priority"], row["id"]))
    return {"priority_only": {"visits": [{"id": row["id"], "block": row["block"], "arrival_minutes": None}
                                        for row in ranked], "minutes": None, "walking_m": None,
                              "geometry": None, "required_unvisited": []}}


def build_plan(payload):
    if not isinstance(payload, dict):
        raise ValueError("Rencana harus dikirim sebagai objek JSON.")
    try:
        first, second = (date.fromisoformat(payload.get(key, "")) for key in ("date_before", "date_after"))
    except (ValueError, TypeError) as error:
        raise ValueError("Masukkan dua tanggal survei yang valid.") from error
    if second <= first:
        raise ValueError("Tanggal survei kedua harus lebih baru.")
    road_rows = None
    if payload.get("network") is None:
        lon, lat = reference_point(payload)
    else:
        road_rows = features(payload["network"], "Jalur", 5000)
        starts = [g.get("coordinates") for row in road_rows if (g := row["geometry"]).get("type") == "Point"]
        if len(starts) != 1:
            raise ValueError("Tambahkan tepat satu Point sebagai pos awal dan akhir petugas.")
        lon, lat = lonlat(starts[0])
    crs = CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m")
    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    inv = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform

    def project(point):
        x, y = fwd(*lonlat(point))
        if not isfinite(x) or not isfinite(y) or hypot(x, y) > 20000:
            raise ValueError("Setiap lokasi harus berada dalam radius 20 km dari pos.")
        return x, y

    radius = number(payload, "match_m", 2.5, .2, 15)
    threshold = number(payload, "change_pct", 25, 5, 95)
    budget = number(payload, "budget_min", 120, 1, 480)
    speed = number(payload, "walk_kmh", 3, .5, 8)/3.6
    visit = number(payload, "visit_min", 4, .5, 60)*60
    access_limit = number(payload, "access_m", 12, 1, 35)
    b = crowns(payload.get("before"), project)
    a = crowns(payload.get("after"), project)
    rows, new_rows = compare(b, a, coverage(payload.get("coverage_before"), project),
                              coverage(payload.get("coverage_after"), project), radius, threshold/100)
    actionable = [row for row in rows if row["status_without_coverage"] in ("missing", "changed")]
    if len(actionable) > 2000:
        raise ValueError("Terlalu banyak kandidat. Batasi satu blok atau naikkan ambang perubahan.")
    required = required_cases(payload)
    if road_rows is None:
        plans, walks = block_plan(actionable, required), []
    else:
        plans, walks = make_routes(road_rows, project, inv, actionable, required, budget, speed, visit, access_limit)
    points = []
    for row in rows + new_rows:
        coordinates = inv(*row.pop("xy"))
        epoch = "after" if row["area_before_m2"] is None else "before"
        row["case_key"] = f"{epoch}:{row['id']}"
        points.append(feature("Point", coordinates, **row))
    return {"dates": [first.isoformat(), second.isoformat()],
            "demo": payload.get("demo") is True, "points": collection(points), "paths": walks,
            "start": [lon, lat], "plans": plans, "unmatched_after": len(new_rows), "required_ids": sorted(required),
            "route_mode": "blocks" if road_rows is None else "network",
            "settings": {"match_m": radius, "change_pct": threshold, "budget_min": budget,
                         "walk_kmh": speed*3.6, "visit_min": visit/60, "access_m": access_limit}}


def demo_payload():
    """Small synthetic example with a costly outlier, a coverage gap and a group."""
    x, y, m = 110.0, -2.0, .000009

    def xy(a, b):
        return [x+a*m, y+b*m]

    def square(a, b, r):
        return [[xy(a-r, b-r), xy(a+r, b-r), xy(a+r, b+r), xy(a-r, b+r), xy(a-r, b-r)]]

    positions = [(16, 3), (28, 4), (45, -4), (65, 3), (255, 3), (100, 3), (10, -10), (90, 5)]
    old, new = [], []
    for i, (a, b) in enumerate(positions, 1):
        old.append(feature("Polygon", square(a, b, 2.5), id=f"A-{i:02}", block="A"))
        if i not in (5, 7):
            scale = .7 if i < 5 else 1
            new.append(feature("Polygon", square(a+.4, b, 2.5*scale), id=f"B-{i:02}", block="A"))
    baseline = feature("Polygon", [[xy(-10,-30),xy(285,-30),xy(285,30),xy(-10,30),xy(-10,-30)]])
    later = feature("Polygon", [[xy(-10,-7),xy(285,-7),xy(285,30),xy(-10,30),xy(-10,-7)]])
    network = collection([feature("Point", xy(0,0)),
                          feature("LineString", [xy(i,0) for i in range(0, 281, 5)])])
    return {"before": collection(old), "after": collection(new),
            "coverage_before": collection([baseline]), "coverage_after": collection([later]),
            "network": network, "date_before": "2026-01-10", "date_after": "2026-03-10",
            "budget_min": 13, "visit_min": 2, "walk_kmh": 3, "demo": True}
