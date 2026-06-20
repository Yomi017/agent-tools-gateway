# WinDesktop Agent Control Research

本文件记录 WinDesktop bridge 后续优化方向：让模型 Agent 操作 Windows VM 时，不再完全依赖“看整张截图、再猜坐标”的慢循环，而是优先使用结构化桌面信息、UI Automation 和可验证的批量动作。

## 背景

当前通用流程是：截图、模型看图、选择坐标、点击或输入、再截图确认。这个方案可靠但慢，主要瓶颈有三类：

- 截图传输和视觉推理成本高，每一步都要重新观察整屏。
- 坐标动作不稳定，窗口移动、缩放、DPI 或遮挡都会让坐标失效。
- 模型缺少结构化 UI 语义，例如按钮名称、输入框状态、焦点控件、窗口层级，只能从像素里推断。

目标不是移除截图，而是把截图降级为兜底和审计材料：能用结构化 UI 信息解决的，就不要让模型反复看图。

## 推荐方向

优先建设一个 `observe -> plan -> act -> verify` 的混合控制层。

`observe` 阶段同时返回窗口列表、活动窗口、UI Automation 控件树、焦点控件、少量必要截图或裁剪图。Agent 先基于结构化信息定位控件，只有控件树不足时才请求截图。

`act` 阶段优先使用控件动作，例如 `invoke`、`set_text`、`select`、`focus`、`scroll_into_view`，其次才用坐标点击和键盘热键。每个动作都返回操作前后状态摘要和截图路径，方便审计。

`verify` 阶段不要默认再看整屏截图，而是先检查目标控件的文本、状态、焦点、窗口标题或 UIA 属性是否符合预期。只有验证失败或页面视觉变化重要时才截图。

## 候选技术

- `UI Automation / UIA`: Windows 原生辅助功能树，适合读取控件名称、类型、层级、状态，并执行 `InvokePattern`、`ValuePattern`、`SelectionPattern` 等动作。
- `pywinauto`: Python 侧集成成本低，能用 `backend="uia"` 读取和操作很多桌面应用，适合当前 bridge 继续用 Python 维护。
- `uiautomation` Python 包: API 更贴近 UIA 控件树，适合做轻量 selector 和控件 dump。
- `pywin32`: 用于窗口句柄、前台窗口、剪贴板、进程信息、热键和窗口位置等底层能力。
- `FlaUI`: .NET 生态的 UIA 封装，适合后续如果 Windows bridge 改成 C# 或需要更完整控件模式时考虑。
- `Appium Windows Driver / WinAppDriver`: 可以做 WebDriver 风格自动化，但依赖更重，v1 不建议作为默认底座。更适合作为特定应用测试框架，不适合作为轻量通用 bridge 的第一步。
- OCR / image matching: 作为 UIA 失败时的 fallback，用于自绘 UI、游戏式窗口或没有可访问性信息的控件。不要作为主路径。

## 建议新增接口

### Read-only

- `GET /desktop-state`: 返回活动窗口、窗口列表、屏幕尺寸、DPI、鼠标位置、最近截图路径、bridge uptime。
- `GET /ui-tree?window_id=...`: 返回指定窗口的 UIA 控件树，默认限制深度、节点数和文本长度。
- `GET /focused-control`: 返回当前焦点控件的 selector、name、control_type、value、bounds。
- `POST /find-control`: 按窗口、控件类型、name/title 正则、automation_id、class_name、文本包含、相对路径查找控件。
- `POST /screenshot-region`: 按控件 selector 或矩形裁剪截图，减少模型看图范围。

### Mutating

- `POST /focus-control`: 按 selector 聚焦控件。
- `POST /invoke-control`: 执行按钮、菜单项等 UIA invoke。
- `POST /set-control-text`: 对支持 ValuePattern 的输入框设置文本，优先于坐标点击后键盘输入。
- `POST /select-control`: 对列表、下拉框、标签页等控件选择目标项。
- `POST /scroll-control`: 对目标控件或窗口滚动，支持方向、步数和直到文本出现。
- `POST /wait-for-control`: 等待控件出现、消失、启用、文本匹配或窗口标题变化。
- `POST /batch-actions`: 在同一个任务级授权内执行短动作序列，每一步有前置条件、超时和失败停止策略。

