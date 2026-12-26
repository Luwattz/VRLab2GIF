---
name: vrlab2gif-ui
description: 新增、修改或审查 VRLab2GIF 的 Tkinter 页面、主题、窗口、控件或布局相关文案时使用。读取设计规范，渲染桌面、平板和手机宽度，检查截图并修复视觉问题。
---

# VRLab2GIF 界面工作流

1. 以本技能目录向上三级为项目根。动手前读 [DESIGN.md](../../../DESIGN.md) 和 [design_tokens.py](../../../vrlab2gif/design_tokens.py)，检查受影响控件的主操作、可见状态及布局约束。使用现有 Tk 界面。
2. 通过令牌和实际字体度量调整布局。保留拖放、任务数据、键盘焦点和主题切换。为新窗口或页面在 [review_ui.py](../../../tools/review_ui.py) 增加真实渲染场景。只用虚构路径和测试状态。
3. 在 Windows 仓库根目录用安装了 requirements.txt 的 Python 运行 `python tools/review_ui.py`。打开本轮 .test-design 下的报告与截图，逐组查看三档宽度、两个主题和改动涉及的状态。核实窗口实测尺寸，留意字号、列对齐、主次层级、空白、裁切、长路径、滚动和焦点。不能用已有文档图片替代本轮截图。
4. 自动检查失败或目视有问题时，定位组件或令牌，直接修改源代码。重跑矩阵，对照前后截图，直到两项均通过。有环境阻塞时保留失败证据并报告未验项，禁止把尺寸不符或空白截图当作通过。
5. 运行 `python -m unittest discover -s tests` 和 `python main.py --smoke-test`。总结修复点、实测尺寸、报告路径和限制。明确区分 Windows 窗口模拟与移动设备实测。
