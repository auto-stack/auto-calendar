# AutoCalendar 产品设计：从 Demo 升级为 AutoOS 日常可用日历与通用日历组件

> 更新于 2026-12-25。本文记录 AutoCalendar（`016-calendar`）的日常可用产品设计与通用日历组件（`calendarfp`）架构。
> 交付状态与阶段边界见 [产品路线图](../roadmap-v0.6.md)，现行实现合同见 [基本能力规范](../specs/calendar/basic-capabilities.md)、[恢复身份规范](../specs/calendar/recovery-identity.md)、[WorkItems 面板规范](../specs/calendar/work-items-panel.md)、[日常工作台规范](../specs/calendar/daily-use-workbench.md) 与 [通用日历组件与 FeaturePack 规范](../specs/calendar/calendar-component-and-featurepack.md)。

---

## 1. 现状诊断与主流日历应用分析

### 1.1 当前 AutoCalendar 的阶段定位

`auto-calendar` 在 `CALENDAR-001`、`CALENDAR-002`、`CALENDAR-003` 与 `TODO-009` 中已经打下了非常扎实的工程基础：
- 后端墙钟时间权威（`GET /api/v1/now`）与可控测试时钟；
- 恢复身份 v2（单调水位 `rev_high/seq_high`、删除墓碑 `tombstones`、凭据缺失 `recovery_unproven` 只读保全态）；
- 官方主题包（`vendor/themes` `Auto` 跟随宿主策略）与 `workitemsfp 0.2.0`（AutoTodo 行动项嵌入面板）。

然而，**界面与产品能力仍停留在 `w-[448px]` 单卡片 Demo UI 阶段**，距离「AutoOS 用户每天打开并依赖的日历软件」存在明显断层：
1. **无网格事件可视化**：月格里只显示日期数字，用户无法一眼看出哪天有日程、有多少日程、属于什么分类。
2. **单一视图**：只有单月网格，缺少周时间轴、日时间轴与按时间排序的日程清单，无法安排时段、查看全周负荷或快速扫描近期行程。
3. **事件模型过于单薄**：仅有标题、起止时间、备注，缺少全天事件、日历分类与色标、地点/会议链接、重复规则与提醒配置，新建事件还需手工输入完整 `YYYY-MM-DD HH:mm`。
4. **缺少检索与筛选**：事件增多后无法按关键词搜索，也无法按分类筛选。
5. **缺少日常偏好与数据互通**：不支持切换周一/周日起始、默认视图、周数显示，也不支持标准 iCalendar（`.ics`）导入导出。
6. **未沉淀为 AutoOS 通用日历组件**：其他应用（AutoNotes、AutoTodo、桌面状态栏时钟弹窗、通知中心）无法复用带事件标记的轻量月历与日程嵌入面板。

### 1.2 主流日历应用能力矩阵对比

对标日常高频使用的桌面与跨端日历产品（**Apple Calendar、Google Calendar、Notion Calendar、Fantastical、Outlook Calendar、飞书日历**），提炼「日常可用」的核心能力基线：