## Selector 草案

selector 需要能被日志稳定记录，也要能跨截图复用。建议先支持一个简单 JSON 结构：

```json
{
  "window": {"title_regex": "记事本|Notepad", "process": "notepad.exe"},
  "control": {
    "control_type": "Edit",
    "name_regex": ".*",
    "automation_id": "15",
    "index": 0
  }
}
```

如果 UIA 属性不稳定，可以返回 bridge 生成的临时 `element_id`，它只在最近一次 `ui-tree` 快照内有效。Agent 后续动作应带上 `snapshot_id`，bridge 负责发现过期快照并要求重新 observe。

## 性能优化点

- 控件树缓存：按窗口句柄和 `snapshot_id` 缓存短时间结果，避免每一步全量遍历。
- 分层观察：先返回窗口和关键控件摘要，只有用户或模型要求时才展开完整控件树。
- 区域截图：默认只截活动窗口或目标控件周边，不再每次截整屏。
- 批量动作：把“聚焦输入框、设置文本、等待文本出现、截图验证”合并成一次 bridge 调用，减少 Agent 往返。
- 状态 diff：返回上次观察以来窗口标题、焦点、控件 value、截图 hash 的变化，帮助模型快速判断是否成功。
- 限制 payload：控件树默认裁剪节点数、文本长度和深度，避免把整个桌面塞给模型。

## 安全边界

- 只读接口可直接调用；所有改变桌面状态的接口仍需任务级授权。
- 即使在任务级授权内，发送消息、提交表单、删除文件、关闭窗口、切换账号、支付、操作敏感应用，都必须单独确认。
- `batch-actions` 必须有最大步数、最大时长、目标窗口约束和失败即停。
- 每次 mutating task 保留操作前后截图，并写入 `tools/WinDesktop/work/output` 或 VM shared output。
- bridge 只允许专用 Windows VM，不允许指向宿主真实桌面。

## 分阶段计划

### Phase 1: 结构化只读观察

- 增加 `desktop-state`、`focused-control`、`ui-tree`、`find-control`。
- 用 Notepad、Explorer、PowerShell、WeChat 测试控件树覆盖率。
- 给 Hermes/Codex skill 增加规则：先读 UI tree，再决定是否截图。

### Phase 2: Selector 动作

- 增加 `focus-control`、`invoke-control`、`set-control-text`、`wait-for-control`。
- 保留现有 `click/type/hotkey` 作为 fallback。
- 增加操作前后 structured receipt，包含 selector、window、result、screenshot paths。

### Phase 3: 批量动作和验证

- 增加 `batch-actions`，支持短序列、条件等待、失败停止。
- 增加状态 diff 和区域截图。
- 将常见动作封装为模板，例如“在当前输入框输入文本并验证”。

### Phase 4: 专用 helper

- 在通用能力稳定后，再考虑 WeChat、浏览器、文件选择器等 helper。
- helper 只做可审计的窄功能，不绕过任务级授权。

## 待确认问题

- Windows VM 中哪些目标应用的 UIA 覆盖率足够好，哪些需要 OCR fallback。
- 是否需要 token 鉴权常开，还是继续依赖 host-only 网络和本机 ToolHub localhost。
- `batch-actions` 最大步数和最长时间的默认值。
- Hermes skill 中 mutating task 授权文本的标准格式。
- 是否要把 UIA 能力放在当前 Python bridge，还是后续拆成 Windows C# helper。

## 当前建议

短期优先做 Phase 1 和 Phase 2。这样可以显著减少“看图猜坐标”的次数，同时不引入太重的 Appium/WinAppDriver 栈。截图仍保留为兜底和审计输出，整体风险最小，迭代速度也最快。
