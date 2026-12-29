"""Type-specific ranking from query evidence, catalog text, OCR and measured geometry."""

from collections import Counter
import re

from analysis_model import matches, terms
from progress import report
import semantic
import vision

WEIGHTS = {
    'architecture': dict(topology=30, modules=25, fusion=15, family=10, layout=10, innovation=5, task=5),
    'framework': dict(method=25, innovation=20, task=15, stages=15, cooperation=10, layout=10, topology=5),
    'pipeline': dict(order=25, control=20, stages=15, flow=15, operations=10, layout=10, task=5),
}
FOCUS = {
    'architecture': (
        '网络拓扑、模块功能与特征融合',
        'encoder decoder backbone attention skip connection feature fusion',
    ),
    'framework': (
        '研究机制、创新点与阶段协作',
        'method contribution objective supervision training strategy and collaboration',
    ),
    'pipeline': (
        '步骤顺序、分支反馈与数据流向',
        'execution sequence preprocessing iterations decisions inputs and outputs',
    ),
}
FAMILY = set(
    'unet resnet transformer vit graph moe convolution recurrent diffusion backbone pyramid'.split()
)
FUSION = set('fusion skip residual parallel multiscale crossattention pyramid upsample downsample'.split())
MODULES = FAMILY | FUSION | set('encoder decoder attention linear head pooling'.split())
MECHANISMS = set(
    'domainadaptation alignment pseudo teacher student adversarial distillation contrastive reinforcement retrieval diffusion multimodal'.split()
)
# Related tasks share context, without adding a fixed bonus for any one topic.
FAMILIES = (
    {'denoising', 'restoration', 'deblurring', 'superresolution', 'enhancement'},
    {'detection', 'tracking', 'segmentation', 'depth'},
    {'classification', 'recognition'},
    {'retrieval', 'ranking'},
    {'translation', 'summarization', 'generation'},
    {'forecasting', 'prediction'},
)
TASKS = set.union(*FAMILIES)
MODALITIES = {
    'image': r'图像|图片|视觉|\b(?:images?|visual|vision|pixels?)\b',
    'video': r'视频|\bvideo',
    'audio': r'音频|语音|\b(?:speech|audio|acoustic)',
    'text': r'文本|语言|\b(?:text|language|llm)\b',
    'point cloud': r'点云|point.cloud',
    'graph': r'图神经|\bgraph\b',
    'time series': r'时间序列|时序|time.series',
}


def modalities(text):
    return {k for k, v in MODALITIES.items() if re.search(v, text, re.I)}


def subject_match(tasks, media, title, text):
    related = set().union(*(group for group in FAMILIES if tasks & group))
    shared = (tasks & title) or (related & title)
    domain = media & modalities(text)
    strength = 1 if tasks & title else 0.78 if shared else 0
    if media:
        strength = 0.62 * strength + 0.38 * bool(domain)
    return strength, sorted(shared | domain)


CONTROL = {'condition', 'iteration', 'parallel', 'feedback', 'fusion'}
STAGES = set(
    'pretraining finetuning preprocess inference prediction evaluation filtering refine training'.split()
)
OPERATIONS = (
    STAGES
    | MODULES
    | {'alignment', 'retrieval', 'denoising', 'classification', 'segmentation', 'detection'}
)
LABELS = dict(
    modules='模块线索',
    family='架构类型',
    fusion='特征传递',
    task='任务线索',
    method='方法机制',
    innovation='创新点相关词',
    stages='阶段线索',
    cooperation='协作线索',
    control='控制逻辑',
    flow='输入输出',
    operations='处理步骤',
)


