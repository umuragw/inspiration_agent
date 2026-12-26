# 绘图模板的来源与修改说明

来自 wxwsir 的 [DeepLearningDrawingTemplate](https://github.com/wxwsir/DeepLearningDrawingTemplate/tree/b1f4cc945ad44b6259798db2ef3afd0b3bbaac0f)，按上游 [Apache 2.0](LICENSE) 许可保留来源。模板中参考的论文图、标识与其他第三方内容仍归各权利人所有。使用时请核对原论文和许可。

本项目从三个文件的 115 页中选取 95 组图形。去掉 9 页封面或章节页、3 页杂项与色板、7 页跨文件重复图，以及和现有图库重复的 BLIP 图。保留默认页边界外的绘图区，去除同页原图对照和页眉，裁切白边，压缩为 WebP。原文件可在上游固定版本中获取。

| 文件 | 编号 | 收录 |
| --- | --- | ---: |
| 大模型绘图模板.pptx | tpl-llm | 37 |
| 机器学习深度学习绘图模板.pptx | tpl-ml | 49 |
| 注意力机制.pptx | tpl-att | 9 |

previews.zip 中每项的数字后缀为从 1 起算的原始页码。配套 JSON 由组合内形状坐标、可见文字和预设几何类型生成，坐标相对裁切后的图。目录记录页码、来源链接、类别、关键词和每张图的 SHA-256。运行时无需打开原始 PPTX 或其中的嵌入对象。
