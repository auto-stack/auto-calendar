# Spec：AutoCalendar WorkItems 嵌入式日程面板（TODO-009 SD-02）

> 状态：canonical（由 [TODO-009](../../../auto-todo/docs/plans/archived/009-calendar-work-items-featurepack.md) 交付与归档；`auto-calendar` `74e04bdd052c62ff16dea09ff51407490a856341`、`auto-todo` `5d77e9a0beb65d43d258f291d4f723cc9be371ab`）。
> 更新：2026-12-05 · 本规范补充 [basic-capabilities.md](basic-capabilities.md) 与 [recovery-identity.md](recovery-identity.md)。

## 1. 接入定位与依赖

- `auto-calendar`（`016-calendar`）作为 `work-items.fpack/1` 的第二个受管消费方，通过 `pac.at` 构建期依赖 `workitemsfp 0.2.0`（`../auto-todo/src/front/components`），在日历选中日事件区下方挂载 `FpScheduleTasksPanel`。
- `auto-calendar` 本地事件（`events` 目录）与工作项服务（`work-items-service`）存储完全隔离；日历本地事件继续遵循墙钟与恢复身份 v2 契约。

## 2. 服务端代理与凭据边界

- 服务端代理模块 `src/back/work_items_proxy.at` 仅在服务端读取环境变量：
  - 基址解析序：`WORK_ITEMS_FP_URL` → `013_TODO_DAEMON` → `WORK_ITEMS_DAEMON` → `http://127.0.0.1:17815`（仅允许 `http://127.0.0.1:<port>`）；
  - 凭据：`WORK_ITEMS_FP_CRED`（不落盘、不透传给前端）。
- 暴露 4 个 `#[api]` 端点（全部在 `#[api]` 体中先探测 `POST /api/fp/v1/health` 再调用 `http.post_bearer` + `http.last_status()`）：
  - `POST /api/v1/work-items/day`（`date`）→ `POST /api/fp/v1/query-schedule`（`scope="calendar:schedule"`，`from_date=date`，`to_date=date`）；
  - `POST /api/v1/work-items/create`（`date`, `title`, `operation_id`）→ `POST /api/fp/v1/schedule-create`；
  - `POST /api/v1/work-items/set-done`（`item_id`, `done`, `expected_rev`, `operation_id`）→ `POST /api/fp/v1/set-done`；
  - `POST /api/v1/work-items/reschedule`（`item_id`, `due_date`, `expected_rev`, `operation_id`）→ `POST /api/fp/v1/reschedule`。

## 3. 前端状态、故障隔离与双端一致

- `CalendarStore` 在 `Init`、`Today`、`SelectDay` 时同步拉取当日到期行动项；`WiRescheduleNextDay` 使用局部纯 Auto `cal_parse_digits` + `.DaysInMonth` + `.FmtDate` 计算次日 `YYYY-MM-DD`，避免模块内联函数与 store 字段重名遮蔽。
- 服务不可达或凭据未授权（fail-closed）时，仅在 `FpScheduleTasksPanel` 展示错误提示与「重试」按钮，保留草稿，不得阻断 `auto-calendar` 启动或本地事件 CRUD。
- Vue（`auto run`）与 VM（`auto run -r vm`）双端保持一致，永久回归入口为 `D:/autostack/auto-todo/tests/basic/verify_calendar_work_items.py`。
