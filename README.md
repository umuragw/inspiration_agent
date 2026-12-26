# Inspiration Agent

在本机按模型结构图、方法框架图或流程图检索相关论文配图。选取候选图中的已有模块，预览并下载一页可编辑的 PowerPoint。无需 API 密钥。

## 启动

Windows 已安装 Python 3.12 时，克隆后双击 `start.bat`。首次启动会创建虚拟环境、安装依赖并从两个上游仓库下载约 392 MB 图片。等待浏览器打开 [本地页面](http://127.0.0.1:8765/)。关闭运行窗口可停止服务。

也可以手动安装。以下命令使用 Windows PowerShell，其他系统将虚拟环境中的 Python 路径换成 `.venv/bin/python`。

```powershell
git clone https://github.com/umuragw/inspiration_agent.git
cd inspiration_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe library_tools.py
.\.venv\Scripts\python.exe model_setup.py
.\.venv\Scripts\python.exe semantic.py
.\.venv\Scripts\python.exe vision.py
.\.venv\Scripts\python.exe app.py
```

下载中断时重新运行 `library_tools.py`，已有文件按 SHA-256 校验并跳过。可加 `--limit 20` 试用小库，或用 `--verify` 仅校验。补充素材后重启服务。

## 检索与生成

1. 选择模型结构图、方法框架图或流程图，再选择上传代码、上传文档或粘贴文本。支持 Python、C++、JS、配置等 UTF-8 文件，文档支持 Word（DOC、DOCX）与 PDF。表单上限 24 MB。可点击「试用示例」体验。
2. 检查方法、模块作用和候选理由。可选择部分或全部候选图，再点击「生成单页 PPT」。程序在选择的素材中挑选有文字的原图区域，未采用的参考图会列在预览下方。可用模块不足时会提示增加候选图。
3. 预览页可查看原图局部、原标签和目标名称。下拉框允许更换已有模块，选择其他节点占用的区域会交换两者。每个模块都有可追溯的原图坐标。
4. 点击「导出可编辑 PPTX」。始终生成一页 16:9 幻灯片，文字、形状和线段都是原生 PowerPoint 对象。备注记录出处和原图位置。预览和导出共用一份排版数据，字体和圆角在不同软件中可能略有差异。

## 本地分析与适用范围

- model_setup.py 下载带摘要校验的多语言 MiniLM 量化模型（约 135 MB）。semantic.py 索引标题和标签，vision.py 索引图形区域、边缘分布和连线证据。启动脚本会尝试补全这些文件。没有语义模型时使用词项匹配和已有结构证据。补充素材后重新运行 vision.py 并重启服务。
- 深度分析适用于 Windows x64。激活项目环境，运行 python language_setup.py 下载经校验的 Qwen3-1.7B Q4 和 llama.cpp（约 1.14 GB），随后重启应用。推理子进程仅监听本机，使用 CPU，完成即退出。未安装、取消勾选或推理失败时退回静态分析与原文摘录。页面显示实际使用的分析方式。
- PDF 读取所有可读页，Word 提取正文和表格，按参考文献标题截去文献列表。长文按段选择方法和贡献的证据供模型归纳。语言模型的模块名必须在输入中出现。创新点、功能及边关系仍可能误判，请核对原文。扫描件、加密文件需先转换为可读文本。
- Python 静态分析跟踪最后一个 forward 的常见调用、参数与变量依赖，结合类定义识别作用。复杂控制流、动态索引、重复调用及非 Python 代码可能不能精确解析。程序不运行上传代码或 Office 宏。
- 检索融合语义、词项、OCR 文本、任务和拓扑统计。基于框体边缘和间隙内线段估计候选图连接，以节点规模、分支、端点和孤立比例比较拓扑。DOCX 和 PDF 中检测到可用插图时还会比较边缘分布、横纵线密度和布局。分数供相对排序。图中曲线、重叠、双栏和箭头方向可能误判。
- 生成时提取候选模块的比例、圆角和颜色，转为可编辑矩形或圆角矩形。复杂纹理和子图无法完整还原。用输入资料确定目标名称和连线，不确定的连接可能缺失。单页最多 24 个节点，当前不支持循环，密集图可能需要在 PowerPoint 中调整。
- 首次按需识别 OCR 并缓存在本机。运行 python ocr.py 后重启可让更多图内文字参与搜索。分析结果保存在本机进程内，保留最近 32 次检索，下载一小时内有效。深度推理、原图、素材索引均在本机使用。

## 素材与许可

索引 `library/catalog.json` 保存来源、图号或标识、论文链接、会议年份、文件路径与校验值。会议年份沿用上游标注，未逐篇核实录用状态。仅选截至 2026 年的结构图、方法框架和处理流程。

| 来源 | 收录 | 固定版本 |
| --- | ---: | --- |
| [topconf-paper-figure-gallery](https://github.com/qwdwqfwq/topconf-paper-figure-gallery) | 2,195 | 1b8e152 |
| [research-figure-library](https://github.com/RuntimeWarning/research-figure-library) | 172 | a928cde |

共 2,367 张，含 784 张模型结构图、967 张方法框架图和 616 张流程图。入库时检查文件哈希和去白边后的感知哈希、差异哈希，去掉一对跨来源重复的 BLIP-2 图。不同裁切、配色或改版可能绕过近似检测。同一论文的不同图可能同时保留。

本项目原创代码采用 MIT 许可。论文图、元数据和第三方组件各自适用原许可，图片版权归相应作者或出版方。原图、OCR 缓存、缩略图和虚拟环境均不提交到 Git。发表或分发改编图前请核对授权并引用原论文。可在卡片和编辑页打开论文链接。

## 测试

在安装依赖的环境执行 `python -m unittest -v`。应用仅监听本机回环地址，适合个人工作站使用。
