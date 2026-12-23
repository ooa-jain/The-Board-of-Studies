"""The batches move up one year, once: 2026–2027 → 2027–2028.

The Office's batches for the 2027–28 Board of Studies:

    2027–2028  the current batch       (kept under prog_curriculum / prog_syllabus, no year in the key)
    2026–2027  semesters 3 and 4       was 2025–2026
    2025–2026  semesters 5 and 6       was 2024–2025
    2024–2025  semesters 7 and 8, FET  was 2023–2024 (semester 7)

An earlier batch is kept under a key with its year (prog_syllabus_b2025), so a
new year in Settings alone would show the semester 3–4 courses as semester 5–6.
Here each earlier batch moves to the next year's key as it is — its answers,
status, dates and "Edit again" count — together with what points at it.

It runs as the portal starts (init_db) and does nothing once done. Every
record is moved in one write that also marks it, so a run that stopped half
way goes on where it was and nothing is moved twice. Settings change last, in
one write: until then no worker serves a page. A copy of every submission as
it was is kept in the collection batch_backup_2027.
"""

import logging
import re
import time
import uuid
from datetime import timedelta

from pymongo.errors import DuplicateKeyError

FROM, TO = 2026, 2027
KEY = re.compile(r"^prog_syllabus_b(\d{4})$")
BACKUP = f"batch_backup_{TO}"
CURRENT = f"{TO}-{TO + 1}"
EXISTING = [f"{TO - 2}-{TO - 1}", f"{TO - 1}-{TO}"]
SEMESTERS = {str(TO - 1): [3, 4], str(TO - 2): [5, 6]}
MARK = "batch_moved"            # on each record moved: the year it was moved for
LOCK = "batch_shift_lock"
STALE = timedelta(seconds=60)   # a lock not renewed for this long: its worker has stopped

log = logging.getLogger(__name__)


def next_key(key):
    """prog_syllabus_b2025 → prog_syllabus_b2026; any other key as it is."""
    m = KEY.match(str(key or ""))
    return f"prog_syllabus_b{int(m.group(1)) + 1}" if m else key


def next_words(text):
    """"Syllabus — Batch of 2025–2026" → "… Batch of 2026–2027"."""
    return re.sub(r"Batch of (\d{4})–(\d{4})",
                  lambda m: f"Batch of {int(m.group(1)) + 1}–{int(m.group(2)) + 1}", str(text or ""))


def next_details(details):
    """Programme details › Batch: the years the portal worked out from the
    current batch (2026-2029 for three years) go up by one; any others were
    typed by the department and stay. None when nothing changes."""
    from .schema import degree_years, normalise_batch
    if not isinstance(details, dict):
        return None
    have = normalise_batch(details.get("batch"))
    if not have.startswith(f"{FROM}-"):
        return None
    length = int(have[5:]) - FROM
    years = degree_years(details.get("degree_level"))
    if length != years if years else not 1 <= length <= 5:
        return None
    return {**details, "batch": f"{TO}-{TO + length}"}


def shifted_programmes(programmes):
    """A submission's programmes with every earlier batch under its next year."""
    out = {}
    for code, parts in (programmes or {}).items():
        if not isinstance(parts, dict):
            out[code] = parts
            continue
        parts = {next_key(k): v for k, v in parts.items()}
        cur = parts.get("prog_curriculum")
        data = (cur or {}).get("data") if isinstance(cur, dict) else None
        details = next_details((data or {}).get("details")) if isinstance(data, dict) else None
        if details:
            parts["prog_curriculum"] = {**cur, "data": {**data, "details": details}}
        out[code] = parts
    return out


def _move_submission(d, _id):
    """One submission, copied to the backup and moved in one write. It is read
    again when something saved it in between."""
    from .db import now
    for _ in range(20):
        sub = d.submissions.find_one({"_id": _id})
        if not sub or sub.get(MARK) == TO:
            return
        d[BACKUP].update_one({"_id": _id}, {"$setOnInsert": {k: v for k, v in sub.items() if k != "_id"}},
                             upsert=True)
        sets = {MARK: TO}
        moved = shifted_programmes(sub.get("programmes"))
        if moved != (sub.get("programmes") or {}):
            sets["programmes"] = moved
        res = d.submissions.update_one({"_id": _id, MARK: {"$ne": TO}, "updated_at": sub.get("updated_at")},
                                       {"$set": sets})
        if res.matched_count:
            return
    raise RuntimeError(f"batch years: a submission kept changing while it was moved, at {now()}")


