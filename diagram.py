"""Build one set of editable marks for the browser and PowerPoint."""
import ast
from heapq import heappop, heappush
import math
import re
import textwrap

from progress import report


def code_details(source, names):
    """Only use declarations belonging to the owner of the traced forward."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except (ValueError, SyntaxError, RecursionError):
        return {}
    methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'forward']
    if not methods:
        return {}
    method = methods[-1]
    owner = next((c for c in ast.walk(tree) if isinstance(c, ast.ClassDef) and method in c.body), None)
    info = {n: {} for n in names}

    def attr(node):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'self':
            return node.attr

    def operator(call):
        return ast.unparse(call.func).split('.')[-1]

    def parameters(call):
        values = [ast.unparse(x) for x in [*call.args, *call.keywords]]
        return ', '.join(v for v in values if re.fullmatch(r'[\w=., ()+-]{1,32}', v))[:160]

    if owner:
        for init in owner.body:
            if not isinstance(init, ast.FunctionDef) or init.name != '__init__':
                continue
            for s in init.body:
                if not isinstance(s, (ast.Assign, ast.AnnAssign)) or not isinstance(s.value, ast.Call):
                    continue
                target = attr(s.targets[0] if isinstance(s, ast.Assign) else s.target)
                if target not in info:
                    continue
                op = operator(s.value)
                info[target].update(op=op, params=parameters(s.value))
                if op == 'Sequential' and all(isinstance(x, ast.Call) for x in s.value.args):
                    info[target]['layers'] = [dict(name=operator(x), params=parameters(x)) for x in s.value.args]
                    info[target]['params'] = ''
    for s in method.body:
        if isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and isinstance(s.targets[0], ast.Name):
            name = attr(s.value.func)
            if name in info:
                info[name]['out'] = s.targets[0].id
    for call in ast.walk(method):
        if isinstance(call, ast.Call) and attr(call.func) in info:
            details = info[attr(call.func)]
            details['inputs'] = [n.id for arg in call.args for n in ast.walk(arg) if isinstance(n,ast.Name)]
            if len(call.args)==1 and isinstance(call.args[0],ast.Call):
                expr = ast.unparse(call.args[0])
                if re.fullmatch(r'(?:torch\.)?(?:cat|concat|stack)\(\[[\w, ]+\](?:, (?:dim=)?-?\d+)?\)',expr):
                    details['merge'] = expr
            args = [ast.unparse(x) for x in [*call.args, *call.keywords]]
            if args and all(re.fullmatch(r'[\w=.+* ]{1,24}', a) for a in args):
                info[attr(call.func)]['args'] = args
    return dict(title=owner.name if owner else '', modules=info)


def depth_map(nodes, links):
    depth = {}
    for _ in nodes:
        for p in nodes:
            name = p['name']
            incoming = [a for a, b in links if b == name]
            if all(a in depth for a in incoming):
                depth[name] = max([0] + [1 + depth[a] for a in incoming])
    if len(depth) != len(nodes):
        raise ValueError('资料中有循环依赖，无法可靠地排成单页，请使用展开循环后的代码。')
    return depth


def arrange(nodes, links, depth, top):
    """Fold encoder/decoder shortcuts, align parallel branches, wrap long chains."""
    count = len(nodes)
    levels = max(depth.values()) + 1
    ordered = sorted(nodes, key=lambda p: depth[p['name']])
    height = 520 - top
    skip = [(depth[a], depth[b]) for a, b in links if depth[b] > depth[a]+1]
    folded = (3 <= levels == count <= 11 and any(i+j == levels-1 for i,j in skip))
    groups = [[p for p in ordered if depth[p['name']] == d] for d in range(levels)]
    if folded:
        rows = (count+1)//2
        for i, p in enumerate(ordered):
            r = min(i, count-1-i)
            center = i == count-1-i
            p.update(cx=480 if center else 212 if i < rows else 748,
                     cy=top+(r+.5)*height/rows, cw=360, ch=height/rows)
    elif not links or levels > 6 or max(map(len,groups)) > 5:
        cols = min(6, math.ceil(math.sqrt(count*1.65)))
        rows = math.ceil(count/cols)
        for i, p in enumerate(ordered):
            r, j = divmod(i,cols)
            if links and r%2:
                j = cols-1-j
            p.update(cx=26+(j+.5)*908/cols, cy=top+(r+.5)*height/rows,
                     cw=908/cols, ch=height/rows)
    else:
        for i, group in enumerate(groups):
            # Keep aligned branches in their input order across adjacent ranks.
            prev = {p['name']:p['cy'] for p in ordered if depth[p['name']] < i}
            def barycenter(p):
                ys = [prev[a] for a,b in links if b == p['name']]
                return sum(ys)/len(ys) if ys else 270
            group.sort(key=barycenter)
            for j,p in enumerate(group):
                p.update(cx=20+(i+.5)*920/levels, cy=top+(j+.5)*height/len(group),
                         cw=920/levels, ch=height/len(group))
    for p in nodes:
        w = min(320 if folded or levels < 3 else 248, p['cw']*.79)
        limit = p['ch']*.78
        layers = p.get('layers', [])
        if layers and (limit < 32 + 28*len(layers) or w < 134):
            p.pop('layers')
            layers = []
        aspect = min(4, max(.65, p['aspect']))
        h = min(limit, 58+43*len(layers) if layers else
                max(64, min(156, w*(.40+.25/aspect))) if p.get('detail') else min(98, w*.49))
        p.update(x=p['cx']-w/2, y=p['cy']-h/2, w=w, h=h)
    return 'folded' if folded else 'layered' if links else 'grid'


def route(nodes, links):
    """Shortest orthogonal routes along clear channels; penalize turns and reuse."""
    by_name = {p['name']: p for p in nodes}
    rects = [(p['x'],p['y'],p['x']+p['w'],p['y']+p['h']) for p in nodes]
    xs = sorted({round(x,3) for l,t,r,b in rects for x in (l-11,(l+r)/2,r+11)})
    ys = sorted({round(y,3) for l,t,r,b in rects for y in (t-11,(t+b)/2,b+11)})
    grid = {(x,y): [] for x in xs for y in ys
            if not any(l-5 < x < r+5 and t-5 < y < b+5 for l,t,r,b in rects)}
    for axis, outer, inner in [(0,ys,xs),(1,xs,ys)]:
        for u in outer:
            last = None
            for v in inner:
                pos = (u,v) if axis else (v,u)
                if pos not in grid:
                    last = None
                    continue
                if last:
                    grid[pos].append((last,axis))
                    grid[last].append((pos,axis))
                last = pos

    def ports(p):
        l,t,x,y = p['x'],p['y'],p['cx'],p['cy']
        r,b = l+p['w'],t+p['h']
        return {(round(i,3),round(j,3)):((round(a,3),round(c,3)),axis)
                for i,j,a,c,axis in [(l-11,y,l,y,0),(r+11,y,r,y,0),(x,t-11,x,t,1),(x,b+11,x,b,1)]}

    used = set()
    paths = []
    for source, target in links:
        starts, ends = ports(by_name[source]), ports(by_name[target])
        queue, visited = [], set()
        for pos,(tip,axis) in starts.items():
            heappush(queue,(0,pos,axis,[tip,pos]))
        best = math.inf
        while queue:
            cost,pos,axis,path = heappop(queue)
            if cost >= best:
                break
            if (pos,axis) in visited:
                continue
            visited.add((pos,axis))
            if pos in ends:
                tip,final = ends[pos]
                score = cost + 34*(final!=axis)
                if score < best:
                    best, winner = score, path+[tip]
            for nxt,d in grid.get(pos,[]):
                if (nxt,d) in visited:
                    continue
                penalty = 34*(d!=axis) + 80*((pos,nxt) in used)
                heappush(queue,(cost+abs(nxt[d]-pos[d])+penalty,nxt,d,path+[nxt]))
        if best == math.inf:
            raise ValueError('无法在单页内为所有连线留出间距，请缩小模型范围。')
        simple = []
        for a,b in zip(winner,winner[1:]):
            used.update([(a,b),(b,a)])
        for pt in winner:
            if len(simple)>1 and any(simple[-2][d]==simple[-1][d]==pt[d] for d in (0,1)):
                simple.pop()
            simple.append(pt)
        paths.append([list(pt) for pt in simple])
    return paths


def tint(color, amount):
    return ''.join(f'{round(c*(1-amount)+255*amount):02X}' for c in bytes.fromhex(color))


def units(value):
    return sum(1.05 if ord(c)>255 or c in 'WM' else .66 if c.isupper() else .56 for c in value)


def label(text, x, y, width, size, bold=False, ink='25394A'):
    font = round(min(size, width/max(1,units(text))), 1)
    return dict(text=text,x=x,y=y,w=width,font=font,bold=bold,ink=ink)