def query_features(graph, evidence):
    nodes = ' '.join(graph['nodes'])
    functions = ' '.join(graph['functions'].values())
    facts = list(graph['facts'].values())
    phases = ' '.join(f.get('phase', '') for f in facts)
    transfers = ' '.join(t['label'] for t in graph['transfers'])
    io = ' '.join(f.get(k, '') for f in facts for k in ('input', 'output'))
    steps = ' '.join(s for f in facts for s in f.get('steps', []))
    method, innovation, task = graph['method'], graph['innovation'], graph['task']
    context = ' '.join((method, innovation, nodes, functions, steps, evidence[:1800]))
    tokens = terms(context)
    # Prefer the author's own mechanism to mentions of baselines in long documents.
    core = terms(' '.join((method, innovation, nodes, functions, steps))) or tokens
    subject = task or evidence.split('\n', 1)[0][:220]
    tasks = (terms(subject) & TASKS) or (terms(evidence[:400]) & TASKS)
    roles = terms(nodes + ' ' + functions + ' ' + steps)
    cues = {
        'modules': roles | (tokens & MODULES),
        'family': tokens & FAMILY,
        'fusion': (tokens & FUSION) | terms(transfers),
        'task': tasks,
        'method': (core & MECHANISMS) | terms(method),
        'innovation': terms(innovation),
        'cooperation': terms(nodes + ' ' + transfers) | (core & MECHANISMS),
        'stages': terms(phases) | (core & STAGES),
        'control': core & CONTROL,
        'operations': roles | (tokens & OPERATIONS),
        'flow': terms(io + ' ' + transfers),
    }
    focus = {
        'architecture': [nodes, functions, steps, transfers, method],
        'framework': [method, innovation, task, phases, functions],
        'pipeline': [steps, nodes, phases, io, transfers, method],
    }[graph['pattern']]
    order = [(terms(a), terms(b)) for a, b in graph['edges']]
    if graph['pattern'] == 'pipeline' and not order:
        # Recognize explicitly enumerated steps in prose. A plain list does not imply order.
        segments = re.split(
            r'首先|然后|随后|接着|最后|\b(?:first|then|next|finally)\b', evidence[:1800], flags=re.I
        )[1:]
        actions = [terms(re.split(r'[。；.!?\n]', s)[0][:105]) & OPERATIONS for s in segments]
        order.extend(zip(actions, actions[1:]))
    for f in facts:
        ops = f.get('steps', [])
        order.extend((terms(a), terms(b)) for a, b in zip(ops, ops[1:]))
    order = [(a - b, b - a) for a, b in order if a - b and b - a]
    return cues, [s[:450] for s in focus if s.strip()] + [evidence[:500]], order


def ordered_labels(pairs, labels, layout):
    """OCR reading order is a proxy only. Ignore labels sharing the same position."""
    axis = 1 if layout == '纵向' else 0
    positions = {}
    for line in labels:
        center = (line[axis] + line[axis + 2]) / 2
        for word in terms(line[4]):
            positions.setdefault(word, []).append(center)
    agree = compared = 0
    for a, b in pairs:
        left = [x for word in a for x in positions.get(word, ())]
        right = [x for word in b for x in positions.get(word, ())]
        if left and right and (max(left) < min(right) or max(right) < min(left)):
            compared += 1
            agree += max(left) < min(right)
    return agree, compared


def geometry(graph, meta, pattern, order, labels):
    scores, notes = {}, {}
    links = meta.get('links', [])
    topo = vision.graph_match(graph, meta)
    boxes = meta.get('boxes', [])
    if topo is not None:
        scores['topology'] = topo
        notes['topology'] = f'拓扑相似度 {topo:.2f}（估计）'
        if pattern == 'pipeline':
            scores['flow'] = topo
            notes['flow'] = f'连接结构相似度 {topo:.2f}（估计）'
    if graph['edges'] and boxes and links:
        # A linear chain should progress mainly along one axis. Parallel branches use both axes.
        def branching(edges):
            return any(max(Counter(p[i] for p in edges).values()) > 1 for i in (0, 1))

        split = branching(graph['edges'])
        horizontal = sum(abs(boxes[a][0] - boxes[b][0]) >= abs(boxes[a][1] - boxes[b][1]) for a, b in links)
        balance = 2 * min(horizontal, len(links) - horizontal) / len(links)
        scores['layout'] = balance if split else 1 - balance
        notes['layout'] = meta.get('layout', '') + '布局，检测到 ' + str(len(links)) + ' 条疑似连接'
        if pattern == 'pipeline' and len(links) >= 2 and len(graph['edges']) >= 2:
            scores['control'] = float(split == branching(links))
            notes['control'] = '区域连线呈分支或汇合形态' if split else '区域连线呈顺序排列'
    if pattern == 'pipeline' and order and labels:
        agree, total = ordered_labels(order, labels, meta.get('layout'))
        if total:
            scores['order'] = agree / len(order)
            notes['order'] = f'图中文字排列与 {agree} 组步骤顺序一致'
    return scores, notes