def _move_pointers(d, beat):
    """What names an earlier batch by its key: versions, comments, updates,
    queries, uploads and where each department left off."""
    unmarked = {MARK: {"$ne": TO}}
    for col, field, to in (("versions", "stage", "stage"), ("comments", "stage", "stage"),
                           # an upload keeps its stage: its folder and its links are named by it
                           ("files", "stage", "stage_now")):
        for key in [k for k in d[col].distinct(field) if KEY.match(str(k or ""))]:
            d[col].update_many({field: key, **unmarked}, {"$set": {to: next_key(key), MARK: TO}})
            beat()
    for v in d.versions.find({"stage": "prog_curriculum", "data.details.batch": {"$regex": "26"}, **unmarked},
                             {"data.details": 1}):
        details = next_details((v.get("data") or {}).get("details"))
        if details:
            d.versions.update_one({"_id": v["_id"], **unmarked},
                                  {"$set": {"data.details.batch": details["batch"], MARK: TO}})
        beat()
    for n in d.notifications.find({"stage": {"$regex": "^prog_syllabus"}, **unmarked},
                                  {"stage": 1, "stage_title": 1, "text": 1, "changes": 1}):
        d.notifications.update_one({"_id": n["_id"], **unmarked}, {"$set": {
            "stage": next_key(n["stage"]), "stage_title": next_words(n.get("stage_title")),
            "text": next_words(n.get("text")), MARK: TO,
            "changes": [{**c, "section": next_words(c.get("section"))} if isinstance(c, dict) else c
                        for c in n.get("changes") or []]}})
        beat()
    for q in d.queries.find({"page": {"$regex": "prog_syllabus_b"}, **unmarked}, {"page": 1}):
        page = re.sub(r"prog_syllabus_b\d{4}", lambda m: next_key(m.group(0)), q["page"])
        d.queries.update_one({"_id": q["_id"], **unmarked}, {"$set": {"page": page, MARK: TO}})
    for dept in d.departments.find({"last_place.stage": {"$regex": "^prog_syllabus_b"}}, {"last_place": 1}):
        place = dept["last_place"]
        d.departments.update_one({"_id": dept["_id"], f"last_place.{MARK}": {"$ne": TO}},
                                 {"$set": {"last_place.stage": next_key(place["stage"]), f"last_place.{MARK}": TO}})
        beat()


def _finish(d, app_doc, moved):
    """Settings, in one write — the last step."""
    from .db import now
    sets = {"batch_shift": {"to": TO, "moved": moved, "at": now()}}
    if moved:
        d[BACKUP].update_one({"_id": "settings"}, {"$setOnInsert": {
            k: app_doc.get(k) for k in ("current_batch", "existing_batches", "batch_semesters")}}, upsert=True)
        # a batch not shown keeps the semesters ticked for it, under its new year;
        # 2024–2025 is FET's own now and its semesters come from the schema
        kept = {str(int(y) + 1): v for y, v in (app_doc.get("batch_semesters") or {}).items() if str(y).isdigit()}
        kept.pop(str(TO - 3), None)
        sets.update({"current_batch": CURRENT, "existing_batches": list(EXISTING),
                     "batch_semesters": {**kept, **SEMESTERS}})
    d.settings.update_one({"_id": "app"}, {"$set": sets})


def _done(d):
    return bool((d.settings.find_one({"_id": "app"}, {"batch_shift": 1}) or {}).get("batch_shift"))


def _take_lock(d, me):
    from .db import now
    from .people import _aware
    try:
        d.settings.insert_one({"_id": LOCK, "by": me, "beat": now()})
        return True
    except DuplicateKeyError:
        held = d.settings.find_one({"_id": LOCK})
    if not held or now() - _aware(held["beat"]) < STALE:
        return False
    return bool(d.settings.update_one({"_id": LOCK, "by": held["by"], "beat": held["beat"]},
                                      {"$set": {"by": me, "beat": now()}}).matched_count)


def run(d, wait=0.5):
    """Move the batches, if that is still to be done. The portal has several
    workers starting together: one moves them and the others wait for it."""
    from .db import now
    from .schema import batch_start
    me = uuid.uuid4().hex
    while not _done(d):
        if not _take_lock(d, me):
            time.sleep(wait)
            continue
        try:
            if _done(d):            # finished between the look and the lock
                return
            app_doc = d.settings.find_one({"_id": "app"}) or {}
            # Settings never saved its batches: it showed 2026–2027, the portal's own then
            if (batch_start(app_doc.get("current_batch")) or FROM) != FROM:
                _finish(d, app_doc, moved=False)
                return
            last = [time.monotonic()]

            def beat():
                if time.monotonic() - last[0] > 5:
                    d.settings.update_one({"_id": LOCK, "by": me}, {"$set": {"beat": now()}})
                    last[0] = time.monotonic()

            ids = [s["_id"] for s in d.submissions.find({MARK: {"$ne": TO}}, {"_id": 1})]
            for _id in ids:
                _move_submission(d, _id)
                beat()
            _move_pointers(d, beat)
            _finish(d, app_doc, moved=True)
            d.audit.insert_one({"at": now(), "actor": "system", "action": "batch.years",
                                "target": CURRENT, "detail": {"submissions": len(ids)}})
            log.warning("Batch years moved up to %s: %s submissions", CURRENT, len(ids))
        finally:
            d.settings.delete_one({"_id": LOCK, "by": me})


def page_stamp():
    """What a page's save address carries for an earlier batch once the years
    have moved ("" on a portal where they never had to)."""
    from .db import settings
    done = settings().get("batch_shift") or {}
    return str(done.get("to") or "") if done.get("moved") else ""
