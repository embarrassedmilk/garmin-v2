"""Dashboard API + static frontend.  Run: uv run uvicorn backend.main:app --reload"""
import json
import threading
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, insights
from .export import build_export, run_fields, sample_fields
from .samples import SAMPLE_DAYS
from .sync import run_sync

app = FastAPI(title="Garmin dashboard")
_lock = threading.Lock()
MAX_TAG_LEN, MAX_TAGS_PER_DAY = 40, 20


class DayTags(BaseModel):
    tags: list[str]


class CoachNotes(BaseModel):
    notes: str


@app.get("/api/daily")
def daily(days: int = 28):
    with db.connect() as c:
        rows = c.execute("SELECT * FROM daily ORDER BY date DESC LIMIT ?", (days,)).fetchall()
    return [dict(r) for r in reversed(rows)]


@app.get("/api/activities")
def activities(limit: int = -1):  # all stored workouts by default: a few hundred a year at most
    with db.connect() as c:
        rows = c.execute("SELECT * FROM activities ORDER BY start_local DESC LIMIT ?", (limit,)).fetchall()
    return [{**r, "run": run_fields(r) if r["type"] in db.RUN_SUBTYPES else None} for r in map(dict, rows)]


@app.get("/api/activities/{activity_id}/route")
def route(activity_id: int):
    """A run's GPS track. Empty if the file had no GPS or no sync has stored it yet."""
    with db.connect() as c:
        row = c.execute("SELECT points FROM run_routes WHERE id=?", (activity_id,)).fetchone()
    return {"points": json.loads(row["points"]) if row else []}


@app.get("/api/activities/{activity_id}/samples")
def run_samples(activity_id: int):
    """A run's 10-second samples and HR anomaly flags, as in the export. Nulls until a sync has stored the samples."""
    with db.connect() as c:
        row = c.execute("SELECT series FROM run_samples WHERE id=?", (activity_id,)).fetchone()
    return {"samples": None, "hr_anomalies": None, **(sample_fields(row["series"], True) if row else {})}


@app.get("/api/body-battery/{day}")
def body_battery(day: str):
    """One day's curve. Empty until a sync has stored it."""
    with db.connect() as c:
        row = c.execute("SELECT curve FROM body_battery WHERE date=?", (day,)).fetchone()
    return json.loads(row["curve"]) if row and row["curve"] else {"points": [], "events": []}


@app.get("/api/hrv/{day}")
def hrv_readings(day: str):
    """One night's 5-minute HRV readings, dated by wake-up day. Empty until a sync has stored them."""
    with db.connect() as c:
        row = c.execute("SELECT readings FROM hrv_readings WHERE date=?", (day,)).fetchone()
    return {"readings": json.loads(row["readings"]) if row else []}


@app.get("/api/tags")
def tags():
    with db.connect() as c:
        return db.all_tags(c)


@app.put("/api/tags/{day}")
def set_tags(day: str, body: DayTags):
    """Replace one day's tags. Tags are lowercased and trimmed; an empty list clears the day."""
    try:
        when = date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "Day must be YYYY-MM-DD.")
    if when > date.today():
        raise HTTPException(422, "Can't tag a day that hasn't happened yet.")
    clean = sorted({" ".join(t.split()).lower() for t in body.tags} - {""})
    if any(len(t) > MAX_TAG_LEN for t in clean):
        raise HTTPException(422, f"Tags can be at most {MAX_TAG_LEN} characters.")
    if len(clean) > MAX_TAGS_PER_DAY:
        raise HTTPException(422, f"At most {MAX_TAGS_PER_DAY} tags per day.")
    with db.connect() as c:
        c.execute("DELETE FROM tags WHERE date=?", (when.isoformat(),))
        c.executemany("INSERT INTO tags VALUES (?, ?)", [(when.isoformat(), t) for t in clean])
        return db.all_tags(c)


@app.get("/api/status")
def status():
    with db.connect() as c:
        raw = db.get_meta(c, "last_sync")
        last_ok_at = db.get_meta(c, "last_ok_at")
    return {**json.loads(raw), "last_ok_at": last_ok_at} if raw else None


@app.post("/api/sync")
def sync(days: int = 28):
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "A sync is already running.")
    try:
        result = run_sync(days)
    except Exception as e:
        raise HTTPException(500, f"{type(e).__name__}: {e}")
    finally:
        _lock.release()
    insights.start_missing()  # new runs get a Claude summary in the background; if Claude is busy, the next sync does it
    return result


@app.get("/api/export")
def export(days: int = 28, sample_days: int = SAMPLE_DAYS):
    """Download a compact, identifier-free JSON summary to attach to an AI chat."""
    name = f"garmin-export-{date.today().isoformat()}.json"
    return JSONResponse(build_export(days, sample_days), headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/insights")
def get_insights():
    """The last coach overview (or error) and whether a new one is being written."""
    return insights.status()


@app.post("/api/insights", status_code=202)
def new_insights():
    """Ask Claude Code on this machine for a new overview. Takes up to a few minutes: poll GET /api/insights."""
    busy = insights.start()
    if busy:
        raise HTTPException(409, busy)
    return insights.status()


@app.get("/api/activities/{activity_id}/summary")
def run_summary(activity_id: int):
    """A run's stored Claude summary (or nulls), whether one is being written, and the last error."""
    return insights.run_status(activity_id)


@app.post("/api/activities/{activity_id}/summary", status_code=202)
def new_run_summary(activity_id: int):
    """Ask Claude Code for a new summary of one run, replacing the stored one. Poll GET .../summary."""
    try:
        busy = insights.start_run(activity_id)
    except KeyError:
        raise HTTPException(404, "No stored run with that id.")
    if busy:
        raise HTTPException(409, busy)
    return insights.run_status(activity_id)


@app.put("/api/insights/notes")
def coach_notes(body: CoachNotes):
    """Replace my standing notes for the coach. Sent with every overview; not in the export."""
    try:
        return insights.set_notes(body.notes)
    except ValueError as e:
        raise HTTPException(422, str(e))


class Frontend(StaticFiles):
    """Ask browsers to check for a newer file on every load (a cheap 304 when nothing changed), so the phone never mixes a new index.html with an old app.js."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/", Frontend(directory=Path(__file__).resolve().parent.parent / "frontend", html=True), name="ui")