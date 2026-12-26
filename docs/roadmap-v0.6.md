# auto-calendar：日常可用与系统演进路线图

更新：2026-12-26。以 Spec 与真实交付为准，计划目标不表示已实现。

## 里程碑与推进顺序

| 版本 / 顺序 | 计划 / 成果 | 当前状态与边界 |
|---|---|---|
| 基础（已完成） | [CALENDAR-001：真实日期与本地事件日历](plans/archived/001-local-events.md) | 已交付归档/r2（7/7）：真实今日、墙钟合同与单次事件本地持久化；F-5 已由 002 关闭。 |
| 基础（已完成） | [CALENDAR-002：恢复后版本凭据与删除保全](plans/archived/002-recovery-revision-and-deletion.md) | 已交付归档/r1（2026-11-02）：恢复身份 v2（单调水位/墓碑/拒写保全/v1 迁移）生效，四门族全绿。 |
| 基础（已完成） | [CALENDAR-003：当前 SDK 文件写入确认兼容](plans/archived/003-current-sdk-file-write-confirmation.md) | 已交付归档（2026-11-07）：文件写入/删除回读确认兼容。 |
| 基础（已完成） | [TODO-009：日程 FeaturePack 扩展与 AutoCalendar 联动](../../auto-todo/docs/plans/archived/009-calendar-work-items-featurepack.md) | 已交付：接入 `workitemsfp 0.2.0`（`FpScheduleTasksPanel`）与服务端代理（`/api/v1/work-items/*`），fail-closed 隔离本地事件；规范见 [work-items-panel.md](specs/calendar/work-items-panel.md)。 |
| **v0.1.0（已发布里程碑）** | **CALENDAR-004：日常可用桌面工作台、`calendarfp 0.1.0` 与 AutoOS 桌面嵌入** | 已提交并打 tag `v0.1.0`（`7f6c602`）：脱离 448px Demo 卡片，升级为全屏三栏桌面工作台（月/周自适应换行卡片/日/日程四视图、月格事件可视化、富事件模型与重复规则、全局搜索与分类过滤、后端持久化偏好、RFC 5545 `.ics` 导入导出、Dashboard `mini` 视图）；沉淀 `calendarfp 0.1.0`（`MiniCalendarWidget` + `FpCalendarAgendaPanel`）；配套完成 AutoOS 桌面任务栏右下角时钟日历浮层（原生 Iced + Vue 双轨）。设计见 [01-autocalendar-product-design.md](design/01-autocalendar-product-design.md)，规范见 [daily-use-workbench.md](specs/calendar/daily-use-workbench.md) 与 [calendar-component-and-featurepack.md](specs/calendar/calendar-component-and-featurepack.md)。 |
| **v0.2.0（已发布里程碑 · tag `v0.2.0`）** | **CALENDAR-005：离线农历、二十四节气、法定调休、农历重复与可选中国老黄历** | 已发布（`617ada5`）：纯离线历法运算核（[lunar_util.at](../src/front/lunar_util.at) + [repository.at](../src/back/repository.at)，1900–2100 全 73,384 日往返精确、4,824 节气 0 日误差）；月格/周卡/检查器与 AutoOS 桌面时钟浮层接入农历/节气/传统节日副标与 2025–2027 法定 `休/班` 调休角标（支持 `<data_dir>/holidays/cn-YYYY.json` 热更与损坏文件 fail-closed 回退）；支持 `lunar_yearly` 农历年度重复规则与 `.ics` 往返；右侧检查器提供默认关闭、设置一键开启的现代极简中国老黄历卡片及 `GET /api/v1/lunar`、`GET /api/v1/holidays`、`POST /api/v1/preferences/v2` 与 `calendar.fpack/1` 端点。详见 [02-lunar-holidays-and-almanac.md](design/02-lunar-holidays-and-almanac.md)。 |
| **v0.3.0（已发布里程碑 · tag `v0.3.0`）** | **CALENDAR-006：时间中枢协议、多源图层、时间复盘与系统级 Calendar Cap（`calendar.fpack/1`）** | 已发布（`fa9c47e`）：事件模型增量扩展 `kind`（`event` / `milestone` 纪念日倒数与周年 / `focus_block` 专注时间盒）、`layer_id`（本地 + `layer:contacts` / `layer:goals` / 外部投影图层）、`origin_year`、`refs_json`（`@联系人` / `#目标` 关联引用与按引用检索）、`source_app` / `source_entity_id` 与 `status`（`planned/done/canceled`）；新增 `POST /api/v1/events/create-hub`、`update-hub`、`set-status`、`GET /api/v1/events/by-ref`、`GET /api/v1/layers`、`GET /api/v1/audit`（月度时间投入复盘与专注块完成率）；升级 `calendar.fpack/1` 受管接口支持 `POST /api/fp/v1/layer-upsert`、`layer-remove`（按 `(layer_id, principal, source_entity_id)` 幂等同步、防跨主体篡改与禁止污染 `local`、`recovery_unproven` 拒写）与 `POST /api/fp/v1/lunar`（`calendar:lunar`）。详见 [03-time-hub-and-calendar-cap.md](design/03-time-hub-and-calendar-cap.md)。 |
| **v0.4.0（已发布里程碑 · tag `v0.4.0`）** | **CALENDAR-007：年视图热力概览、重复单次例外（`EXDATE`）、到期提醒引擎与快捷改期** | 已发布（`1ed02d4`）：事件模型增量支持 `exdates`（公历与农历重复展开统一过滤 + `.ics` `EXDATE;VALUE=DATE` 无损往返）；新增 `POST /api/v1/events/skip-occurrence`、`detach-occurrence`、`reschedule`（保留跨度与全部 v0.3.0 属性、乐观锁与 `recovery_unproven` 拒写）；新增 `GET /api/v1/year-summary` 与响应式 12 月热力概览视图（顶栏 `年 \| 月 \| 周 \| 日 \| 日程` 切换）；新增后端权威墙钟驱动的到期提醒引擎（`GET /api/v1/reminders/due`、`POST /api/v1/reminders/dismiss`、`POST /api/fp/v1/due-reminders`）与顶部提醒条，并同步 AutoOS 桌面任务栏时钟浮层支持 `exdates` 与到期提醒横幅；同时修复首次启动仅写入辅助文件（`preferences.json`/`reminders-dismissed.json`）时的空库初始化判定。详见 [04-year-view-exdate-and-reminders.md](design/04-year-view-exdate-and-reminders.md)。 |
| **v0.5.0（本轮已落地 · `CALENDAR-008`）** | **CALENDAR-008：远端 `.ics` 订阅增量同步、离线 IANA 时区/DST 引擎与千级事件索引治理** | 已落地验收：新增远端 `.ics` 订阅源管理与幂等差量同步（`GET /api/v1/subscriptions`、`POST /api/v1/subscriptions/add`、`sync`、`delete`，独立投影图层 `layer:sub:<id>`，按 `UID` 新增/更新/自动清理且严格受 `recovery_unproven` 拒写约束）；事件模型增量支持 `tz_id`，内置离线 IANA 时区与美/欧/澳 DST 规则及春季跳过时段（DST gap）检测（`GET /api/v1/tz/convert` + `.ics` `Z` / `TZID` 自动本地时区换算）；引入与 `manifest.rev` 同步的单文件查询索引 `store/index-v1.json`（后端与桌面时钟浮层双端加速读路径 + 滞后/缺失自动回退重建）与安全历史快照压缩端点 `POST /api/v1/store/compact`（100% 保留 v2 恢复身份水位与删除墓碑）。详见 [05-subscriptions-timezone-and-scale.md](design/05-subscriptions-timezone-and-scale.md)。 |

