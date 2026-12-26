# AutoCalendar v0.3.0 路线设计：时间中枢协议、人际/规划能力边界与系统 Calendar Cap

> 状态：**已落地验收（Delivered · v0.3.0 / CALENDAR-006，2026-12-26）**。已通过 7/7 后端 HTTP 集成测试（含 `test_07_time_hub_layers_refs_audit_and_fp_layer_publish`）、5/5 ACE 原生桌面验收与 Vue Vite 生产构建。
> 关联路线总表：[roadmap-v0.6.md](../roadmap-v0.6.md) · 主产品设计：[01-autocalendar-product-design.md](01-autocalendar-product-design.md) · 通用组件规范：[calendar-component-and-featurepack.md](../specs/calendar/calendar-component-and-featurepack.md)。

---

## 1. 核心架构原则：日历本体 vs 外部专用应用

随着 AutoOS 生态扩展到**人际关系管理（Personal CRM / `AutoContacts`）**、**个人规划管理（OKR / 目标 / 习惯 / `AutoGoals`）**与**日记/知识库（`AutoNotes`）**，所有这些场景都天然带有时间维度。

为避免把 AutoCalendar 做成臃肿的「万能大杂烩」或导致多源真相冲突，确立以下**职责红线**：

| 维度 | **日历本体（AutoCalendar）负责** | **外部专用 App（消费 Calendar Cap）负责** |
|---|---|---|
| **核心定位** | **时间画布 + 多源图层聚合 + 统一排期/时间复盘** | 各自领域的深度数据模型、业务流与专属视图 |
| **人际关系管理（Personal CRM）** | 存储/展示纪念日/生日（含农历）、约会日程上的轻量 `contact` 引用与跳转链接、按联系人快速过滤历史/未来日程 | 联系人完整档案、关系图谱、交往背景笔记、定期联系频率策略（如「每 30 天联系一次」）、礼物/偏好记录 |
| **个人规划管理（Goals / Habits）** | 时间盒（`focus_block`）排期、目标里程碑节点（`milestone` + 倒数天数）、按分类/标签统计周/月**计划 vs 实际时间投入** | 目标树（年/季/月 OKR）、拆解子任务、进度百分比、习惯连击热力图与阶段复盘文档 |
| **任务管理（AutoTodo）** | 右侧 `FpScheduleTasksPanel` 展示当日到期行动项、可选将任务拖入/映射为时间盒（已通过 `TODO-009` 确立 fail-closed 隔离） | 待办清单、优先级、项目看板、子任务与完成状态 |
| **笔记/日记（AutoNotes）** | 日程附带轻量 `note` 引用链接（点击打开会议纪要） | 富文本/Markdown 文档、双向链接与全文知识库 |

> **一句话原则**：**厚协议、轻宿主、双向解耦**。日历本体只沉淀**领域无关的时间底座**；人际关系与个人规划的业务在各自应用中生长，通过 **Calendar Cap** 把关键时间节点投射进日历图层，同时按需嵌入 `calendarfp` UI 组件。

---

## 2. 日历本体增量底座（领域无关能力）

### 2.1 可扩展多日历图层（Calendar Layers / Sources）

将 v0.1.0 的静态 5 分类升级为**分层日历源架构**：

- **内置本地日历层（可读写）**：工作、会议、个人、重要、学习（保持向后兼容，可新增/重命名/改色自定义本地日历）。
- **外部应用投影图层（受控发布，按源标识）**：
  - `layer:contacts`（亲友生日、纪念日、计划回访提醒）
  - `layer:goals`（个人规划里程碑、目标截止日、专注时间盒）
  - `layer:work-items`（AutoTodo 到期行动项时间映射）
  - `layer:holidays`（法定节假日与自定义订阅日历）
- 每个图层支持独立的**显隐开关、色标与只读/双向策略**；外部图层不可用时严格 **fail-closed**，绝不阻塞本地日历读写。

### 2.2 事件类型细分（`kind`）与纪念日倒数

在事件模型上增量追加领域无关字段（缺省 `kind = "event"`，100% 兼容旧事件）：

```json
{
  "kind": "event | milestone | focus_block",
  "layer_id": "local:work",
  "origin_year": 1995,
  "refs": [
    { "type": "contact", "id": "c-042", "label": "张三", "uri": "auto://contacts/c-042" },
    { "type": "goal", "id": "g-q1", "label": "AutoOS v0.6 发布", "uri": "auto://goals/g-q1" }
  ],
  "source_app": "016-calendar",
  "source_entity_id": "",
  "status": "planned | done | canceled"
}
```

- **`event`（日程）**：标准占时段会议/活动/约会。
- **`milestone`（纪念日 / 里程碑）**：
  - 支持 `origin_year`（起始年份），自动在日历与检查器计算并展示**「第 N 周年」**或**「距今还有 X 天 / 已过 X 天」**（生日、结婚纪念日、项目上线倒计时）；
  - 与 v0.2.0 的 `lunar_yearly` 组合后，天然支持**农历周年纪念日**。
- **`focus_block`（时间盒 / 专注规划块）**：
  - 用于个人时间规划（Time Blocking），支持标记 `planned | done | canceled` 完成态，用于后续时间复盘。

