# Spec：AutoCalendar 日常可用桌面工作台（CALENDAR-004）

> 状态：active（本轮实施与双端/后端验证同步落地）。
> 更新：2026-12-25 · 补充 [basic-capabilities.md](basic-capabilities.md)、[recovery-identity.md](recovery-identity.md) 与 [work-items-panel.md](work-items-panel.md)。
> 产品设计与视觉样稿见 [01-autocalendar-product-design.md](../../design/01-autocalendar-product-design.md)。

---

## 1. 兼容红线（零回归不变量）

升级后的日常桌面工作台严格继承既有全部合同：
1. **墙钟语义与时钟权威**（CALENDAR-001）：所有「今日」仍仅由 `GET /api/v1/now` 提供（支持 `AUTO_CALENDAR_TEST_MODE=1` 注入）；起止时间仍采用固定格式 `"YYYY-MM-DD HH:mm"`（闰年/大小月校验、`end > start`）。
2. **恢复身份 v2**（CALENDAR-002）：`store/manifest.json` + `store/identity.json`（`rev_high / seq_high / tombstones`）+ `store/events/ev-<seq>.r<6位rev>.json` 布局与提交序不变；`recovery_unproven` 只读保全态拒绝全部事件写入与 `.ics` 导入，原文件一字不动；v1 迁移先备份逻辑不变。
3. **Axum `#[api]` 请求签名后向兼容**：既有端点（`/api/v1/now`、`/api/v1/status`、`/api/v1/events`、`POST /api/v1/events`、`/api/v1/events/update`、`/api/v1/events/delete`、`/api/v1/test/setup`、`/api/v1/work-items/*`）参数签名 100% 保持不变；旧事件 JSON 文件（缺新字段）可无损读取。
4. **官方主题与 WorkItems 隔离**（PLAN-056 / TODO-009）：`vendor/themes` 快照不修改，`design { theme: "Auto", mode: dark_mode }` 保持在根 `App` widget；`FpScheduleTasksPanel` 保持 fail-closed 隔离。

---

## 2. 扩展事件模型与后端 API 增量

### 2.1 事件文档扩展字段（向后兼容）

| 字段 | 类型 | 缺省值（旧文件回落） | 合法值域与说明 |
|---|---|---|---|
| `all_day` | `bool` | `false` | 全天事件标识；起止仍存合法 `"YYYY-MM-DD HH:mm"`（如 `00:00`–`23:59`），维持排序与校验统一 |
| `category` | `str` | `"work"` | 闭集：`work`（工作）/ `meeting`（会议）/ `personal`（个人）/ `important`（重要）/ `focus`（学习）；非法值回落 `"work"` 或返回 `invalid_category` |
| `location` | `str` | `""` | 地点或会议链接，长度 ≤ 300 |
| `recurrence` | `str` | `""` | 闭集：`""`（不重复）/ `daily` / `weekly` / `weekdays` / `monthly` / `yearly` |
| `recurrence_until` | `str` | `""` | 可选重复截止日 `"YYYY-MM-DD"`；非空时须为有效日期且不早于事件开始日期 |
| `reminder_min` | `int` | `-1` | 提醒提前分钟数：`-1`（无）、`0`、`5`、`15`、`30`、`60`、`1440` |

`CalEvent` 返回结构体额外携带 `series_start: str`、`series_end: str`、`is_occurrence: bool`（非重复事件等于自身 `start/end` 且 `is_occurrence = false`），便于前端编辑重复系列时回填母事件起止时间而不漂移。

### 2.2 增量端点表（全部新增，不改动旧端点签名）

| 方法与路径 | 参数 | 返回类型 | 说明 |
|---|---|---|---|
| `POST /api/v1/events/create-rich` | `title, start, end, notes, all_day, category, location, recurrence, recurrence_until, reminder_min` | `EventResult` | 创建含富属性的事件；遵守恢复身份 v2 提交序与 `recovery_unproven` 拒写 |
| `POST /api/v1/events/update-rich` | `id, expected_rev, title, start, end, notes, all_day, category, location, recurrence, recurrence_until, reminder_min` | `EventResult` | 按 `expected_rev` 乐观锁更新富属性；保留 `created_offset_min / created_epoch_ms` |
| `GET /api/v1/events/search` | `query, category` | `EventsList` | 全库不区分大小写/子串检索 `title / notes / location`，支持按 `category`（空串=全部）过滤 |
| `GET /api/v1/preferences` | — | `CalPreferences` | 读取 `<root>/store/preferences.json`（缺失时返回安全缺省：`week_start="mon"`, `default_view="month"`, `show_week_numbers=false`, `dark_mode=false`, `accent_color="indigo"`） |
| `POST /api/v1/preferences` | `week_start, default_view, show_week_numbers, dark_mode, accent_color` | `CalPreferences` | 校验闭集并持久化用户偏好；独立于事件水位 |
| `GET /api/v1/export/ics` | — | `IcsResult` | 导出全库持久事件为标准 RFC 5545 `VCALENDAR` 2.0 文本 |
| `POST /api/v1/import/ics` | `ics_text` | `IcsImportResult` | 解析标准 `VEVENT` 块并逐条经 v2 提交序落盘；`recovery_unproven` 时拒写返回错误 |

