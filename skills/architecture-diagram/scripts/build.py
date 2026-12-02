# /// script
# requires-python = ">=3.9"
# ///
"""把 diagram.json 排版成 Excalidraw 文件。

用法：
  uv run scripts/build.py diagram.json -o architecture.excalidraw
  uv run scripts/build.py diagram.json -o out.excalidraw --theme other-theme.json

diagram.json 只写画什么（分层、节点、连线），坐标、尺寸、颜色、连线走向由本脚本决定。
连线是带圆角的直角折线，走层与层之间的通道，脚本会自动排布以减少交叉。
同一份 diagram.json 每次生成的文件完全一样。

输出一行 JSON：
  {"ok": true, "file": ..., "nodes": N, "edges": M, "crossings": K, "warnings": [...]}
  {"ok": false, "errors": [...]}   （退出码 1）
warnings 不为空时，按提示改 diagram.json 后重新生成。
"""
import argparse
import itertools
import json
import math
import random
import string
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_THEME = SKILL_DIR / "assets" / "theme.json"

MARGIN_LEFT = 220
MARGIN_RIGHT = 120
TOP = 160
BOTTOM = 160
ROW_GAP = 150
TRACK_GAP = 30
COL_GAP = 80
PAD_X = 36
MIN_NODE_W = 200
MAX_LABEL_W = 340
CORNER = 14
FRAME_MIN_W, FRAME_MIN_H = 1600, 1000
MAX_NODES = 12
MAX_PER_LAYER = 6


def measure(s, size):
    lines = s.split("\n")
    w = max(sum(size if ord(c) > 0x2E80 else size * 0.58 for c in ln) for ln in lines)
    return w, len(lines) * size * 1.25


class Doc:
    def __init__(self, theme):
        self.theme = theme
        self.rng = random.Random(7)
        self.elements = []

    def color(self, name):
        return self.theme["colors"][name]

    def uid(self):
        return "".join(self.rng.choices(string.ascii_letters + string.digits, k=20))

    def base(self, t, x, y, w, h, frame, stroke, ss="solid", roundness=None, groups=None):
        return {
            "id": self.uid(), "type": t, "x": x, "y": y, "width": w, "height": h,
            "angle": 0, "strokeColor": stroke, "backgroundColor": "transparent",
            "fillStyle": "solid", "strokeWidth": 2, "strokeStyle": ss,
            "roughness": self.theme.get("roughness", 1), "opacity": 100,
            "groupIds": groups or [], "frameId": frame, "roundness": roundness,
            "seed": self.rng.randint(1, 2**31 - 1), "version": 1,
            "versionNonce": self.rng.randint(1, 2**31 - 1), "isDeleted": False,
            "boundElements": [], "updated": 1, "link": None, "locked": False,
        }

    def text(self, x, y, s, size, frame, color, groups=None):
        w, h = measure(s, size)
        e = self.base("text", x, y, w, h, frame, color, groups=groups)
        e.update({
            "text": s, "originalText": s, "fontSize": size,
            "fontFamily": self.theme.get("fontFamily", 5), "textAlign": "left",
            "verticalAlign": "top", "containerId": None, "lineHeight": 1.25,
            "autoResize": True,
        })
        self.elements.append(e)
        return e

    def shape(self, t, x, y, w, h, frame, color, ss, groups=None):
        e = self.base(t, x, y, w, h, frame, color, ss=ss,
                      roundness={"type": 3} if t == "rectangle" else {"type": 2}, groups=groups)
        self.elements.append(e)
        return e

    def arrow(self, pts, frame, color, ss, start=None, end=None, groups=None):
        x0, y0 = pts[0]
        rel = [[px - x0, py - y0] for px, py in pts]
        xs = [p[0] for p in rel]
        ys = [p[1] for p in rel]
        e = self.base("arrow", x0, y0, max(xs) - min(xs), max(ys) - min(ys), frame, color, ss=ss,
                      roundness=None, groups=groups)
        e.update({
            "points": rel, "lastCommittedPoint": None, "startBinding": None,
            "endBinding": None, "startArrowhead": None, "endArrowhead": "arrow",
            "elbowed": False,
        })
        for key, target in (("startBinding", start), ("endBinding", end)):
            if target:
                e[key] = {"elementId": target["id"], "focus": 0, "gap": 6}
                target["boundElements"].append({"id": e["id"], "type": "arrow"})
        self.elements.append(e)
        return e


