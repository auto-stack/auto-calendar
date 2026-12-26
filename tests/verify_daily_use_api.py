#!/usr/bin/env python3
"""CALENDAR-004 daily-use backend & compatibility integration tests.

Builds and launches the real generated Rust backend (`auto-calendar-*-back`)
on an isolated port & temporary `AUTO_CALENDAR_DATA` directory, verifying:
  1. Legacy v1/v2 backward compatibility (event JSON without rich fields, v1 routes,
     CALENDAR-002 recovery_unproven refusal on rich CRUD & ICS import).
  2. Rich CRUD validation & persistence (all_day, category, location, recurrence,
     recurrence_until, reminder_min) + legacy update preserving rich fields.
  3. Recurrence expansion: daily, weekly, weekdays (Mon-Fri), monthly month-end
     clamping (Jan 31 -> Feb 28/29), yearly leap-day clamping, recurrence_until.
  4. Global search across title, notes, location + category filtering.
  5. User preferences persistence (week_start, default_view, show_week_numbers,
     dark_mode, accent_color) without mutating event store revision.
  6. RFC 5545 iCalendar (.ics) export and round-trip import into a clean store.
"""
from __future__ import annotations

import http.server
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RUST_WS = REPO_ROOT / "rust-workspace"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def find_backend_bin() -> pathlib.Path:
    for p in sorted((RUST_WS / "target" / "debug").glob("auto-calendar-*-back*")):
        if p.is_file() and os.access(p, os.X_OK) and not p.name.endswith(".d"):
            return p
    raise FileNotFoundError(
        f"Backend binary not found under {RUST_WS / 'target' / 'debug'}; run cargo build first"
    )


