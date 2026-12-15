"""Render docs/demo.svg: an animated terminal session that runs the real hpl CLI.

Each command is run under script(1) so hpl prints its colours, then typed out and
played back as frames of a looping SVG animation. No dependencies beyond Python.

    python -I scripts/make_demo.py
"""
from __future__ import annotations

import os
import re
import subprocess
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = ["hpl lint ai_draft.md",
            "hpl fix ai_draft.md --diff",
            "hpl lint report/report.md --genre report"]
COLS, ROWS = 120, 30
CW, LH, PAD, TOP = 8.4, 18, 16, 40          # char width, line height, padding, title bar
FG, BG = "#d4d4d4", "#1e1e1e"
SGR = {"31": "#f87171", "33": "#facc15", "36": "#22d3ee", "32": "#4ade80"}
TYPE_MS, LINE_MS, AFTER_TYPE_MS, HOLD_MS = 45, 30, 500, 7000


def run(cmd: str) -> str:
    env = dict(os.environ, PATH=f"{ROOT / '.venv/bin'}:{os.environ['PATH']}", COLUMNS=str(COLS))
    out = subprocess.run(["script", "-qec", cmd, "/dev/null"], cwd=ROOT / "examples",
                         env=env, capture_output=True, text=True).stdout
    return out.replace("\r", "")


def segments(line: str) -> list[tuple[str, str]]:
    """Split one line with ANSI colours into (text, colour) pieces."""
    out, color = [], FG
    for part in re.split(r"(\x1b\[[0-9;]*m)", line):
        if part.startswith("\x1b["):
            color = SGR.get(part[2:-1], FG)
        elif part:
            out.append((part, color))
    return out


def wrap(segs: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    rows, row, n = [], [], 0
    for text, color in segs:
        while text:
            take = text[:COLS - n]
            row.append((take, color))
            n += len(take)
            text = text[len(take):]
            if n == COLS:
                rows.append(row)
                row, n = [], 0
    return rows + [row] if row or not rows else rows


def frames() -> list[tuple[list, int]]:
    """(screen rows, duration ms) for each frame."""
    screen: list = []
    out: list = []

    def snap(ms):
        out.append((list(screen[-ROWS:]), ms))

    for cmd in COMMANDS:
        screen.append([("$ ", SGR["32"])])
        for i in range(0, len(cmd), 2):
            screen[-1] = [("$ ", SGR["32"]), (cmd[:i + 2], "#ffffff")]
            snap(TYPE_MS * 2)
        out[-1] = (out[-1][0], AFTER_TYPE_MS)
        for line in run(cmd).rstrip("\n").split("\n"):
            screen.extend(wrap(segments(line)))
            snap(LINE_MS)
        screen.append([])
        snap(HOLD_MS)
    return out


def svg(fr: list[tuple[list, int]]) -> str:
    W, H = COLS * CW + 2 * PAD, ROWS * LH + PAD + 8
    defs, ids = [], {}

    def line_id(row):
        key = tuple(row)
        if key not in ids:
            ids[key] = f"l{len(ids)}"
            x, spans = PAD, []
            for text, color in row:
                spans.append(f'<tspan x="{x:.1f}" fill="{color}">{escape(text)}</tspan>')
                x += len(text) * CW
            defs.append(f'<text id="{ids[key]}">{"".join(spans)}</text>')
        return ids[key]

    total = sum(ms for _, ms in fr)
    strip, keys, t = [], [], 0
    for i, (rows, ms) in enumerate(fr):
        uses = "".join(f'<use href="#{line_id(r)}" y="{i * H + 14 + k * LH}"/>' for k, r in enumerate(rows) if r)
        strip.append(uses)
        keys.append(f"{100 * t / total:.3f}%{{transform:translateY({-i * H}px)}}")
        t += ms
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H + TOP:.0f}" viewBox="0 0 {W:.0f} {H + TOP:.0f}">
<style>
text{{font-family:"DejaVu Sans Mono",Menlo,Consolas,"Liberation Mono",monospace;font-size:14px;white-space:pre}}
#strip{{animation:play {total / 1000:.2f}s step-end infinite}}
@keyframes play{{{"".join(keys)}}}
</style>
<defs>{"".join(defs)}<clipPath id="screen"><rect x="0" y="{TOP}" width="{W:.0f}" height="{H:.0f}"/></clipPath></defs>
<rect width="100%" height="100%" rx="10" fill="{BG}"/>
<circle cx="20" cy="20" r="6" fill="#ff5f56"/><circle cx="40" cy="20" r="6" fill="#ffbd2e"/><circle cx="60" cy="20" r="6" fill="#27c93f"/>
<text x="{W / 2:.0f}" y="25" fill="#888" text-anchor="middle">hpl</text>
<g clip-path="url(#screen)"><g transform="translate(0 {TOP})"><g id="strip">{"".join(strip)}</g></g></g>
</svg>
'''


if __name__ == "__main__":
    dest = ROOT / "docs/demo.svg"
    dest.parent.mkdir(exist_ok=True)
    fr = frames()
    dest.write_text(svg(fr))
    print(f"{dest.relative_to(ROOT)}: {len(fr)} frames, {sum(ms for _, ms in fr) / 1000:.1f}s, {dest.stat().st_size // 1024} KB")
