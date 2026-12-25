# auto-calendar：日常可用与应用路线图

更新：2026-12-25。以 Spec 与真实交付为准，计划目标不表示已实现。

| 顺序 | 计划 / 成果 | 当前状态与边界 |
|---|---|---|
| 基础（已完成） | [CALENDAR-001：真实日期与本地事件日历](plans/archived/001-local-events.md) | 已交付归档/r2（7/7）：真实今日、墙钟合同与单次事件本地持久化；F-5 已由 002 关闭。 |
| 已完成 | [CALENDAR-002：恢复后版本凭据与删除保全](plans/archived/002-recovery-revision-and-deletion.md) | 已交付归档/r1（2026-11-02）：恢复身份 v2（单调水位/墓碑/拒写保全/v1 迁移）生效，四门族全绿。 |
| 已完成 | [CALENDAR-003：当前 SDK 文件写入确认兼容](plans/archived/003-current-sdk-file-write-confirmation.md) | 已交付归档（2026-11-07）：文件写入/删除回读确认兼容。 |
| 已完成 | [TODO-009：日程 FeaturePack 扩展与 AutoCalendar 联动](../../auto-todo/docs/plans/archived/009-calendar-work-items-featurepack.md) | 接入 `workitemsfp 0.2.0`（`FpScheduleTasksPanel`）与服务端代理（`/api/v1/work-items/*`），fail-closed 隔离本地事件；规范见 [work-items-panel.md](specs/calendar/work-items-panel.md)。 |
| 本轮落地 | **CALENDAR-004：日常可用桌面工作台与通用日历组件（`calendarfp 0.1.0`）** | 脱离 448px Demo 卡片，升级为全屏三栏桌面工作台：月/周/日/日程四视图、月格事件可视化、富事件模型（全天/分类色标/地点/重复规则与截止日/提醒/快捷时长）、全局搜索与分类过滤、后端持久化偏好（周一/周日起始、默认视图、周数、主题）、RFC 5545 `.ics` 导入导出；沉淀 `calendarfp 0.1.0`（`MiniCalendarWidget` + `FpCalendarAgendaPanel`）并在主应用真机自用。设计见 [01-autocalendar-product-design.md](design/01-autocalendar-product-design.md)，规范见 [daily-use-workbench.md](specs/calendar/daily-use-workbench.md) 与 [calendar-component-and-featurepack.md](specs/calendar/calendar-component-and-featurepack.md)。 |
| 后续规划 · Phase 5 | **`calendar.fpack/1` 受管服务与 AutoOS 桌面壳 / AutoNotes 联合装配** | 沿袭 `notes.fpack/1` 与 `work-items.fpack/1`：独立 `calendar-service` 发布件、`fp-policy.json` 按 App 授权（`calendar:read/write/agenda`）、桌面任务栏时钟弹窗消费 `MiniCalendarWidget`、AutoNotes 消费 `FpCalendarAgendaPanel`。 |
| 后续规划 · Phase 6 | **系统提醒、年视图与日历生态扩展** | 对接 AutoOS 系统通知守护进程实现后台到期提醒；支持年视图概览、农历/法定节假日数据包、重复事件单次例外（`EXDATE`）与拖拽改期。 |
| 后续规划 · Phase 7 | **外部同步与大规模存储升级** | CalDAV / `.ics` 订阅双向同步、千级以上事件 SQLite 仓储迁移（保留 v2 恢复身份语义与自动导入）、tz 数据库接入后的时刻级 DST 校验。 |

## 核心不变式（跨版本永不破坏）

1. **恢复身份 v2**：旧条件凭据（`expected_rev`）恢复后绝不复效；删除以墓碑为事实不复活；已分配 ID 永不重发；新空库与缺证据旧库严格区分，证据不足进入 `recovery_unproven` 只读保全态。
2. **墙钟与 API 后向兼容**：事件保持墙钟语义；所有既有 v1 `#[api]` 端点签名零破坏，新能力以增量端点与向后兼容字段扩展。
3. **故障隔离**：AutoTodo WorkItems 面板与未来跨应用 FeaturePack 严格 fail-closed，永不阻塞本地日历核心读写。
4. **通用组件先行**：通用日历 UI 能力沉淀在 `src/front/components/`（`calendarfp`），主应用作为第一消费者持续验收。

## 验收入口

- **ACE 原生桌面包验收**：`python3 tests/ace_acceptance.py -v`（覆盖 001/002 基线 + 004 多视图/富属性/重复/搜索/偏好/`.ics`）
- **001/002 双端回放**：`tests/basic/verify_basic.py` 与 `tests/basic/verify_recovery_identity.py`（`--profile vue|vm`）；独立端口门 `tests/free_ports.py --check` 只查不杀。
- **AutoUI 静态风格门**：`audit_autoui.py` + `auto-ui-tool gen-vue` + Vite 构建检查。

[README](../README.md) · [产品设计](design/01-autocalendar-product-design.md) · [基本能力规范](specs/calendar/basic-capabilities.md) · [恢复身份规范](specs/calendar/recovery-identity.md) · [WorkItems 日程面板规范](specs/calendar/work-items-panel.md) · [日常工作台规范](specs/calendar/daily-use-workbench.md) · [通用日历组件规范](specs/calendar/calendar-component-and-featurepack.md)
