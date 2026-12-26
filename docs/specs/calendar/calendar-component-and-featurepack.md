# Spec：AutoCalendar 通用日历组件包（`calendarfp`）与 FeaturePack 契约

> 状态：active（UI 组件包 `calendarfp 0.1.0` 与 `calendar.fpack/1` 后端受管接口均已落地，并在 `auto-calendar` 自用及 `auto-todo` Pro v2.0 跨进程联调中通过验收）。
> 更新：2026-12-25 · 关联设计：[01-autocalendar-product-design.md](../../design/01-autocalendar-product-design.md) · 参照先例：[featurepack-v0.md](../../../../docs/specs/communication/featurepack-v0.md)、[work-items-panel.md](work-items-panel.md)、[date-picker.md](../../../../auto-ui/docs/specs/ui/date-picker.md)。

---

## 1. 组件分层定位

为避免重复造轮子与职责混乱，AutoStack 内日历类组件遵循明确的三层划分：

| 层级 | 包名与路径 | 定位 | 边界 |
|---|---|---|---|
| **L1 表单日期选择** | `date_picker` (`auto-ui/packages/date-picker`) | 通用表单字段级单日期/日期范围选择 | 无事件标记、无分类、无日程列表 |
| **L2 日历业务组件包** | `calendarfp` (`auto-calendar/src/front/components`) | 可嵌入任意 AutoOS 应用的轻量月历导航与当日日程面板 | 纯 props/回调驱动，零 store、零网络、零本地时钟 |
| **L3 完整日历应用** | `auto-calendar` (`016-calendar`) | 桌面三栏多视图日历工作台 + 本地存储/搜索/重复/`.ics` | 持有独立后端与持久化存储 |

---

## 2. `calendarfp 0.1.0` UI 包结构与消费方式

包目录位于 `src/front/components/`：

```text
src/front/components/
  pac.at                       # name: "calendarfp", version: "0.1.0"
  package.at                   # 包导出入口
  mini_calendar_widget.at      # MiniCalendarWidget 轻量月历组件
  fp_calendar_agenda_panel.at  # FpCalendarAgendaPanel 嵌入式日程面板
```

### 2.1 消费方接入（构建期 path-only 依赖）

1. 消费方 `pac.at`：
   ```auto
   dep calendarfp {
       path: "../auto-calendar/src/front/components"
   }
   ```
   （`auto-calendar` 自身采用本地路径 `path: "src/front/components"` 或同源目录导入，确保与外部消费者使用同一源码。）
2. 消费方 `.at` 文件导入：
   ```auto
   use calendarfp.mini_calendar_widget: MiniCalendarWidget
   use calendarfp.fp_calendar_agenda_panel: FpCalendarAgendaPanel
   ```
3. **双端一致约束（Vue + ACE/VM）**：
   - 组件内零 store、零网络请求、零时钟调用；全部状态由宿主传入。
   - 所有内部消息必须在 `on { ... }` 中显式声明，确保 Vue 与 ACE/VM 转发一致。
   - 视图内不直接调用复杂日期运算函数；月格单元由宿主或 `calendar_util` 预计算后通过 `cells` 传入，避免 VM 逐帧重复求值。
   - 每个 `for` 循环体内保持单一根节点；行内按钮显式标注 `w-auto`，避免 VM 拉伸。

---

## 3. 组件 A：`MiniCalendarWidget` 契约

### 3.1 数据行结构（`MiniCalCell` 记录/对象形态）

```auto
// Row shape passed inside cells: List
// { label: str, date: str, ymd: int, is_other_month: bool,
//   is_today: bool, is_selected: bool, event_count: int, week_num: str }
```

### 3.2 Props 与回调

| Prop | 类型 | 语义 |
|---|---|---|
| `month_title` | `str` | 当前展示月份标题（如 `"2026年12月"`） |
| `weekdays` | `List` (`str` 列表) | 7 列星期头（由宿主按 `week_start` 提供 `["一".."日"]` 或 `["日".."六"]`） |
| `cells` | `List` (42 格行对象) | 42 格（6 周）预计算日格列表 |
| `on_prev_month` | `msg` | 点击上一月回调 |
| `on_next_month` | `msg` | 点击下一月回调 |
| `on_today` | `msg` | 点击回今日回调 |
| `on_select_day` | `msg` | 点击日格回调，透传 `(date: str, ymd: int)` |

