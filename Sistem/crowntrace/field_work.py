"""Persistent field observations and actual shift metrics for CrownTrace plans."""

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .field_plan import number

ARM_KEYS = ("practice", "priority_only", "time_aware", "without_coverage")
VERDICTS = ("confirmed", "unchanged", "inconclusive", "inaccessible")
DECISIVE = frozenset(("confirmed", "unchanged"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    inventory_id TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    first_date TEXT NOT NULL,
    second_date TEXT NOT NULL,
    demo INTEGER NOT NULL,
    result TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS inventory_plans ON plans(inventory_id);
CREATE TABLE IF NOT EXISTS field_log (
    revision INTEGER PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES plans(id),
    kind TEXT NOT NULL,
    arm TEXT NOT NULL,
    case_key TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS plan_events ON field_log(plan_id, revision);
"""


class StaleFieldwork(Exception):
    """A newer revision was saved after the client loaded its copy."""


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def now():
    return datetime.now(timezone.utc).isoformat()


def status_for(events):
    verdicts = {event["verdict"] for event in events}
    decisive = verdicts & DECISIVE
    if len(decisive) == 2:
        return "conflict"
    if decisive:
        return next(iter(decisive))
    if "inconclusive" in verdicts:
        return "inconclusive"
    return "inaccessible" if verdicts else "pending"


def planned_cases(plan, arm):
    return {f"before:{visit['id']}" for visit in plan["plans"].get(arm, {}).get("visits", ())}


def text(value, label, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{label} harus berupa teks hingga {limit} karakter.")
    return value.strip()


def survey_sources(payload):
    sources = payload.get("survey_sources", {})
    if not isinstance(sources, dict):
        raise ValueError("Sumber survei tidak valid.")
    result = {}
    for epoch in ("before", "after"):
        if epoch not in sources:
            continue
        source = sources[epoch]
        if not isinstance(source, dict):
            raise ValueError("Sumber survei tidak valid.")
        item = {key: text(source[key], "Sumber survei", 260)
                for key in ("name", "profile", "detector", "segmenter") if source.get(key) is not None}
        if isinstance(source.get("survey_id"), str) and re.fullmatch(r"[a-f0-9]{32}", source["survey_id"]):
            item["survey_id"] = source["survey_id"]
        for key, bounds in {"tile_size": (256, 1536), "threshold": (0, 1), "overlap": (0, .5)}.items():
            if source.get(key) is not None:
                item[key] = number(source, key, None, *bounds)
        result[epoch] = item
    return result


class FieldWork:
    def __init__(self, store):
        path = Path(store)
        path.mkdir(parents=True, exist_ok=True)
        self.path = path / "field_work.sqlite3"
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def create(self, plan, payload):
        plan_id = uuid4().hex
        name = text(payload.get("name", "Simulasi inspeksi" if plan["demo"] else "Inspeksi tajuk"),
                    "Nama rencana", 120)
        if not name:
            name = "Simulasi inspeksi" if plan["demo"] else "Inspeksi tajuk"
        # The same survey pair shares an inventory when route settings change.
        inventory_id = plan_id if plan["demo"] else sha256(
            canonical([plan["dates"], plan["settings"]["match_m"], payload["before"], payload["after"]]).encode("utf-8")
        ).hexdigest()
        plan = {**plan, "id": plan_id, "name": name, "inventory_id": inventory_id,
                "survey_sources": survey_sources(payload)}
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO plans VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (plan_id, inventory_id, name, now(), *plan["dates"], plan["demo"], canonical(plan)))
            return {**plan, "fieldwork": self.snapshot(db, plan, inventory_id)}

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT id, name, created_at, first_date, second_date, demo FROM plans
                                 ORDER BY created_at DESC""")
            return [{**dict(row), "demo": bool(row["demo"])} for row in rows]

    def load(self, db, plan_id):
        row = db.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        if row is None:
            raise FileNotFoundError("Rencana inspeksi tidak ditemukan.")
        return json.loads(row["result"]), row["inventory_id"]

    def events(self, db, inventory_id):
        rows = db.execute("""SELECT field_log.* FROM plans JOIN field_log ON plans.id = field_log.plan_id
                             WHERE plans.inventory_id = ? ORDER BY revision""", (inventory_id,))
        return [{**json.loads(row["value"]), **{key: row[key] for key in (
            "revision", "plan_id", "kind", "arm", "case_key", "recorded_at"
        )}} for row in rows]

    def snapshot(self, db, plan, inventory_id, *, include_history=False):
        history = self.events(db, inventory_id)
        latest = {(r["plan_id"], r["kind"], r["arm"], r["case_key"]): r for r in history}
        by_case = defaultdict(list)
        current = defaultdict(lambda: {"visits": {}, "audit_visits": {}, "shift": None, "sample": None})
        for (plan_id, kind, arm, key), entry in latest.items():
            if kind in ("visits", "audit_visits"):
                by_case[key].append(entry)
            if plan_id == plan["id"]:
                if key:
                    current[arm][kind][key] = entry
                else:
                    current[arm][kind] = entry
        inventory = {key: {"status": status_for(entries), "observations": len(entries)}
                     for key, entries in by_case.items()}
        required = {f"before:{key}" for key in plan["required_ids"]}
        arms = {}
        for arm in (key for key in ARM_KEYS if key == "practice" or key in plan["plans"]):
            run = current[arm]
            verified_cases = {key for key, r in run["visits"].items() if r["verdict"] == "confirmed"}
            verified = len(verified_cases)
            shift = run["shift"]
            critical = {key for key in required if inventory.get(key, {}).get("status") == "confirmed"}
            resolved = {key for key in required if inventory.get(key, {}).get("status") in DECISIVE}
            arms[arm] = {**run, "metrics": {
                "confirmed": verified,
                "findings_per_hour": round(60 * verified / shift["work_minutes"], 2) if shift else None,
                "critical_missed": len(critical - verified_cases) if shift else None,
                "critical_unknown": len(required - resolved),
                "audit_confirmed": sum(r["verdict"] == "confirmed" for r in run["audit_visits"].values()),
            }}
        state = {"inventory": inventory, "arms": arms}
        if include_history:
            state["history"] = [row for row in history if row["plan_id"] == plan["id"]]
        return state

    def get(self, plan_id, *, export=False):
        with closing(self.connect()) as db:
            plan, inventory_id = self.load(db, plan_id)
            return {**plan, "fieldwork": self.snapshot(db, plan, inventory_id, include_history=export)}

    def record(self, plan_id, action, payload):
        if not isinstance(payload, dict) or payload.get("arm") not in ARM_KEYS:
            raise ValueError("Pilih strategi pemeriksaan yang valid.")
        arm = payload["arm"]
        revision = payload.get("revision", 0)
        if type(revision) is not int or revision < 0:
            raise ValueError("Revisi catatan tidak valid.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            plan, inventory_id = self.load(db, plan_id)
            if arm != "practice" and arm not in plan["plans"]:
                raise ValueError("Strategi ini tidak tersedia untuk rencana tersebut.")
            cases = {item["properties"]["case_key"] for item in plan["points"]["features"]}
            route_cases = planned_cases(plan, arm)
            key = ""
            if action == "sample":
                if arm == "practice":
                    raise ValueError("Sampel di luar rute tersedia untuk strategi dengan daftar rute.")
                seed = text(payload.get("seed"), "Seed sampel", 64)
                count = number(payload, "size", 5, 1, 200)
                if not seed or type(count) is not int:
                    raise ValueError("Masukkan seed dan ukuran sampel bilangan bulat.")
                pool = cases - route_cases
                if len(pool) < count:
                    raise ValueError(f"Tersedia {len(pool)} tajuk di luar daftar.")
                ranked = sorted(pool, key=lambda item: (sha256(canonical([seed, item]).encode()).digest(), item))
                value = {"seed": seed, "population": len(pool), "case_keys": ranked[:count]}
            elif action == "shift":
                work = number(payload, "work_minutes", None, .1, 1440)
                walk = number(payload, "walking_minutes", None, 0, work)
                operator = text(payload.get("operator", ""), "Kode petugas", 80)
                try:
                    shift_date = date.fromisoformat(payload.get("date", "")).isoformat()
                except (TypeError, ValueError) as error:
                    raise ValueError("Masukkan tanggal giliran yang valid.") from error
                value = {"work_minutes": work, "walking_minutes": walk, "operator": operator, "date": shift_date}
            elif action in ("visits", "audit_visits"):
                key = payload.get("case_key")
                if not isinstance(key, str) or key not in cases:
                    raise ValueError("Tajuk tidak ditemukan dalam inventaris survei.")
                verdict = payload.get("verdict")
                if verdict not in VERDICTS:
                    raise ValueError("Pilih hasil pemeriksaan yang valid.")
                if action == "audit_visits":
                    sample = db.execute("""SELECT value FROM field_log WHERE plan_id = ? AND arm = ?
                                           AND kind = 'sample' ORDER BY revision DESC LIMIT 1""",
                                        (plan_id, arm)).fetchone()
                    if not sample or key not in json.loads(sample["value"])["case_keys"]:
                        raise ValueError("Tajuk ini belum termasuk dalam sampel audit strategi.")
                value = {"verdict": verdict, "note": text(payload.get("note", ""), "Catatan", 1200),
                         "on_route": key in route_cases}
            else:
                raise ValueError("Tindakan verifikasi tidak dikenal.")
            prior = db.execute("""SELECT revision, value FROM field_log WHERE plan_id = ? AND kind = ?
                                  AND arm = ? AND case_key = ? ORDER BY revision DESC LIMIT 1""",
                               (plan_id, action, arm, key)).fetchone()
            if prior and prior["value"] == canonical(value):
                return self.snapshot(db, plan, inventory_id)
            if revision != (prior["revision"] if prior else 0) or (action == "sample" and prior):
                raise StaleFieldwork("Catatan sudah berubah atau sampel sudah ditetapkan. Muat ulang rencana.")
            db.execute("""INSERT INTO field_log (plan_id, kind, arm, case_key, recorded_at, value)
                          VALUES (?, ?, ?, ?, ?, ?)""", (plan_id, action, arm, key, now(), canonical(value)))
            return self.snapshot(db, plan, inventory_id)