| 能力维度 | Apple Calendar | Google / 飞书日历 | Notion Calendar / Fantastical | AutoCalendar 现状（Demo） | AutoCalendar 升级目标（日常可用 v1.0） |
|---|---|---|---|---|---|
| 桌面工作台布局 | 左侧迷你月历+日历列表 / 中间主画布 / 右侧检查器 | 三栏（迷你月历+分类 / 多视图画布 / 任务侧栏） | 三栏高信息密度工作台 + 快捷操作 | 448px 居中单卡片 | **全屏三栏响应式工作台**（左侧导航+迷你月历+分类 / 中间多视图画布 / 右侧检查器+AutoTodo） |
| 多视图切换 | 年 / 月 / 周 / 日 | 年 / 月 / 周 / 日 / 日程 | 月 / 周 / 日 / 议程 | 仅简陋月格 | **月视图 / 周时间轴 / 日时间轴 / 日程清单** 四视图无缝切换，保留选中日与筛选状态 |
| 月格事件呈现 | 色条+标题+时间+`+N 更多` | 全天通栏+时段胶囊+溢出计数 | 高对比度分类色条+今日标记 | 仅日期数字（零事件提示） | **分类色点/色条 + 事件标题胶囊 + `+N 更多` 溢出提示 + 今日/选中高亮** |
| 周/日时间轴 | 全天区 + 按小时时段块 + 当前时间线 | 全天区 + 时段块 + 空档点击新建 | 全天区 + 时段块 + 右侧详情 | 无 | **全天事件带 + 分时段日程块（07:00–22:00）+ 一键快捷填时段** |
| 事件属性模型 | 标题/全天/起止/地点/日历/重复/提醒/备注 | 标题/全天/起止/地点/色标/重复/提醒/参会人 | 标题/时段/日历/会议链接/重复/提醒/备注 | 仅标题/起止/备注 | **全天开关 + 5 类日历色标 + 地点/链接 + 重复规则（日/周/工作日/月/年+截止日）+ 提醒 + 时长快捷预设** |
| 搜索与筛选 | 顶栏全局搜索 + 日历勾选 | 全局搜索 + 分类显隐 | 快捷键命令搜索 + 分类筛选 | 无 | **全局关键词搜索（标题/地点/备注）+ 左侧分类开关筛选** |
| 日常偏好 | 周起始日/默认视图/周数/时区 | 周起始日/默认视图/深浅主题 | 周起始日/默认视图/快捷键 | 仅内存级深浅主题（重启丢失） | **后端持久化偏好**（周一/周日起始、默认视图、显示周数、主题与强调色） |
| 外部数据互通 | `.ics` 导入导出 + CalDAV | `.ics` 导入导出 + 云同步 | Google/iCloud 双向同步 | 无 | **RFC 5545 `.ics` 标准导出与导入**（本地闭环；CalDAV/云同步排入后续路线） |
| OS 生态与任务联动 | 集成 Apple Reminders | 集成 Google Tasks / 飞书任务 | 集成 Notion Database | 卡片底部堆叠 AutoTodo 面板 | **右侧检查器独立分区集成 `FpScheduleTasksPanel`**，并与左侧迷你月历/选中日联动 |
| 通用组件复用 | 系统级 Calendar 控件 | 嵌入侧栏 Widget | 菜单栏迷你日历 | 无复用封装 | **`calendarfp` 通用组件包**（`MiniCalendarWidget` + `FpCalendarAgendaPanel`）+ `calendar.fpack/1` 契约 |

---

## 2. 产品定位与分层架构

AutoCalendar 定位为 **AutoOS 的时间与日程中枢**：既是用户每天依赖的独立桌面日历应用（注册 ID `016-calendar`），也是向 AutoOS 桌面壳及其他应用提供轻量月历与日程嵌入能力的标准组件提供方。

| 架构层 | 归属路径 | 核心职责 |
|---|---|---|
| **本地日程引擎与存储 v2** | `src/back/{api,db,repository}.at` | 保持墙钟权威、恢复身份 v2（单调水位/墓碑/`recovery_unproven` 拒写保全）；增量扩展事件模型、重复规则展开、全局搜索、偏好持久化与 RFC 5545 `.ics` 导入导出 |
| **纯 Auto 日历运算核** | `src/front/calendar_util.at` | 零外部依赖的公历运算：闰年/月天数、周一/周日双起始月格、ISO 周数、周视图 7 日切片、事件按日归属与时段投影、时间格式与时长快捷推算（Vue / ACE / VM 三端同源） |
| **通用日历组件包 (`calendarfp`)** | `src/front/components/` | 纯 props/回调驱动、零 store/网络依赖的共享 UI 组件：`MiniCalendarWidget`（带事件密度点的轻量月历）与 `FpCalendarAgendaPanel`（可嵌入其他 App 的当日日程与快速建项面板） |
| **AutoCalendar 桌面工作台** | `src/front/{app,calendar_store,types}.at` | 全屏三栏日常工作台：左侧消费自有 `MiniCalendarWidget` 与分类筛选，中央承载月/周/日/日程四视图与搜索，右侧承载选中日检查器、富事件编辑器与 `workitemsfp` 行动项面板 |
| **跨应用服务契约 (`calendar.fpack/1`)** | 规范冻结 + 后续受管宿主装配 | 沿袭 `notes.fpack/1` 与 `work-items.fpack/1` 模式，定义 `calendar:read / calendar:write / calendar:agenda` 授权作用域，供桌面状态栏弹窗、AutoNotes、AutoTodo 按权调用 |

---

## 3. 信息架构与子界面设计

