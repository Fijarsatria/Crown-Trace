import json
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from crowntrace.field_plan import build_plan, collection, demo_payload
from crowntrace.server import Service, make_handler


def ids(plan):
    return [visit["id"] for visit in plan["visits"]]


def test_route_budget_and_coverage_control():
    result = build_plan(demo_payload())
    priority, timed, control = [result["plans"][name] for name in ("priority_only", "time_aware", "without_coverage")]
    assert ids(priority) == ["A-05"]
    assert ids(timed) == ["A-01", "A-02", "A-03", "A-04"]
    assert "A-07" in ids(control) and "A-07" not in ids(timed)
    assert all(plan["minutes"] <= 13 for plan in result["plans"].values())
    for plan in result["plans"].values():
        coords = plan["geometry"]["coordinates"]
        assert coords[0] == coords[-1]


def test_access_uses_segment_interior_and_required_visits():
    payload = demo_payload()
    payload["network"]["features"][1]["geometry"] = {
        "type": "MultiLineString", "coordinates": [[[110, -2], [110.00252, -2]]],
    }
    payload["required_ids"] = ["A-05"]
    plans = build_plan(payload)["plans"]
    assert all(ids(plan)[0] == "A-05" for plan in plans.values())
    assert plans["time_aware"]["visits"][0]["access_m"] == pytest.approx(3, abs=.1)
    payload["budget_min"] = 4
    assert build_plan(payload)["plans"]["time_aware"]["required_unvisited"] == ["A-05"]


def test_empty_second_crown_layer_and_partial_grid_coverage():
    payload = demo_payload()
    payload["after"] = collection([])
    payload["coverage_after"]["features"][0]["properties"]["missing_pixels"] = 1
    plan = build_plan(payload)
    assert all(p["properties"]["status"] == "coverage" for p in plan["points"]["features"])
    assert not plan["plans"]["time_aware"]["visits"]
    assert plan["plans"]["without_coverage"]["visits"]


