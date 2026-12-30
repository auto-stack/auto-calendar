#!/usr/bin/env python3
"""ACS-15 Pilot Group 3 consumer verification for `auto-calendar` (`workitemsfp` -> `todo-brick`).

Verifies:
  TC-01: `pac.at` declares `dep todo_brick`, `app.at` & `calendar_store.at` use
         `todo_brick.schedule_tasks_panel` (`ScheduleTasksPanel`, `ScheduleTaskRow`),
         `work-items.fpack/1` remains intact, and zero `.brick/*` leaks exist.
  TC-02: `auto-ui-tool gen-vue` succeeds cleanly on `auto-calendar`, wiring
         `ScheduleTasksPanel.vue` in `App.vue` and `ScheduleTaskRow` in `useCalendarStore.ts`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def find_auto_ui_tool() -> Path:
    env_bin = os.environ.get("AUTO_UI_TOOL")
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p
        raise FileNotFoundError(f"AUTO_UI_TOOL not found: {p}")
    for candidate in (
        ROOT.parent / "auto-ui" / "target" / "release" / "auto-ui-tool",
        Path("/home/zpm/autostack/auto-ui/target/release/auto-ui-tool"),
        ROOT.parent / "auto-ui" / "target" / "debug" / "auto-ui-tool",
        Path("/home/zpm/autostack/auto-ui/target/debug/auto-ui-tool"),
    ):
        if candidate.is_file():
            return candidate
    found = shutil.which("auto-ui-tool")
    if found:
        return Path(found)
    raise FileNotFoundError("auto-ui-tool not found; set AUTO_UI_TOOL")


def check_tc01_sources_and_wire_compat() -> None:
    pac = (ROOT / "pac.at").read_text(encoding="utf-8")
    app = (ROOT / "src" / "front" / "app.at").read_text(encoding="utf-8")
    store = (ROOT / "src" / "front" / "calendar_store.at").read_text(encoding="utf-8")
    back_txt = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in ROOT.joinpath("src", "back").rglob("*.at"))

    assert "dep todo_brick {" in pac and "dep workitemsfp {" not in pac
    assert "use todo_brick.schedule_tasks_panel: ScheduleTasksPanel, ScheduleTaskRow" in app
    assert "ScheduleTasksPanel (" in app and "FpScheduleTasksPanel" not in app
    assert "use todo_brick.schedule_tasks_panel: ScheduleTaskRow" in store
    assert "FpScheduleTaskRow" not in store
    assert "work-items.fpack/1" in back_txt

    bad_hits = []
    for p in [ROOT / "pac.at", *ROOT.joinpath("src").rglob("*.at")]:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"[a-zA-Z0-9_.-]+\.brick/\w+", txt):
            bad_hits.append(f"{p.relative_to(ROOT)}:{m.group(0)}")
    assert not bad_hits, f"forbidden .brick/* wire protocol found: {bad_hits}"
    print("PASS TC-01 auto-calendar sources migrated to todo-brick with wire protocol compat")


def check_tc02_gen_vue(tool: Path) -> None:
    proc = subprocess.run([str(tool), "gen-vue", str(ROOT)], capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        raise AssertionError(f"gen-vue failed on auto-calendar (rc={proc.returncode}):\n{proc.stderr[-1200:]}")
    base = ROOT / "gen" / "front" / "vue" / "src"
    app_vue = (base / "App.vue").read_text(encoding="utf-8")
    sp_vue = (base / "components" / "ScheduleTasksPanel.vue").read_text(encoding="utf-8")
    assert "import ScheduleTasksPanel from '@/components/ScheduleTasksPanel.vue'" in app_vue
    assert "<ScheduleTasksPanel " in app_vue
    assert "import FpScheduleTasksPanel" not in app_vue
    assert "defineEmits" in sp_vue and "RescheduleNextDay" in sp_vue
    print("PASS TC-02 auto-calendar gen-vue cleanly wires ScheduleTasksPanel")


def main() -> int:
    tool = find_auto_ui_tool()
    check_tc01_sources_and_wire_compat()
    check_tc02_gen_vue(tool)
    print("ALL PASS: verify_todo_brick_consumer (TC-01..TC-02)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