def validate(spec, theme):
    errors = []
    kinds = list(theme["kinds"])
    if not isinstance(spec.get("title"), str) or not spec["title"].strip():
        errors.append("缺少 title（字符串），例如 \"订单服务架构\"")
    layers = spec.get("layers")
    if not isinstance(layers, list) or not layers:
        errors.append("layers 必须是非空数组，每一层形如 {\"name\": \"业务层\", \"nodes\": [...]}")
        return errors
    ids = set()
    for li, layer in enumerate(layers):
        if not isinstance(layer.get("name"), str):
            errors.append(f"layers[{li}] 缺少 name")
        nodes = layer.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            errors.append(f"layers[{li}].nodes 必须是非空数组；空层直接删掉")
            continue
        for ni, n in enumerate(nodes):
            where = f"layers[{li}].nodes[{ni}]"
            if not isinstance(n.get("id"), str) or not n["id"]:
                errors.append(f"{where} 缺少 id")
                continue
            if n["id"] in ids:
                errors.append(f"{where}.id = \"{n['id']}\" 重复，id 必须唯一")
            ids.add(n["id"])
            if not isinstance(n.get("label"), str) or not n["label"]:
                errors.append(f"{where} 缺少 label")
            if n.get("kind", "service") not in kinds:
                errors.append(f"{where}.kind = \"{n.get('kind')}\" 不存在，可选：{', '.join(kinds)}")
            for key in ("x", "y", "color", "width", "height"):
                if key in n:
                    errors.append(f"{where} 不要写 {key}，坐标和样式由脚本决定")
    for ei, e in enumerate(spec.get("edges", [])):
        for key in ("from", "to"):
            if e.get(key) not in ids:
                errors.append(f"edges[{ei}].{key} = \"{e.get(key)}\" 不存在，可用的 id：{', '.join(sorted(ids))}")
        if e.get("from") == e.get("to"):
            errors.append(f"edges[{ei}] 起点和终点相同，删掉这条")
    return errors


def order_layers(layers, edges):
    """重心法排序：每个节点尽量靠近它在相邻层的邻居，减少连线交叉。"""
    pos = {}
    for layer in layers:
        for i, n in enumerate(layer):
            pos[n["id"]] = i
    layer_of = {n["id"]: li for li, layer in enumerate(layers) for n in layer}
    nbrs = {nid: [] for nid in pos}
    for e in edges:
        nbrs[e["from"]].append(e["to"])
        nbrs[e["to"]].append(e["from"])

    def sweep(indices, ref_offset):
        for li in indices:
            ref = li + ref_offset
            def key(n):
                near = [pos[m] for m in nbrs[n["id"]] if layer_of[m] == ref]
                return sum(near) / len(near) if near else pos[n["id"]]
            layers[li].sort(key=key)
            for i, n in enumerate(layers[li]):
                pos[n["id"]] = i

    for _ in range(2):
        sweep(range(1, len(layers)), -1)
        sweep(range(len(layers) - 2, -1, -1), 1)


def seg_hits_box(p, q, box, step=4.0):
    (x1, y1), (x2, y2) = p, q
    L = max(abs(x2 - x1), abs(y2 - y1))
    n = max(1, int(L / step))
    bx, by, bw, bh = box
    for k in range(n + 1):
        t = k / n
        x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        if bx < x < bx + bw and by < y < by + bh:
            return True
    return False


def boxes_overlap(a, b, pad=4):
    return not (a[0] + a[2] + pad <= b[0] or b[0] + b[2] + pad <= a[0]
                or a[1] + a[3] + pad <= b[1] or b[1] + b[3] + pad <= a[1])


def simplify(pts):
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) > 0.5 or abs(p[1] - out[-1][1]) > 0.5:
            out.append(p)
    k = 1
    while k < len(out) - 1:
        (x0, y0), (x1, y1), (x2, y2) = out[k - 1], out[k], out[k + 1]
        if (abs(x0 - x1) < 0.5 and abs(x1 - x2) < 0.5) or (abs(y0 - y1) < 0.5 and abs(y1 - y2) < 0.5):
            out.pop(k)
        else:
            k += 1
    return out