@contextmanager
def serve(store):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Service(store)))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def api(base, path="", payload=None):
    request = Request(base + "/api/field-plan" + path, data=json.dumps(payload).encode() if payload is not None else None,
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def test_field_plan_http_page_and_inputs(tmp_path):
    with serve(tmp_path) as base:
        for path, expected in [("/rencana-inspeksi", b"Bandingkan survei"),
                               ("/field-plan.js", b"/api/field-plan"), ("/field-plan.css", b".plan-card"),
                               ("/field-work.js", b"Temuan berbeda")]:
            with urlopen(base + path, timeout=10) as response:
                assert expected in response.read()
        with urlopen(base + "/api/field-plan/demo", timeout=10) as response:
            assert json.load(response)["demo"] is True
        with urlopen(base + "/api/field-plan/status", timeout=10) as response:
            assert json.load(response)["ready"] is True
        payload = demo_payload()
        payload.pop("demo")
        request = Request(base + "/api/field-plan", json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            assert json.load(response)["demo"] is False
        payload["date_after"] = payload["date_before"]
        request = Request(base + "/api/field-plan", json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=10)
        assert error.value.code == 422


def test_fieldwork_survives_restart_and_is_separate_from_audit(tmp_path):
    payload = demo_payload()
    payload.update(demo=False, required_ids=["A-05"], name="Blok uji")
    model = {"name": "survei.tif", "survey_id": "c" * 32, "profile": "roboflow_fast", "detector": "detector.pth@abc",
             "segmenter": "CrownPrompt@def", "tile_size": 640, "threshold": .25, "overlap": .2}
    payload["survey_sources"] = {"before": model, "after": model}
    with serve(tmp_path) as base:
        demo = api(base, "/demo", {})
        assert demo["demo"] and demo["id"]
        plan = api(base, payload=payload)
        path = "/" + plan["id"]
        confirmed = {"arm": "time_aware", "case_key": "before:A-05", "verdict": "confirmed",
                     "note": "Pelepah rusak, diverifikasi petugas uji"}
        state = api(base, path + "/visits", confirmed)
        first = state["arms"]["time_aware"]["visits"]["before:A-05"]
        assert first["on_route"]
        assert state["inventory"]["before:A-05"]["status"] == "confirmed"
        assert state["arms"]["time_aware"]["metrics"]["findings_per_hour"] is None
        assert api(base, path + "/visits", confirmed)["arms"]["time_aware"]["visits"]["before:A-05"] == first
        with pytest.raises(HTTPError) as error:
            api(base, path + "/visits", {**confirmed, "verdict": "unchanged"})
        assert error.value.code == 409
        api(base, path + "/shift", {"arm": "practice", "date": "2026-03-12", "work_minutes": 30, "walking_minutes": 20})
        api(base, path + "/shift", {"arm": "time_aware", "date": "2026-03-12", "work_minutes": 30, "walking_minutes": 12})
        draw_data = {"arm": "time_aware", "seed": "uji-A", "size": 2}
        draw = api(base, path + "/sample", draw_data)["arms"]["time_aware"]["sample"]
        assert api(base, path + "/sample", draw_data)["arms"]["time_aware"]["sample"] == draw
        with pytest.raises(HTTPError) as error:
            api(base, path + "/sample", {**draw_data, "seed": "tidak-boleh-ganti"})
        assert error.value.code == 409
        assert "before:A-05" not in draw["case_keys"]
        with pytest.raises(HTTPError) as error:
            api(base, path + "/audit_visits", confirmed)
        assert error.value.code == 422
        audited = draw["case_keys"][0]
        state = api(base, path + "/audit_visits", {**confirmed, "case_key": audited})
        assert state["arms"]["time_aware"]["metrics"]["findings_per_hour"] == 2
        assert state["arms"]["time_aware"]["metrics"]["audit_confirmed"] == 1
        assert state["arms"]["practice"]["metrics"]["critical_missed"] == 1
        second = api(base, payload={**payload, "budget_min": 14})
        assert second["inventory_id"] == plan["inventory_id"]
        assert second["fieldwork"]["inventory"]["before:A-05"]["status"] == "confirmed"
        assert second["fieldwork"]["arms"]["time_aware"]["metrics"]["findings_per_hour"] is None
        assert api(base, "/" + demo["id"])["fieldwork"]["inventory"] == {}
    with serve(tmp_path) as base:
        plan_ids = {r["id"] for r in api(base)["plans"]}
        assert {plan["id"], second["id"], demo["id"]} <= plan_ids
        state = api(base, path)["fieldwork"]
        assert state["inventory"][audited]["status"] == "confirmed"
        assert state["arms"]["practice"]["shift"]["walking_minutes"] == 20
        api(base, path + "/visits", {**confirmed, "arm": "practice", "verdict": "unchanged"})
        assert api(base, path)["fieldwork"]["inventory"]["before:A-05"]["status"] == "conflict"
        exported = api(base, path + "/export")
        assert exported["survey_sources"]["before"] == model
        assert exported["fieldwork"]["arms"]["time_aware"]["metrics"]["findings_per_hour"] == 2
        assert len(exported["fieldwork"]["history"]) == 6


def test_block_fallback_and_required_case_over_budget(tmp_path):
    payload = demo_payload()
    payload["required_ids"] = ["A-05"]
    payload["budget_min"] = 5
    plan = build_plan(payload)
    assert "A-05" in plan["plans"]["time_aware"]["required_unvisited"]
    assert plan["plans"]["time_aware"]["visits"]
    payload.pop("network")
    with serve(tmp_path) as base:
        plan = api(base, payload=payload)
        assert plan["route_mode"] == "blocks"
        assert set(plan["fieldwork"]["arms"]) == {"practice", "priority_only"}
        block = plan["plans"]["priority_only"]
        assert block["geometry"] is None and block["minutes"] is None
        assert block["visits"][0]["id"] == "A-05" and block["visits"][0]["block"] == "A"
        with pytest.raises(HTTPError) as error:
            api(base, "/" + plan["id"] + "/shift", {"arm": "time_aware"})
        assert error.value.code == 422
