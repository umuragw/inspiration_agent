# Inspiration Agent

在本机按模型结构图、方法框架图或流程图检索相关论文配图。可用原图的模块改字、重排并预览。无需 API 密钥。

## 启动

Windows 已安装 Python 3.12 时，克隆后双击 `start.bat`。首次启动会创建虚拟环境、安装依赖并从两个上游仓库下载约 392 MB 图片。等待浏览器打开 [本地页面](http://127.0.0.1:8765/)。关闭运行窗口可停止服务。

也可以手动安装。以下命令使用 Windows PowerShell，其他系统将虚拟环境中的 Python 路径换成 `.venv/bin/python`。

```powershell
git clone https://github.com/umuragw/inspiration_agent.git
cd inspiration_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe library_tools.py
.\.venv\Scripts\python.exe app.py
```

下载中断时重新运行 `library_tools.py`，已有文件按 SHA-256 校验并跳过。可加 `--limit 20` 试用小库，或用 `--verify` 仅校验。补充素材后重启服务。

## 从资料到图

1. 先选择「模型结构图」「方法框架图」或「流程图」，再选一种检索方式。上传代码支持 PY、CPP、H、CU、JS、TS、TXT、MD、TEX、JSON、YAML 和 YML。上传文档支持 Word（DOCX、常见 Word 97–2003 DOC）和 PDF。粘贴文本支持模型代码、论文段落或关键词。每次只提交当前方式的资料，表单限制为 24 MB。服务仅在本机静态读取，不执行上传的代码或宏，也不持久保存上传的文件。Word 读取正文及表格，最多 14 万字符。加密文档或纯图片文档请改用粘贴文本。
2. 查看最多六个候选图和各自的匹配依据。可按会议、结构图、方法框架或流程图筛选。检索根据中英文术语、标识符、标题、标签和已有 OCR 文本排序，稀有词和模块重合会提高排名。匹配词仅供判断参考价值，不保证拓扑相同。没有相关词时会显示空结果。
3. 检查解析的路径。支持最后一个 Python `forward` 中常见的 `self.xxx(...)`、嵌套调用、赋值和跳连。函数式算子作为依赖传递，不单独绘制。动态分支、循环、重复调用、解包、多个模型以及复杂表达式需要人工核对。论文读取前 24 页文本，扫描件需粘贴方法段。论文没有明确箭头路径时，请在「模块连接路径」中填入实际连接，手填优先。每行一条路径，同名节点合并。

```text
Encoder → Attention → Decoder
Encoder → Decoder
```

4. 选图后点击原图中的文字或右侧输入框修改。「匹配模块名」按名称提示替换，漏识别时可手动拖框覆盖文字。OCR 采用本地 RapidOCR，首开时识别并缓存。若要提前识别全部图，关闭服务，运行 `python ocr.py` 后重启。批处理较慢，可中断续跑。
5. 若要重组，点击「框选模块」，按提示逐个框选原图中的完整模块，避开外部连线。单一文字选区默认替换为对应节点名，可取消勾选。点击节点名可以重选。所有节点都映射后点击「按路径重组」。程序只排布原图裁片并按输入画连接，缺少裁片会提示补选。当前支持有向无环图。
6. 改动只在当前预览中生效。改字采用局部背景色遮盖，公式、旋转文字、复杂底色和多行标签可能需要手调。切换参考图或刷新会丢弃编辑。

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
