# VRLab2GIF 界面改动

新增、修改或审查任何窗口、页面、弹窗、主题、控件或影响布局的文案前，先读 [DESIGN.md](DESIGN.md)、[项目技能](.agents/skills/vrlab2gif-ui/SKILL.md) 和 [运行时令牌](vrlab2gif/design_tokens.py)，按 `$vrlab2gif-ui` 执行。若技能未自动加载，直接读取上述文件。

每次改动后运行 `python tools/review_ui.py`，逐张查看桌面、平板、手机宽度的真实窗口截图。发现错位、裁切、间距或层级问题，直接修改源文件并重跑，直至自动检查与目视复查均通过。新增界面同时补充渲染场景。报告结果、证据路径和未验证项。纯编码、COM 或 PPT 文件格式变更且不影响应用界面时无需跑截图矩阵。