全屏工作台采用与 AutoTodo / AutoNotes 一致的 AutoOS 视觉语言：扁平发丝线（`border-border`）、语义主题 token（`bg-background` / `bg-card` / `bg-muted` / `text-foreground` / `text-muted-foreground`）、默认 `Auto` 主题跟随宿主策略并兼容深/浅模式与 5 组品牌强调色。

| 子界面 | 核心交互与日常价值 | 设计样稿 |
|---|---|---|
| 1. 月视图主工作台 | 左侧迷你月历+分类过滤；中央 7×6 全尺寸月格展示彩色事件胶囊与 `+N 更多`；右侧检查器联动事件详情与 AutoTodo 行动项 | [原图](assets/01-month-workbench.png) |
| 2. 周视图时间轴 | 7 日并排显示：顶部全天事件带 + 07:00–22:00 时段网格 + 彩色事件块，直观对比全周日程密度与空档 | [原图](assets/02-week-timeline.png) |
| 3. 日视图与详情检查器 | 专注单日分时段行程，右侧同步展开事件元数据（地点/重复/提醒/备注）与当日 AutoTodo 行动项 | [原图](assets/03-day-and-inspector.png) |
| 4. 日程清单与全局搜索 | 按日期分组的连续日程流，支持跨月全文检索标题/地点/备注、分类过滤与一键跳转对应日期 | [原图](assets/04-agenda-and-search.png) |
| 5. 事件编辑器与设置（深色模式） | 支持全天开关、快捷时长胶囊（30分/1小时/2小时/全天）、分类色标、重复规则与截止日、提醒、地点/备注；设置抽屉管理主题、周起始日、默认视图、周数与 `.ics` 导入导出 | [原图](assets/05-event-editor-and-settings.png) |
| 6. 通用日历组件与 FeaturePack | 展示 `MiniCalendarWidget`（任务栏弹窗 & 侧栏嵌入）与 `FpCalendarAgendaPanel`（AutoNotes/AutoTodo 侧栏嵌入 + fail-closed 错误隔离态）及三层组件体系 | [原图](assets/06-calendar-component-and-featurepack.png) |

> 以下 6 张界面设计图由 Nano Banana（`image-generator`）生成，用于统一视觉层级、信息密度与交互分区；具体数据、时间与文案为示意，工程实现以本设计及各 canonical 规范为准。

### 3.1 月视图主工作台（Month Workbench）

![AutoCalendar 月视图主工作台](assets/01-month-workbench.png)

- **左侧边栏（固定宽度 `w-64`）**：
  - 品牌区与主按钮 `＋ 新建`（保持既有按钮文案以兼容验收合同，醒目主色调）。
  - 嵌入式 `MiniCalendarWidget`：支持独立翻月、点击跳转选中日、显示有事件日期的彩色指示点，周数可选开启。
  - **我的日历（分类筛选）**：内置 5 个语义分类，支持一键勾选/取消过滤主画布与侧栏事件：
    - `work`（工作 · Indigo）
    - `meeting`（会议 · Sky）
    - `personal`（个人 · Emerald）
    - `important`（重要 · Rose）
    - `focus`（学习/专注 · Amber）
  - 底部状态区：展示存储保护状态（`本地存储 v2` / `只读保全态`）、`⚙ 设置` 按钮及选中日摘要（`Selected: YYYY-MM-DD`）。
- **顶部工具栏**：
  - 导航组：`<`、`Today`（回真实今日）、`>`（在月/周/日视图下分别按月/周/日步进）+ 当前周期标题（含中英文月年展示，如 `2026年12月 · December 2026`）。
  - 视图切换胶囊：`月` | `周` | `日` | `日程`。
  - 全局搜索框（支持回车/实时检索标题、地点、备注，一键清空）+ 快速主题切换按钮。
- **中央月视图网格**：
  - 支持周一或周日起始，周末列柔和区分。
  - 每个日期格显示：日期数字（今日主色徽章、选中态外框/高亮）、可选周数、当日最多 3 条彩色事件预览胶囊（含时间或「全天」标签 + 截断标题）以及超出后的 `+N 更多` 提示。
  - 点击任意日期选中并联动右侧检查器；点击事件胶囊可直接聚焦或编辑。

### 3.2 周视图时间轴（Week Timeline）

![AutoCalendar 周视图时间轴](assets/02-week-timeline.png)

