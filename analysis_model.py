"""Static extraction only. Uploaded code is never imported or executed."""
import ast
import re
import textwrap
from collections import Counter
from math import log

ALIASES = {
    "unet": "u-net|unet|u型网络|u形网络|unet3d|unet2d|swinunet",
    "resnet": "resnet|resnet18|resnet34|resnet50|resnet101|resnet152",
    "residual": "residual|resblock|残差|shortcut|basicblock|bottleneck",
    "segmentation": "segmentation|segment|segformer|deeplab|分割|seg|maskrcnn|unet|swinunet|mask2former",
    "detection": "目标检测|物体检测|detection|detector|detr|fasterrcnn|yolo|detect|fcos",
    "attention": "attention|attn|注意力|multiheadattention|selfattention|crossattention|mha",
    "crossattention": "crossattention|cross-attention|交叉注意力|crossattn",
    "transformer": "transformer|transformerencoder|transformerdecoder|vit|swin|变换器|swintransformer|多头注意力",
    "vit": "vit|visiontransformer|视觉变换器|视觉transformer",
    "convolution": "conv|cnn|conv2d|conv3d|convolutional|convolution|卷积|conv1d",
    "encoder": "encoder|编码器|enc|encode|transformerencoder",
    "decoder": "decoder|解码器|dec|decode|transformerdecoder",
    "fusion": "fusion|fuse|融合|concat|concatenate",
    "diffusion": "diffusion|扩散|ddpm|ddim|denoiserdiffusion|latentdiffusion",
    "graph": "graph|gcn|gnn|图神经|图卷积|gat|graphsage|gcnconv|gatconv",
    "multimodal": "multimodal|multi-modal|多模态|图文|visionlanguage|clip|llava",
    "language": "language|语言|llm|llms|llama|bert",
    "forecasting": "预测|forecast|forecasting|时序|时间序列|timeseries",
    "temporal": "时空|temporal|spatiotemporal|时序",
    "recurrent": "rnn|gru|lstm|循环神经网络|recurrent|convlstm",
    "pointcloud": "pointcloud|pointnet|点云",
    "medical": "医学|医疗|medical|器官|肿瘤",
    "contrastive": "对比学习|contrastive|simclr|moco",
    "depth": "深度估计|depth|单目",
    "deblurring": "deblurring|去模糊",
    "superresolution": "超分辨|super-resolution|superresolution|srgan|esrgan",
    "reinforcement": "强化学习|reinforcement|rl",
    "skip": "跳跃连接|跳连|skip|shortcut",
    "moe": "moe|混合专家|mixtureofexperts",
    "video": "视频|video|videos",
    "distillation": "蒸馏|distillation|distill",
    "retrieval": "检索|retrieval|rag",
    "pyramid": "金字塔|fpn|pyramid",
    "backbone": "骨干|backbone",
    "head": "预测头|head|输出头",
    "pooling": "pool|maxpool2d|avgpool2d|pooling|池化",
    "linear": "linear|fc|全连接",
    "upsample": "upsample|上采样|convtranspose2d|upsampling",
    "downsample": "downsample|下采样|downsampling",
}
STOP = set("""the for and are from our this with using that their into model models module modules network networks neural learning deep image images method based class self forward torch import def return super init none batch size input output data function encoderlayer layer layers true false relu channels in_channels out_channels init batchnorm2d all can has have via new was more than use used such these which also fig figure training features feature architecture framework approach paper proposed different only each after before between through section where task tasks performance results both other first two its without out one set here standard high state over while same end""".split())
STOP.update("net res block blocks name none here which each when few but may design show results method methods effectively well datasets input output target provide can state through performance previous recent use applied learns between especially existing under perform architecture proposed develop tasks shows paper improve achieves presents without both under across low high based improve effective approach algorithm learning study accuracy conference".split())
GROUPS = {key: val.split("|") for key, val in ALIASES.items()}


def terms(text):
    words = re.findall(r"[a-zA-Z][a-zA-Z0-9_-]*", text)
    chunks = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    tokens = {s.lower().replace("_", "").replace("-", "") for s in words}
    tokens.update(s.lower() for s in re.findall(r"[A-Za-z][A-Za-z0-9]*", chunks))
    lower = text.lower()
    for name, variants in GROUPS.items():
        if any(v.replace("-", "") in tokens if v.isascii() else v in lower for v in variants):
            tokens.add(name)
    if re.search(r"time[- ]series", lower):
        tokens.add("forecasting")
    if "point cloud" in lower:
        tokens.add("pointcloud")
    return {s for s in tokens if len(s) >= 3 and s not in STOP}