### 2.3 通用实体关联引用（`refs` + 深链跳转）

- 事件可挂接 0..N 个轻量外部引用 `refs`（仅存 `type / id / label / uri`，不复制对方完整档案）；
- 在日历检查器与日程卡片中以柔和胶囊展示关联对象（如 `@张三`、`#AutoOS发布`、`📝 会议纪要`）：
  - 点击即可通过 AutoOS 桌面路由/深链唤起对应应用并定位到目标实体；
  - 对应应用未安装时温和提示，不报错不崩溃。
- 全局搜索（`GET /api/v1/events/search`）支持按 `ref` 过滤（例如「查与 `@张三` 相关的全部历史见面与未来约定」）。

### 2.4 轻量时间分配复盘（Time Audit）

服务个人规划管理在日历侧最高价值的闭环——**看见时间去哪了**：

- 在周视图与月视图提供可折叠的「时间投入统计」摘要条/抽屉：
  - 按日历分类 / 图层 / `goal` 标签统计本周与本月的**总时长与占比**；
  - 针对 `focus_block` 展示**计划块数 vs 实际完成率**；
  - 纯基于本地事件聚合，零重型报表依赖。

---

## 3. 系统级 Calendar Cap（`calendar.fpack/1`）协议设计

沿袭 AutoOS 的 `notes.fpack/1` 与 `work-items.fpack/1` 范式，将日历能力以受管服务与能力授权（Capability）形式暴露给桌面壳及任意业务应用：

### 3.1 能力作用域（`fp-policy.json` 最小权限授权）

| Capability Scope | 权限语义 | 典型消费方 |
|---|---|---|
| `calendar:read` | 读取时间窗内事件、搜索事件、读取图层列表 | AutoOS 桌面时钟浮层、AutoNotes、AutoContacts |
| `calendar:write` | 创建/更新/删除授权图层内的事件（受恢复身份 v2 保护） | 桌面时钟浮层快捷创建、AutoNotes 会议转日程 |
| `calendar:agenda` | 只读查询某日/近 7 日精简议程摘要 | 桌面 Dashboard Widget、通知中心、AI 助手 |
| `calendar:layer.publish` | 以本 App 身份注册并幂等 upsert/delete 专属投影图层中的事件（基于 `source_app + source_entity_id` 幂等键，不能篡改其他图层） | AutoContacts（同步生日/回访）、AutoGoals（同步里程碑/时间盒）、AutoTodo |
| `calendar:lunar` | 调用离线农历/节气/调休/黄历查询接口 | 桌面时钟浮层、AutoWeather、AutoContacts |

### 3.2 幂等外部图层同步契约（`layer.publish`）

为防止外部 App 反复写入产生重复日程，外部投影统一走幂等接口：
- `POST /api/v1/layers/{layer_id}/upsert`：按 `(source_app, source_entity_id)` 幂等创建或更新，保持 v2 恢复身份单调水位与墓碑一致性；
- `POST /api/v1/layers/{layer_id}/remove`：按 `(source_app, source_entity_id)` 移除对应投影条目；
- 宿主在 `recovery_unproven` 只读保全态下统一拒写并返回标准错误码，外部消费方按 fail-closed 降级展示。

### 3.3 跨应用消费蓝图

1. **AutoContacts（人际关系管理 App）**：
   - 消费 `calendar:layer.publish`：将联系人公历/农历生日、纪念日与「下次联系提醒」自动投射到 `layer:contacts`；
   - 消费 `calendar:read`（按 `ref=contact:<id>` 过滤）：在联系人详情页直接展示「历史见面时间线 + 下一次日程」，嵌入 `FpCalendarAgendaPanel`。
2. **AutoGoals（个人规划 / 习惯 App）**：
   - 消费 `calendar:layer.publish`：将 OKR 关键里程碑（`milestone`）与每日计划时间盒（`focus_block`）投射到 `layer:goals`；
   - 嵌入 `calendarfp` 的 `MiniCalendarWidget` 与周视图排期组件，在规划界面直接完成 Time Blocking。
3. **AutoNotes（笔记与日记 App）**：
   - 消费 `calendar:agenda` + 嵌入 `FpCalendarAgendaPanel`：日记页自动挂载当日日程并一键生成会议纪要，同时反向往事件写入 `note` 引用。
4. **AutoOS 桌面壳（任务栏时钟浮层 & Dashboard）**：
   - 消费 `calendar:agenda` + `calendar:write` + `calendar:lunar`，通过受管 Cap 而非直接读文件/私有路径完成全闭环。

---

## 4. 验收门禁（v0.3.0 完成定义）

1. **向后兼容门**：v0.1.0 / v0.2.0 全部事件文件、API 与 `CALENDAR-001/002/004` 验收零回归。
2. **图层隔离与幂等门**：模拟外部 App 通过 `layer.publish` 反复 upsert/delete，验证零重复、越权跨图层写入被拒、`recovery_unproven` 下严格拒写。
3. **事件类型与倒数门**：`milestone` 周年/倒数计算（含公历与农历）、`focus_block` 完成率与周/月时间投入统计通过单元与端到端验收。
4. **引用深链与过滤门**：按 `ref` 检索关联日程正确；缺失目标 App 时深链点击优雅降级不崩溃。