- 以当前 `selected_date` 所在的自然周（遵循 `week_start` 偏好：周一至周日或周日至周六）展开 7 列视图。
- **顶部 7 列日期头**：高亮今日与当前选中日，点击列头可切换 `selected_date`；显示当日事件总数徽章。
- **全天事件带（All-Day Strip）**：将全天事件及跨多日事件置于时间轴上方，避免遮挡具体时段。
- **时段列表区**：按小时段分组展示每日日程块（带分类左色条、起止时间、标题、地点、重复标识），并支持点击空白日列快捷在该日新建事件。

### 3.3 日视图与详情检查器（Day View & Inspector）

![AutoCalendar 日视图与详情检查器](assets/03-day-and-inspector.png)

- **单日时间轴主区**：聚焦 `selected_date` 当日全部日程，区分「全天/跨日」置顶区与按时间排序的「时段日程流」（上午 / 下午 / 晚间或逐时段展示），提供快捷时间段新建入口（如「09:00」「14:00」「19:00」一键预填）。
- **右侧检查器（固定宽度 `w-80`）**：
  - 顶部显示选中日完整日期、星期与当日统计。
  - 选中日事件列表卡片：展示分类色标、时间范围（或「全天」）、标题、地点、重复徽章、提醒徽章、备注摘要，以及行内 `编辑` / `删除` 操作。
  - 下半区固定挂载 AutoTodo `FpScheduleTasksPanel`（严格保持 `TODO-009` fail-closed 隔离：工作项服务未配置或不可达时仅在面板内报错与重试，绝不阻塞本地日历）。

### 3.4 日程清单与全局搜索（Agenda & Search）

![AutoCalendar 日程清单与全局搜索](assets/04-agenda-and-search.png)

- **常规态（日程清单）**：按日期升序分组呈现当月及近期日程（跨月查询支持），每组显示日期头、星期与「今天」徽章；支持按分类胶囊一键过滤。
- **搜索态（全局检索）**：当搜索框非空时，调用 `GET /api/v1/events/search` 检索全部持久事件（不限于当前月），返回命中结果列表，点击任意结果可一键跳转到该事件所在日期并在主视图高亮。

### 3.5 事件编辑器与偏好设置（Event Editor & Settings）

![AutoCalendar 事件编辑器与设置（深色模式）](assets/05-event-editor-and-settings.png)

- **富事件编辑器**（保持 `store` 持有草稿与失败保留输入合同）：
  - 必填：`标题`（placeholder `事件标题`）、`开始`（placeholder `2026-01-01 09:00`）、`结束`（placeholder `2026-01-01 10:00`）。
  - 提效控件：
    - `全天事件` 切换（自动切换并标准化起止时段，后端继续严格校验证件合法性）；
    - **快捷时长预设**：`30分`、`1小时`、`2小时`、`全天` 一键推算结束时间，彻底告别手工改写；
  - 丰富属性：
    - **分类选择**：工作 / 会议 / 个人 / 重要 / 学习；
    - **地点 / 链接**：会议室、地址或 URL；
    - **重复规则**：不重复 / 每天 / 每周 / 工作日 / 每月 / 每年 + 可选 `重复截止日 (YYYY-MM-DD)`；
    - **提醒**：无 / 准时 / 提前 5 分 / 提前 15 分 / 提前 30 分 / 提前 1 小时 / 提前 1 天；
    - **备注**：多行文本框（placeholder `备注（可选）`）。
  - 错误处理：后端返回 `invalid_title / invalid_start / invalid_end / inverted_range / conflict / recovery_unproven` 时表单绝不关闭、全部输入逐字保留并展示明确错误码。
- **偏好设置与 `.ics` 互通面板**：
  - 主题（Dark / Light，遵循 PLAN-056 `themes` 合同）与 5 色强调色板；
  - 周起始日（周一 / 周日）、默认启动视图（月 / 周 / 日 / 日程）、是否显示周数（后端持久化至 `<data_dir>/store/preferences.json`）；
  - **iCalendar `.ics` 导入导出**：一键生成标准 RFC 5545 `VCALENDAR` 文本供复制/保存，以及粘贴 `.ics` 文本批量导入至当前日历（受恢复身份 v2 水位保护，只读保全态自动拒绝）。

### 3.6 通用日历组件与 FeaturePack 体系（Component Architecture）

![AutoOS 通用日历组件与 FeaturePack 设计](assets/06-calendar-component-and-featurepack.png)

为了回应「**日历作为一个常见组件**」的系统级诉求，AutoOS 将日历相关前端能力清晰划分为三层，职责不重叠、可按需组合：