def trace_forward(source):
    try:
        tree = ast.parse(textwrap.dedent(source))
    except (ValueError, SyntaxError, RecursionError):
        return [], [], ""
    methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "forward"]
    if not methods:
        return [], [], ""
    method = methods[-1]
    if any(isinstance(n, (ast.If, ast.IfExp, ast.For, ast.While, ast.Try, ast.Match, ast.comprehension)) for n in ast.walk(method)):
        return [], [], "forward 含分支或循环，请按实际路径填写连接。"
    nodes, edges, env = [], [], {}
    def visit(expr):
        if isinstance(expr, ast.Name):
            return env.get(expr.id, set())
        if isinstance(expr, ast.Call):
            deps = set()
            for arg in [*expr.args, *(k.value for k in expr.keywords)]:
                deps |= visit(arg)
            fn = expr.func
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "self":
                name = fn.attr
                if name in nodes:
                    return deps | {name}
                nodes.append(name)
                edges.extend([d, name] for d in nodes if d in deps and d != name)
                return {name}
            return deps | visit(fn)
        return set().union(*(visit(n) for n in ast.iter_child_nodes(expr)))
    for stmt in method.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            if stmt.value is None:
                continue
            deps = visit(stmt.value)
            for target in stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]:
                if isinstance(target, ast.Name):
                    env[target.id] = deps | (env.get(target.id, set()) if isinstance(stmt, ast.AugAssign) else set())
                else:
                    return [], [], "存在解包或索引赋值，请手动确认连接。"
        elif isinstance(stmt, ast.Return) and stmt.value:
            visit(stmt.value)
            break
        elif isinstance(stmt, ast.Expr):
            visit(stmt.value)
    calls = [n.func.attr for n in ast.walk(method) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "self"]
    if len(set(calls)) < len(calls):
        return [], [], "存在重复调用，请手动区分各次调用。"
    return nodes, edges, "从最后一个 forward 的 self 调用和变量依赖提取，请核对。" if nodes else ""


def parse_flow(text):
    nodes, edges = [], []
    for line in text.splitlines():
        if not re.search("->|→|=>", line):
            continue
        parts = [s.strip() for s in re.split(r"->|→|=>", line)]
        if not all(re.fullmatch(r"[\w./ +()-]{1,55}", s) for s in parts):
            continue
        for s in parts:
            if s not in nodes:
                nodes.append(s)
        for a, b in zip(parts, parts[1:]):
            if a != b and [a, b] not in edges:
                edges.append([a, b])
    return nodes, edges


def analyze(source, flow=""):
    if flow.strip():
        nodes, edges = parse_flow(flow)
        if not edges or any(not parse_flow(line)[1] for line in flow.splitlines() if line.strip()):
            raise ValueError("请用 A → B → C 描述连接，每行一条路径。")
        note = "使用你确认的连接。"
    else:
        nodes, edges, note = trace_forward(source) if "forward" in source else ([], [], "")
        if not nodes and not note:
            nodes, edges = parse_flow(source)
            if edges:
                note = "已提取箭头路径，请核对。"
    if len(nodes) > 60:
        raise ValueError("节点超过 60 个，请在路径栏指定要展示的主干。")
    return dict(nodes=nodes, edges=edges, note=note or "未识别到明确的连接。可直接改字，重组前请填写路径。")


class Search:
    def __init__(self, rows, labels=None):
        self.docs = []
        counts = Counter()
        for item in rows:
            title = terms(item["title"] + " " + " ".join(item["tags"]))
            ocr = terms((labels or {}).get(item["id"], ""))
            self.docs.append((item, title, ocr))
            counts.update(title | ocr)
        self.idf = {k: log((len(rows)+1)/(v+1))+1 for k,v in counts.items()}

    def search(self, source, graph, venue="", pattern="", limit=6):
        query = terms(source[:50000])
        main = terms(source[:1600] + " " + " ".join(graph['nodes']))
        node_terms = {n: terms(n) for n in graph["nodes"]}
        if len(source) > 3500:
            query = main | (query & set(GROUPS))
        def weight(t):
            return self.idf.get(t, 1) * (1.35 if t in main else 1) * (1.25 if t in GROUPS else 1)
        ranked = []
        for row, title, ocr in self.docs:
            if venue and row['venue'] != venue or pattern and row['pattern'] != pattern:
                continue
            hits = (query | main) & title
            extra = ((query | main) & ocr) - hits
            if not hits and not extra:
                continue
            score = (sum(weight(t) for t in hits) + .55 * sum(weight(t) for t in extra)) / (len(title)+4)**.23
            shared = [n for n, keys in node_terms.items() if keys & (title | ocr)]
            score *= 1 + .12 * min(len(shared), 5)
            if row['pattern'] == 'architecture':
                score *= 1.18
            reasons = []
            if shared:
                reasons.append("对应输入模块 " + "、".join(shared[:4]))
            for active, label in [(hits, "标题或标签"), (extra, "图内文字")]:
                if active:
                    best = sorted(active, key=lambda t:(-weight(t), t))[:5]
                    reasons.append(f"{label}匹配 " + "、".join(best))
            ranked.append((score, dict(row, reasons=reasons)))
        ranked.sort(key=lambda p:-p[0])
        return [r for score, r in ranked[:limit] if score >= .32 * ranked[0][0]]
