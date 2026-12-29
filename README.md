# Inspiration Agent

Inspiration Agent 用于检索计算机科学论文中的模型结构图、方法框架图和流程图，支持浏览图库、限定发表年份和查看匹配依据。

## 启动

Windows 已安装 Python 3.12 时，克隆后双击 `start.bat`。首次启动会创建虚拟环境、安装依赖并从两个上游仓库下载约 410 MB 图片。等待浏览器打开 [本地页面](http://127.0.0.1:8765/)。关闭运行窗口可停止服务。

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

## 前端开发

检索页使用 React、TypeScript 和 [BoardUI](https://github.com/BoardUI/boardui)。所用组件和主题位于 [frontend/boardui](frontend/boardui/README.md)，沿用 [MIT 许可](frontend/boardui/LICENSE)。日常启动使用打包好的本地静态文件，无需安装 Node.js 或另启前端服务。

修改前端源码后，在项目根目录用 Node.js 24 和 pnpm 11 重新构建。构建命令先做类型检查，再用 Vite 更新 `static/main.js` 和 `static/style.css`。

```powershell
cd frontend
pnpm install --frozen-lockfile --ignore-scripts
pnpm run build
```

## 使用方式

1. 选择模型结构图、方法框架图或流程图，上传代码、Word 或 PDF，或粘贴文本。代码只做静态解析，不会执行。上传上限 24 MB，正文上限 60 万字符。扫描件请先转成可读文本。可填写图号来聚焦正文中的方法描述。
2. 可按来源及发表年份筛选。年份支持不限、指定年份、闭区间。没有发表年份的模板仅在不限年份时显示。调整筛选条件只刷新图库，点击检索后才分析资料。
3. 默认开启深度分析。先获取模型列表并选定文本分析模型。关闭后使用本地检索。示例按钮只做本地分析。检索时查看实时进度和耗时，完成后可查看匹配依据、放大配图或打开论文链接。图库可切换网格与列表，原图预览支持左右方向键切换及 Esc 关闭。

检索综合使用论文标题、标签、图内 OCR、方法摘要、模块功能、语义向量和图形区域的连接估计。先按发表年份、来源和图类型限定候选，再计算相对得分。返回至多 6 张。图中连接由图像处理估计，请以论文原文为准。

## 三种检索规则

选择图类型后，正文段落筛选、模型提问、检索词与候选排序都会随之改变。切换图类型只刷新图库，点击检索才提交资料。不同类型的结果分别保存，旧记录可查看，更新算法后首次检索会重新计算。

| 类型 | 专项评分权重（合计 100） |
| --- | --- |
| 模型结构图 | 拓扑 30、模块 25、特征传递与融合 15、架构 10、布局 10、创新 5、任务 5 |
| 方法框架图 | 方法 25、创新 20、任务 15、阶段 15、协作 10、布局 10、拓扑 5 |
| 流程图 | 顺序 25、分支与反馈 20、阶段 15、数据流 15、操作 10、布局 10、任务 5 |

[排序代码](ranking.py) 将专项评分与关键词、语义、任务及研究对象的基础相关度按 65% 和 35% 混合。缺少可比较的结构特征时参考基础相关度，连线较少时降低其影响。跨任务的弱匹配会降权，流程图的文字排列与步骤顺序一致时会加权。各项权重是初始设置，分数仅用于相对排序。

候选端使用标题、标签、已有 OCR 文字及坐标、检测出的区域和连线。流程图根据版面横纵方向估算文字顺序，无法据此确认箭头方向、真实分支条件或循环。深度分析用于理解用户提交的材料，不逐张调用外部视觉模型。查看候选图大图可阅读完整推荐理由。

## 检索历史

点击页面右上角的「检索历史」即可查看上次的候选图、推荐理由和原始耗时，无需上传文件或填写密钥。可按文件名、候选论文标题、图类型和模型搜索，也可单条删除或清空记录。

浏览器在提交前计算文件内容或去除首尾空白的文本的 SHA-256 摘要。相同内容、格式、图号、图类型、来源、年份和分析设置会复用成功结果，不会再次上传资料。深度分析还会核对所选模型及服务标识。素材目录或检索代码更新后，重启服务并刷新页面会更新复用标识。点击「重新检索」可强制更新，深度分析可能再次产生费用。无候选图或失败的请求不会写入历史。

历史保存在当前浏览器、当前站点的本地存储中，保留最近 50 条不同检索结果。同一浏览器配置下的使用者可以看到文件名、检索条件、候选图信息及推荐理由，其中可能包含匹配词。记录不包含原始文件、粘贴全文、完整分析结果或 API Key。图片从本机素材库读取，素材被移除后可能无法显示。更换浏览器或地址不会同步历史，清除站点数据会删除记录。

## 模型与隐私

通过服务端环境变量 IA_MODEL_BASE_URL 或本地 .env.model-url 设置兼容 Chat Completions 的地址。深度分析会将筛选过的正文、代码片段和模块名发给所选服务，可能产生费用。请使用 HTTPS 和专用密钥。Windows 通过 DPAPI 保护浏览器 HttpOnly Cookie 内的密钥，有效期 24 小时，可随时清除。仅监听本机回环地址。

## 本机论文示例

可以在项目目录放置未跟踪的 `.env.demo.json`，将示例按钮切换为指定的本机 PDF。配置包含 file、sha256、task、method、innovation、evidence、note、modules 和 edges。modules 每项依次为名称、作用、分组、输入和输出，edges 每项为从零开始的源序号、目标序号和连线文字。可选的 steps 字段按模块名列出经人工核对的内部算子顺序。示例会读取 PDF，校验版本、模块原名及摘录，使用已核对的标注进行本地检索。仅示例按钮使用这些标注。上传文件独立解析。示例检索不调用外部模型，不提供 PDF 下载。请勿将私有论文或配置加入仓库。

## 素材与许可

索引 `library/catalog.json` 保存来源、图号或标识、论文链接、会议年份、文件路径与校验值。会议年份沿用上游标注，未逐篇核实录用状态。按图片内容归类。截至本次更新，从上游图库的论文元数据和图像中另选了 100 张配图，涵盖 NeurIPS 30 张、ICLR 19 张、AAAI 17 张、ICML 14 张、CVPR 12 张、ACL 8 张。

| 来源 | 收录 | 固定版本 |
| --- | ---: | --- |
| [topconf-paper-figure-gallery](https://github.com/qwdwqfwq/topconf-paper-figure-gallery) | 2,295 | 1b8e152 |
| [research-figure-library](https://github.com/RuntimeWarning/research-figure-library) | 172 | a928cde |
| [DeepLearningDrawingTemplate](https://github.com/wxwsir/DeepLearningDrawingTemplate) | 95 | b1f4cc9 |

共 2,562 张，含 868 张模型结构图、1,028 张方法框架图和 666 张流程图。入库时检查文件哈希和去白边后的感知哈希、差异哈希，去掉一对跨来源重复的 BLIP-2 图。不同裁切、配色或改版可能绕过近似检测。同一论文的不同图可能同时保留。

可在素材来源中选择「绘图模板」。项目附带从 PPTX 提取的绘图组合及原生区域数据，使用 `python library_tools.py --templates` 可单独恢复。来源版本、页码和修改说明见 [模板说明](library/templates/README.md)。

本项目原创代码采用 MIT 许可。论文图、元数据和第三方组件各自适用原许可，图片版权归相应作者或出版方。原图、OCR 缓存、缩略图和虚拟环境均不提交到 Git。发表或分发改编图前请核对授权并引用原论文。可在候选卡片打开论文链接。

## 进度接口与测试

GET /browse 和 POST /search 支持 year 或 year_from 与 year_to。两种方式互斥。检索参数 deep 默认值为 1，本地检索需传 0。深度分析需要在 /models 获取模型后指定 model。请求头 Accept 设为 application/x-ndjson 可接收 percent 和 stage，末行返回 result 或 error。elapsed_ms 为服务器处理时间，页面显示从提交至取得结果的总耗时。

运行 python -m unittest -v 可执行回归测试。运行 python library_tools.py --verify 核对图片完整性。运行 python ocr.py 可补齐本地图内文字缓存。