### 2.3 重复展开合同（`GET /api/v1/events?from_date&to_date`）

- 非重复事件（`recurrence == ""`）：按 `[start.date, end.date]` 与 `[from_date, to_date]` 交集过滤，与 CALENDAR-001 100% 等价。
- 重复事件：
  - 按 `daily`（+1天）、`weekly`（+7天）、`weekdays`（仅周一至周五）、`monthly`（+1月，月末夹紧如 31→28/29/30）、`yearly`（+1年，2/29 平年夹紧为 2/28）推进发生日期；
  - 每次发生保持母事件的本地钟面起止时刻与跨日偏移天数；
  - 受 `recurrence_until`（若非空）与查询上限 `to_date` 双重截断，同时设有单事件最大展开步数保护（上限 4000 步）防异常输入死循环；
  - 输出实例与母事件共享 `id`，`is_occurrence = true`（非首日实例），并携带母事件 `series_start / series_end`。

---

## 3. 前端多视图工作台规格

### 3.1 桌面三栏布局

- **左栏（导航与筛选）**：
  - 品牌标题、`＋ 新建` 按钮；
  - 复用自有 `calendarfp` 的 `MiniCalendarWidget`（支持事件指示点、周起始日联动、点击快速跳转）；
  - 5 类日历分类过滤开关（工作 / 会议 / 个人 / 重要 / 学习），支持「全部显示 / 单独开关」；
  - 底部状态区：存储保护状态标签、`⚙ 设置` 按钮、`Selected: YYYY-MM-DD` 状态文案。
- **中栏（顶栏 + 四视图画布）**：
  - 顶栏：`<` / `Today` / `>` 周期导航 + 当前周期标题（月视图保留英文月名与年份及中文标注，如 `2026年12月 · December 2026`）+ 视图切换胶囊（`月` / `周` / `日` / `日程`）+ 全局搜索框 + 深浅主题快捷切换；
  - **月视图（Month）**：7×6 全尺寸网格，每格渲染日期数字、今日/选中态、最多 3 条带分类色标的事件预览胶囊及 `+N 更多` 溢出提示；
  - **周视图（Week）**：围绕 `selected_date` 所在自然周的 7 日列视图（遵循 `week_start`），每列展示日期头、全天事件与按时间排序的日程卡片，并支持在任意列快速新建当日日程；
  - **日视图（Day）**：聚焦 `selected_date` 的全天置顶带 + 分时段日程流（早间/上午/下午/晚间或逐条详情卡）+ 常用时段（`09:00` / `14:00` / `19:00`）一键新建；
  - **日程视图（Agenda）**：按日期分组的连续日程清单；搜索框非空时自动呈现跨月全局搜索结果，支持一键跳转至命中事件日期。
- **右栏（检查器 + 富编辑器 + AutoTodo 行动项）**：
  - 选中日事件列表：展示每条事件的分类色标、时间/全天、标题、地点、重复/提醒标签、备注，提供 `编辑` / `删除` 按钮；
  - 富事件表单（创建/编辑）：支持标题、全天开关、快捷时长胶囊（`30分`/`1小时`/`2小时`/`全天`）、开始/结束时间、分类选择、地点、重复规则与截止日、提醒、备注；保存失败保留全部输入；
  - 嵌入式 `FpScheduleTasksPanel`（AutoTodo 行动项，保持 `TODO-009` 隔离契约）。
- **设置与 `.ics` 互通面板**：
  - 主题（Dark / Light）、5 组强调色板、周起始日（周一 / 周日）、默认视图（月 / 周 / 日 / 日程）、显示周数开关（实时持久化）；
  - `.ics` 导出预览区与导入文本框（一键导出 / 一键导入，展示导入条数反馈）。

---

## 4. 验收入口

1. **静态风格门**：`python3 ~/.agents/skills/autoui-style/scripts/audit_autoui.py .`（零 `zombie_dark_ifs`、零 `dead_recipes`、零 `*_class` 状态字段、已使用 `enum` + `is` 与参数化 `style` 配方）。
2. **Vue 生成与构建门**：`auto-ui-tool gen-vue .` + `vite build`（确认 `App.vue` / `useCalendarStore.ts` / `MiniCalendarWidget.vue` / `FpCalendarAgendaPanel.vue` 零编译错误）。
3. **ACE 原生桌面包验收门**：`AUTO_UI_TOOL_BIN=... python3 tests/ace_acceptance.py -v`（覆盖原有 4 项基线 + 新增多视图/富属性/重复/搜索/偏好/`.ics` 验收用例）。
4. **HTTP 后端与恢复身份回归**：覆盖 CALENDAR-001/002 全部不变量及 CALENDAR-004 富属性/重复/搜索/偏好/`.ics` 完整测试矩阵。
