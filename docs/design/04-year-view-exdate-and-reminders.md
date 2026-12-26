# AutoCalendar v0.4.0 路线设计：年视图热力概览、重复单次例外（EXDATE）、到期提醒引擎与快捷改期

> 状态：**已落地验收（v0.4.0 / CALENDAR-007，2026-12-26）**。
> 关联路线总表：[roadmap-v0.6.md](../roadmap-v0.6.md) · 主产品设计：[01-autocalendar-product-design.md](01-autocalendar-product-design.md)。

---

## 1. 目标与核心痛点

在 v0.1.0（日常桌面工作台）、v0.2.0（离线农历/节气/调休/老黄历）与 v0.3.0（时间中枢/多源图层/时间复盘/Calendar Cap）之后，日常高频使用中仍有四个明显缺口：

1. **缺少全年视角**：查看一整年的里程碑、假期节奏或忙碌分布时，只能逐月翻页。
2. **重复事件只能整系列删改**：每周站会遇到某天请假或取消时，无法「仅跳过这一次」或「仅修改这一次」，只能删除整条重复规则。
3. **提醒字段尚未闭环触达**：事件已支持 `reminder_min`，但缺少后端权威墙钟驱动的到期提醒引擎、持久化消警与桌面浮层联动提示。
4. **单次事件改期步骤偏长**：把某件事临时推迟到明天，必须点「编辑 → 改开始日期 → 改结束日期 → 保存」。

---

## 2. 四大核心能力设计

### 2.1 重复事件单次例外（`EXDATE`）与快捷改期

- **事件增量字段（`schema_version: 1` 零破坏）**：
  - `exdates: str`：逗号分隔的排除日期列表（`YYYY-MM-DD,YYYY-MM-DD`），缺省 `""`。
  - 后端展开引擎（公历 5 种重复 + 农历 `lunar_yearly / lunar_yearly_both`）与桌面时钟浮层（`calendar_flyout.rs`）统一在展开实例前过滤 `exdates`。
- **增量端点**：
  - `POST /api/v1/events/skip-occurrence(id, expected_rev, occurrence_date)`：幂等追加排除日期（乐观锁 + `recovery_unproven` 拒写）。
  - `POST /api/v1/events/detach-occurrence(id, expected_rev, occurrence_date, title, start, end, notes)`：先排除该日实例，再生成继承原分类/地点/提醒/引用等属性的单次例外事件。
  - `POST /api/v1/events/reschedule(id, expected_rev, new_date, new_start_hhmm, new_end_hhmm)`：保留原时长与全部属性，一键将事件改期（支持 UI「+1天」快捷顺延）。
- **RFC 5545 `.ics` 互通**：
  - 导出：`EXDATE;VALUE=DATE:YYYYMMDD,...`；
  - 导入：解析 `EXDATE` 行并回写 `exdates`。

### 2.2 年视图 12 月热力概览（Year View）

- `valid_view_mode` 扩展支持 `"year"`；顶栏视图胶囊升级为 `年 | 月 | 周 | 日 | 日程`。
- 后端新增轻量聚合端点 `GET /api/v1/year-summary?year=YYYY`：一次展开全年事件，返回全年总数、忙碌天数、12 月计数与紧凑日期密度串 `YYYYMMDD:N;...`，保证年视图秒开。
- 前端采用响应式换行 12 月卡片（宽屏 4×3，窄窗自动换行并纵向滚动）：每张月卡展示当月事件计数 + 每日 4 档热力密度点（0 / 1 / 2 / 3+），点击月份跳入该月，点击任意日期选中并跳转。

### 2.3 到期提醒引擎与桌面浮层联动

- 持久化已消警记录独立存储于 `<root>/store/reminders-dismissed.json`（key = `<event_id>@<occ_start>`），绝不污染 v2 事件版本号与恢复身份判定。
- 新增端点：
  - `GET /api/v1/reminders/due?window_min=60`：基于后端墙钟 `now()`（兼容真实时钟与测试时钟）展开近期事件，返回处于到期（`due`）或即将到期预警窗（`upcoming`）且未消警的提醒列表；
  - `POST /api/v1/reminders/dismiss(reminder_key)`：幂等持久化消警；
  - `POST /api/fp/v1/due-reminders`（`calendar.fpack/1`）：供 AutoOS 系统通知守护进程 / 桌面壳按权限拉取。
- UI 呈现：AutoCalendar 顶部展示克制提醒条（支持「查看」「+1天」「知道了」消警）；桌面任务栏右下角时钟浮层同步支持 `exdates` 跳过并在有即将到期日程时显示提醒横幅。

---

## 3. 验收门禁（v0.4.0 完成定义）

1. **后端集成门（`test_08_year_view_exdate_reschedule_and_reminders`）**：
   - `skip-occurrence` 精确跳过公历与农历重复中的单次日期、保留其他实例；
   - `detach-occurrence` 原系列排除该日 + 生成单次新事件；
   - `reschedule` 保留跨度与全部 v0.3.0 属性 + 乐观锁冲突检测 + `recovery_unproven` 拒写；
   - `.ics` 导出/导入无损往返 `EXDATE`；
   - `GET /api/v1/year-summary` 返回精确月计数与日密度；
   - `GET /api/v1/reminders/due` 精确命中即将到期与已到期日程，`dismiss` 后立即消警且不递增事件 `rev`；`POST /api/fp/v1/due-reminders` 权限校验通过。
2. **ACE 原生桌面验收（5/5）+ Vue 生产构建 + 桌面浮层单元测试（6/6）全绿**。
