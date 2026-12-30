# Garmin Dashboard: Plan

Local web dashboard for my Garmin watch metrics, with AI insights (Antigravity CLI `agy`, Gemini Helium).
Status as of 2026-11-03: dashboard v1 works locally, with data from 2026-10-15 onwards. Since 2026-11-08 it runs on the Raspberry Pi with a daily sync. Next: confirm history depth, then baselines. Insights wait until there are 6 to 8 weeks of data.

## Stack (confirmed)
- Backend: Python (managed with uv) + FastAPI
- Storage: SQLite (`data/garmin.db`, gitignored)
- Frontend: plain HTML/JS + Chart.js (CDN), served by the backend
- Garmin access: Garmin's official Python client (`garmin_personal_api`)
- Secrets: `.env` (never committed)

## Architecture
```
Garmin Personal API -> sync.py -> SQLite -> FastAPI -> local dashboard
                                      |
                                      +-> /api/export (identifier-free JSON, for attaching to an AI chat)
                                      +-> insights.py: export JSON -> agy on the Pi (headless, locked down) -> narrative
```

## Known facts about the Garmin Personal API
- Self-service key from Garmin Connect; shown once; expires (30/90/180/365 days). Set a renewal reminder.
- Key is exchanged for an access token valid 24h (the official client caches it). No refresh tokens.
- Read-only. Base URL: https://personal.connectapi.garmin.com
- Per-request limits: 28 days (steps, stress), 31 days (daily summaries, sleep summaries, body battery), 365 days (HRV), ~45 activities per page. Daily summaries over ~90 days fail with HTTP 500. Chunk at 28 days.
- VO2 max and recovery time are only in activity files (undocumented fields, both checked against the watch).
- Not available: training readiness, training status, acute and chronic load, run temperature.
- Details and quirks: `docs/data-notes.md`
- Docs: https://developer.garmin.com/gc-developer-program/personal/personal-api
- Swagger (needs a browser, JavaScript): https://developer.garmin.com/gc-developer-program/personal/swagger-docs/

## Phases (tick as we go)
### 1. Setup
- [x] `uv init --bare`, `uv add fastapi uvicorn python-dotenv garmin-connect-personal-api-python`
- [x] `.env` with `GARMIN_API_KEY` (and `GEMINI_API_KEY`)
- [x] `git init`, confirm `.env`, `data/` and `raw_dumps/` are ignored
- [x] FastAPI server runs

### 2. Garmin exploration
- [x] `scripts/explore.py` using the official client; raw dumps in `raw_dumps/`
- [ ] Findings in `docs/data-notes.md` (still a stub)
- [x] v1 metrics chosen
- [ ] How far back does each endpoint's history go? A 28-day sync on 2026-11-01 returned nothing before 2026-10-15, so one older-window probe should settle it. HRV is settled: a 365-day request on 2026-11-08 returned nothing before 2026-10-16. Activities too: nothing before 2026-10-16 (checked 2026-11-09)

### 3. Data layer
- [x] `backend/db.py`: SQLite schema (daily, activities, meta)
- [x] `backend/sync.py`: 28-day chunking, per-endpoint error isolation
- [x] Manual sync: button, `POST /api/sync`, `python -m backend.sync`
- [x] Daily sync on the Pi: systemd timer, `deploy/sync-timer.sh` to change or turn it off
- [x] Stale-data banner and failed logins shown in the dashboard
- [ ] Longer backfill once history depth is known

### 4. Dashboard v1
- [x] Sleep hero, stat row (resting HR, HRV, steps, stress, body battery)
- [x] Charts: sleep stages + score, resting HR + HRV, steps, stress, body battery, training load
- [x] Workouts table, with a tab per workout type
- [x] Graphs and Workouts views; Workouts shows every stored workout, not just the selected range
- [x] Run pop-up: summary stats, time in each zone, km splits
- [x] Stress pop-up: time in each band, body battery curve (the API has no stress readings through the day)
- [x] Range select: 7 / 14 / 28 days (extend to 90 after backfill)
- [x] Export for Claude button (`GET /api/export`); button removed 2026-12-27, the Coach replaced it
- [x] Sleep pop-up: detailed sleep score breakdown when clicking the sleep score
- [x] Run pop-up: map of the route. Thinned GPS track stored locally in `run_routes`, never exported; OpenStreetMap tiles
- [x] HRV detail: Garmin's balanced range on the HRV chart, status and highest 5 minutes per night, 5-minute readings through the night in the sleep pop-up
- [ ] Stat row: show each value against my own baseline
- [x] Daily tag log (e.g. alcohol, illness, travel, late meal), included in the export. Garmin's app has its own Lifestyle Logging, but the Personal API doesn't expose it, so tags are entered on the dashboard