### 3.3 视觉与交互不变量

- 仅使用语义主题 token（`bg-card` / `bg-primary` / `text-foreground` / `text-muted-foreground` / `border-border`），自动跟随宿主 Light/Dark 与 Accent 主题；事件指示点允许使用分类身份色。
- 选中态优先级高于今日态高于跨月弱化态；当 `event_count > 0` 时在日期数字下方渲染小圆点，帮助用户快速识别日程分布。

---

## 4. 组件 B：`FpCalendarAgendaPanel` 契约

### 4.1 数据行结构（`FpAgendaEventRow` 记录/对象形态）

```auto
// Row shape passed inside events: List
// { id: str, title: str, time_label: str, category: str,
//   category_label: str, location: str, recurrence_label: str, all_day: bool }
```

### 4.2 Props 与回调

| Prop | 类型 | 语义 |
|---|---|---|
| `date_label` | `str` | 当前展示日期（`YYYY-MM-DD`） |
| `draft_title` | `str` | 快速创建输入框草稿（由宿主持有，失败不丢失） |
| `events` | `List` (日程行对象列表) | 当日日程列表 |
| `loading` | `bool` | 同步中指示 |
| `error_msg` | `str` | 非空时展示 fail-closed 错误横幅与「重试」按钮 |
| `on_draft_edit` | `msg` | 输入变化 `(str)` |
| `on_quick_create` | `msg` | 回车或点击「添加」快速创建当日默认日程 |
| `on_select_event` | `msg` | 点击日程条目 `(id: str)` |
| `on_open_calendar` | `msg` | 点击「打开日历」跳转主应用 |
| `on_retry` | `msg` | 错误态点击「重试」 |

### 4.3 故障隔离不变量（fail-closed）

- 与 `workitemsfp` 同律：当后端日历服务未就绪、端口不可达或凭据未授权时，面板仅展示 `error_msg` 与「重试」按钮并保留 `draft_title`，绝不影响宿主应用主流程。

---

## 5. `calendar.fpack/1` 系统级跨应用服务契约（已实现并跨仓联调）

为支持 AutoTodo、AutoNotes、桌面状态栏弹窗等外部应用安全读写系统日历数据，定义并实现版本化 FeaturePack 服务契约（沿袭 `notes.fpack/1` 与 `work-items.fpack/1`）：

| 字段 | 契约值 |
|---|---|
| `pack_id` | `calendar-fpack` |
| `version` | `0.1.0` |
| `host` | `auto-calendar`（`016-calendar`，front 17820 / back 17821） |
| `back.interface` | `calendar.fpack/1` |
| `ui.package` | `calendarfp`（`../auto-calendar/src/front/components`） |
| `ui.exports` | `MiniCalendarWidget`, `FpCalendarAgendaPanel` |
| `permissions.operations` | `query_range`, `quick_create`, `get`, `receipt` |
| `permissions.scopes` | `calendar:read`, `calendar:write`, `calendar:agenda` |

### 5.1 已实现后端端点与安全不变量

- `GET /api/health`、`POST /api/fp/v1/health`：返回 `protocol: "calendar.fpack/1"`、`pack_id: "calendar-fpack"` 与版本信息；
- `POST /api/fp/v1/query-range`：按日期区间查询并展开重复日程（校验 `query_range` 权限）；
- `POST /api/fp/v1/quick-create`：校验 `quick_create` 权限、`Idempotency-Key` 幂等回执（持久化于 `store/fp-receipts.json`）、载荷哈希防冲突（`operation_conflict`）与 `recovery_unproven` 拒写保护；
- `POST /api/fp/v1/get`、`POST /api/fp/v1/receipt`：按事件 ID 或幂等键回读；
- 鉴权采用 fail-closed `fp-policy.json` 策略文件，策略缺失、凭据不匹配或权限不足一律拒绝。已在 `tests/verify_daily_use_api.py`（`test_05_calendar_fpack_v1_system_service`）与 `auto-todo/tests/verify_pro_workbench_api.py`（`test_04_system_calendar_fpack_live_proxy`）完成单仓与跨进程实时验证。
