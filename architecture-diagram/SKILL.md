---
name: architecture-diagram
description: 阅读代码仓库，画出可编辑的手绘风 Excalidraw 架构图（.excalidraw），使用团队统一的画图风格。当用户要画架构图、系统图、模块关系图、技术方案配图，或想看懂一个项目由哪些部分组成、请求怎么流转时使用，即使用户没提到 Excalidraw。
---

# 架构图

不要自己手写 Excalidraw JSON。手算坐标会让框重叠、文字溢出、箭头穿过别的框。
你只决定“画什么”：分几层、有哪些节点、谁调用谁。“画在哪、长什么样”交给脚本。

下面的路径都相对于本 skill 所在目录。脚本当黑盒用：不确定参数就先跑 `--help`，不需要读源码。

## 流程

1. 读仓库，理清组件和调用关系。读哪些文件、画多细、怎么分层，见 [references/drawing-rules.md](references/drawing-rules.md)。
2. 按 [references/spec-format.md](references/spec-format.md) 在用户的项目里写 `diagram.json`。
3. 生成：
   ```bash
   uv run scripts/build.py diagram.json -o architecture.excalidraw
   ```
   - 返回 `"ok": false`：按 `errors` 改 `diagram.json`。
   - `warnings` 不为空：逐条改 `diagram.json` 后重新生成，直到为空。
4. 渲染一张 PNG，打开自己看一遍：
   ```bash
   uv run scripts/render.py architecture.excalidraw -o /tmp/architecture-check.png
   ```
   按 drawing-rules.md 最后的“交付前自查”检查，有问题回到第 2 步。
   这张 PNG 只用来查布局，线条和字体不是手绘效果，不要交给用户。
5. 只交付 `architecture.excalidraw`，告诉用户拖进 excalidraw.com 打开就是手绘效果，也能继续编辑。

没有 `uv` 时：`build.py` 只用标准库，可以直接 `python3 scripts/build.py ...`；`render.py` 需要先 `pip install pillow`。

## 风格

颜色、形状、字号都在 `assets/theme.json` 里，`build.py` 自动套用，同一份 `diagram.json` 每次生成的结果完全一样。
不要在 `diagram.json` 里写颜色或坐标。用户要换风格时，复制一份主题文件改好，用 `--theme` 指过去。
