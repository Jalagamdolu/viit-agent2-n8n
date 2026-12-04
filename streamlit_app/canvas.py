"""Draws the n8n "VIIT Agent" canvas as SVG from the committed workflows/agent.json
(node names, positions and connections exactly as n8n stores them)."""

from __future__ import annotations

import html
import json

from llm import ROOT

W, H = 150, 46


def canvas_svg() -> str:
    wf = json.loads((ROOT / "workflows" / "agent.json").read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in wf["nodes"] if not n["type"].endswith("stickyNote")}
    xs = [n["position"][0] for n in nodes.values()]
    ys = [n["position"][1] for n in nodes.values()]
    x0, y0 = min(xs) - 20, min(ys) - 20
    sx, sy = 1.0, 1.0
    width = (max(xs) - x0) * sx + W + 40
    height = (max(ys) - y0) * sy + H + 40

    def pos(name: str) -> tuple[float, float]:
        x, y = nodes[name]["position"]
        return (x - x0) * sx + 10, (y - y0) * sy + 10

    parts = []
    for src, kinds in wf["connections"].items():
        if src not in nodes:
            continue
        for kind, outs in kinds.items():
            for out in outs:
                for c in out or []:
                    if c["node"] not in nodes:
                        continue
                    (ax, ay), (bx, by) = pos(src), pos(c["node"])
                    if kind == "main":
                        a, b = (ax + W, ay + H / 2), (bx, by + H / 2)
                        col, dash = "#7a7a7a", ""
                    else:  # model / memory / tool -> agent (drawn from the sub-node up)
                        a, b = (ax + W / 2, ay), (bx + W / 2, by + H)
                        col, dash = "#b07cd8", ' stroke-dasharray="5 4"'
                    mx = (a[0] + b[0]) / 2
                    parts.append(f'<path d="M{a[0]:.0f},{a[1]:.0f} C{mx:.0f},{a[1]:.0f} {mx:.0f},'
                                 f'{b[1]:.0f} {b[0]:.0f},{b[1]:.0f}" fill="none" stroke="{col}" '
                                 f'stroke-width="1.6"{dash}/>')
    for name, n in nodes.items():
        x, y = pos(name)
        t = n["type"]
        fill = ("#e8f3ff" if "agent" in t and "Workflow" not in t else
                "#f3eaff" if "toolWorkflow" in t else
                "#fff4e0" if "lmChat" in t or "memory" in t else
                "#eaf7ee" if "chatTrigger" in t else "#f4f4f4")
        label = html.escape(name if len(name) <= 22 else name[:21] + "…")
        parts.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{W}" height="{H}" rx="8" fill="{fill}" '
                     f'stroke="#9a9a9a"/><text x="{x + W / 2:.0f}" y="{y + H / 2 + 4:.0f}" '
                     f'font-size="12" text-anchor="middle" font-family="sans-serif" '
                     f'fill="#222">{label}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
            f'width="{width:.0f}" height="{height:.0f}">'
            + "".join(parts) + "</svg>")