def rank(searcher, source, graph, evidence, pattern, venue, period):
    kind = graph['pattern']
    weights = WEIGHTS[kind]
    cues, phrases, order = query_features(graph, evidence)
    media = modalities(graph['task'] or evidence[:220])
    tasks = cues['task']
    if tasks:
        phrases.insert(0, ' '.join(sorted(media) + sorted(tasks)))
    report(82, '检索' + FOCUS[kind][0])
    sem = semantic.compare(phrases)
    graph['semantic'] = bool(sem)
    _, _, visual = vision.load()
    query = ' '.join(phrases) + ' ' + evidence
    pool = searcher.search(query, graph, venue, pattern, limit=200, floor=0, period=period)
    lexical = {item['id']: item for item in pool}
    identifiers = set(re.findall(r'arxiv\s*[:/]\s*(\d{4}\.\d{4,5})', source[:4000], re.I))
    report(89, '按' + FOCUS[kind][0] + '排序')
    scored = []
    for row, title, ocr in searcher.docs:
        if not matches(row, venue, pattern, period):
            continue
        if any(code in row.get('paper', '') for code in identifiers):
            continue
        key = row['id']
        lex, sim = lexical.get(key, {}), max(0, sem.get(key, 0))
        context, subjects = (
            subject_match(tasks, media, title, row['title'] + ' ' + ' '.join(row['tags']))
            if tasks
            else (0, [])
        )
        if not lex and sim < 0.49 and context < 0.48:
            continue
        # Use text relevance as a shared prior when a particular facet is unavailable.
        prior = 0.56 * lex.get('relative', 0) + 0.44 * sim if sem else lex.get('relative', 0)
        if tasks:
            mix = {'architecture': 0.18, 'framework': 0.46, 'pipeline': 0.24}[kind]
            prior = (1 - mix) * prior + mix * context
        scores, notes = geometry(graph, visual.get(key, {}), kind, order, searcher.positions.get(key))
        # A word occurring in multiple descriptions is still a single piece of evidence.
        counted = set()
        priority = ('fusion', 'family', 'modules', 'innovation') if kind == 'architecture' else weights
        for name in priority:
            if name not in cues or name == 'task':
                continue
            wanted = cues[name] - counted
            if not wanted:
                continue
            hits = wanted & (title | ocr)
            counted.update(hits)
            strength = sum(1 if t in title else 0.85 for t in hits) / min(5, len(wanted))
            overlap = min(1, strength)
            if name in scores:
                scores[name] = 0.5 * (scores[name] + overlap)
            else:
                scores[name] = overlap
            if hits:
                best = sorted(hits, key=lambda t: (-searcher.idf.get(t, 1), t))[:3]
                notes[name] = LABELS[name] + ' · ' + '、'.join(best)
        if tasks:
            scores['task'] = context
            if subjects:
                notes['task'] = '研究主题 · ' + '、'.join(subjects)
        # A single edge (e.g. encoder -> decoder) describes only part of a network.
        # Blend sparse geometric evidence toward the text prior rather than treating it as exact.
        for key_name in ('topology', 'layout'):
            if key_name in scores:
                confidence = min(1, len(graph['edges']) / 4, len(visual[key]['links']) / 4)
                scores[key_name] = prior + confidence * (scores[key_name] - prior)
        score = sum(w * (0.65 * scores.get(k, prior) + 0.35 * prior) for k, w in weights.items()) / 100
        # A lone shared word like feedback or alignment is weak evidence across unrelated tasks.
        if tasks and context < 0.48 and len(counted) < 3 and sim < 0.58:
            score *= {'architecture': 0.92, 'framework': 0.65, 'pipeline': 0.78}[kind]
        if scores.get('order', 0) > 0:
            # A visually supported sequence is more helpful than a shared topic alone.
            score *= 1 + 0.12 * scores['order']
        ranked = sorted(weights, key=lambda k: -weights[k] * scores.get(k, 0))
        reasons = [notes[k] for k in ranked if k in notes and scores.get(k, 0) > 0][:2]
        if context >= 0.48 and 'task' in notes and notes['task'] not in reasons:
            reasons.insert(0, notes['task'])
        reasons.extend(r for r in lex.get('reasons', []) if not r.startswith('对应输入模块'))
        if sim > 0.31:
            reasons.append(f'标题与标签语义相似度 {sim:.2f}')
        if not reasons:
            reasons.append('依据标题、标签与图内文字综合匹配')
        scored.append((score, dict(row, reasons=reasons[:3])))
    scored.sort(key=lambda x: (-x[0], x[1]['id']))
    if not scored:
        return []
    return [row for score, row in scored if score >= 0.4 * scored[0][0]][:6]
