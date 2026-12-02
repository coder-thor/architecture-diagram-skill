# /// script
# requires-python = ">=3.9"
# dependencies = ["pillow>=10"]
# ///
"""把 .excalidraw 渲染成 PNG 预览图，用来自己检查画面。

用法：
  uv run scripts/render.py architecture.excalidraw -o architecture.png

有多个 frame 时，每个 frame 输出一张：architecture-1.png、architecture-2.png ...
输出一行 JSON：{"ok": true, "images": [...]}
渲染只是近似效果（直线代替手绘线条），最终效果以 excalidraw.com 打开为准。
"""
import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CJK_FONTS = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "C:/Windows/Fonts/msyh.ttc",
]
_font_path = next((p for p in CJK_FONTS if Path(p).exists()), None)
_fonts = {}


def font(size):
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(_font_path, int(size)) if _font_path else ImageFont.load_default()
    return _fonts[size]


def dashed(draw, pts, color, width=2, dash=10, gap=7):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        if L == 0:
            continue
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        t = 0.0
        while t < L:
            t2 = min(t + dash, L)
            draw.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * t2, y0 + uy * t2)], fill=color, width=width)
            t = t2 + gap


def outline(e, x, y):
    w, h = e["width"], e["height"]
    if e["type"] == "ellipse":
        return [(x + w / 2 + w / 2 * math.cos(a / 48 * 2 * math.pi),
                 y + h / 2 + h / 2 * math.sin(a / 48 * 2 * math.pi)) for a in range(49)]
    if e["type"] == "diamond":
        return [(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2), (x + w / 2, y)]
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def render(elements, frame, path, bg):
    if frame:
        ox, oy, W, H = frame["x"], frame["y"], frame["width"], frame["height"]
        els = [e for e in elements if e.get("frameId") == frame["id"]]
    else:
        els = [e for e in elements if e["type"] != "frame"]
        xs = [e["x"] for e in els] + [e["x"] + e["width"] for e in els]
        ys = [e["y"] for e in els] + [e["y"] + e["height"] for e in els]
        ox, oy = min(xs) - 40, min(ys) - 40
        W, H = max(xs) - ox + 40, max(ys) - oy + 40
    img = Image.new("RGB", (int(W), int(H)), bg)
    d = ImageDraw.Draw(img)
    for e in els:
        x, y, c = e["x"] - ox, e["y"] - oy, e["strokeColor"]
        is_dashed = e.get("strokeStyle") == "dashed"
        if e["type"] in ("rectangle", "ellipse", "diamond"):
            if e["type"] == "rectangle" and not is_dashed:
                d.rounded_rectangle([x, y, x + e["width"], y + e["height"]], radius=14, outline=c, width=2)
            elif e["type"] == "ellipse" and not is_dashed:
                d.ellipse([x, y, x + e["width"], y + e["height"]], outline=c, width=2)
            else:
                pts = outline(e, x, y)
                dashed(d, pts, c) if is_dashed else d.line(pts, fill=c, width=2)
        elif e["type"] in ("arrow", "line"):
            pts = [(x + px, y + py) for px, py in e["points"]]
            dashed(d, pts, c) if is_dashed else d.line(pts, fill=c, width=2, joint="curve")
            if e["type"] == "arrow" and e.get("endArrowhead"):
                (ax, ay), (bx, by) = pts[-2], pts[-1]
                ang = math.atan2(by - ay, bx - ax)
                head = [(bx, by)] + [(bx - 16 * math.cos(ang + s), by - 16 * math.sin(ang + s)) for s in (0.45, -0.45)]
                d.polygon(head, fill=c)
        elif e["type"] == "text":
            s = e["fontSize"]
            for k, ln in enumerate(e["text"].split("\n")):
                d.text((x, y + s * 1.25 * k + s * 0.1), ln, fill=c, font=font(s))
    if frame:
        d.rectangle([0, 0, W - 1, H - 1], outline="#dee2e6", width=2)
    img.save(path)


def main():
    ap = argparse.ArgumentParser(description="把 .excalidraw 渲染成 PNG 预览图")
    ap.add_argument("file", help=".excalidraw 文件")
    ap.add_argument("-o", "--output", required=True, help="输出的 PNG 路径")
    args = ap.parse_args()
    try:
        doc = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "errors": [f"读取失败：{exc}"]}, ensure_ascii=False))
        sys.exit(1)
    elements = [e for e in doc["elements"] if not e.get("isDeleted")]
    bg = doc.get("appState", {}).get("viewBackgroundColor", "#ffffff")
    frames = [e for e in elements if e["type"] == "frame"]
    out = Path(args.output)
    images = []
    if len(frames) <= 1:
        render(elements, frames[0] if frames else None, out, bg)
        images.append(str(out))
    else:
        for i, fr in enumerate(frames, 1):
            p = out.with_name(f"{out.stem}-{i}{out.suffix}")
            render(elements, fr, p, bg)
            images.append(str(p))
    result = {"ok": True, "images": images}
    if not _font_path:
        result["warning"] = "没找到中文字体，中文会显示成方块；装一个 Noto Sans CJK 后重试"
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