### 5. AI insights
Automate only once there are 6 to 8 weeks of data (around 2026-11-26 to 2026-12-10). Until then, most output would be "too thin to say".
- [x] Manual route: export JSON attached to a Claude chat (works today)
- [x] Export: detailed running fields (elevation, GAP, splits, HR zones, form, drift), `stats.runs`, `readiness` (VO2 max), new caveats
- [x] Activity file message 140 field 9 is recovery minutes (matched the watch on 2026-11-08); exported as `recovery_hours_at_finish`
- [x] Export: `hrv_status`, `hrv_5min_high_ms`, `hrv_baseline_low_ms`, `hrv_baseline_high_ms` on daily entries (5-minute readings not exported)
- [x] Run pop-up: heart rate over time (HR, pace, cadence) with flagged stretches shaded; Heart rate sensor tile with artifact counts
- [x] Export: per-run `hr_source`, `hr_anomalies` (spike, cadence lock, sudden drop, linked into episodes), and 10 s `samples` for runs in the last 14 days (`run_samples` table, `backend/samples.py`)
- [x] `backend/insights.py`: code computes stats (the export), `agy` on the Pi (Gemini Helium, `high`) writes the narrative with the subscription login, no API key
- [ ] Provider switch (`gemini` | `anthropic` API) with the same prompt, if comparing outputs is still wanted
- [x] Prompt rules: state confidence and sample size, flag thin data, no causal claims, no medical advice
- [x] Cache result (`meta`); Write overview / Regenerate button; Coach panel on Graphs, on demand only
- [x] Coach tab: the training plan's week-by-week table, this week and the next 4 (or all weeks)
- [ ] Decide which insights are worth automating (from the manual route)

### 6. Polish
- [x] Smoke and export tests (`tests/test_app.py`, temporary database, no Garmin calls)
- [ ] Tests with sanitized fixtures (parsers in `sync.py`, stats in `export.py`)
- [x] Sync failures shown in the UI (expired key, Garmin down)
- [x] Phone layout (iPhone 13 Pro width) and home-screen web app: manifest, icon, safe areas, full-screen pop-ups, export via the share sheet
- [x] Switched to a Pixel 11 Pro (2026-12-11): installed Chrome app, maskable icon, no iOS status-bar padding, export shared as .txt if Chrome won't share JSON
- [ ] Loading states
- [ ] README
- [x] Hosted on the Raspberry Pi: systemd units, deploy by `git push pi main`, database on the HDD (`GARMIN_DB`), `docs/deploy-pi.md`

## Open decisions
- Which Gemini / Claude model for insights, and what each costs (API credits are separate from a Claude subscription).
- How much history to backfill.
- Which insights are worth showing every week.

## Ideas
Unsorted ideas, often added from the phone. Move them into a phase when picked up.
- Check if sleep restlessness can be adjusted.
- Tab with the gear information. On hold: the Personal API has no gear data (checked 2026-11-11, see log).