## 核心不变式（跨版本永不破坏）

1. **恢复身份 v2**：旧条件凭据（`expected_rev`）恢复后绝不复效；删除以墓碑为事实不复活；已分配 ID 永不重发；新空库与缺证据旧库严格区分，证据不足进入 `recovery_unproven` 只读保全态。
2. **墙钟与 API 后向兼容**：事件保持墙钟语义；所有既有 v1 `#[api]` 端点签名零破坏，新能力以增量端点与向后兼容字段扩展。
3. **故障隔离与职责边界**：AutoTodo WorkItems 面板、外部投影图层与跨应用 FeaturePack 严格 fail-closed，永不阻塞本地日历核心读写；不把联系人档案、OKR 树等重业务逻辑堆入日历本体。
4. **通用组件与能力先行**：通用 UI 能力沉淀在 `src/front/components/`（`calendarfp`），历法运算沉淀在独立无 UI 模块（`calendar-lunar`），主应用与桌面壳作为第一消费者持续验收。

## 验收入口

- **ACE 原生桌面包验收**：`python3 tests/ace_acceptance.py -v`（覆盖 001/002 基线 + 004 多视图/富属性/重复/搜索/偏好/`.ics`）
- **后端日常能力 HTTP 集成验收**：`python3 tests/verify_daily_use_api.py -v`
- **001/002 双端回放**：`tests/basic/verify_basic.py` 与 `tests/basic/verify_recovery_identity.py`（`--profile vue|vm`）；独立端口门 `tests/free_ports.py --check` 只查不杀。
- **AutoUI 静态风格门**：`audit_autoui.py` + `auto-ui-tool gen-vue` + Vite 构建检查。

[README](../README.md) · [主产品设计](design/01-autocalendar-product-design.md) · [v0.2.0 农历与老黄历设计](design/02-lunar-holidays-and-almanac.md) · [v0.3.0 时间中枢与 Calendar Cap 设计](design/03-time-hub-and-calendar-cap.md) · [v0.4.0 年视图/EXDATE/提醒设计](design/04-year-view-exdate-and-reminders.md) · [v0.5.0 订阅/时区/索引设计](design/05-subscriptions-timezone-and-scale.md) · [基本能力规范](specs/calendar/basic-capabilities.md) · [恢复身份规范](specs/calendar/recovery-identity.md) · [WorkItems 日程面板规范](specs/calendar/work-items-panel.md) · [日常工作台规范](specs/calendar/daily-use-workbench.md) · [通用日历组件规范](specs/calendar/calendar-component-and-featurepack.md)