| 层级 | 包名 / 位置 | 适用场景 | 典型消费方 |
|---|---|---|---|
| **L1 · 表单基础组件** | `auto-ui/packages/date-picker` (`DatePicker`, `DateRangePicker`) | 纯日期/日期范围表单输入，无事件、无分类、无业务服务 | 任意表单页、筛选栏、工单/报表过滤 |
| **L2 · 通用日历组件包 (`calendarfp`)** | `auto-calendar/src/front/components` (`MiniCalendarWidget`, `FpCalendarAgendaPanel`) | 带**事件密度标记点、周数、周一/周日起始、跨应用当日日程与快速创建**的业务日历组件；纯 props/回调驱动、零 store/网络耦合，构建期 path-only 依赖 | AutoCalendar 自身侧栏、AutoOS 桌面任务栏时钟弹窗、AutoNotes 会议笔记侧栏、AutoTodo 日程规划页 |
| **L3 · 独立日历工作台与服务** | `auto-calendar` (`016-calendar` + 规划中的 `calendar.fpack/1` 受管服务) | 完整多视图日程管理、重复规则、检索、`.ics` 互通、v2 恢复身份存储及受管跨应用 API | AutoOS 桌面用户 + 各受管 FeaturePack 消费方 |

#### 组件 A：`MiniCalendarWidget`
- **定位**：轻量、可复用、主题自适应的月历导航与标记组件。
- **核心能力**：
  - 支持周一/周日起始切换（`week_start: "mon" | "sun"`）；
  - 支持传入 `marked_dates`（有事件的日期集合或按日计数），在日期下方渲染清晰色点指示；
  - 支持 `show_week_numbers` 开关展示 ISO 周数；
  - 支持受控 `year / month / today / selected_date`，通过 `on_prev_month / on_next_month / on_today / on_select_day` 与宿主同步，零内部时钟与网络依赖。
- **第一消费者**：`auto-calendar` 左侧栏自身即直接挂载 `MiniCalendarWidget`，确保组件在真实产品中长期受验而非「孤立样板」。

#### 组件 B：`FpCalendarAgendaPanel`
- **定位**：镜像 `workitemsfp` 的 `FpScheduleTasksPanel` 与 `notesfp` 的 `FpNoteEditor`，供 AutoNotes / AutoTodo / 桌面面板嵌入展示指定日期的日程并快速添加日程。
- **核心能力**：
  - 展示选中日的日程条目（分类色条、时间/全天、标题、地点、重复标签）；
  - 顶部快速输入框一键添加当日日程（支持默认 1 小时时段或由宿主解析）；
  - 内置 `loading` 与 fail-closed `error_msg` + `重试` 按钮，严格隔离外部服务故障，不阻断宿主应用主流程。

---

## 4. 数据模型、后端契约与向后兼容红线

### 4.1 事件模型向后兼容扩展（v1/v2 无损升级）

保留既有磁盘布局（`store/manifest.json` + `store/identity.json` + `store/events/ev-<seq>.r<6位rev>.json`）与 **CALENDAR-002 恢复身份 v2 全部不变式**（单调水位、删除墓碑、`recovery_unproven` 拒写保全、v1 迁移先备份）。

事件文档在 `schema_version: 1` 基础上采用**纯增量可选字段**扩展：

```json
{
  "schema_version": 1,
  "id": "ev-1",
  "title": "AutoOS 日历架构评审",
  "start": "2026-12-25 09:30",
  "end": "2026-12-25 11:00",
  "notes": "核对多视图与组件契约",
  "created_offset_min": 480,
  "created_epoch_ms": "1798162200000",
  "all_day": false,
  "category": "work",
  "location": "3楼会议室 A",
  "recurrence": "weekly",
  "recurrence_until": "2027-03-31",
  "reminder_min": 15
}
```

- **读取旧文件兼容**：当既有 v1/v2 事件 JSON 缺少上述新字段时，读取层自动回落安全缺省值：`all_day=false`、`category="work"`、`location=""`、`recurrence=""`、`recurrence_until=""`、`reminder_min=-1`。
- **Axum `#[api]` 零破坏**：所有既有端点（`GET /api/v1/now`、`GET /api/v1/status`、`GET /api/v1/events`、`POST /api/v1/events`、`POST /api/v1/events/update`、`POST /api/v1/events/delete`、`POST /api/v1/test/setup`、`/api/v1/work-items/*`）的请求参数签名 **100% 不变**；富属性创建/更新、搜索、偏好与 `.ics` 互通全部通过新增端点提供。

