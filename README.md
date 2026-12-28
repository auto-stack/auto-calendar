# auto-calendar (AutoCalendar)

AutoOS 的日常可用桌面日历应用与通用日历组件包（`calendarfp 0.1.0`），使用 AutoLang / AutoUI 开发，支持 Vue Web 与 ACE 原生桌面双端同源运行。

更新：2026-12-25。已完成 `CALENDAR-004` 全面升级：脱离 448px Demo 卡片形态，进化为全屏三栏日常桌面工作台（月/周/日/日程四视图、月格事件可视化、全天/分类色标/地点/重复规则/提醒/快捷时长、全局搜索与分类过滤、后端持久化偏好、RFC 5545 `.ics` 导入导出），并沉淀可跨应用复用的 `calendarfp 0.1.0` 组件包（`MiniCalendarWidget` + `FpCalendarAgendaPanel`）。完整保留 `CALENDAR-001` 墙钟合同、`CALENDAR-002` 恢复身份 v2（单调水位/删除墓碑/拒写保全）、`PLAN-056` 官方主题包与 `TODO-009` AutoTodo 行动项联动。

## 核心能力一览

- **全屏三栏工作台**：左侧品牌 + 嵌入式 `MiniCalendarWidget` + 5 类日历过滤；中央多视图画布（`月` / `周` / `日` / `日程`）与全局搜索栏；右侧选中日事件检查器 + 富事件编辑器 + AutoTodo 行动项面板（`FpScheduleTasksPanel`）。
- **富事件模型（向后兼容 v1/v2）**：支持全天事件、5 组语义分类（工作/会议/个人/重要/学习）、地点/会议链接、重复规则（每天/每周/工作日/每月/每年 + 截止日期，含月末/闰日夹紧）、提醒配置与快捷时长预设（30分/1小时/2小时/全天）。
- **日常偏好与 `.ics` 互通**：后端持久化周一/周日起始、默认视图、周数显示、深浅模式与强调色；支持标准 RFC 5545 iCalendar `.ics` 导出与导入（受 v2 恢复身份只读保全约束）。
- **通用日历组件包 (`calendarfp 0.1.0`)**：位于 `src/front/components/`，纯 props/回调驱动、零 store/网络耦合，导出 `MiniCalendarWidget` 与 `FpCalendarAgendaPanel`，可供 AutoCalendar 自身、AutoOS 桌面壳、AutoNotes、AutoTodo 复用。

## Windows 与 Linux 原生桌面发布

在目标平台安装 Rust、Python 3、Auto CLI 和 AutoUI 工具。仓库所在的工作区还需有同版本的 auto-lang、auto-ui、auto-todo 和 assets。Windows 使用 MSVC、Windows SDK 和 Pillow 将官方日历图标嵌入 EXE。可通过 AUTOSTACK_ROOT 指定工作区根目录。

```sh
node scripts/build-portable-inputs.mjs
```

默认产物是 `target/native/auto-calendar.exe` 或 `target/native/auto-calendar`。构建时把 AutoUI 视图、主题和日程数据库编入同一进程，在临时数据目录运行 `--self-check`，验证闰日、五种视图、事件增删改与重新读取。构建目录中的其余文件只供编译使用。

通过 `scripts/package-portable.mjs` 传入 `--output-dir`、`--commit`、`--tag` 交给 AutoPacs。它校验版本并再次运行自检，仅将原生可执行文件放入应用包。可以用 `--binary` 指定自定义构建路径。旧的浏览器启动器和 Vue 产物均不用于桌面发布。

## 运行与开发

安装对应版本的 `auto` / `auto-ui-tool` CLI 后，从本仓根执行：

```sh
auto run -r vue # Vue（后端 17821 + 前端 17820）
auto run -r vm  # VM 原生窗口（同一 Rust 后端 17821）
```

- 以下端口只供分离开发模式使用。后端端口 `17821`、前端 `17820`（`pac.at`）。启动前端口必须空闲：`python3 tests/free_ports.py --check` 只查不杀。
- 用户数据根：`AUTO_CALENDAR_DATA` 覆盖，缺省 `%APPDATA%/auto-calendar`（Linux 为 `$XDG_DATA_HOME/auto-calendar` 或 `~/.local/share/auto-calendar`）。
- 测试可控时钟：`AUTO_CALENDAR_TEST_MODE=1` + `AUTO_CALENDAR_FAKE_DATE` / `AUTO_CALENDAR_FAKE_TIME` / `AUTO_CALENDAR_FAKE_OFFSET_MIN`。

## 验收入口

- **ACE 原生桌面包验收（含 001/002 基线 + 004 日常能力）**：
  ```sh
  AUTO_UI_TOOL_BIN=<path-to-auto-ui-tool> python3 tests/ace_acceptance.py -v
  ```
- **后端日常能力与恢复身份 HTTP 集成验收**：
  ```sh
  python3 tests/verify_daily_use_api.py -v
  ```
