"""ACE acceptance tests for `auto-calendar` (`D:/autostack/auto-calendar`).

Exercises the real `auto-ui-tool --internal-vm-exec-ace` package lane
(merged in-process backend, zero TCP) for `AC-A16`:
1. Leap-day / cross-month & cross-year navigation + Event Create/Edit/Delete
   + persistence across restart + 2-instance isolation on `AUTO_CALENDAR_DATA`
2. Failure / boundary preservation (invalid input + `recovery_unproven`
   refuses writes while preserving prior persisted events)
3. Legacy v1 store (`store/manifest.json` + `store/events/ev-1.r000002.json`
   without `identity.json`) migration & readability
4. Negative `AUTO_UI_ENGINE=vm` refusal
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ENTRY = REPO_ROOT / "src" / "front" / "app.at"
DEFAULT_TOOL = pathlib.Path(
    r"D:\autostack\plan-artifacts\plan-064\auto-os\build\debug\auto-ui-tool.exe"
)


def resolve_tool_bin() -> pathlib.Path:
    env_bin = os.environ.get("AUTO_UI_ACE_BIN") or os.environ.get("AUTO_UI_TOOL_BIN")
    if env_bin:
        p = pathlib.Path(env_bin)
        if not p.is_file():
            raise FileNotFoundError(f"AUTO_UI_TOOL_BIN not found: {p}")
        return p
    if DEFAULT_TOOL.is_file():
        return DEFAULT_TOOL
    raise FileNotFoundError(
        f"auto-ui-tool.exe not found at {DEFAULT_TOOL}; set AUTO_UI_TOOL_BIN"
    )


def package_states(ev: dict, instance: int = 0) -> dict:
    sessions = ev.get("sessions") or []
    if not sessions:
        raise AssertionError("evidence missing sessions")
    st = sessions[0].get("package_states") or []
    if instance >= len(st):
        raise AssertionError(f"missing package_states[{instance}] (len={len(st)})")
    return dict(st[instance])


def read_manifest(data_dir: pathlib.Path) -> dict:
    return json.loads((data_dir / "store" / "manifest.json").read_text(encoding="utf-8"))


def read_event_doc(data_dir: pathlib.Path, file_name: str) -> dict:
    return json.loads(
        (data_dir / "store" / "events" / file_name).read_text(encoding="utf-8")
    )


def run_ace_calendar(
    data_dir: pathlib.Path,
    *,
    engine: str = "ace",
    script: str = "",
    hold_ms: int = 8000,
    min_frames: int = 3,
    instances: int = 1,
    fake_date: str | None = "2024-02-29",
) -> tuple[subprocess.CompletedProcess[str], dict | None]:
    tool = resolve_tool_bin()
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        ev_path = pathlib.Path(tf.name)
    try:
        env = os.environ.copy()
        env["AUTO_CALENDAR_DATA"] = str(data_dir)
        if fake_date is not None:
            env["AUTO_CALENDAR_TEST_MODE"] = "1"
            env["AUTO_CALENDAR_FAKE_DATE"] = fake_date
            env["AUTO_CALENDAR_FAKE_TIME"] = "09:30"
        else:
            env.pop("AUTO_CALENDAR_TEST_MODE", None)
            env.pop("AUTO_CALENDAR_FAKE_DATE", None)
        env["AUTO_UI_ENGINE"] = engine
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = str(min_frames)
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_INSTANCES"] = str(instances)
        if script:
            env["AUTO_UI_SCRIPT"] = script
        else:
            env.pop("AUTO_UI_SCRIPT", None)

        proc = subprocess.run(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
        )
        ev = None
        if ev_path.is_file() and ev_path.stat().st_size > 0:
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
        return proc, ev
    finally:
        ev_path.unlink(missing_ok=True)


class AutoCalendarAceAcceptanceTest(unittest.TestCase):
    def test_leap_day_cross_month_and_event_crud_persistence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="auto_cal_ace_") as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir(parents=True, exist_ok=True)

            # 1. Leap-day boot (2024-02-29), cross-month/year nav, CreateEvent
            proc1, ev1 = run_ace_calendar(
                data_dir,
                script=(
                    "50:await-click:0:PrevMonth,"
                    "70:await-click:0:PrevMonth,"
                    "90:await-click:0:NextMonth,"
                    "110:await-click:0:NextMonth,"
                    "130:await-click:0:OpenCreate,"
                    "160:await-type:0:FormTitle:Leap Planning,"
                    "180:await-type:0:FormNotes:Check leap day,"
                    "200:await-click:0:SaveForm"
                ),
                hold_ms=20000,
            )
            combined1 = proc1.stdout + "\n" + proc1.stderr
            self.assertEqual(proc1.returncode, 0, f"Run 1 failed:\n{combined1}")
            self.assertNotIn("VM_SESSION_FATAL", combined1)
            self.assertIsNotNone(ev1)
            assert ev1 is not None
            self.assertEqual(ev1.get("engine"), "package")
            self.assertEqual(ev1.get("errors"), [])
            st1 = package_states(ev1)
            self.assertEqual(st1.get("st_year"), 2024)
            self.assertEqual(st1.get("st_month"), 2)
            self.assertEqual(st1.get("st_today"), "2024-02-29")
            self.assertEqual(st1.get("st_selected_date"), "2024-02-29")
            self.assertEqual(st1.get("st_store_rev"), 1, st1)
            self.assertEqual(st1.get("st_store_err"), "", st1)
            man1 = read_manifest(data_dir)
            self.assertEqual(man1.get("rev"), 1)
            self.assertEqual(len(man1.get("events", [])), 1)
            doc1 = read_event_doc(data_dir, man1["events"][0]["file"])
            self.assertEqual(doc1.get("title"), "Leap Planning")
            self.assertEqual(doc1.get("start"), "2024-02-29 09:00")

            # 2. Reopen same AUTO_CALENDAR_DATA with 2 instances, edit on instance 0,
            #    and navigate instance 1 across year boundary (2024-02 -> 2023-12)
            #    Wait for the edit form bindings after the event card has loaded.
            proc2, ev2 = run_ace_calendar(
                data_dir,
                script=(
                    "50:await-click:0:OpenEdit,"
                    "80:await-type:0:FormTitle:Leap Planning Updated,"
                    "110:await-click:0:SaveForm,"
                    "130:await-click:1:PrevMonth,"
                    "150:await-click:1:PrevMonth"
                ),
                hold_ms=20000,
                instances=2,
            )
            combined2 = proc2.stdout + "\n" + proc2.stderr
            self.assertEqual(proc2.returncode, 0, f"Run 2 failed:\n{combined2}")
            self.assertIsNotNone(ev2)
            assert ev2 is not None
            self.assertEqual(ev2.get("errors"), [])
            st2_0 = package_states(ev2, 0)
            st2_1 = package_states(ev2, 1)
            self.assertEqual(st2_0.get("st_store_rev"), 2, st2_0)
            self.assertEqual(st2_0.get("st_store_err"), "", st2_0)
            self.assertEqual(st2_1.get("st_year"), 2023, st2_1)
            self.assertEqual(st2_1.get("st_month"), 12, st2_1)
            self.assertIs(st2_1.get("st_form_open"), False)
            man2 = read_manifest(data_dir)
            self.assertEqual(man2.get("rev"), 2)
            doc2 = read_event_doc(data_dir, man2["events"][0]["file"])
            self.assertEqual(doc2.get("title"), "Leap Planning Updated")

            # 3. Reopen to verify update persisted, then delete
            proc3, ev3 = run_ace_calendar(
                data_dir,
                script="80:await-click:0:DeleteEvent",
                hold_ms=10000,
            )
            combined3 = proc3.stdout + "\n" + proc3.stderr
            self.assertEqual(proc3.returncode, 0, f"Run 3 failed:\n{combined3}")
            self.assertIsNotNone(ev3)
            assert ev3 is not None
            self.assertEqual(ev3.get("errors"), [])
            st3 = package_states(ev3)
            self.assertEqual(st3.get("st_store_rev"), 3, st3)
            man3 = read_manifest(data_dir)
            self.assertEqual(man3.get("rev"), 3)
            self.assertEqual(man3.get("events"), [])

            # 4. Reopen after delete to verify deletion persisted
            proc4, ev4 = run_ace_calendar(data_dir, hold_ms=6000)
            self.assertEqual(proc4.returncode, 0, proc4.stdout + "\n" + proc4.stderr)
            assert ev4 is not None
            st4 = package_states(ev4)
            self.assertEqual(st4.get("st_store_rev"), 3, st4)
            self.assertEqual(read_manifest(data_dir).get("events"), [])

    def test_invalid_and_unproven_store_preserves_prior_events(self) -> None:
        with tempfile.TemporaryDirectory(prefix="auto_cal_err_") as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir(parents=True, exist_ok=True)

            # Await each binding and previous request before reopening the form.
            # The first save also refreshes the month and changes control indices.
            # 1. Seed one valid event + attempt invalid empty-title create
            proc1, ev1 = run_ace_calendar(
                data_dir,
                script=(
                    "50:await-click:0:OpenCreate,"
                    "80:await-type:0:FormTitle:Keep Me,"
                    "100:await-click:0:SaveForm,"
                    "130:await-click:0:OpenCreate,"
                    "150:await-click:0:SaveForm"
                ),
                hold_ms=10000,
            )
            self.assertEqual(proc1.returncode, 0, proc1.stdout + "\n" + proc1.stderr)
            assert ev1 is not None
            self.assertEqual(ev1.get("errors"), [])
            st1 = package_states(ev1)
            self.assertEqual(st1.get("st_store_rev"), 1, st1)
            self.assertEqual(st1.get("st_store_err"), "invalid_title", st1)
            man1 = read_manifest(data_dir)
            self.assertEqual(len(man1.get("events", [])), 1)
            self.assertEqual(
                read_event_doc(data_dir, man1["events"][0]["file"]).get("title"),
                "Keep Me",
            )

            # 2. Unusable credentials (missing manifest + wrong-schema identity) with
            #    event file present -> recovery_unproven preserves read & blocks write
            ident_path = data_dir / "store" / "identity.json"
            man_path = data_dir / "store" / "manifest.json"
            self.assertTrue(ident_path.is_file())
            self.assertTrue(man_path.is_file())
            man_path.unlink()
            ident_path.write_text('{"schema_version":99}', encoding="utf-8")

            proc2, ev2 = run_ace_calendar(
                data_dir,
                script=(
                    "50:await-click:0:OpenCreate,"
                    "80:await-type:0:FormTitle:Blocked Write,"
                    "110:await-click:0:SaveForm"
                ),
                hold_ms=10000,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stdout + "\n" + proc2.stderr)
            assert ev2 is not None
            self.assertEqual(ev2.get("errors"), [])
            st2 = package_states(ev2)
            self.assertEqual(st2.get("st_recovery_state"), "unproven", st2)
            self.assertEqual(st2.get("st_store_err"), "recovery_unproven", st2)
            ev_files = list((data_dir / "store" / "events").glob("ev-*.json"))
            self.assertEqual(len(ev_files), 1)
            self.assertEqual(
                json.loads(ev_files[0].read_text(encoding="utf-8")).get("title"),
                "Keep Me",
            )

    def test_legacy_v1_store_migrates_and_reopens(self) -> None:
        with tempfile.TemporaryDirectory(prefix="auto_cal_v1_") as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            events_dir = data_dir / "store" / "events"
            events_dir.mkdir(parents=True, exist_ok=True)
            (data_dir / "store" / "manifest.json").write_text(
                json.dumps(
                    {
                        "rev": 2,
                        "next_seq": 2,
                        "events": [
                            {
                                "id": "ev-1",
                                "file": "ev-1.r000002.json",
                                "rev": 2,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (events_dir / "ev-1.r000002.json").write_text(
                json.dumps(
                    {
                        "id": "ev-1",
                        "title": "Legacy Event",
                        "start": "2024-02-29 14:00",
                        "end": "2024-02-29 15:00",
                        "notes": "v1 event",
                        "created_offset_min": 480,
                        "created_epoch_ms": "1709186400000",
                    }
                ),
                encoding="utf-8",
            )

            proc, ev = run_ace_calendar(data_dir, hold_ms=7000)
            combined = proc.stdout + "\n" + proc.stderr
            self.assertEqual(proc.returncode, 0, f"v1 migration failed:\n{combined}")
            self.assertNotIn("VM_SESSION_FATAL", combined)
            self.assertIsNotNone(ev)
            assert ev is not None
            self.assertEqual(ev.get("errors"), [])
            st = package_states(ev)
            self.assertEqual(st.get("st_recovery_state"), "ok", st)
            self.assertEqual(st.get("st_generation"), "g-v1", st)
            self.assertEqual(st.get("st_store_rev"), 2, st)
            self.assertTrue((data_dir / "store" / "identity.json").is_file())
            self.assertTrue((data_dir / "store" / "identity-v1-migration.json").is_file())
            self.assertEqual(
                read_event_doc(data_dir, "ev-1.r000002.json").get("title"),
                "Legacy Event",
            )

    def test_vm_engine_refused_by_ace_lane(self) -> None:
        with tempfile.TemporaryDirectory(prefix="auto_cal_vm_refusal_") as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            proc, _ = run_ace_calendar(data_dir, engine="vm", hold_ms=6000)
            self.assertNotEqual(
                proc.returncode,
                0,
                f"AUTO_UI_ENGINE=vm must be refused:\n{proc.stdout}\n{proc.stderr}",
            )

    def test_daily_use_workbench_multiview_rich_event_search_prefs_ics(self) -> None:
        with tempfile.TemporaryDirectory(prefix="auto_cal_daily_") as tmp:
            data_dir = pathlib.Path(tmp) / "data"
            data_dir.mkdir(parents=True, exist_ok=True)

            # 1. Create a rich event (title/location/notes), persist week_numbers pref,
            #    and export RFC 5545 .ics via the workbench UI.
            proc1, ev1 = run_ace_calendar(
                data_dir,
                fake_date="2026-12-25",
                script=(
                    "40:await-click:0:OpenCreate,"
                    "70:await-type:0:FormTitle:AutoOS 日历评审,"
                    "90:await-type:0:FormLocation:3楼会议室A,"
                    "110:await-type:0:FormNotes:检查多视图与组件,"
                    "130:await-click:0:SaveForm,"
                    "160:await-click:0:ToggleSettings,"
                    "180:await-click:0:ToggleWeekNumbers,"
                    "210:await-click:0:ToggleIcsPanel,"
                    "230:await-click:0:ExportIcs"
                ),
                hold_ms=22000,
            )
            combined1 = proc1.stdout + "\n" + proc1.stderr
            self.assertEqual(proc1.returncode, 0, f"Daily workbench run 1 failed:\n{combined1}")
            self.assertNotIn("VM_SESSION_FATAL", combined1)
            self.assertIsNotNone(ev1)
            assert ev1 is not None
            self.assertEqual(ev1.get("errors"), [])
            st1 = package_states(ev1)
            self.assertEqual(st1.get("st_store_rev"), 1, st1)
            self.assertEqual(st1.get("st_store_err"), "", st1)
            self.assertIs(st1.get("st_show_week_numbers"), True, st1)
            self.assertIn("BEGIN:VCALENDAR", str(st1.get("st_ics_export_text", "")), st1)
            self.assertIn("SUMMARY:AutoOS 日历评审", str(st1.get("st_ics_export_text", "")), st1)

            man1 = read_manifest(data_dir)
            self.assertEqual(len(man1.get("events", [])), 1)
            doc1 = read_event_doc(data_dir, man1["events"][0]["file"])
            self.assertEqual(doc1.get("title"), "AutoOS 日历评审")
            self.assertEqual(doc1.get("location"), "3楼会议室A")
            self.assertEqual(doc1.get("category"), "work")

            prefs_path = data_dir / "store" / "preferences.json"
            self.assertTrue(prefs_path.is_file(), "preferences.json should persist")
            prefs_doc = json.loads(prefs_path.read_text(encoding="utf-8"))
            self.assertIs(prefs_doc.get("show_week_numbers"), True)

            # 2. Reopen on same data dir: verify persisted preferences hydrated and
            #    global search finds the persisted event by location & switches to agenda view.
            proc2, ev2 = run_ace_calendar(
                data_dir,
                fake_date="2026-12-25",
                script=(
                    "50:await-type:0:SetSearchQuery:会议室,"
                    "90:await-click:0:RunSearch"
                ),
                hold_ms=14000,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stdout + "\n" + proc2.stderr)
            assert ev2 is not None
            self.assertEqual(ev2.get("errors"), [])
            st2 = package_states(ev2)
            self.assertIs(st2.get("st_show_week_numbers"), True, st2)
            self.assertEqual(st2.get("st_store_rev"), 1, st2)
            self.assertIs(st2.get("st_search_active"), True, st2)
            self.assertEqual(st2.get("st_view_mode"), "agenda", st2)


if __name__ == "__main__":
    unittest.main()