def round_corners(pts, r=CORNER):
    """把直角折线的每个拐角换成一小段圆弧。"""
    out = [pts[0]]
    for (x0, y0), (x1, y1), (x2, y2) in zip(pts, pts[1:], pts[2:]):
        d1, d2 = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
        rr = min(r, d1 / 2, d2 / 2)
        ax, ay = x1 - (x1 - x0) / d1 * rr, y1 - (y1 - y0) / d1 * rr
        bx, by = x1 + (x2 - x1) / d2 * rr, y1 + (y2 - y1) / d2 * rr
        for t in (0, 0.25, 0.5, 0.75, 1):
            out.append(((1 - t) ** 2 * ax + 2 * (1 - t) * t * x1 + t * t * bx,
                        (1 - t) ** 2 * ay + 2 * (1 - t) * t * y1 + t * t * by))
    out.append(pts[-1])
    return out


def ortho_segments(pts):
    segs = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if abs(x0 - x1) < 0.5:
            segs.append(("V", x0, min(y0, y1), max(y0, y1)))
        else:
            segs.append(("H", y0, min(x0, x1), max(x0, x1)))
    return segs


def count_crossings(seg_groups, overlap_penalty=5):
    """seg_groups：每条线一组 ("H", y, x0, x1) / ("V", x, y0, y1)。"""
    c = 0
    for ga, gb in itertools.combinations(seg_groups, 2):
        for sa in ga:
            for sb in gb:
                if sa[0] == sb[0]:
                    if abs(sa[1] - sb[1]) < 3 and min(sa[3], sb[3]) - max(sa[2], sb[2]) > 1:
                        c += overlap_penalty
                    continue
                h, v = (sa, sb) if sa[0] == "H" else (sb, sa)
                if h[2] + 0.5 < v[1] < h[3] - 0.5 and v[2] + 0.5 < h[1] < v[3] - 0.5:
                    c += 1
    return c


def gap_shape(it, t, H):
    """一条线在某个层间通道里的形状。通道顶部 y=0，底部 y=H，第 t 条轨道 y=t。"""
    typ = it["type"]
    if typ == "v":
        return [("V", it["x"], 0, H)]
    a, b = it["a"], it["b"]
    h = ("H", t, min(a, b), max(a, b))
    if typ == "z":
        return [("V", a, 0, t), h, ("V", b, t, H)]
    if typ == "ut":
        return [("V", a, 0, t), h, ("V", b, 0, t)]
    return [("V", a, t, H), h, ("V", b, t, H)]


def order_tracks(items):
    """给通道里每条需要横走的线分一条轨道，让交叉最少。"""
    tracked = [i for i, it in enumerate(items) if it["type"] != "v"]

    def cost(order):
        H = len(order) + 1
        track = {idx: k + 1 for k, idx in enumerate(order)}
        return count_crossings([gap_shape(it, track.get(i, 0), H) for i, it in enumerate(items)])

    order = sorted(tracked, key=lambda i: (items[i]["a"], items[i]["b"]))
    best = cost(order)
    improved = True
    while improved and best:
        improved = False
        for i, j in itertools.combinations(range(len(order)), 2):
            cand = order[:]
            cand[i], cand[j] = cand[j], cand[i]
            c = cost(cand)
            if c < best:
                order, best, improved = cand, c, True
    return order


