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

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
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


if __name__ == "__main__":
    unittest.main()