- **001 基本能力 / 002 恢复身份双端回放**：
  ```sh
  python3 tests/basic/verify_basic.py --profile vue|vm
  python3 tests/basic/verify_recovery_identity.py --profile vue|vm
  ```
- **Vue 生成与构建验证**：
  ```sh
  auto-ui-tool gen-vue . && cd gen/front/vue && pnpm install && pnpm exec vite build
  ```

## 文档导航

- **路线图与里程碑排期**：[docs/roadmap-v0.6.md](docs/roadmap-v0.6.md)
- **产品与路线设计**：
  - [产品总设计与 UI 样稿（v0.1.0，含 6 张子界面与组件设计图）](docs/design/01-autocalendar-product-design.md)
  - [v0.2.0 路线设计：离线农历、节气、法定调休、农历重复与可选老黄历](docs/design/02-lunar-holidays-and-almanac.md)
  - [v0.3.0 路线设计：时间中枢协议、人际/规划边界与系统 Calendar Cap](docs/design/03-time-hub-and-calendar-cap.md)
  - [v0.4.0 路线设计：年视图热力概览、重复单次例外（EXDATE）、到期提醒引擎与快捷改期](docs/design/04-year-view-exdate-and-reminders.md)
  - [v0.5.0 路线设计：远端 `.ics` 订阅增量同步、离线 IANA 时区/DST 引擎与千级事件索引治理](docs/design/05-subscriptions-timezone-and-scale.md)
- **核心规范**：
  - [日常可用桌面工作台规范（CALENDAR-004）](docs/specs/calendar/daily-use-workbench.md)
  - [通用日历组件与 FeaturePack 规范（`calendarfp`）](docs/specs/calendar/calendar-component-and-featurepack.md)
  - [基本能力规范（CALENDAR-001）](docs/specs/calendar/basic-capabilities.md)
  - [恢复身份与删除保全规范（CALENDAR-002）](docs/specs/calendar/recovery-identity.md)
  - [WorkItems 嵌入式日程面板规范（TODO-009）](docs/specs/calendar/work-items-panel.md)
  - [官方主题采纳合同（PLAN-056）](docs/specs/theme-adoption.md)

## 历史交付记录

- **CALENDAR-001**（2026-10-29，归档/r2）：真实日期与本地单次事件日历，墙钟合同。
- **CALENDAR-002**（2026-11-02，归档/r1）：恢复身份 v2（`store/identity.json` 单调水位 + 删除墓碑 + `recovery_unproven` 只读保全 + v1 迁移先备份）。
- **PLAN-056**（2026-11-03）：接入 `vendor/themes` 官方主题包（`themes 0.2.0` 固定快照，follow 宿主策略）。
- **CALENDAR-003**（2026-11-07，归档）：当前 SDK 文件写入与删除回读确认兼容。
- **TODO-009**（2026-12-05）：接入 `workitemsfp 0.2.0` 与服务端代理（`/api/v1/work-items/*`），fail-closed 隔离本地事件。
- **v0.1.0 / CALENDAR-004**（2026-12-25，tag `v0.1.0`）：全屏三栏桌面工作台（月/周自适应换行/日/日程）、富事件与重复规则、搜索/偏好/`.ics`、`calendarfp 0.1.0` 通用组件包与 AutoOS 桌面时钟浮层联动。
- **v0.2.0 / CALENDAR-005**（2026-12-26，tag `v0.2.0`）：1900–2100 离线农历/二十四节气/传统节日、2025–2027 法定节假日调休（含本地热更）、`lunar_yearly` 农历年度重复、可选现代老黄历卡片与 `calendar.fpack/1` 基础受管接口。
- **v0.3.0 / CALENDAR-006**（2026-12-26，tag `v0.3.0`）：时间中枢协议（多源图层、`event/milestone/focus_block` 纪念日倒数与专注时间盒、`refs` 关联筛选、时间投入复盘）及 `calendar.fpack/1` 幂等外部图层同步（`calendar:layer.publish`、`calendar:lunar`）。
- **v0.4.0 / CALENDAR-007**（2026-12-26，tag `v0.4.0`）：年视图 12 月热力概览（`GET /api/v1/year-summary`）、重复事件单次例外 `EXDATE`（`skip-occurrence` / `detach-occurrence` + `.ics` 往返）、一键改期（`reschedule` / `+1天`）、后端墙钟到期提醒引擎与持久化消警（`/api/v1/reminders/due`、`dismiss`、`calendar.fpack/1` `/api/fp/v1/due-reminders`）及 AutoOS 桌面时钟浮层同步。
- **v0.5.0 / CALENDAR-008**（2026-12-26，tag `v0.5.0`）：远端 `.ics` 订阅管理与幂等差量同步（`layer:sub:<id>`）、离线 IANA 时区/DST 转换与春季跳过时段检测（`GET /api/v1/tz/convert` + `.ics` `TZID`/`Z` 自动换算）、以及 `store/index-v1.json` 单文件查询索引与历史快照安全压缩（`POST /api/v1/store/compact`）。