def route(edges, layers, info, kinds, frame_w, hints):
    """决定每条线怎么走：端口位置、跨层线的竖直通道、每个层间通道里有哪些线段。

    hints：跨层线已选好的竖直通道 x，用来让端口按线的实际来向排序。
    """
    n_rows = len(layers)

    def cx_of(nid):
        return info[nid]["x"] + info[nid]["w"] / 2

    plans, ports = [], {}
    for ei, e in enumerate(edges):
        a, b = info[e["from"]], info[e["to"]]
        la, lb = a["layer"], b["layer"]
        if la == lb:
            if abs(a["idx"] - b["idx"]) == 1 or n_rows == 1:
                plans.append({"kind": "side"})
                continue
            side = "bottom" if la < n_rows - 1 else "top"
            plans.append({"kind": "u", "side": side})
            ports.setdefault((e["from"], side), []).append((ei, cx_of(e["to"])))
            ports.setdefault((e["to"], side), []).append((ei, cx_of(e["from"])))
            continue
        up_id, lo_id = (e["from"], e["to"]) if la < lb else (e["to"], e["from"])
        plans.append({"kind": "adj" if abs(la - lb) == 1 else "skip", "up": up_id, "lo": lo_id})
        ports.setdefault((up_id, "bottom"), []).append((ei, hints.get(ei, cx_of(lo_id))))
        ports.setdefault((lo_id, "top"), []).append((ei, hints.get(ei, cx_of(up_id))))

    anchor = {}
    for (nid, side), lst in ports.items():
        d = info[nid]
        lst.sort(key=lambda t: t[1])
        span = d["w"] * (0.5 if kinds[d["node"].get("kind", "service")]["shape"] == "ellipse" else 0.8)
        left = d["x"] + (d["w"] - span) / 2
        for k, (ei, _) in enumerate(lst):
            anchor[(ei, nid)] = left + span * (k + 1) / (len(lst) + 1)

    # 层间通道里的线段：先放相邻层和同层的，再给跨层的线挑竖直通道
    gaps = [[] for _ in range(max(0, n_rows - 1))]
    for ei, plan in enumerate(plans):
        e = edges[ei]
        if plan["kind"] == "adj":
            g = info[plan["up"]]["layer"]
            a, b = anchor[(ei, plan["up"])], anchor[(ei, plan["lo"])]
            gaps[g].append({"ei": ei, "type": "v" if abs(a - b) < 1 else "z", "a": a, "b": b, "x": a})
        elif plan["kind"] == "u":
            la = info[e["from"]]["layer"]
            g, typ = (la, "ut") if plan["side"] == "bottom" else (la - 1, "ub")
            gaps[g].append({"ei": ei, "type": typ, "a": anchor[(ei, e["from"])], "b": anchor[(ei, e["to"])]})

    corridors = []
    for ei, plan in enumerate(plans):
        if plan["kind"] != "skip":
            continue
        ux, lx = anchor[(ei, plan["up"])], anchor[(ei, plan["lo"])]
        g0, g1 = info[plan["up"]]["layer"], info[plan["lo"]]["layer"] - 1
        free = [(MARGIN_LEFT - 30, frame_w - 50)]
        for li in range(g0 + 1, g1 + 1):
            for n in layers[li]:
                d = info[n["id"]]
                bl, br = d["x"] - 30, d["x"] + d["w"] + 30
                nxt = []
                for fl, fr in free:
                    if br <= fl or bl >= fr:
                        nxt.append((fl, fr))
                    else:
                        if bl > fl:
                            nxt.append((fl, bl))
                        if br < fr:
                            nxt.append((br, fr))
                free = [(fl, fr) for fl, fr in nxt if fr - fl >= 40]
        if not free:
            free = [(frame_w - 70, frame_w - 50)]
        want = (ux + lx) / 2
        cands = {c for c in (ux, lx) if any(fl <= c <= fr for fl, fr in free)}
        for fl, fr in free:
            cands |= {(fl + fr) / 2, min(max(want, fl), fr)}

        def corridor_cost(cx):
            c = 0
            for g in range(g0, g1 + 1):
                hs = []
                if g == g0:
                    hs.append((min(ux, cx), max(ux, cx)))
                if g == g1:
                    hs.append((min(cx, lx), max(cx, lx)))
                for it in gaps[g]:
                    if it["type"] != "v" and min(it["a"], it["b"]) < cx < max(it["a"], it["b"]):
                        c += 1
                    for vx in ([it["x"]] if it["type"] == "v" else [it["a"], it["b"]]):
                        if abs(vx - cx) < 3:
                            c += 3
                        c += sum(1 for h0, h1 in hs if h0 < vx < h1)
            c += sum(3 for u in corridors if abs(u - cx) < 20)
            bends = (abs(ux - cx) > 1) + (abs(lx - cx) > 1)
            return c * 10 + bends * 2 + abs(cx - want) / 200

        cx = min(sorted(cands), key=corridor_cost)
        corridors.append(cx)
        plan["cx"] = cx
        gaps[g0].append({"ei": ei, "type": "v" if abs(ux - cx) < 1 else "z", "a": ux, "b": cx, "x": ux})
        for g in range(g0 + 1, g1):
            gaps[g].append({"ei": ei, "type": "v", "x": cx})
        gaps[g1].append({"ei": ei, "type": "v" if abs(cx - lx) < 1 else "z", "a": cx, "b": lx, "x": cx})

    return plans, anchor, gaps


