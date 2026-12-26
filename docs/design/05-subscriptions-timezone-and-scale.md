# AutoCalendar v0.5.0 路线设计：远端 `.ics` 订阅同步、跨时区/DST 引擎与千级事件索引治理

> 状态：**已落地验收（v0.5.0 / CALENDAR-008，2026-12-26）**。
> 关联路线总表：[roadmap-v0.6.md](../roadmap-v0.6.md) · 前序设计：[04-year-view-exdate-and-reminders.md](04-year-view-exdate-and-reminders.md)。

---

## 1. 目标与核心痛点

在 v0.1.0–v0.4.0 完成桌面工作台、离线农历/黄历、时间中枢/多源图层、年视图热力与到期提醒之后，进入跨设备与重度长期使用阶段还面临三类硬需求：

1. **外部日历源接入**：团队节假日表、Apple/Google/Nextcloud 公开 `.ics` 订阅链接或局域网日程源，需要一键订阅并增量同步，且不能污染用户本地私有日历。
2. **跨时区与夏令时（DST）**：订阅国际日程（`DTSTART:...Z`、`DTSTART;TZID=America/New_York:...`）或安排跨国会议时，需要准确的 IANA 时区偏移计算、DST 夏令时自动切换与春季跳过时段（DST gap）检测。
3. **千级事件性能与存储治理**：事件规模上千后，逐文件读取事件 JSON 耗时线性增长，且高频编辑会残留旧版本快照文件；需要在 100% 保留 `CALENDAR-002` v2 恢复身份（单调水位/墓碑/拒写保全）的前提下引入单文件查询索引与安全历史版本压缩。

---

## 2. 三大核心能力设计

### 2.1 远端 `.ics` 订阅与幂等增量同步

- 订阅元数据独立持久化于 `<root>/store/subscriptions.json`（绝不污染 v2 事件存储身份）。
- 每条订阅自动映射到独立的只读外部投影图层 `layer:sub:<sub_id>`（完全复用 v0.3.0 多源图层机制）：
  - `GET /api/v1/subscriptions`：列出全部订阅及最近同步状态、事件数。
  - `POST /api/v1/subscriptions/add(name, url, category)`：校验 `http://` / `https://` URL 并创建订阅记录。
  - `POST /api/v1/subscriptions/sync(id)`：服务端发起 `http.get(url)` 拉取 `.ics` 文本，解析 `UID / SUMMARY / DTSTART(含 TZID 与 UTC Z) / DTEND / LOCATION / DESCRIPTION / RRULE / EXDATE`，按 `(layer_id, source_entity_id=uid)` 执行幂等差量同步（新增 / 变更更新 / 远端已删自动清理），严格受 `recovery_unproven` 拒写约束。
  - `POST /api/v1/subscriptions/delete(id)`：删除订阅记录并清理 `layer:sub:<id>` 下的投影日程。

### 2.2 离线 IANA 时区与夏令时（DST）转换引擎

- 事件增量字段（`schema_version: 1` 零破坏）：`tz_id: str`（缺省 `""` 表示本地浮动墙钟；显式设置如 `"America/New_York"` 时持久化并于 `.ics` 导出为 `DTSTART;TZID=...:`）。
- 内置离线时区规则库（覆盖 UTC、中国/东亚/南亚固定偏移，以及北美 3月第2周日–11月第1周日、欧洲/英国 3月最后周日–10月最后周日、澳洲 10月第1周日–4月第1周日 DST 规则）：
  - `GET /api/v1/tz/convert?dt=YYYY-MM-DD HH:mm&from_tz=...&to_tz=...`：返回转换后时刻、两端偏移分钟数、是否处于 DST、以及是否落入春季 DST 跳过空洞（`in_dst_gap`）。
  - `.ics` 导入与远端订阅同步自动将 `Z`（UTC）及 `TZID=...` 时刻换算为当前宿主本地时区偏移，并保留源 `tz_id`。

### 2.3 千级事件同步索引（`index-v1.json`）与安全压缩治理

- 辅助索引文件 `<root>/store/index-v1.json` 与 `manifest.json` 共享 `rev` 水印：
  - 读路径（`events_list` / `events_search` / `year_summary` / `reminders_due`）当 `index.rev == manifest.rev` 时单文件直读，将 O(N) 次文件 I/O 降至 O(1) 次；
  - 索引缺失、损坏或 `rev` 滞后时自动回退至 `manifest.json` + 单事件文件并懒重建索引；
  - 辅助文件（`index-v1.json`、`subscriptions.json`、`preferences.json`、`reminders-dismissed.json`）在 `recover_unknown()` 中不误判为受损事件库痕迹，v2 恢复身份不变式 100% 保持。
- 新增 `POST /api/v1/store/compact`：在非 `recovery_unproven` 状态下，安全清理已被新版本取代的历史事件快照文件（保留所有 manifest 活跃文件、`identity.json` 水位与墓碑），并强制重建 `index-v1.json`。

---

## 3. 验收门禁（v0.5.0 完成定义）

1. **后端集成门（`test_09_subscriptions_timezone_dst_and_scale_compact`）**：
   - 本地临时 HTTP 静态 `.ics` 服务实现真实端到端订阅添加、首次同步、远端增删改二次增量同步（验证幂等更新与已删清理）、以及取消订阅自动清空图层；
   - 覆盖 `America/New_York` 冬/夏令时转换、`Europe/London` BST、UTC `Z` `.ics` 换算及 `2026-03-08 02:30` 春季 DST gap 检测；
   - 批量写入 + 更新制造历史快照与索引验证：`index-v1.json` 加速查询结果与重建一致，`/api/v1/store/compact` 精确回收历史旧版本文件并保持活跃事件与 `identity.json` 完整，损坏 `identity.json` 后 `subscriptions/sync` 与 `store/compact` 严格返回 `recovery_unproven`。
2. **既有全部测试零回归**：`verify_daily_use_api.py`（9/9）、`ace_acceptance.py`（5/5）、Vue 生产构建、`calendar_flyout` 单元测试（6/6）全绿。
