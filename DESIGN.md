# VRLab2GIF 界面规范

VRLab2GIF 服务于在 Windows 上处理 Ansys 观察视角、制作 GIF 和汇报材料的工程人员。一次任务只有一组输入和输出。优先保证长路径、角度范围、任务状态和主操作清晰可见。保留中文、键盘操作、原生拖放、默认深色和已有分段切换。

## 选型依据

采用 **Fluent 2** 的布局、语义令牌和交互层级，用 Tkinter、ttk、Canvas 和 Pillow 实现。沿用现有 `AppleAppearance` 和 `Apple.*` 样式名以兼容已有调用。下面的具体尺寸是本项目取值。

| 官方资料 | 取舍和落实 |
| --- | --- |
| Microsoft [Fluent 2 布局](https://fluent2.microsoft.design/layout) · [令牌](https://fluent2.microsoft.design/design-tokens) · [字体](https://fluent2.microsoft.design/typography) · [按钮](https://fluent2.microsoft.design/components/web/react/core/button/usage) | Windows 桌面表单最接近当前场景。用 4 px 基准表达亲疏，基础量映射到组件角色。每个窗口仅一个蓝色主操作，次操作用中性色，清除和恢复默认用低强调样式。 |
| Apple [HIG 布局](https://developer.apple.com/design/human-interface-guidelines/layout) | 保留标题、分段导航和内容的明确层级。用实际字体度量决定换行、纵排和滚动。检查最小尺寸、大字号、中文与英文混排。 |
| Google [Material 3 典型布局](https://m3.material.io/foundations/layout/canonical-examples/overview) · [官方实现](https://developer.android.com/develop/ui/compose/layouts/adaptive/canonical-layouts) · [窗口尺寸](https://developer.android.com/develop/ui/compose/layouts/adaptive/use-window-size-classes) | 按可用窗口宽度重排。单任务表单配辅助页面，日志可独立滚动。没有列表和选中详情的关系，无需强加双栏导航。借鉴 600、840 分界，以 Tk 逻辑像素实现。 |
| IBM [Carbon 间距](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview) | H/V 使用同一列基线和单位位置。密集日志由行距和颜色区分，组间距大于组内距。断点切换间距档位，保持尺度定义稳定。 |
| W3C [WCAG 2.2 文字](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) · [非文字](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) | 将网页标准用作桌面验收基线。正文、提示、状态及悬停与按下文字均至少 4.5:1，必要输入边界、焦点提示和进度差异至少 3:1。大字也按正文验收。禁用态单列，装饰边线不承担识别功能。 |
| Atlassian [间距变量](https://atlassian.design/foundations/spacing) | 借鉴 8 px 基准与分数档位的复用方式，统一引用项目间距变量。组件不再维护第二套数值表。 |
| Ant Design [24 栅格](https://ant.design/components/grid) | 用 24/24 表示整行，12+12 表示等分参数组，8+8+8 表示分段导航。由 Tk 的 uniform、weight 与跨列实现等价比例，标签和单位按内容测量。 |

## 页面决策

- **生成设置**。先选择原生文件或 PNG 目录，再核对输出位置，最后调整延时和字号。两种输入入口同等突出，拖入只选择来源。路径末端优先展示文件名，保留原生编辑和横向滚动。唯一的主操作是生成 GIF。
- **角度筛选**。最小值与最大值的列在 H/V 两行对齐。保留“留空不限制”的提示。切到设置或日志后，用户仍能通过标签上的“已设”或“检查”识别隐藏条件。
- **运行日志**。将可用高度分给日志，自动跟随末尾时显示完整行。成功和失败有文字标记。处理中锁定输入，保留切页、复制日志和取消。窄窗口无需横向滚动阅读日志。
- **导出 PPT**。标题、页脚、导出范围和保存位置按填写顺序排列，错误文字靠近操作区。弹窗滚动时操作区保持可见。关闭后回到原任务，不清空结果。

## 令牌与布局

[design_tokens.py](vrlab2gif/design_tokens.py) 是运行时唯一数值来源。改变公共值时同步更新本表和相应检查。尺寸经 `appearance.px` 一次换算。Tk 字体使用 pt，由系统缩放。坐标运算中的抗锯齿采样、像素边界和比例不属于间距。

| 令牌 | 规则 |
| --- | --- |
| `Type` | Windows 优先 Microsoft YaHei UI，依次回退 Segoe UI、Noto Sans CJK SC、Tk 默认字体。标题 17 pt 粗，分区 11 pt 粗，正文 10 pt，提示 9 pt，版权 8 pt。保持 GIF 水印和导出的幻灯片字体独立。 |
| `PALETTES` | dark / light 各自声明窗口、表面、正文、辅助文字、主按钮三态、输入、选择、滚动条、进度、成功、错误和禁用色。主题动画沿用两端插值，文字及图形引用角色。 |
| `Space` | 主尺度 4、8、12、16、20、24。2、6、10 用于紧凑控件内边距、状态行和光学校正。 |
| `Grid` | 24 栅格。桌面内容最大宽 960，页面外边距按宽度为 12、16、24。参数组间距 12。高窗口收拢表单和操作区，日志使用剩余高度。 |
| `Radius` / `Shadow` | 卡片 16，按钮和拖入区 10，输入 9，分段轨道 11、滑块 8。卡片阴影向下偏移 2，使用主题阴影色，无模糊。 |
| `Size` | 默认 700×450，最小 360×360。主题开关 132×34，导航高 36，常规按钮最小高 36，输入最小高 32，进度条高 6。字体增加时按实际请求扩展。 |
| `Breakpoint` | 依据客户区宽度和实际控件可用空间决定重排，不依赖显示器类型。 |

颜色按使用场景选择，两个主题都要定义同名角色。修改颜色时对照 [ui_checks.py](tools/ui_checks.py) 的 `contrast_report`，为新增前景与背景组合补充阈值。

| 场景 | 文字或指示色 | 背景 |
| --- | --- | --- |
| 标题与表单 | `text`、`secondary` | `background`、`surface` |
| 输入、焦点、文字选区 | `text`、`entry_border`、`accent`、`on_primary` | `entry`、`selection` |
| 生成与导出 | `on_primary` | `primary` → `primary_hover` → `primary_pressed` |
| 次操作、禁用 | `text`、`disabled_text` | `button` → `button_hover` → `button_pressed`、`disabled_surface` |
| 当前页和主题 | `text`、`secondary`、`accent` 描边 | `selected`、`track` |
| 运行反馈 | `success`、`error`、`progress` | `surface`、`trough` |

| 逻辑宽度 | 布局与交互 |
| --- | --- |
| 360–599 | 路径输入和浏览操作分行，参数纵排。一般将次操作和主操作分行。高度低于 440 时缩短主按钮文字并合为一排，给表单留出滚动空间。空间不足时隐藏重复版本号，缩短筛选标签并保留“已设”或“检查”。 |
| 600–839 | 路径标签与输入、按钮同行。参数在可用宽度足够时等分。保留默认窗口紧凑性。 |
| ≥840 | 放宽外边距，限制内容行长，保留一致的标签列和右边界。 |

- 窄窗口高度达到 720、其余窗口高度达到 540 时增加卡片内边距。切页后导航纵坐标保持不变。参数组内部宽度小于 540 时改为纵排。
- 路径用原生单行可水平滚动输入框，说明和错误自动换行。长路径错误在状态区显示摘要，完整诊断保留在日志中。禁止压扁字体或裁掉单位。小高度时仅中间内容滚动，Tab 聚焦后将控件带入视野。
- 深浅主题都要辨认默认、悬停、按下、焦点、禁用、拖入和选中态。异常同时显示文字，筛选在其他页面仍要可见。保留 Ctrl+Tab、Ctrl+Enter、Esc 和系统减少动态效果设置。
- 导出 PPT 对话框按父窗口和工作区约束尺寸。保存路径与更改按钮可用，错误提示可见，恢复默认、取消、导出始终可达。

## 开发与视觉验收

1. 改页面前先读本规范、运行时令牌和 [SKILL.md](.agents/skills/vrlab2gif-ui/SKILL.md)。确定任务、主操作和状态，复用角色。新页面要注册截图场景。
2. 在带交互桌面的 Windows 上安装 `requirements.txt`，从仓库根目录运行 `python tools/review_ui.py`。使用真实 Tk 客户区和合成测试数据，不调用 Ansys 或写入用户输出。
3. 桌面 1200×760、平板 768×900、手机 390×844 均覆盖深浅主题、设置、筛选、日志、PPT。补查默认、断点两侧、最窄窗口、缩放、拖放、注册提示、处理中和无效输入。平板和手机指 Windows 窗口等效尺寸，不能据此宣称支持移动系统。
4. 每次执行都在 `.test-design/<时间戳>/` 生成 `index.html`、`report.json` 与原始 PNG。自动规则核对请求与实测尺寸、页面可见性、越界、重叠、对齐、文本和对比度，发现问题会以非零状态退出。按 [项目技能](.agents/skills/vrlab2gif-ui/SKILL.md) 打开每组截图复查留白、焦点、分组、阅读顺序和主题层级。由 Codex 逐项修复源代码，再跑同一矩阵并复看。保留失败记录，禁止改图或降低门槛来通过。
5. 执行 `python -m unittest discover -s tests`、`python main.py --smoke-test`。交付时列出截图和报告、修复点及未覆盖的环境。缺失 GUI、空白截图或尺寸被系统改写均算验证未完成。

如果 PowerShell 找不到 `python`，可沿用 [build.ps1](build.ps1) 的查找顺序，优先使用项目虚拟环境，或指定已安装依赖的解释器。本机验证使用的命令如下。

```powershell
$python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
& $python tools/review_ui.py
& $python -m unittest discover -s tests
& $python main.py --smoke-test
```