def build(spec, theme):
    sizes = theme["sizes"]
    kinds = theme["kinds"]
    warnings = []
    edges = spec.get("edges", [])
    layers = [list(layer["nodes"]) for layer in spec["layers"]]
    if not spec.get("keep_order"):
        order_layers(layers, edges)
    n_rows = len(layers)

    total = sum(len(l) for l in layers)
    if total > MAX_NODES:
        warnings.append(f"节点有 {total} 个，超过 {MAX_NODES} 个就读不清了：合并同类模块，或拆成一张总览图加几张子系统图")
    for li, layer in enumerate(layers):
        if len(layer) > MAX_PER_LAYER:
            warnings.append(f"「{spec['layers'][li]['name']}」这一层有 {len(layer)} 个节点，超过 {MAX_PER_LAYER} 个：合并同类节点或拆层")

    # 尺寸：同一层的节点等宽等高
    info = {}
    row_w, row_h = [], []
    for layer in layers:
        ws, hs = [], []
        for n in layer:
            lw, _ = measure(n["label"], sizes["label"])
            if lw > MAX_LABEL_W:
                warnings.append(f"节点 {n['id']} 的 label 太长：缩短到 12 个字以内，细节放 note")
            nw = measure(n["note"], sizes["note"])[0] if n.get("note") else 0
            w = max(MIN_NODE_W, max(lw, nw) + 2 * PAD_X)
            h = 124 if n.get("note") else 96
            if kinds[n.get("kind", "service")]["shape"] == "ellipse":
                w, h = w * 1.2, h + 16
            ws.append(w)
            hs.append(h)
        uw, uh = max(ws), max(hs)
        row_w.append(uw * len(layer) + COL_GAP * (len(layer) - 1))
        row_h.append(uh)
        for i, n in enumerate(layer):
            info[n["id"]] = {"node": n, "w": uw, "h": uh, "idx": i}

    # 横向位置
    frame_w = max(FRAME_MIN_W, MARGIN_LEFT + max(row_w) + MARGIN_RIGHT)
    area_l, area_r = MARGIN_LEFT, frame_w - MARGIN_RIGHT
    for li, layer in enumerate(layers):
        x = area_l + (area_r - area_l - row_w[li]) / 2
        for n in layer:
            info[n["id"]].update(x=x, layer=li)
            x += info[n["id"]]["w"] + COL_GAP

    plans, anchor, gaps = route(edges, layers, info, kinds, frame_w, {})
    hints = {ei: p["cx"] for ei, p in enumerate(plans) if "cx" in p}
    if hints:
        plans, anchor, gaps = route(edges, layers, info, kinds, frame_w, hints)

    track = {}
    gap_h = []
    for g, items in enumerate(gaps):
        order = order_tracks(items)
        for k, i in enumerate(order):
            track[(g, items[i]["ei"])] = (k + 1, len(order))
        gap_h.append(max(ROW_GAP, TRACK_GAP * (len(order) + 1)))

    # 纵向位置
    content_h = sum(row_h) + sum(gap_h)
    frame_h = max(FRAME_MIN_H, TOP + content_h + BOTTOM)
    y = TOP + (frame_h - TOP - BOTTOM - content_h) / 2
    row_top, row_bottom = [], []
    for li, layer in enumerate(layers):
        for n in layer:
            d = info[n["id"]]
            d["y"] = y + (row_h[li] - d["h"]) / 2
        row_top.append(y)
        row_bottom.append(y + row_h[li])
        y += row_h[li] + (gap_h[li] if li < len(gap_h) else 0)

    def track_y(g, ei):
        k, K = track[(g, ei)]
        return row_bottom[g] + gap_h[g] * k / (K + 1)

    def port(nid, x, side):
        d = info[nid]
        if kinds[d["node"].get("kind", "service")]["shape"] == "ellipse":
            rx, ry = d["w"] / 2, d["h"] / 2
            dy = ry * math.sqrt(max(0.0, 1 - ((x - d["x"] - rx) / rx) ** 2))
            return (x, d["y"] + ry + (dy if side == "bottom" else -dy))
        return (x, d["y"] + d["h"] if side == "bottom" else d["y"])

    doc = Doc(theme)
    frame = doc.base("frame", 0, 0, frame_w, frame_h, None, doc.color("ink"))
    frame["name"] = spec["title"]
    fid = frame["id"]

    tw, _ = measure(spec["title"], sizes["title"])
    doc.text((frame_w - tw) / 2, 50, spec["title"], sizes["title"], fid, doc.color("ink"))
    occupied = []
    for li, layer in enumerate(spec["layers"]):
        lh = measure(layer["name"], sizes["layer"])[1]
        t = doc.text(40, (row_top[li] + row_bottom[li] - lh) / 2, layer["name"], sizes["layer"], fid, doc.color("muted"))
        occupied.append((t["x"], t["y"], t["width"], t["height"]))

    node_box = {}
    for nid, d in info.items():
        n = d["node"]
        k = kinds[n.get("kind", "service")]
        color = doc.color(k["color"])
        g = [doc.uid()]
        d["el"] = doc.shape(k["shape"], d["x"], d["y"], d["w"], d["h"], fid, color, k["stroke"], g)
        lw, lh = measure(n["label"], sizes["label"])
        note = n.get("note")
        nh = measure(note, sizes["note"])[1] if note else 0
        ty = d["y"] + (d["h"] - lh - (nh + 6 if note else 0)) / 2
        doc.text(d["x"] + (d["w"] - lw) / 2, ty, n["label"], sizes["label"], fid,
                 doc.color("accent") if n.get("kind") == "core" else doc.color("ink"), g)
        if note:
            nw = measure(note, sizes["note"])[0]
            doc.text(d["x"] + (d["w"] - nw) / 2, ty + lh + 6, note, sizes["note"], fid, doc.color("muted"), g)
        node_box[nid] = (d["x"], d["y"], d["w"], d["h"])
        occupied.append(node_box[nid])

    # 每条线的直角折线
    paths = []
    for ei, plan in enumerate(plans):
        e = edges[ei]
        a, b = info[e["from"]], info[e["to"]]
        if plan["kind"] == "side":
            ya, yb = a["y"] + a["h"] / 2, b["y"] + b["h"] / 2
            if a["x"] < b["x"]:
                pts = [(a["x"] + a["w"], ya), (b["x"], yb)]
            else:
                pts = [(a["x"], ya), (b["x"] + b["w"], yb)]
        elif plan["kind"] == "u":
            side = plan["side"]
            g = a["layer"] if side == "bottom" else a["layer"] - 1
            t = track_y(g, ei)
            p = port(e["from"], anchor[(ei, e["from"])], side)
            q = port(e["to"], anchor[(ei, e["to"])], side)
            pts = [p, (p[0], t), (q[0], t), q]
        else:
            up, lo = plan["up"], plan["lo"]
            g0, g1 = info[up]["layer"], info[lo]["layer"] - 1
            ux, lx = anchor[(ei, up)], anchor[(ei, lo)]
            mid = plan.get("cx", lx)
            pts = [port(up, ux, "bottom")]
            if abs(ux - mid) >= 1:
                t = track_y(g0, ei)
                pts += [(ux, t), (mid, t)]
            if plan["kind"] == "skip" and abs(mid - lx) >= 1:
                t = track_y(g1, ei)
                pts += [(mid, t), (lx, t)]
            pts.append(port(lo, lx, "top"))
            pts = simplify(pts)
            if e["from"] != up:
                pts = pts[::-1]
        paths.append(simplify(pts))

    labels_to_place = []
    for ei, pts in enumerate(paths):
        e = edges[ei]
        ss = "dashed" if e.get("async") else "solid"
        g = [doc.uid()]
        doc.arrow(round_corners(pts), fid, doc.color("ink"), ss,
                  info[e["from"]]["el"], info[e["to"]]["el"], g)
        for s0, s1 in zip(pts, pts[1:]):
            hit = next((nid for nid, box in node_box.items() if nid not in (e["from"], e["to"])
                        and seg_hits_box(s0, s1, (box[0] + 4, box[1] + 4, box[2] - 8, box[3] - 8))), None)
            if hit:
                warnings.append(f"连线 {e['from']} → {e['to']} 穿过了节点 {hit}：调整分层，让它连到相邻层")
                break
        if e.get("label"):
            labels_to_place.append((ei, e, pts, g))

    crossings = count_crossings([ortho_segments(p) for p in paths], overlap_penalty=1)
    if crossings:
        warnings.append(f"有 {crossings} 处连线交叉或重叠：调整同层节点的先后顺序并加 \"keep_order\": true，"
                        "或检查是否有节点放错了层")

    def clear(box):
        if any(boxes_overlap(box, o) for o in occupied):
            return False
        bx, by, bw, bh = box
        return not any(seg_hits_box(s0, s1, (bx - 4, by - 4, bw + 8, bh + 8)) for pts in paths
                       for s0, s1 in zip(pts, pts[1:]))

    for ei, e, pts, g in labels_to_place:
        lw, lh = measure(e["label"], sizes["edge"])
        segs = sorted(zip(pts, pts[1:]), key=lambda s: -abs(s[1][1] - s[0][1]) - abs(s[1][0] - s[0][0]))
        cands = []
        for (x0, y0), (x1, y1) in segs[:3]:
            for t in (0.5, 0.35, 0.65, 0.2, 0.8):
                mx, my = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                if abs(x0 - x1) < 0.5:
                    cands += [(mx + 10, my - lh / 2), (mx - 10 - lw, my - lh / 2)]
                else:
                    cands += [(mx - lw / 2, my - lh - 6), (mx - lw / 2, my + 6)]
        spot = next((c for c in cands if clear((c[0], c[1], lw, lh))), None)
        if spot is None:
            warnings.append(f"连线 {e['from']} → {e['to']} 的标签「{e['label']}」放不下：缩短或删掉它")
            spot = cands[0]
        t = doc.text(spot[0], spot[1], e["label"], sizes["edge"], fid, doc.color("muted"), g)
        occupied.append((t["x"], t["y"], t["width"], t["height"]))

    # 图例：只列出用到的节点类型
    used = []
    for layer in layers:
        for n in layer:
            k = n.get("kind", "service")
            if k not in used:
                used.append(k)
    lx, ly = 40, frame_h - 80
    for k in used:
        st = kinds[k]
        doc.shape(st["shape"], lx, ly, 44, 28, fid, doc.color(st["color"]), st["stroke"])
        t = doc.text(lx + 56, ly + 2, st["legend"], sizes["legend"], fid, doc.color("muted"))
        lx += 56 + t["width"] + 40

    linked = {e["from"] for e in edges} | {e["to"] for e in edges}
    for nid in info:
        if nid not in linked:
            warnings.append(f"节点 {nid} 没有任何连线：补上它和谁交互，或者删掉它")

    doc.elements.append(frame)
    return doc.elements, total, crossings, warnings


def main():
    ap = argparse.ArgumentParser(description="把 diagram.json 排版成 Excalidraw 文件")
    ap.add_argument("spec", help="diagram.json 路径，格式见 references/spec-format.md")
    ap.add_argument("-o", "--output", required=True, help="输出的 .excalidraw 路径")
    ap.add_argument("--theme", default=str(DEFAULT_THEME), help="主题文件，默认 assets/theme.json")
    args = ap.parse_args()

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        theme = json.loads(Path(args.theme).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "errors": [f"读取失败：{exc}"]}, ensure_ascii=False))
        sys.exit(1)

    errors = validate(spec, theme)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, ensure_ascii=False, indent=1))
        sys.exit(1)

    elements, total, crossings, warnings = build(spec, theme)
    doc = {
        "type": "excalidraw", "version": 2, "source": "https://excalidraw.com",
        "elements": elements,
        "appState": {"gridSize": None, "viewBackgroundColor": theme["colors"]["background"]},
        "files": {},
    }
    Path(args.output).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": True, "file": args.output, "nodes": total,
                      "edges": len(spec.get("edges", [])), "crossings": crossings,
                      "warnings": warnings}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