class DailyUseApiTest(unittest.TestCase):
    proc: subprocess.Popen[str]
    base_url: str
    tmp_dir: tempfile.TemporaryDirectory[str]
    data_dir: pathlib.Path

    @classmethod
    def setUpClass(cls) -> None:
        build = subprocess.run(
            ["cargo", "build", "--manifest-path", str(RUST_WS / "Cargo.toml")],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=240,
        )
        if build.returncode != 0:
            raise RuntimeError(f"cargo build failed:\n{build.stdout}\n{build.stderr}")
        bin_path = find_backend_bin()
        port = free_port()
        cls.tmp_dir = tempfile.TemporaryDirectory(prefix="auto_cal_daily_api_")
        cls.data_dir = pathlib.Path(cls.tmp_dir.name) / "data"
        cls.data_dir.mkdir(parents=True, exist_ok=True)
        cls.base_url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env["AUTO_HTTP_PORT"] = str(port)
        env["AUTO_CALENDAR_DATA"] = str(cls.data_dir)
        env["AUTO_CALENDAR_TEST_MODE"] = "1"
        env["AUTO_CALENDAR_FAKE_DATE"] = "2026-12-25"
        env["AUTO_CALENDAR_FAKE_TIME"] = "09:30"
        env["AUTO_CALENDAR_FAKE_OFFSET_MIN"] = "480"
        cls.proc = subprocess.Popen(
            [str(bin_path)],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(cls.base_url + "/api/v1/status", timeout=2) as r:
                    if r.status == 200:
                        return
            except Exception:
                time.sleep(0.2)
        cls.tearDownClass()
        raise RuntimeError("Backend did not become ready in 15s")

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "proc") and cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        if hasattr(cls, "tmp_dir"):
            cls.tmp_dir.cleanup()

    def api_get(self, path: str, params: dict[str, str] | None = None) -> dict:
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def api_post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def switch_store(self, name: str) -> pathlib.Path:
        sub = pathlib.Path(self.tmp_dir.name) / name
        sub.mkdir(parents=True, exist_ok=True)
        res = self.api_post("/api/v1/test/setup", {"data_dir": str(sub)})
        # test_setup returns a JSON string envelope
        parsed = json.loads(res) if isinstance(res, str) else res
        self.assertTrue(parsed.get("ok"), parsed)
        return sub

    def test_01_rich_crud_and_legacy_compat(self) -> None:
        self.switch_store("rich_crud")
        now = self.api_get("/api/v1/now")
        self.assertTrue(now["ok"])
        self.assertEqual(now["date"], "2026-12-25")

        # Create rich event
        cr = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "AutoOS 日历评审",
                "start": "2026-12-25 09:30",
                "end": "2026-12-25 11:00",
                "notes": "核对多视图与组件接口",
                "all_day": False,
                "category": "meeting",
                "location": "3楼会议室 A",
                "recurrence": "weekly",
                "recurrence_until": "2027-01-15",
                "reminder_min": 15,
            },
        )
        self.assertTrue(cr["ok"], cr)
        ev = cr["event"]
        self.assertEqual(ev["id"], "ev-1")
        self.assertEqual(ev["category"], "meeting")
        self.assertEqual(ev["location"], "3楼会议室 A")
        self.assertEqual(ev["recurrence"], "weekly")
        self.assertEqual(ev["reminder_min"], 15)

        # Legacy update must preserve rich attributes!
        upd_legacy = self.api_post(
            "/api/v1/events/update",
            {
                "id": "ev-1",
                "expected_rev": cr["rev"],
                "title": "AutoOS 日历评审（修订）",
                "start": "2026-12-25 09:30",
                "end": "2026-12-25 11:00",
                "notes": "核对多视图与组件接口",
            },
        )
        self.assertTrue(upd_legacy["ok"], upd_legacy)
        self.assertEqual(upd_legacy["event"]["category"], "meeting")
        self.assertEqual(upd_legacy["event"]["location"], "3楼会议室 A")
        self.assertEqual(upd_legacy["event"]["recurrence"], "weekly")
        self.assertEqual(upd_legacy["event"]["reminder_min"], 15)

        # Validation negative cases
        bad_cat = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "BadCat",
                "start": "2026-12-25 12:00",
                "end": "2026-12-25 13:00",
                "notes": "",
                "all_day": False,
                "category": "bogus",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": -1,
            },
        )
        self.assertFalse(bad_cat["ok"])
        self.assertEqual(bad_cat["err_code"], "invalid_category")

        bad_until = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "BadUntil",
                "start": "2026-12-25 12:00",
                "end": "2026-12-25 13:00",
                "notes": "",
                "all_day": False,
                "category": "work",
                "location": "",
                "recurrence": "daily",
                "recurrence_until": "2026-12-20",
                "reminder_min": -1,
            },
        )
        self.assertFalse(bad_until["ok"])
        self.assertEqual(bad_until["err_code"], "invalid_recurrence_until")

    def test_02_recurrence_expansion_and_clamping(self) -> None:
        self.switch_store("recurrence")
        # 1) Weekdays event starting Friday 2026-12-25 until Tue 2026-12-29
        # Should hit Fri 25, Mon 28, Tue 29 (skipping Sat 26, Sun 27)
        r1 = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "工作日站会",
                "start": "2026-12-25 09:00",
                "end": "2026-12-25 09:15",
                "notes": "",
                "all_day": False,
                "category": "work",
                "location": "",
                "recurrence": "weekdays",
                "recurrence_until": "2026-12-29",
                "reminder_min": 5,
            },
        )
        self.assertTrue(r1["ok"], r1)
        lst = self.api_get("/api/v1/events", {"from_date": "2026-12-25", "to_date": "2026-12-31"})
        dates = [e["start"][:10] for e in lst["events"]]
        self.assertEqual(dates, ["2026-12-25", "2026-12-28", "2026-12-29"])
        self.assertFalse(lst["events"][0]["is_occurrence"])
        self.assertTrue(lst["events"][1]["is_occurrence"])
        self.assertEqual(lst["events"][1]["series_start"], "2026-12-25 09:00")

        # 2) Monthly event on Jan 31 -> Feb 28 (2026 non-leap), Mar 31, Apr 30
        r2 = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "月末结算",
                "start": "2026-01-31 18:00",
                "end": "2026-01-31 19:00",
                "notes": "",
                "all_day": False,
                "category": "important",
                "location": "",
                "recurrence": "monthly",
                "recurrence_until": "2026-04-30",
                "reminder_min": 60,
            },
        )
        self.assertTrue(r2["ok"], r2)
        m_lst = self.api_get("/api/v1/events", {"from_date": "2026-01-01", "to_date": "2026-05-01"})
        m_dates = [e["start"][:10] for e in m_lst["events"] if e["title"] == "月末结算"]
        self.assertEqual(m_dates, ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"])

        # 3) Yearly leap-day event Feb 29, 2024 -> Feb 28, 2025 -> Feb 29, 2028
        r3 = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "闰日纪念",
                "start": "2024-02-29 00:00",
                "end": "2024-02-29 23:59",
                "notes": "",
                "all_day": True,
                "category": "personal",
                "location": "",
                "recurrence": "yearly",
                "recurrence_until": "2028-03-01",
                "reminder_min": 1440,
            },
        )
        self.assertTrue(r3["ok"], r3)
        y_lst = self.api_get("/api/v1/events", {"from_date": "2024-02-01", "to_date": "2028-03-01"})
        y_dates = [e["start"][:10] for e in y_lst["events"] if e["title"] == "闰日纪念"]
        self.assertEqual(
            y_dates, ["2024-02-29", "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]
        )

    def test_03_search_and_preferences(self) -> None:
        self.switch_store("search_prefs")
        self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "Architecture Sync",
                "start": "2026-12-25 14:00",
                "end": "2026-12-25 15:00",
                "notes": "Discuss calendarfp props",
                "all_day": False,
                "category": "meeting",
                "location": "Room Phoenix",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 15,
            },
        )
        self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "户外骑行",
                "start": "2026-12-26 10:00",
                "end": "2026-12-26 12:00",
                "notes": "西湖环线",
                "all_day": False,
                "category": "personal",
                "location": "滨江公园",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": -1,
            },
        )
        # Search by location (case-insensitive)
        s1 = self.api_get("/api/v1/events/search", {"query": "phoenix", "category": ""})
        self.assertEqual(s1["count"], 1)
        self.assertEqual(s1["events"][0]["title"], "Architecture Sync")
        # Search by notes + category filter
        s2 = self.api_get("/api/v1/events/search", {"query": "西湖", "category": "personal"})
        self.assertEqual(s2["count"], 1)
        s3 = self.api_get("/api/v1/events/search", {"query": "西湖", "category": "work"})
        self.assertEqual(s3["count"], 0)

        # Preferences defaults & persistence without bumping event rev
        rev_before = self.api_get("/api/v1/status")["rev"]
        pf0 = self.api_get("/api/v1/preferences")
        self.assertTrue(pf0["ok"])
        self.assertEqual(pf0["week_start"], "mon")
        self.assertEqual(pf0["default_view"], "month")
        pf1 = self.api_post(
            "/api/v1/preferences",
            {
                "week_start": "sun",
                "default_view": "week",
                "show_week_numbers": True,
                "dark_mode": True,
                "accent_color": "ocean",
            },
        )
        self.assertTrue(pf1["ok"], pf1)
        pf2 = self.api_get("/api/v1/preferences")
        self.assertEqual(pf2["week_start"], "sun")
        self.assertEqual(pf2["default_view"], "week")
        self.assertTrue(pf2["show_week_numbers"])
        self.assertTrue(pf2["dark_mode"])
        self.assertEqual(pf2["accent_color"], "ocean")
        self.assertEqual(self.api_get("/api/v1/status")["rev"], rev_before)

    def test_04_ics_roundtrip_and_unproven_guard(self) -> None:
        self.switch_store("ics_src")
        self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "圣诞节",
                "start": "2026-12-25 00:00",
                "end": "2026-12-25 23:59",
                "notes": "全天假期",
                "all_day": True,
                "category": "important",
                "location": "",
                "recurrence": "yearly",
                "recurrence_until": "",
                "reminder_min": 1440,
            },
        )
        self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "项目同步",
                "start": "2026-12-25 14:00",
                "end": "2026-12-25 15:30",
                "notes": "议题A, 议题B",
                "all_day": False,
                "category": "meeting",
                "location": "线上会议",
                "recurrence": "weekly",
                "recurrence_until": "",
                "reminder_min": 15,
            },
        )
        exp = self.api_get("/api/v1/export/ics")
        self.assertTrue(exp["ok"], exp)
        self.assertEqual(exp["count"], 2)
        ics_text = exp["ics"]
        self.assertIn("BEGIN:VCALENDAR", ics_text)
        self.assertIn("DTSTART;VALUE=DATE:20261225", ics_text)
        self.assertIn("RRULE:FREQ=WEEKLY", ics_text)
        self.assertIn("SUMMARY:项目同步", ics_text)

        # Round-trip import into a clean store
        dst = self.switch_store("ics_dst")
        imp = self.api_post("/api/v1/import/ics", {"ics_text": ics_text})
        self.assertTrue(imp["ok"], imp)
        self.assertEqual(imp["imported"], 2)
        self.assertEqual(imp["skipped"], 0)
        lst = self.api_get("/api/v1/events", {"from_date": "2026-12-25", "to_date": "2026-12-25"})
        self.assertEqual(lst["count"], 2)
        by_title = {e["title"]: e for e in lst["events"]}
        self.assertTrue(by_title["圣诞节"]["all_day"])
        self.assertEqual(by_title["圣诞节"]["category"], "important")
        self.assertEqual(by_title["项目同步"]["location"], "线上会议")
        self.assertEqual(by_title["项目同步"]["recurrence"], "weekly")

        # Damage identity + manifest -> recovery_unproven must block ICS import too
        (dst / "store" / "manifest.json").unlink()
        (dst / "store" / "identity.json").write_text('{"schema_version":99}', encoding="utf-8")
        imp_blocked = self.api_post("/api/v1/import/ics", {"ics_text": ics_text})
        self.assertFalse(imp_blocked["ok"])
        self.assertEqual(imp_blocked["err_code"], "recovery_unproven")

    def test_05_calendar_fpack_v1_system_service(self) -> None:
        sub = self.switch_store("cal_fpack")
        # 1. Health probe (GET + POST)
        h1 = self.api_get("/api/health")
        self.assertEqual(h1["status"], "ok")
        self.assertEqual(h1["interface"], "calendar.fpack/1")
        h2 = self.api_post("/api/fp/v1/health", {})
        self.assertEqual(h2["interface"], "calendar.fpack/1")

        # 2. Fail-closed deny-all when fp-policy.json is absent
        denied = self.api_post(
            "/api/fp/v1/query-range",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:agenda",
                "from_date": "2026-12-01",
                "to_date": "2026-12-31",
            },
        )
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["err_code"], "permission_denied")

        # 3. Provision policy file for auto-todo consumer
        policy = {
            "entries": [
                {
                    "cred": "secret-todo",
                    "principal": "auto-todo",
                    "app_id": "013-todo",
                    "operations": ["query_range", "quick_create", "get", "receipt"],
                    "scopes": ["calendar:agenda", "calendar:read", "calendar:write"],
                }
            ]
        }
        (sub / "fp-policy.json").write_text(json.dumps(policy), encoding="utf-8")

        # Wrong interface version rejected
        bad_ver = self.api_post(
            "/api/fp/v1/query-range",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/99",
                "scope": "calendar:agenda",
                "from_date": "2026-12-01",
                "to_date": "2026-12-31",
            },
        )
        self.assertFalse(bad_ver["ok"])
        self.assertEqual(bad_ver["err_code"], "unsupported_version")

        # 4. Idempotent quick-create + replay + conflict
        qc1 = self.api_post(
            "/api/fp/v1/quick-create",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "attempt_id": "att-1",
                "operation_id": "op-todo-1",
                "scope": "calendar:agenda",
                "date": "2026-12-25",
                "title": "聚焦实现 AutoTodo 日历视图",
                "start_time": "14:00",
                "end_time": "16:00",
                "category": "focus",
                "notes": "From AutoTodo #12",
            },
        )
        self.assertTrue(qc1["ok"], qc1)
        self.assertFalse(qc1["replayed"])
        self.assertEqual(qc1["event"]["title"], "聚焦实现 AutoTodo 日历视图")
        self.assertEqual(qc1["event"]["start"], "2026-12-25 14:00")
        self.assertEqual(qc1["event"]["end"], "2026-12-25 16:00")
        self.assertEqual(qc1["receipt"]["status"], "committed")
        ev_id = qc1["event"]["id"]

        # Exact replay returns replayed=True without creating duplicate
        qc2 = self.api_post(
            "/api/fp/v1/quick-create",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "attempt_id": "att-2",
                "operation_id": "op-todo-1",
                "scope": "calendar:agenda",
                "date": "2026-12-25",
                "title": "聚焦实现 AutoTodo 日历视图",
                "start_time": "14:00",
                "end_time": "16:00",
                "category": "focus",
                "notes": "From AutoTodo #12",
            },
        )
        self.assertTrue(qc2["ok"], qc2)
        self.assertTrue(qc2["replayed"])
        self.assertEqual(qc2["event"]["id"], ev_id)

        # Same operation_id with different payload -> operation_conflict
        qc_conf = self.api_post(
            "/api/fp/v1/quick-create",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "attempt_id": "att-3",
                "operation_id": "op-todo-1",
                "scope": "calendar:agenda",
                "date": "2026-12-25",
                "title": "不同标题",
                "start_time": "14:00",
                "end_time": "16:00",
                "category": "focus",
                "notes": "",
            },
        )
        self.assertFalse(qc_conf["ok"])
        self.assertEqual(qc_conf["err_code"], "operation_conflict")

        # 5. query-range, get, receipt
        qr = self.api_post(
            "/api/fp/v1/query-range",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:agenda",
                "from_date": "2026-12-25",
                "to_date": "2026-12-25",
            },
        )
        self.assertTrue(qr["ok"], qr)
        self.assertEqual(len(qr["events"]), 1)
        self.assertEqual(qr["events"][0]["id"], ev_id)

        got = self.api_post(
            "/api/fp/v1/get",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:agenda",
                "event_id": ev_id,
            },
        )
        self.assertTrue(got["ok"], got)
        self.assertEqual(got["event"]["id"], ev_id)

        rec = self.api_post(
            "/api/fp/v1/receipt",
            {
                "cred": "secret-todo",
                "interface_version": "calendar.fpack/1",
                "operation_id": "op-todo-1",
            },
        )
        self.assertTrue(rec["ok"], rec)
        self.assertEqual(rec["receipt"]["status"], "committed")
        self.assertEqual(rec["receipt"]["event_id"], ev_id)

    def test_06_lunar_almanac_holidays_and_lunar_yearly_recurrence(self) -> None:
        d_root = self.switch_store("lunar_v020")

        # 1. Authoritative lunar dates, leap month, solar terms, and Chinese Almanac
        l_chuxi = self.api_get("/api/v1/lunar", {"date": "2026-02-16"})
        self.assertTrue(l_chuxi["ok"], l_chuxi)
        self.assertEqual((l_chuxi["lunar_year"], l_chuxi["lunar_month"], l_chuxi["lunar_day"]), (2025, 12, 29))
        self.assertFalse(l_chuxi["is_leap_month"])
        self.assertEqual(l_chuxi["holiday_kind"], "rest")

        l_cny = self.api_get("/api/v1/lunar", {"date": "2026-02-17"})
        self.assertTrue(l_cny["ok"], l_cny)
        self.assertEqual((l_cny["lunar_year"], l_cny["lunar_month"], l_cny["lunar_day"]), (2026, 1, 1))
        self.assertEqual(l_cny["lunar_month_zh"], "正月")
        self.assertEqual(l_cny["lunar_day_zh"], "初一")
        self.assertIn("丙午", l_cny["lunar_full"])
        self.assertEqual(l_cny["holiday_kind"], "rest")

        l_leap = self.api_get("/api/v1/lunar", {"date": "2025-07-25"})
        self.assertTrue(l_leap["ok"], l_leap)
        self.assertEqual((l_leap["lunar_year"], l_leap["lunar_month"], l_leap["lunar_day"]), (2025, 6, 1))
        self.assertTrue(l_leap["is_leap_month"])
        self.assertEqual(l_leap["lunar_month_zh"], "闰六月")

        l_solstice = self.api_get("/api/v1/lunar", {"date": "2026-12-22"})
        self.assertTrue(l_solstice["ok"], l_solstice)
        self.assertEqual(l_solstice["solar_term"], "冬至")

        l_today = self.api_get("/api/v1/lunar", {"date": "2026-12-26"})
        self.assertTrue(l_today["ok"], l_today)
        self.assertEqual((l_today["lunar_year"], l_today["lunar_month"], l_today["lunar_day"]), (2026, 11, 18))
        self.assertIn("甲戌日", l_today["gz_line"])
        self.assertTrue(l_today["nayin"])
        self.assertTrue(l_today["jianchu"])
        self.assertTrue(l_today["yi"])
        self.assertTrue(l_today["ji"])
        self.assertTrue(l_today["chongsha"])
        self.assertTrue(l_today["jishen"])
        self.assertTrue(l_today["pengzu"])
        self.assertEqual(len(l_today["shichen"].split()), 12)

        l_bad = self.api_get("/api/v1/lunar", {"date": "not-a-date"})
        self.assertFalse(l_bad["ok"])
        self.assertEqual(l_bad["err_code"], "invalid_date")

        # 2. Statutory holidays built-in + override hot-reload + corrupt fail-closed fallback
        h_bi = self.api_get("/api/v1/holidays", {"year": "2026"})
        self.assertTrue(h_bi["ok"], h_bi)
        self.assertEqual(h_bi["source"], "builtin")
        self.assertIn("20260217:R:春节", h_bi["rules"])
        self.assertIn("20260214:W:春节调休", h_bi["rules"])

        h_dir = d_root / "holidays"
        h_dir.mkdir(parents=True, exist_ok=True)
        (h_dir / "cn-2026.json").write_text(
            json.dumps({
                "year": 2026,
                "days": [
                    {"date": "2026-08-08", "kind": "rest", "name": "公司年假"},
                    {"date": "2026-08-09", "kind": "work", "name": "调休班"},
                ],
            }),
            encoding="utf-8",
        )
        h_ov = self.api_get("/api/v1/holidays", {"year": "2026"})
        self.assertTrue(h_ov["ok"], h_ov)
        self.assertEqual(h_ov["source"], "override")
        self.assertIn("20260808:R:公司年假", h_ov["rules"])
        self.assertIn("20260809:W:调休班", h_ov["rules"])

        (h_dir / "cn-2026.json").write_text("{corrupt json", encoding="utf-8")
        h_fb = self.api_get("/api/v1/holidays", {"year": "2026"})
        self.assertTrue(h_fb["ok"], h_fb)
        self.assertEqual(h_fb["source"], "builtin_fallback")
        self.assertIn("20260217:R:春节", h_fb["rules"])

        # 3. Lunar yearly recurrence (different Gregorian dates each year + small-month 30→29 clamping)
        cr1 = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "农历新年团圆饭",
                "start": "2025-01-29 18:00",
                "end": "2025-01-29 21:00",
                "notes": "每年正月初一",
                "all_day": False,
                "category": "personal",
                "location": "老家",
                "recurrence": "lunar_yearly",
                "recurrence_until": "2027-12-31",
                "reminder_min": 60,
            },
        )
        self.assertTrue(cr1["ok"], cr1)
        # Small-month clamping: 2024-02-09 is 2023 腊月三十 (30 days); 2024 & 2025 腊月 have only 29 days!
        cr2 = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "除夕守岁",
                "start": "2024-02-09 20:00",
                "end": "2024-02-09 23:30",
                "notes": "大月三十在腊月小自动夹紧至廿九",
                "all_day": False,
                "category": "important",
                "location": "",
                "recurrence": "lunar_yearly",
                "recurrence_until": "2026-12-31",
                "reminder_min": -1,
            },
        )
        self.assertTrue(cr2["ok"], cr2)

        q_cny = self.api_get("/api/v1/events", {"from_date": "2025-01-01", "to_date": "2027-12-31"})
        self.assertTrue(q_cny["ok"], q_cny)
        cny_dates = sorted(e["start"][:10] for e in q_cny["events"] if e["title"] == "农历新年团圆饭")
        self.assertEqual(cny_dates, ["2025-01-29", "2026-02-17", "2027-02-06"])

        q_chuxi = self.api_get("/api/v1/events", {"from_date": "2024-01-01", "to_date": "2026-12-31"})
        chuxi_dates = sorted(e["start"][:10] for e in q_chuxi["events"] if e["title"] == "除夕守岁")
        self.assertEqual(chuxi_dates, ["2024-02-09", "2025-01-28", "2026-02-16"])

        # ICS export & import preserves lunar_yearly
        ics_exp = self.api_get("/api/v1/export/ics")
        self.assertTrue(ics_exp["ok"], ics_exp)
        self.assertIn("X-AUTO-RECURRENCE:LUNAR-YEARLY", ics_exp["ics"])
        self.switch_store("lunar_ics_dst")
        ics_imp = self.api_post("/api/v1/import/ics", {"ics_text": ics_exp["ics"]})
        self.assertTrue(ics_imp["ok"], ics_imp)
        self.assertEqual(ics_imp["imported"], 2)
        q_imp = self.api_get("/api/v1/events", {"from_date": "2026-02-01", "to_date": "2026-02-28"})
        imp_dates = sorted(e["start"][:10] for e in q_imp["events"])
        self.assertEqual(imp_dates, ["2026-02-16", "2026-02-17"])

        # 4. Preferences v2 persistence + legacy prefs_save preservation
        pf_def = self.api_get("/api/v1/preferences")
        self.assertTrue(pf_def["show_lunar"])
        self.assertTrue(pf_def["show_holidays_cn"])
        self.assertFalse(pf_def["show_almanac"])

        pf_v2 = self.api_post(
            "/api/v1/preferences/v2",
            {
                "week_start": "mon",
                "default_view": "month",
                "show_week_numbers": False,
                "dark_mode": True,
                "accent_color": "indigo",
                "show_lunar": True,
                "show_holidays_cn": False,
                "show_almanac": True,
            },
        )
        self.assertTrue(pf_v2["ok"], pf_v2)
        self.assertTrue(pf_v2["show_almanac"])
        self.assertFalse(pf_v2["show_holidays_cn"])

        # Legacy 5-field POST /api/v1/preferences must preserve show_almanac & show_holidays_cn!
        pf_leg = self.api_post(
            "/api/v1/preferences",
            {
                "week_start": "sun",
                "default_view": "week",
                "show_week_numbers": True,
                "dark_mode": True,
                "accent_color": "sage",
            },
        )
        self.assertTrue(pf_leg["ok"], pf_leg)
        self.assertTrue(pf_leg["show_almanac"])
        self.assertFalse(pf_leg["show_holidays_cn"])

    def test_07_time_hub_layers_refs_audit_and_fp_layer_publish(self) -> None:
        d_root = self.switch_store("time_hub_v030")

        # 1. Create milestone (with origin_year + lunar_yearly + contact ref) & focus blocks
        ms = self.api_post(
            "/api/v1/events/create-hub",
            {
                "title": "妈妈生日",
                "start": "2026-12-26 00:00",
                "end": "2026-12-26 23:59",
                "notes": "买鲜花和蛋糕",
                "all_day": True,
                "category": "personal",
                "location": "老家",
                "recurrence": "lunar_yearly",
                "recurrence_until": "",
                "reminder_min": 1440,
                "kind": "milestone",
                "layer_id": "local",
                "origin_year": 1968,
                "refs_json": json.dumps([
                    {"type": "contact", "id": "c-mom", "label": "妈妈", "uri": "auto://contacts/c-mom"}
                ], ensure_ascii=False),
                "status": "planned",
            },
        )
        self.assertTrue(ms["ok"], ms)
        self.assertEqual(ms["event"]["kind"], "milestone")
        self.assertEqual(ms["event"]["origin_year"], 1968)
        self.assertIn("c-mom", ms["event"]["refs_json"])

        fb1 = self.api_post(
            "/api/v1/events/create-hub",
            {
                "title": "深度编码：Calendar Cap",
                "start": "2026-12-26 09:00",
                "end": "2026-12-26 10:30",
                "notes": "",
                "all_day": False,
                "category": "work",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 15,
                "kind": "focus_block",
                "layer_id": "local",
                "origin_year": 0,
                "refs_json": json.dumps([
                    {"type": "goal", "id": "g-q1", "label": "Q1发布", "uri": "auto://goals/g-q1"}
                ], ensure_ascii=False),
                "status": "planned",
            },
        )
        self.assertTrue(fb1["ok"], fb1)
        fb2 = self.api_post(
            "/api/v1/events/create-hub",
            {
                "title": "阅读历法论文",
                "start": "2026-12-26 14:00",
                "end": "2026-12-26 15:00",
                "notes": "",
                "all_day": False,
                "category": "focus",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": -1,
                "kind": "focus_block",
                "layer_id": "local",
                "origin_year": 0,
                "refs_json": "[]",
                "status": "planned",
            },
        )
        self.assertTrue(fb2["ok"], fb2)

        # Quick status toggle with optimistic lock check
        st_conflict = self.api_post(
            "/api/v1/events/set-status",
            {"id": fb1["event"]["id"], "expected_rev": fb1["rev"] - 1, "status": "done"},
        )
        self.assertFalse(st_conflict["ok"])
        self.assertEqual(st_conflict["err_code"], "conflict")

        st_ok = self.api_post(
            "/api/v1/events/set-status",
            {"id": fb1["event"]["id"], "expected_rev": fb2["rev"], "status": "done"},
        )
        self.assertTrue(st_ok["ok"], st_ok)
        self.assertEqual(st_ok["event"]["status"], "done")

        # Legacy update-rich must preserve v0.3.0 kind/origin_year/refs_json/status
        leg_upd = self.api_post(
            "/api/v1/events/update-rich",
            {
                "id": ms["event"]["id"],
                "expected_rev": st_ok["rev"],
                "title": "妈妈农历生日",
                "start": "2026-12-26 00:00",
                "end": "2026-12-26 23:59",
                "notes": "已订蛋糕",
                "all_day": True,
                "category": "personal",
                "location": "老家",
                "recurrence": "lunar_yearly",
                "recurrence_until": "",
                "reminder_min": 1440,
            },
        )
        self.assertTrue(leg_upd["ok"], leg_upd)
        self.assertEqual(leg_upd["event"]["kind"], "milestone")
        self.assertEqual(leg_upd["event"]["origin_year"], 1968)
        self.assertIn("c-mom", leg_upd["event"]["refs_json"])

        # 2. Entity refs query
        by_mom = self.api_get("/api/v1/events/by-ref", {"ref_query": "c-mom"})
        self.assertTrue(by_mom["ok"], by_mom)
        self.assertEqual(by_mom["count"], 1)
        self.assertEqual(by_mom["events"][0]["id"], ms["event"]["id"])

        by_goal = self.api_get("/api/v1/events/by-ref", {"ref_query": "g-q1"})
        self.assertTrue(by_goal["ok"], by_goal)
        self.assertEqual(by_goal["count"], 1)
        self.assertEqual(by_goal["events"][0]["id"], fb1["event"]["id"])

        # 3. Time Audit aggregation
        au = self.api_get("/api/v1/audit", {"from_date": "2026-12-01", "to_date": "2026-12-31"})
        self.assertTrue(au["ok"], au)
        self.assertEqual(au["milestone_count"], 1)
        self.assertEqual(au["event_count"], 2)
        self.assertEqual(au["focus_total"], 2)
        self.assertEqual(au["focus_done"], 1)
        self.assertEqual(au["work_min"], 90)
        self.assertEqual(au["focus_min"], 60)
        self.assertEqual(au["total_minutes"], 150)

        # 4. Managed FeaturePack calendar:layer.publish + calendar:lunar + cross-principal isolation
        policy_path = d_root / "fp-policy.json"
        policy_path.write_text(
            json.dumps({
                "schema_version": 1,
                "entries": [
                    {
                        "principal": "auto-contacts",
                        "cred": "cred-contacts",
                        "operations": ["layer_upsert", "layer_remove", "lunar", "query_range"],
                        "scopes": ["calendar:layer.publish", "calendar:lunar", "calendar:read"],
                    },
                    {
                        "principal": "auto-goals",
                        "cred": "cred-goals",
                        "operations": ["layer_upsert", "layer_remove"],
                        "scopes": ["calendar:layer.publish"],
                    },
                ],
            }),
            encoding="utf-8",
        )

        # Publishing into "local" is forbidden for external apps
        bad_local = self.api_post(
            "/api/fp/v1/layer-upsert",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "local",
                "source_entity_id": "c-alice-bday",
                "title": "Alice 生日",
                "start": "2026-12-27 00:00",
                "end": "2026-12-27 23:59",
                "notes": "",
                "all_day": True,
                "category": "personal",
                "location": "",
                "recurrence": "yearly",
                "recurrence_until": "",
                "kind": "milestone",
                "origin_year": 1996,
                "refs_json": "[]",
                "status": "planned",
            },
        )
        self.assertFalse(bad_local["ok"])
        self.assertEqual(bad_local["err_code"], "layer_forbidden")

        # First publish creates event in layer:contacts
        pub1 = self.api_post(
            "/api/fp/v1/layer-upsert",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
                "title": "Alice 生日",
                "start": "2026-12-27 00:00",
                "end": "2026-12-27 23:59",
                "notes": "",
                "all_day": True,
                "category": "personal",
                "location": "",
                "recurrence": "yearly",
                "recurrence_until": "",
                "kind": "milestone",
                "origin_year": 1996,
                "refs_json": json.dumps([{"type": "contact", "id": "c-alice", "label": "Alice", "uri": "auto://contacts/c-alice"}]),
                "status": "planned",
            },
        )
        self.assertTrue(pub1["ok"], pub1)
        self.assertFalse(pub1["replayed"])
        self.assertEqual(pub1["event"]["layer_id"], "layer:contacts")
        self.assertEqual(pub1["event"]["source_app"], "auto-contacts")
        ev_alice_id = pub1["event"]["id"]

        # Second publish with same (layer:contacts, c-alice-bday) updates in place (zero duplicates!)
        pub2 = self.api_post(
            "/api/fp/v1/layer-upsert",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
                "title": "Alice 30岁生日",
                "start": "2026-12-27 00:00",
                "end": "2026-12-27 23:59",
                "notes": "准备礼物",
                "all_day": True,
                "category": "personal",
                "location": "",
                "recurrence": "yearly",
                "recurrence_until": "",
                "kind": "milestone",
                "origin_year": 1996,
                "refs_json": json.dumps([{"type": "contact", "id": "c-alice", "label": "Alice", "uri": "auto://contacts/c-alice"}]),
                "status": "planned",
            },
        )
        self.assertTrue(pub2["ok"], pub2)
        self.assertTrue(pub2["replayed"])
        self.assertEqual(pub2["event"]["id"], ev_alice_id)
        self.assertEqual(pub2["event"]["title"], "Alice 30岁生日")

        # Layers list reflects both local and external layer:contacts
        lyrs = self.api_get("/api/v1/layers", {})
        self.assertTrue(lyrs["ok"], lyrs)
        by_id = {l["layer_id"]: l for l in lyrs["layers"]}
        self.assertIn("local", by_id)
        self.assertIn("layer:contacts", by_id)
        self.assertTrue(by_id["layer:contacts"]["readonly"])
        self.assertEqual(by_id["layer:contacts"]["event_count"], 1)

        # Cross-principal overwrite / remove MUST be rejected!
        hijack = self.api_post(
            "/api/fp/v1/layer-upsert",
            {
                "cred": "cred-goals",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
                "title": "Tampered",
                "start": "2026-12-27 00:00",
                "end": "2026-12-27 23:59",
                "notes": "",
                "all_day": True,
                "category": "work",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "kind": "event",
                "origin_year": 0,
                "refs_json": "[]",
                "status": "planned",
            },
        )
        self.assertFalse(hijack["ok"])
        self.assertEqual(hijack["err_code"], "layer_forbidden")

        hijack_rm = self.api_post(
            "/api/fp/v1/layer-remove",
            {
                "cred": "cred-goals",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
            },
        )
        self.assertFalse(hijack_rm["ok"])
        self.assertEqual(hijack_rm["err_code"], "layer_forbidden")

        # Owner removes projection cleanly + second remove is idempotent
        rm1 = self.api_post(
            "/api/fp/v1/layer-remove",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
            },
        )
        self.assertTrue(rm1["ok"], rm1)
        self.assertFalse(rm1["replayed"])

        rm2 = self.api_post(
            "/api/fp/v1/layer-remove",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-alice-bday",
            },
        )
        self.assertTrue(rm2["ok"], rm2)
        self.assertTrue(rm2["replayed"])

        # FeaturePack calendar:lunar authorized + denied check
        fp_l_ok = self.api_post(
            "/api/fp/v1/lunar",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:lunar",
                "date": "2026-12-26",
            },
        )
        self.assertTrue(fp_l_ok["ok"], fp_l_ok)
        self.assertEqual((fp_l_ok["lunar_year"], fp_l_ok["lunar_month"], fp_l_ok["lunar_day"]), (2026, 11, 18))

        fp_l_deny = self.api_post(
            "/api/fp/v1/lunar",
            {
                "cred": "cred-goals",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:lunar",
                "date": "2026-12-26",
            },
        )
        self.assertFalse(fp_l_deny["ok"])
        self.assertEqual(fp_l_deny["err_code"], "permission_denied")

        # recovery_unproven refuses layer-upsert strictly
        (d_root / "store" / "manifest.json").unlink()
        (d_root / "store" / "identity.json").write_text('{"schema_version":99}', encoding="utf-8")
        unp = self.api_post(
            "/api/fp/v1/layer-upsert",
            {
                "cred": "cred-contacts",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:layer.publish",
                "layer_id": "layer:contacts",
                "source_entity_id": "c-bob",
                "title": "Bob",
                "start": "2026-12-28 09:00",
                "end": "2026-12-28 10:00",
                "notes": "",
                "all_day": False,
                "category": "personal",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "kind": "event",
                "origin_year": 0,
                "refs_json": "[]",
                "status": "planned",
            },
        )
        self.assertFalse(unp["ok"])
        self.assertEqual(unp["err_code"], "recovery_unproven")

    def test_08_year_view_exdate_reschedule_and_reminders(self) -> None:
        d_root = self.switch_store("v040_year_exdate_rem")

        # 1. Preferences accepts default_view="year"
        pf = self.api_post(
            "/api/v1/preferences/v2",
            {
                "week_start": "mon",
                "default_view": "year",
                "show_week_numbers": False,
                "dark_mode": True,
                "accent_color": "indigo",
                "show_lunar": True,
                "show_holidays_cn": True,
                "show_almanac": False,
            },
        )
        self.assertTrue(pf["ok"], pf)
        self.assertEqual(pf["default_view"], "year")

        # 2. Recurring solar event + skip-occurrence + detach-occurrence
        rec_ev = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "每日晨会",
                "start": "2026-12-21 09:00",
                "end": "2026-12-21 09:30",
                "notes": "同步进度",
                "all_day": False,
                "category": "meeting",
                "location": "会议室A",
                "recurrence": "daily",
                "recurrence_until": "2026-12-25",
                "reminder_min": 15,
            },
        )
        self.assertTrue(rec_ev["ok"], rec_ev)
        rec_id = rec_ev["event"]["id"]
        rev = rec_ev["rev"]

        # Conflict rejected on stale rev
        bad_skip = self.api_post(
            "/api/v1/events/skip-occurrence",
            {"id": rec_id, "expected_rev": rev - 1, "occurrence_date": "2026-12-22"},
        )
        self.assertFalse(bad_skip["ok"])
        self.assertEqual(bad_skip["err_code"], "conflict")

        # Skip 2026-12-22
        sk = self.api_post(
            "/api/v1/events/skip-occurrence",
            {"id": rec_id, "expected_rev": rev, "occurrence_date": "2026-12-22"},
        )
        self.assertTrue(sk["ok"], sk)
        self.assertEqual(sk["event"]["exdates"], "2026-12-22")
        rev = sk["rev"]

        # Detach 2026-12-23 into an edited standalone event at 11:00
        det = self.api_post(
            "/api/v1/events/detach-occurrence",
            {
                "id": rec_id,
                "expected_rev": rev,
                "occurrence_date": "2026-12-23",
                "title": "晨会（临时改期）",
                "start": "2026-12-23 11:00",
                "end": "2026-12-23 11:45",
                "notes": "改至11点",
            },
        )
        self.assertTrue(det["ok"], det)
        self.assertEqual(det["event"]["recurrence"], "")
        self.assertEqual(det["event"]["category"], "meeting")
        self.assertEqual(det["event"]["location"], "会议室A")
        self.assertEqual(det["event"]["start"], "2026-12-23 11:00")
        rev = det["rev"]

        # Verify expansion over 2026-12-21..2026-12-25: 21(orig), 22(skipped), 23(detached only), 24(orig), 25(orig)
        lst = self.api_get("/api/v1/events", {"from_date": "2026-12-21", "to_date": "2026-12-25"})
        self.assertTrue(lst["ok"], lst)
        occ_pairs = sorted((e["start"], e["title"]) for e in lst["events"])
        self.assertEqual(
            occ_pairs,
            [
                ("2026-12-21 09:00", "每日晨会"),
                ("2026-12-23 11:00", "晨会（临时改期）"),
                ("2026-12-24 09:00", "每日晨会"),
                ("2026-12-25 09:00", "每日晨会"),
            ],
        )

        # 3. Lunar yearly recurrence + skip-occurrence
        lunar_ev = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "春节家宴",
                "start": "2025-01-29 18:00",
                "end": "2025-01-29 20:00",
                "notes": "",
                "all_day": False,
                "category": "personal",
                "location": "",
                "recurrence": "lunar_yearly",
                "recurrence_until": "2027-12-31",
                "reminder_min": -1,
            },
        )
        self.assertTrue(lunar_ev["ok"], lunar_ev)
        rev = lunar_ev["rev"]
        l_skip = self.api_post(
            "/api/v1/events/skip-occurrence",
            {"id": lunar_ev["event"]["id"], "expected_rev": rev, "occurrence_date": "2026-02-17"},
        )
        self.assertTrue(l_skip["ok"], l_skip)
        rev = l_skip["rev"]
        feb26 = self.api_get("/api/v1/events", {"from_date": "2026-02-01", "to_date": "2026-02-28"})
        self.assertEqual(feb26["count"], 0, "2026 lunar 1-1 occurrence must be skipped")
        feb27 = self.api_get("/api/v1/events", {"from_date": "2027-02-01", "to_date": "2027-02-28"})
        self.assertEqual(feb27["count"], 1, "2027 lunar 1-1 occurrence must remain")

        # 4. ICS export & import preserves EXDATE
        ics_exp = self.api_get("/api/v1/export/ics")
        self.assertTrue(ics_exp["ok"], ics_exp)
        self.assertIn("EXDATE;VALUE=DATE:20261222,20261223", ics_exp["ics"])
        self.switch_store("v040_ics_rt")
        ics_imp = self.api_post("/api/v1/import/ics", {"ics_text": ics_exp["ics"]})
        self.assertTrue(ics_imp["ok"], ics_imp)
        self.assertGreaterEqual(ics_imp["imported"], 3)
        rt_lst = self.api_get("/api/v1/events", {"from_date": "2026-12-21", "to_date": "2026-12-25"})
        rt_starts = sorted(e["start"] for e in rt_lst["events"])
        self.assertNotIn("2026-12-22 09:00", rt_starts)
        self.assertNotIn("2026-12-23 09:00", rt_starts)
        self.assertIn("2026-12-23 11:00", rt_starts)

        # Switch back to main v040 store
        self.api_post("/api/v1/test/setup", {"data_dir": str(d_root)})

        # 5. Quick reschedule (+1 day & preserving multi-day span + Time-Hub fields)
        hub_ev = self.api_post(
            "/api/v1/events/create-hub",
            {
                "title": "架构评审",
                "start": "2026-05-10 14:00",
                "end": "2026-05-11 16:00",
                "notes": "两天专项",
                "all_day": False,
                "category": "focus",
                "location": "二楼大厅",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 30,
                "kind": "focus_block",
                "layer_id": "local",
                "origin_year": 0,
                "refs_json": '[{"type":"goal","id":"g1","label":"Q2发布","uri":"auto://goals/g1"}]',
                "status": "planned",
            },
        )
        self.assertTrue(hub_ev["ok"], hub_ev)
        rev = hub_ev["rev"]
        rs = self.api_post(
            "/api/v1/events/reschedule",
            {
                "id": hub_ev["event"]["id"],
                "expected_rev": rev,
                "new_date": "2026-05-12",
                "new_start_hhmm": "",
                "new_end_hhmm": "",
            },
        )
        self.assertTrue(rs["ok"], rs)
        self.assertEqual(rs["event"]["start"], "2026-05-12 14:00")
        self.assertEqual(rs["event"]["end"], "2026-05-13 16:00")
        self.assertEqual(rs["event"]["kind"], "focus_block")
        self.assertIn("Q2发布", rs["event"]["refs_json"])
        rev = rs["rev"]

        # 6. Year summary heatmap aggregation
        ys = self.api_get("/api/v1/year-summary", {"year": 2026})
        self.assertTrue(ys["ok"], ys)
        self.assertEqual(ys["year"], 2026)
        self.assertGreaterEqual(ys["total_events"], 5)
        self.assertGreaterEqual(ys["busy_days"], 6)
        m_counts = [int(x) for x in ys["month_counts_csv"].split(",")]
        self.assertEqual(len(m_counts), 12)
        self.assertEqual(m_counts[4], 1, f"May has 1 multi-day event: {m_counts}")
        self.assertGreaterEqual(m_counts[11], 4, f"Dec has >=4 occurrences: {m_counts}")
        self.assertIn("20260512:1", ys["day_counts_rules"])
        self.assertIn("20260513:1", ys["day_counts_rules"])
        self.assertNotIn("20261222:", ys["day_counts_rules"])

        # 7. Due reminders engine (fake clock is 2026-12-25 09:30)
        # Due event: 09:40 with 15m advance -> trigger 09:25 <= 09:30
        rem_due = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "版本发布检查",
                "start": "2026-12-25 09:40",
                "end": "2026-12-25 10:10",
                "notes": "",
                "all_day": False,
                "category": "important",
                "location": "线上",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 15,
            },
        )
        self.assertTrue(rem_due["ok"], rem_due)
        # Upcoming event: 10:15 with 15m advance -> trigger 10:00 (30m from 09:30 <= 60m)
        rem_up = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "客户演示",
                "start": "2026-12-25 10:15",
                "end": "2026-12-25 11:00",
                "notes": "",
                "all_day": False,
                "category": "meeting",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 15,
            },
        )
        self.assertTrue(rem_up["ok"], rem_up)
        # Far-away event: 18:00 -> outside 60m window
        rem_far = self.api_post(
            "/api/v1/events/create-rich",
            {
                "title": "晚间复盘",
                "start": "2026-12-25 18:00",
                "end": "2026-12-25 19:00",
                "notes": "",
                "all_day": False,
                "category": "personal",
                "location": "",
                "recurrence": "",
                "recurrence_until": "",
                "reminder_min": 15,
            },
        )
        self.assertTrue(rem_far["ok"], rem_far)
        rev_before_dismiss = rem_far["rev"]

        due_res = self.api_get("/api/v1/reminders/due", {"window_min": 60})
        self.assertTrue(due_res["ok"], due_res)
        self.assertEqual(due_res["now_dt"], "2026-12-25 09:30")
        by_t = {it["title"]: it for it in due_res["items"]}
        self.assertIn("版本发布检查", by_t)
        self.assertEqual(by_t["版本发布检查"]["state"], "due")
        self.assertEqual(by_t["版本发布检查"]["minutes_until"], 10)
        self.assertIn("客户演示", by_t)
        self.assertEqual(by_t["客户演示"]["state"], "upcoming")
        self.assertEqual(by_t["客户演示"]["minutes_until"], 45)
        self.assertNotIn("晚间复盘", by_t)

        # Dismiss does not mutate event store rev
        dis = self.api_post("/api/v1/reminders/dismiss", {"reminder_key": by_t["版本发布检查"]["key"]})
        self.assertTrue(dis["ok"], dis)
        self.assertTrue(dis["dismissed"])
        st_after = self.api_get("/api/v1/status")
        self.assertEqual(st_after["rev"], rev_before_dismiss, "dismiss must not bump event rev")

        due_after = self.api_get("/api/v1/reminders/due", {"window_min": 60})
        titles_after = [it["title"] for it in due_after["items"]]
        self.assertNotIn("版本发布检查", titles_after)
        self.assertIn("客户演示", titles_after)

        # 8. FeaturePack /api/fp/v1/due-reminders authorization check
        policy = {
            "entries": [
                {
                    "cred": "cred-notify",
                    "principal": "auto-notify",
                    "app_id": "000-desktop",
                    "operations": ["due_reminders"],
                    "scopes": ["calendar:reminders"],
                }
            ]
        }
        (d_root / "fp-policy.json").write_text(json.dumps(policy), encoding="utf-8")
        fp_ok = self.api_post(
            "/api/fp/v1/due-reminders",
            {
                "cred": "cred-notify",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:reminders",
                "window_min": 60,
            },
        )
        self.assertTrue(fp_ok["ok"], fp_ok)
        self.assertTrue(any(it["title"] == "客户演示" for it in fp_ok["items"]))

        fp_deny = self.api_post(
            "/api/fp/v1/due-reminders",
            {
                "cred": "bad-cred",
                "interface_version": "calendar.fpack/1",
                "scope": "calendar:reminders",
                "window_min": 60,
            },
        )
        self.assertFalse(fp_deny["ok"])
        self.assertEqual(fp_deny["err_code"], "permission_denied")

        # 9. recovery_unproven refuses skip & reschedule strictly
        (d_root / "store" / "manifest.json").unlink()
        (d_root / "store" / "identity.json").write_text('{"schema_version":99}', encoding="utf-8")
        sk_unp = self.api_post(
            "/api/v1/events/skip-occurrence",
            {"id": rec_id, "expected_rev": rev_before_dismiss, "occurrence_date": "2026-12-24"},
        )
        self.assertFalse(sk_unp["ok"])
        self.assertEqual(sk_unp["err_code"], "recovery_unproven")
        rs_unp = self.api_post(
            "/api/v1/events/reschedule",
            {
                "id": hub_ev["event"]["id"],
                "expected_rev": rev_before_dismiss,
                "new_date": "2026-05-14",
                "new_start_hhmm": "",
                "new_end_hhmm": "",
            },
        )
        self.assertFalse(rs_unp["ok"])
        self.assertEqual(rs_unp["err_code"], "recovery_unproven")

    def test_09_subscriptions_timezone_dst_and_scale_compact(self) -> None:
        d_root = self.switch_store("v050_sub_tz_scale")

        # 1. Offline IANA Timezone + DST conversion & spring-forward gap check
        ny_win = self.api_get(
            "/api/v1/tz/convert",
            {"dt": "2026-01-15 09:00", "from_tz": "America/New_York", "to_tz": "Asia/Shanghai"},
        )
        self.assertTrue(ny_win["ok"], ny_win)
        self.assertEqual(ny_win["converted_dt"], "2026-01-15 22:00")
        self.assertEqual(ny_win["from_offset_min"], -300)
        self.assertEqual(ny_win["to_offset_min"], 480)
        self.assertFalse(ny_win["from_dst"])
        self.assertFalse(ny_win["in_dst_gap"])

        ny_sum = self.api_get(
            "/api/v1/tz/convert",
            {"dt": "2026-07-15 09:00", "from_tz": "America/New_York", "to_tz": "Asia/Shanghai"},
        )
        self.assertTrue(ny_sum["ok"], ny_sum)
        self.assertEqual(ny_sum["converted_dt"], "2026-07-15 21:00")
        self.assertEqual(ny_sum["from_offset_min"], -240)
        self.assertTrue(ny_sum["from_dst"])

        # 2026-03-08 is 2nd Sunday of March -> 02:30 does not exist in America/New_York
        ny_gap = self.api_get(
            "/api/v1/tz/convert",
            {"dt": "2026-03-08 02:30", "from_tz": "America/New_York", "to_tz": "UTC"},
        )
        self.assertTrue(ny_gap["ok"], ny_gap)
        self.assertTrue(ny_gap["in_dst_gap"])

        # Europe/London BST in July (+60) -> Asia/Tokyo (+540) = +8h
        lon_sum = self.api_get(
            "/api/v1/tz/convert",
            {"dt": "2026-07-01 12:00", "from_tz": "Europe/London", "to_tz": "Asia/Tokyo"},
        )
        self.assertTrue(lon_sum["ok"], lon_sum)
        self.assertEqual(lon_sum["converted_dt"], "2026-07-01 20:00")
        self.assertTrue(lon_sum["from_dst"])

        # Australia/Sydney Southern Hemisphere DST (Jan = AEDT +660, Jul = AEST +600)
        syd_jan = self.api_get(
            "/api/v1/tz/convert",
            {"dt": "2026-01-15 11:00", "from_tz": "Australia/Sydney", "to_tz": "UTC"},
        )
        self.assertTrue(syd_jan["ok"], syd_jan)
        self.assertEqual(syd_jan["converted_dt"], "2026-01-15 00:00")
        self.assertTrue(syd_jan["from_dst"])

        # 2. Real local HTTP server serving a remote .ics subscription feed
        feed_state = {
            "ics": (
                "BEGIN:VCALENDAR\r\n"
                "VERSION:2.0\r\n"
                "BEGIN:VEVENT\r\n"
                "UID:remote-ny-1\r\n"
                "DTSTART;TZID=America/New_York:20260715T090000\r\n"
                "DTEND;TZID=America/New_York:20260715T100000\r\n"
                "SUMMARY:纽约全球周会\r\n"
                "LOCATION:Zoom\r\n"
                "END:VEVENT\r\n"
                "BEGIN:VEVENT\r\n"
                "UID:remote-utc-2\r\n"
                "DTSTART:20260716T020000Z\r\n"
                "DTEND:20260716T030000Z\r\n"
                "SUMMARY:UTC 运维窗口\r\n"
                "END:VEVENT\r\n"
                "END:VCALENDAR\r\n"
            )
        }

        class FeedHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                data = feed_state["ics"].encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/calendar; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, fmt: str, *args: object) -> None:
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), FeedHandler)
        feed_port = srv.server_address[1]
        thr = threading.Thread(target=srv.serve_forever, daemon=True)
        thr.start()
        try:
            feed_url = f"http://127.0.0.1:{feed_port}/team.ics"
            added_sub = self.api_post(
                "/api/v1/subscriptions/add",
                {"name": "国际团队日历", "url": feed_url, "category": "meeting"},
            )
            self.assertTrue(added_sub["ok"], added_sub)
            self.assertEqual(added_sub["count"], 1)
            sub_id = added_sub["items"][0]["id"]
            sub_lid = added_sub["items"][0]["layer_id"]
            self.assertEqual(sub_lid, f"layer:sub:{sub_id}")

            # First sync: 2 added
            s1 = self.api_post("/api/v1/subscriptions/sync", {"id": sub_id})
            self.assertTrue(s1["ok"], s1)
            self.assertEqual((s1["added"], s1["updated"], s1["removed"], s1["total"]), (2, 0, 0, 2))

            # Verify timezone conversion to host offset (+480) & tz_id preserved
            july = self.api_get("/api/v1/events", {"from_date": "2026-07-15", "to_date": "2026-07-16"})
            self.assertTrue(july["ok"], july)
            by_t = {e["title"]: e for e in july["events"]}
            self.assertIn("纽约全球周会", by_t)
            self.assertEqual(by_t["纽约全球周会"]["start"], "2026-07-15 21:00")
            self.assertEqual(by_t["纽约全球周会"]["tz_id"], "America/New_York")
            self.assertEqual(by_t["纽约全球周会"]["layer_id"], sub_lid)
            self.assertIn("UTC 运维窗口", by_t)
            self.assertEqual(by_t["UTC 运维窗口"]["start"], "2026-07-16 10:00")
            self.assertEqual(by_t["UTC 运维窗口"]["tz_id"], "UTC")

            # Idempotent re-sync with unchanged feed
            s2 = self.api_post("/api/v1/subscriptions/sync", {"id": sub_id})
            self.assertTrue(s2["ok"], s2)
            self.assertEqual((s2["added"], s2["updated"], s2["removed"], s2["total"]), (0, 0, 0, 2))

            # Mutate remote feed: edit remote-ny-1, remove remote-utc-2, add remote-3
            feed_state["ics"] = (
                "BEGIN:VCALENDAR\r\n"
                "VERSION:2.0\r\n"
                "BEGIN:VEVENT\r\n"
                "UID:remote-ny-1\r\n"
                "DTSTART;TZID=America/New_York:20260715T090000\r\n"
                "DTEND;TZID=America/New_York:20260715T103000\r\n"
                "SUMMARY:纽约全球周会（延长）\r\n"
                "LOCATION:Zoom Room B\r\n"
                "END:VEVENT\r\n"
                "BEGIN:VEVENT\r\n"
                "UID:remote-3\r\n"
                "DTSTART;VALUE=DATE:20260720\r\n"
                "DTEND;VALUE=DATE:20260721\r\n"
                "SUMMARY:海外休假日\r\n"
                "END:VEVENT\r\n"
                "END:VCALENDAR\r\n"
            )
            s3 = self.api_post("/api/v1/subscriptions/sync", {"id": sub_id})
            self.assertTrue(s3["ok"], s3)
            self.assertEqual((s3["added"], s3["updated"], s3["removed"], s3["total"]), (1, 1, 1, 2))

            july2 = self.api_get("/api/v1/events", {"from_date": "2026-07-15", "to_date": "2026-07-20"})
            titles2 = sorted(e["title"] for e in july2["events"])
            self.assertEqual(titles2, ["海外休假日", "纽约全球周会（延长）"])

            # Delete subscription purges projected events automatically
            dsub = self.api_post("/api/v1/subscriptions/delete", {"id": sub_id})
            self.assertTrue(dsub["ok"], dsub)
            self.assertEqual(dsub["count"], 0)
            july3 = self.api_get("/api/v1/events", {"from_date": "2026-07-15", "to_date": "2026-07-20"})
            self.assertEqual(july3["count"], 0)

            # 3. High-scale query index (index-v1.json) & safe compaction
            created_ids = []
            rev = july3["rev"]
            for idx_n in range(25):
                day_num = 1 + (idx_n % 25)
                cr = self.api_post(
                    "/api/v1/events",
                    {
                        "title": f"批量事件-{idx_n + 1}",
                        "start": f"2026-08-{day_num:02d} 09:00",
                        "end": f"2026-08-{day_num:02d} 10:00",
                        "notes": "scale test",
                    },
                )
                self.assertTrue(cr["ok"], cr)
                created_ids.append(cr["event"]["id"])
                rev = cr["rev"]
            # Update first 5 events twice -> 10 superseded revision files
            for upd_id in created_ids[:5]:
                for round_i in range(2):
                    ur = self.api_post(
                        "/api/v1/events/update",
                        {
                            "id": upd_id,
                            "expected_rev": rev,
                            "title": f"已更新-{upd_id}-r{round_i + 1}",
                            "start": "2026-08-01 10:00",
                            "end": "2026-08-01 11:00",
                            "notes": "updated",
                        },
                    )
                    self.assertTrue(ur["ok"], ur)
                    rev = ur["rev"]

            aug = self.api_get("/api/v1/events", {"from_date": "2026-08-01", "to_date": "2026-08-31"})
            self.assertTrue(aug["ok"], aug)
            self.assertEqual(aug["count"], 25)
            idx_file = d_root / "store" / "index-v1.json"
            self.assertTrue(idx_file.is_file(), "index-v1.json should be built on read")
            idx_doc = json.loads(idx_file.read_text(encoding="utf-8"))
            self.assertEqual(idx_doc["rev"], rev)
            self.assertEqual(len(idx_doc["items"]), 25)

            events_dir = d_root / "store" / "events"
            before_files = list(events_dir.glob("*.json"))
            self.assertEqual(len(before_files), 35)

            cmp_res = self.api_post("/api/v1/store/compact", {})
            self.assertTrue(cmp_res["ok"], cmp_res)
            self.assertEqual(cmp_res["live_events"], 25)
            self.assertEqual(cmp_res["pruned_files"], 10)
            self.assertTrue(cmp_res["index_rebuilt"])
            after_files = list(events_dir.glob("*.json"))
            self.assertEqual(len(after_files), 25)

            # Re-add subscription then damage identity + manifest -> recovery_unproven blocks both compact & sync
            sub2 = self.api_post(
                "/api/v1/subscriptions/add",
                {"name": "保全测试源", "url": feed_url, "category": "work"},
            )
            self.assertTrue(sub2["ok"], sub2)
            sub2_id = sub2["items"][0]["id"]
            (d_root / "store" / "manifest.json").unlink()
            (d_root / "store" / "identity.json").write_text('{"schema_version":99}', encoding="utf-8")

            cmp_unp = self.api_post("/api/v1/store/compact", {})
            self.assertFalse(cmp_unp["ok"])
            self.assertEqual(cmp_unp["err_code"], "recovery_unproven")

            sync_unp = self.api_post("/api/v1/subscriptions/sync", {"id": sub2_id})
            self.assertFalse(sync_unp["ok"])
            self.assertEqual(sync_unp["err_code"], "recovery_unproven")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