## Notes / log
- 2026-10-31: first explore run; all 15 endpoints worked. Chose Garmin's official client over third-party `gcpapi-sync`.
- 2026-10-31: dashboard v1 and export button built in chat.
- 2026-11-02: moving to Claude Code; `CLAUDE.md` rewritten.
- 2026-11-03: fixed the `sync.py` import; removed an all-NULL `daily` row that emptied workouts in the 28-day export; `daily.date` is now NOT NULL; added `.gitignore` and tests.
- 2026-11-03: sync runs chunks newest first and isolates errors per chunk; a day stays partial until fetched after it ended; last night's sleep and HRV now count in stats.
- 2026-11-03: dropped the scheduled sync in favour of syncing manually; kept the out-of-date banner (over 36 hours since the last successful sync).
- 2026-11-03: added the daily tag log and baselines to the plan; insights wait for 6 to 8 weeks of data.
- 2026-11-03: added detailed running fields to the export, using the activity file for laps (new dependency: `garmin-fit-sdk`). Sleep SpO2 is null since 2026-10-28 because Garmin returns none, not because of the parser. Added VO2 max from an undocumented activity file field, after matching it to the watch. Export went from 15,025 to 27,100 bytes on the 20-day range.
- 2026-11-06: Garmin Connect's Lifestyle Logging can't be read through the Personal API (no client method; `/lifestylelogging-service/dailyLog/{date}` returns 404). Built the tag log on the dashboard instead: `tags` table, `GET /api/tags`, `PUT /api/tags/{day}`, `tags` on daily export entries.
- 2026-11-08: HRV history starts 2026-10-16, so there's nothing older to backfill. Now storing Garmin's HRV status, balanced range and highest 5 minutes per night, plus the 5-minute readings (`hrv_readings`, one `get_daily_hrv` call per night, once). Onboarding ended around 2026-11-03.
- 2026-11-08: moved hosting to the Raspberry Pi (the laptop can't stay on). Database path set by `GARMIN_DB`, which now refuses a missing folder. Added back a scheduled sync now that something is always on: daily systemd timer, easy to change or turn off.
- 2026-11-09: split the page into Graphs and Workouts views. Workouts lists every stored workout (25 at a time) instead of the selected range. No backfill needed: Garmin has no activities before 2026-10-16, and the daily sync keeps adding new ones.
- 2026-11-11: looked into a Gear tab. Gear can't be read through the Personal API (no client method; `/gear-service/` paths return 404; no gear field on activities). Not built; re-check when the client updates.
- 2026-11-12: built the Ideas item to swipe left and right between Graphs and Workouts (not from charts, the map, sideways-scrolling rows or the screen edges). Chart tooltips now hide on a tap outside the chart or on the same day again.
- 2026-11-12: the swipe between Graphs and Workouts now slides the other view in over the current one as the finger moves (the current one shifts a little the same way); a short or slow drag springs back.
- 2026-11-14: added run time series to the export to check HR spikes and sensor glitches. Each run's records (HR, cadence, speed, altitude, about one per second, no position) are stored in `run_samples` at sync; the export resamples them to 10 s for runs in the last 14 days and flags spikes and cadence lock on every run. All runs so far are wrist HR. 14-day export went from 26,521 to 84,350 bytes. On 2026-11-14, the two HR peaks near 170 (10.7 and 11.4 km) are flagged as cadence lock; the 2026-10-18 jump (a 22 s pause at 7.37 km, then a manual lap at 7.44 km) is a step up across a pause and a gradual climb, which neither rule flags.
- 2026-11-14: refined `hr_anomalies`: no spike flags in the first 120 s or within 90 s after a gap, new `sudden_drop` type (HR down 12 bpm in 20 s at a steady pace, with `low_hr`), and `episode` numbers linking a spike or cadence lock to a drop within 5 minutes without a gap. On 2026-11-14 this leaves two episodes (around 59 and 79 min) and an unlinked spike plus cadence lock before the pause at 4590 s.
- 2026-11-15: run pop-up shows heart rate over time from the stored samples (`GET /api/activities/{id}/samples`), with flagged stretches shaded and listed, and a Heart rate sensor tile (source, likely artifacts, other flags; removed the same day as noise). Max HR is marked when it falls in a flagged stretch.
- 2026-12-19: built the Coach panel. `POST /api/insights` runs `claude -p` on the Pi in the background (subscription login, no API key) with the 28-day export minus the 10 s samples on stdin; `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`, `--no-session-persistence`, an empty temporary folder and an environment without the `.env` keys, so it can only write text. The prompt is fixed in the backend. On demand only, not after the sync.
- 2026-12-19: the Coach now has memory and the marathon plan: every overview is kept (`insights` table) and the last 3 go back to Claude; the plan (20 weeks, 2026-12-21 to the race on 2027-05-09) lives in `coach-plan.md` next to the database, out of git; `plan_progress` (weekly runs, km, long run, other workouts, plus 4 weeks before the plan) is computed in code. The prompt now has a Plan check section.
- 2026-12-19: Notes for the coach: one free-text box in the Coach panel for standing context (moved runs, niggles, kit, feedback preferences), sent with every overview, not exported.
- 2026-12-19: moved the Coach out of Graphs into a third tab, after Workouts (swipe order Graphs, Workouts, Coach; `#coach` in the URL).
- 2026-12-20: Coach summary per run in the run pop-up: one paragraph on what went well and what could be better, written on request, compared with the 10 runs before it and their stored summaries (`run_summaries` table). Overview and run summaries share one Claude call at a time.
- 2026-12-20: backfilled summaries for all 19 runs, oldest first. From now on each sync (timer, CLI or button) writes summaries for runs that don't have one; the Coach overview stays on demand only.
- 2026-12-27: removed the Export button (the endpoint stays; the Coach's input is built from the same code). The Coach tab now starts with the training plan's week-by-week table, read from `coach-plan.md`, so editing that file updates it.
- 2026-12-30: switched AI coach, run summaries, docs and project instructions (`CLAUDE.md` -> `AGENTS.md`) from Claude Code to Antigravity CLI (`agy`) using `gemini-helium-xhigh` (`--effort xhigh`). Uses `--input-format stream-json` / `--output-format stream-json` (since `agy -p` ignores piped stdin), `--sandbox`, `--no-server`, `--disable-slash-commands`, explicit `permissions.deny` rules via `--settings`, and deletes each temporary conversation afterwards.
- 2026-12-30: switched `agy` to `gemini-helium-high` (`--effort high`), and set `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true` in both Pi systemd units (forwarded by `ENV_KEEP`) so headless `agy` reads the SSH login's token file instead of failing on the locked desktop keyring.