### 4.2 重复规则展开（墙钟语义）

支持 5 种日常高频重复模式（`"" | "daily" | "weekly" | "weekdays" | "monthly" | "yearly"`），带可选截止日期 `recurrence_until`（`YYYY-MM-DD`）：
- **墙钟不变**：重复实例保持原事件的本地钟面时刻（`HH:mm`）与持续跨度（支持跨日事件），不做时区换算。
- **月末/闰日夹紧**：按月重复（如 31 日遇到 2 月/小月）与按年重复（如 2 月 29 日遇到平年）按目标月实际最后一天夹紧（如 `2026-01-31 → 2026-02-28`、`2024-02-29 → 2025-02-28`）。
- **查询窗口展开**：`events_list(from_date, to_date)` 对重复事件在查询窗口内展开实例，每个实例保留源事件 `id` 及 `series_start / series_end` 以便编辑整个系列；非重复事件行为与 CALENDAR-001 完全等价。

### 4.3 偏好持久化与 `.ics` 互通

- **偏好文件**：`<root>/store/preferences.json`，独立于 `manifest.json`/`identity.json`（不污染事件版本水位，不影响恢复身份判定，也不受 `recovery_unproven` 读阻塞）。
- **iCalendar `.ics`（RFC 5545 子集）**：
  - 导出：`VCALENDAR` 2.0，输出每个持久事件的 `UID`、`SUMMARY`、`DTSTART`/`DTEND`（全天用 `VALUE=DATE`，时段用浮动墙钟 `YYYYMMDDTHHMMSS`）、`LOCATION`、`DESCRIPTION`、`CATEGORIES`、`RRULE`、`VALARM`。
  - 导入：解析标准 `BEGIN:VEVENT ... END:VEVENT` 块，校验日期合法性与起止顺序，通过标准写入提交序（事件文件 → identity 水位 → manifest）落盘，跳过非法条并返回结构化统计（`imported / skipped`）。

---

## 5. 交付分期与非目标边界

- **本轮落地范围（CALENDAR-004 日常可用工作台 + `calendarfp 0.1.0` 组件包）**：
  - 全屏三栏工作台 + 月/周/日/日程四视图 + 网格事件可视化；
  - 富事件属性（全天/分类/地点/重复/提醒/快捷时长）+ 后端向后兼容扩展与重复展开；
  - 全局搜索与分类过滤 + 后端持久化偏好 + `.ics` 导入导出；
  - `calendarfp 0.1.0` 通用组件包（`MiniCalendarWidget` + `FpCalendarAgendaPanel`）并在 `auto-calendar` 内真机自用；
  - 保持 CALENDAR-001/002、PLAN-056 主题、TODO-009 WorkItems 零回归，通过 `ace_acceptance.py`、Vue `gen-vue` + 构建与后端 HTTP 集成验收。
- **后续按顺序推进的演进路线（规划态，非当前已实现）**：
  - **v0.2.0（CALENDAR-005 · 农历与老黄历）**：独立离线历法核 `calendar-lunar`、农历/节气/传统节日副标、法定节假日调休 `休/班` 角标、`lunar_yearly` 农历年度重复规则（含闰月策略）与默认关闭的克制现代老黄历卡片；详见 [02-lunar-holidays-and-almanac.md](02-lunar-holidays-and-almanac.md)。
  - **v0.3.0（CALENDAR-006 · 时间中枢与 Calendar Cap）**：可扩展多日历图层、事件 `kind`（`event / milestone / focus_block`）与纪念日倒数、通用外部实体 `refs` 深链、周/月时间投入复盘（Time Audit），以及受管 `calendar.fpack/1` 能力协议（供人际关系 App、个人规划 App、AutoNotes 与桌面壳双向装配）；详见 [03-time-hub-and-calendar-cap.md](03-time-hub-and-calendar-cap.md)。
  - **v0.4.0（CALENDAR-007 · 提醒与进阶交互）**：系统级后台定时提醒弹窗（对接 AutoOS 通知守护进程）、年视图热力概览、重复事件单次例外（`EXDATE`）与拖拽改期。
  - **v0.5.0（CALENDAR-008 · 网络同步与规模存储）**：CalDAV / `.ics` 远端订阅双向同步、千级以上事件 SQLite 仓储迁移与 tz 数据库 DST 时刻校验。
