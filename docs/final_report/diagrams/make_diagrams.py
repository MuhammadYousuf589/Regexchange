"""Generate the SVG diagrams used by the regex-change project report.

Run:  python docs/final_report/diagrams/make_diagrams.py
Writes *.svg next to this file. Standard library only. Automaton diagrams for the worked
example (ab* vs ab+) are drawn from the exact state tables printed by the real engine
(see Chapter 6 of the report); the Thompson-fragment figure is an educational illustration.
"""

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent
FONT = "Segoe UI, Helvetica, Arial, sans-serif"
MONO = "Consolas, 'Courier New', monospace"
INK = "#1f2933"
MUTED = "#52606d"
BLUE = "#2f3f9e"
RED = "#b23a1e"
GREEN = "#17734f"
PAPER = "#fbf8f1"
LINE = "#9aa5b1"

DEFS = f"""<defs>
<marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>
<marker id="arm" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
<path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker>
</defs>"""


def svg(w: int, h: int, body: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'font-family="{FONT}" font-size="13" fill="{INK}">{DEFS}'
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="white"/>' + "".join(body) + "</svg>"
    )


def text(x, y, s, size=13, anchor="middle", weight="normal", fill=INK, mono=False, italic=False):
    fam = f' font-family="{MONO}"' if mono else ""
    st = ' font-style="italic"' if italic else ""
    halo = ' stroke="white" stroke-width="3" paint-order="stroke"' if fill == MUTED else ""
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
        f'fill="{fill}"{fam}{st}{halo}>{escape(s)}</text>'
    )


def box(x, y, w, h, title, lines=(), fill=PAPER, stroke=INK, title_size=14, mono_lines=False, dash=False):
    d = ' stroke-dasharray="6 4"' if dash else ""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="1.4"{d}/>']
    n = len(lines)
    top = y + h / 2 - (n * 16) / 2 + (4 if n == 0 else -2)
    out.append(text(x + w / 2, top + (5 if n == 0 else 0), title, title_size, weight="bold"))
    for i, ln in enumerate(lines):
        out.append(text(x + w / 2, top + 18 + i * 16, ln, 11.5, fill=MUTED, mono=mono_lines))
    return "".join(out)


def arrow(x1, y1, x2, y2, label=None, color=INK, dash=False, lx=0, ly=-6, size=11.5):
    m = "arm" if color == MUTED else "ar"
    d = ' stroke-dasharray="5 4"' if dash else ""
    out = [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.4" marker-end="url(#{m})"{d}/>']
    if label:
        out.append(text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, size, fill=MUTED))
    return "".join(out)


def poly(points, label=None, lpos=None, color=INK):
    pts = " ".join(f"{a},{b}" for a, b in points)
    out = [f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.4" marker-end="url(#ar)"/>']
    if label and lpos:
        out.append(text(lpos[0], lpos[1], label, 11.5, fill=MUTED))
    return "".join(out)


# ---------------------------------------------------------------- automaton drawing
R = 20


def state(x, y, sid, accepting=False, start=False, dead=False, color=BLUE, sub=None, sub_below=False):
    dash = ' stroke-dasharray="4 3"' if dead else ""
    out = [f'<circle cx="{x}" cy="{y}" r="{R}" fill="white" stroke="{color}" stroke-width="1.8"{dash}/>']
    if accepting:
        out.append(f'<circle cx="{x}" cy="{y}" r="{R - 4}" fill="none" stroke="{color}" stroke-width="1.4"/>')
    out.append(text(x, y + 4.5, str(sid), 13, weight="bold", mono=True))
    if start:
        out.append(f'<line x1="{x - R - 34}" y1="{y}" x2="{x - R - 2}" y2="{y}" stroke="{INK}" stroke-width="1.4" marker-end="url(#ar)"/>')
        out.append(text(x - R - 40, y - 6, "start", 11, anchor="middle", fill=MUTED, italic=True))
    if dead:
        out.append(text(x, y + R + 14, "dead / sink", 10.5, fill=MUTED, italic=True))
    if sub:
        out.append(text(x, y + R + 16 if sub_below else y - R - 8, sub, 10.5, fill=MUTED, mono=True))
    return "".join(out)


def edge(p, q, label, bend=0.0, color=INK, loff=10, mono=True):
    (x1, y1), (x2, y2) = p, q
    dx, dy = x2 - x1, y2 - y1
    dist = math.hypot(dx, dy)
    ux, uy = dx / dist, dy / dist
    nx, ny = -uy, ux
    mx, my = (x1 + x2) / 2 + nx * bend, (y1 + y2) / 2 + ny * bend
    # start/end on circle boundary toward control point
    def clip(cx, cy, tx, ty):
        vx, vy = tx - cx, ty - cy
        d = math.hypot(vx, vy)
        return cx + vx / d * R, cy + vy / d * R
    sx, sy = clip(x1, y1, mx, my)
    ex, ey = clip(x2, y2, mx, my)
    path = f"M{sx:.1f},{sy:.1f} Q{mx:.1f},{my:.1f} {ex:.1f},{ey:.1f}"
    lx = 0.25 * sx + 0.5 * mx + 0.25 * ex
    ly = 0.25 * sy + 0.5 * my + 0.25 * ey
    side = 1 if bend >= 0 else -1
    lx += nx * loff * side
    ly += ny * loff * side + 4
    return (
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.4" marker-end="url(#ar)"/>'
        + text(lx, ly, label, 11.5, fill=MUTED, mono=mono)
    )


def loop(p, label, up=True, color=INK):
    x, y = p
    s = -1 if up else 1
    a = (x - 9, y + s * (R - 3))
    b = (x + 9, y + s * (R - 3))
    c1 = (x - 30, y + s * (R + 38))
    c2 = (x + 30, y + s * (R + 38))
    path = f"M{a[0]},{a[1]} C{c1[0]},{c1[1]} {c2[0]},{c2[1]} {b[0]},{b[1]}"
    ly = y + s * (R + 40) + (0 if up else 10)
    return (
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.4" marker-end="url(#ar)"/>'
        + text(x, ly, label, 11.5, fill=MUTED, mono=True)
    )


# ---------------------------------------------------------------- figures
def architecture() -> str:
    b = []
    b.append(text(450, 26, "regex-change: implemented layered architecture (single local process + worker child)", 15, weight="bold"))
    # adapters row
    b.append(box(40, 50, 230, 74, "Browser UI (Tracing Paper)", ["static/index.html, js/*.js, css/*.css", "vanilla ES modules, textContent only"]))
    b.append(box(335, 50, 230, 74, "CLI adapter", ["cli.py (argparse), 5 subcommands:", "compare, trace, export, check-cases, serve"]))
    b.append(box(630, 50, 230, 74, "Test oracle (tests only)", ["Python re, NFA simulation,", "Hypothesis; never in production"], fill="#f1f3f5", dash=True))
    b.append(arrow(155, 124, 155, 168, "fetch JSON (same origin)", lx=-70, ly=4))
    b.append(box(40, 170, 230, 84, "HTTP adapter", ["web.py: FastAPI + uvicorn", "127.0.0.1 only, Host/Origin/size guards", "GET /api/dialect, POST compare/trace/export"]))
    b.append(arrow(155, 254, 155, 296, "run_job: 1 slot, 5 s timeout", lx=-75, ly=4))
    b.append(box(40, 298, 230, 74, "Worker process", ["worker.py: multiprocessing 'spawn'", "terminate/kill/join on timeout"]))
    b.append(arrow(270, 335, 330, 335))
    b.append(arrow(450, 124, 450, 166))
    # core
    b.append(f'<rect x="330" y="168" width="530" height="300" rx="10" fill="#f6f7fb" stroke="{BLUE}" stroke-width="1.6"/>')
    b.append(text(595, 190, "Pure analysis core (no HTTP, no regex/automata library)", 13.5, weight="bold", fill=BLUE))
    b.append(box(350, 204, 155, 110, "language/", ["tokens.py  lexer.py", "parser.py  ast.py", "validation.py", "-> AST + diagnostics"], mono_lines=True))
    b.append(box(520, 204, 155, 110, "automata/", ["nfa.py  dfa.py", "minimize.py  trace.py", "models.py", "-> NFA, DFA, min DFA"], mono_lines=True))
    b.append(box(690, 204, 155, 110, "analysis/", ["compare.py (BFS)", "budget.py  report.py", "graphs.py  cases.py", "-> report, cases"], mono_lines=True))
    b.append(arrow(505, 259, 518, 259))
    b.append(arrow(675, 259, 688, 259))
    b.append(box(350, 330, 495, 52, "Budget (one per request)", ["NFA 5000 | DFA 2000 per side | 100000 product pairs | 2 s deadline"]))
    b.append(box(350, 396, 495, 56, "Outputs", ["ComparisonReport (canonical JSON), trace payload, graph JSON,", "versioned case bundle (schema 1.0, dialect ascii-fullmatch-v1)"]))
    b.append(text(450, 498, "Nothing is stored server-side; the browser stores only the theme choice (localStorage).", 12, fill=MUTED))
    return svg(900, 515, b)


def pipeline() -> str:
    b = []
    b.append(text(470, 24, "Processing pipeline for one comparison (old and new patterns compiled independently)", 15, weight="bold"))
    steps = [
        ("1 Source checks", ["length <= 256", "printable ASCII only"], "validation.check_source"),
        ("2 Lexing", ["mode-aware lexer", "tokens + spans"], "lexer.Lexer"),
        ("3 Parsing", ["recursive descent", "immutable AST"], "parser.parse"),
        ("4 AST validation", ["depth, size, bounds", "group depth <= 32"], "validation.validate"),
        ("5 Thompson NFA", ["epsilon-NFA", "<= 5000 states"], "nfa.build_nfa"),
        ("6 Subset DFA", ["symbol classes", "sink; <= 2000"], "dfa.build_dfa"),
        ("7 Minimization", ["Hopcroft", "canonical ids"], "minimize.minimize"),
    ]
    x0, y0, w, h, gap = 20, 50, 122, 92, 12
    for i, (t, ls, f) in enumerate(steps):
        x = x0 + i * (w + gap)
        b.append(box(x, y0, w, h, t, ls, title_size=12.5))
        b.append(text(x + w / 2, y0 + h + 16, f, 10, fill=BLUE, mono=True))
        if i < len(steps) - 1:
            b.append(arrow(x + w, y0 + h / 2, x + w + gap, y0 + h / 2))
    b.append(text(20, 186, "Steps 1-4 failing -> InvalidPatternsError (diagnostics for both sides) -> CLI exit 2 / HTTP 422. Never a verdict.", 11.5, anchor="start", fill=RED))
    # second row
    y1 = 220
    lastx = x0 + 6 * (w + gap) + w / 2
    b.append(poly([(lastx, y0 + h + 22), (lastx, y1 - 10), (870, y1 - 10), (870, y1)]))
    b.append(box(700, y1, 240, 96, "8 Product BFS", ["both minimized DFAs, joint classes", "shortlex order, pruning of dead pairs", "<= 100000 pairs, deadline"], title_size=13))
    b.append(text(820, y1 + 112, "compare.search_product", 10, fill=BLUE, mono=True))
    b.append(arrow(700, y1 + 48, 610, y1 + 48))
    b.append(box(370, y1, 240, 96, "9 Witnesses + verdict", ["added = new minus old", "removed = old minus new", "equivalent/expanded/narrowed/changed"], title_size=13))
    b.append(text(490, y1 + 112, "report._derive", 10, fill=BLUE, mono=True))
    b.append(arrow(370, y1 + 48, 280, y1 + 48))
    b.append(box(40, y1, 240, 96, "10 Report", ["canonical JSON (sorted, ASCII)", "metrics, graphs (<=150 states),", "limits; optional case bundle"], title_size=13))
    b.append(text(160, y1 + 112, "report.ComparisonReport", 10, fill=BLUE, mono=True))
    b.append(f'<rect x="20" y="358" width="920" height="46" rx="8" fill="#fff4e5" stroke="#c77700"/>')
    b.append(text(480, 377, "Any BudgetExceeded in steps 5-8 (NFA/DFA states, product pairs, 2 s deadline) -> status INCONCLUSIVE:", 12, fill="#7a4a00"))
    b.append(text(480, 395, "relation and booleans null, fixed-text reason, partial metrics; a witness already found is kept (it is provably final).", 12, fill="#7a4a00"))
    return svg(960, 418, b)


def lexparse() -> str:
    b = []
    b.append(text(400, 24, "Lexing and parsing \"ab*\" (exact engine output)", 15, weight="bold"))
    src = "ab*"
    for i, ch in enumerate(src):
        x = 60 + i * 44
        b.append(f'<rect x="{x}" y="44" width="40" height="36" fill="{PAPER}" stroke="{INK}"/>')
        b.append(text(x + 20, 68, ch, 18, mono=True, weight="bold"))
        b.append(text(x + 20, 96, str(i), 10, fill=MUTED, mono=True))
    b.append(text(60, 116, "source positions (zero-based)", 10.5, anchor="start", fill=MUTED))
    toks = [
        ("CharTok", "code=97 'a'", "[0,1)"),
        ("CharTok", "code=98 'b'", "[1,2)"),
        ("QuantTok", "min=0 max=None", "[2,3)"),
        ("Punct EOF", "end of pattern", "[3,3)"),
    ]
    for i, (k, v, sp) in enumerate(toks):
        y = 136 + i * 52
        b.append(box(40, y, 200, 46, k, [f"{v}  span {sp}"], title_size=12))
    b.append(arrow(250, 240, 330, 240, "parser pulls tokens", ly=-8))
    # AST tree
    b.append(box(470, 60, 210, 46, "Concat", ["span [0,3)"], fill="#eef1fb", stroke=BLUE))
    b.append(box(360, 170, 170, 46, "CharSet {a}", ["span [0,1)"], fill="#eef1fb", stroke=BLUE))
    b.append(box(590, 170, 190, 46, "Repeat min=0 max=None", ["span [1,3)"], fill="#eef1fb", stroke=BLUE, title_size=12))
    b.append(box(600, 280, 170, 46, "CharSet {b}", ["span [1,2)"], fill="#eef1fb", stroke=BLUE))
    b.append(arrow(540, 106, 460, 168))
    b.append(arrow(610, 106, 680, 168))
    b.append(arrow(685, 216, 685, 278))
    b.append(text(575, 360, "Literals, '.', escapes and [classes] all become CharSet nodes (a frozenset of ASCII codes).", 11, fill=MUTED))
    return svg(820, 380, b)


def thompson() -> str:
    b = []
    b.append(text(450, 24, "Thompson fragments as implemented in nfa.py (educational illustration; state numbers schematic)", 14.5, weight="bold"))
    def frag_title(x, y, s):
        b.append(text(x, y, s, 13, weight="bold", anchor="start"))
    # CharSet
    frag_title(30, 58, "CharSet {c}: two states, one labelled edge")
    b.append(state(70, 100, "s"))
    b.append(state(200, 100, "f", accepting=True))
    b.append(edge((70, 100), (200, 100), "c"))
    # Empty
    frag_title(470, 58, "Empty / {0}: two states, one epsilon edge")
    b.append(state(510, 100, "s"))
    b.append(state(640, 100, "f", accepting=True))
    b.append(edge((510, 100), (640, 100), "eps", mono=False))
    # Concat
    frag_title(30, 168, "Concat XY: child fragments chained by epsilon (no new states)")
    b.append(box(40, 190, 110, 46, "X", title_size=14))
    b.append(box(220, 190, 110, 46, "Y", title_size=14))
    b.append(arrow(150, 213, 220, 213, "eps"))
    # Alternation
    frag_title(470, 168, "Alternation X|Y: new start and accept")
    b.append(state(500, 240, "s"))
    b.append(box(590, 186, 100, 40, "X", title_size=13))
    b.append(box(590, 254, 100, 40, "Y", title_size=13))
    b.append(state(790, 240, "f", accepting=True))
    b.append(arrow(518, 231, 590, 206, "eps", ly=-4))
    b.append(arrow(518, 249, 590, 274, "eps", ly=12))
    b.append(arrow(690, 206, 772, 231, "eps", ly=-4))
    b.append(arrow(690, 274, 772, 249, "eps", ly=12))
    # Star
    frag_title(30, 330, "Star X* = {0,}: s -> X, s -> f, X.accept -> X.start, X.accept -> f")
    b.append(state(70, 410, "s"))
    b.append(box(160, 388, 110, 44, "X", title_size=14))
    b.append(state(370, 410, "f", accepting=True))
    b.append(arrow(90, 410, 160, 410, "eps"))
    b.append(arrow(270, 410, 350, 410, "eps"))
    b.append(f'<path d="M265,388 C250,350 180,350 170,386" fill="none" stroke="{INK}" stroke-width="1.4" marker-end="url(#ar)"/>')
    b.append(text(218, 356, "eps (repeat)", 11, fill=MUTED))
    b.append(f'<path d="M75,430 C120,480 320,480 365,430" fill="none" stroke="{INK}" stroke-width="1.4" marker-end="url(#ar)"/>')
    b.append(text(220, 476, "eps (skip)", 11, fill=MUTED))
    # bounded repeat
    frag_title(470, 330, "Bounded X{m,n}: m mandatory copies, then nested optionals")
    b.append(text(470, 360, "c{2,4}  becomes  c c (c (c)?)?", 13, anchor="start", mono=True))
    b.append(text(470, 384, "X{m,}  becomes  m copies followed by X*", 13, anchor="start", mono=True))
    b.append(text(470, 408, "X+ = X{1,}    X? = X{0,1}", 13, anchor="start", mono=True))
    b.append(text(470, 436, "Each copy is rebuilt from the child AST, so", 11.5, anchor="start", fill=MUTED))
    b.append(text(470, 452, "((a{100}){100}){100} is stopped by the 5000-state", 11.5, anchor="start", fill=MUTED))
    b.append(text(470, 468, "NFA budget during expansion (INCONCLUSIVE).", 11.5, anchor="start", fill=MUTED))
    return svg(900, 495, b)


def nfa_ab_star() -> str:
    b = []
    b.append(text(420, 24, "Exact Thompson NFA for \"ab*\" (6 states; start 0, accept 5)", 15, weight="bold"))
    pos = {0: (80, 120), 1: (200, 120), 2: (320, 120), 3: (460, 120), 4: (600, 120), 5: (740, 120)}
    b.append(state(*pos[0], 0, start=True))
    for s in (1, 2, 3, 4):
        b.append(state(*pos[s], s))
    b.append(state(*pos[5], 5, accepting=True))
    b.append(edge(pos[0], pos[1], "a"))
    b.append(edge(pos[1], pos[2], "eps", mono=False))
    b.append(edge(pos[2], pos[3], "eps", mono=False))
    b.append(edge(pos[3], pos[4], "b"))
    b.append(edge(pos[4], pos[3], "eps", bend=-45, mono=False))
    b.append(edge(pos[4], pos[5], "eps", mono=False))
    b.append(edge(pos[2], pos[5], "eps (skip b*)", bend=90, mono=False))
    b.append(text(420, 250, "CharSet a: states 0-1.  Concat link 1->2.  Star fragment for b*: start 2, inner CharSet b 3-4, accept 5.", 11.5, fill=MUTED))
    return svg(840, 268, b)


def dfa_min(title, rows, accepting, sink, labels_pos, subsets=None) -> str:
    return ""


def dfas_ab() -> str:
    b = []
    b.append(text(450, 24, "Subset DFA and minimized DFA for \"ab*\" (exact engine tables)", 15, weight="bold"))
    # left: subset DFA
    b.append(text(220, 52, "Subset DFA: 4 states (classes [^ab], a, b)", 12.5, weight="bold"))
    p = {0: (70, 150), 2: (220, 150), 3: (370, 150), 1: (220, 280)}
    b.append(state(*p[0], 0, start=True, sub="{0}"))
    b.append(state(*p[2], 2, accepting=True, sub="{1,2,3,5}"))
    b.append(state(*p[3], 3, accepting=True, sub="{3,4,5}", sub_below=True))
    b.append(state(*p[1], 1, dead=True))
    b.append(edge(p[0], p[2], "a"))
    b.append(edge(p[2], p[3], "b"))
    b.append(loop(p[3], "b", up=True))
    b.append(edge(p[0], p[1], "[^a]", bend=-10, loff=14))
    b.append(edge(p[2], p[1], "[^b]", loff=18))
    b.append(edge(p[3], p[1], "[^b]", bend=10, loff=14))
    b.append(text(220, 345, "state 1 = empty NFA subset (rejecting sink, loops on all codes)", 10.5, fill=MUTED))
    # right: minimized
    b.append(f'<line x1="455" y1="45" x2="455" y2="350" stroke="{LINE}" stroke-dasharray="4 4"/>')
    b.append(text(680, 52, "Minimized DFA: 3 states (blocks {0},{1},{2,3})", 12.5, weight="bold"))
    q = {0: (560, 150), 2: (760, 150), 1: (660, 280)}
    b.append(state(*q[0], 0, start=True))
    b.append(state(*q[2], 2, accepting=True))
    b.append(state(*q[1], 1, dead=True))
    b.append(edge(q[0], q[2], "a"))
    b.append(loop(q[2], "b", up=True))
    b.append(edge(q[0], q[1], "[^a]", bend=-10, loff=14))
    b.append(edge(q[2], q[1], "[^b]", bend=10, loff=14))
    b.append(text(680, 345, "DFA states 2 and 3 are equivalent and merge", 10.5, fill=MUTED))
    return svg(900, 362, b)


def min_ab_plus() -> str:
    b = []
    b.append(text(420, 24, "Minimized DFA for \"ab+\" (4 states; DFA had 5, states 3 and 4 merged)", 15, weight="bold"))
    q = {0: (90, 120), 2: (300, 120), 3: (510, 120), 1: (300, 250)}
    b.append(state(*q[0], 0, start=True))
    b.append(state(*q[2], 2))
    b.append(state(*q[3], 3, accepting=True))
    b.append(state(*q[1], 1, dead=True))
    b.append(edge(q[0], q[2], "a"))
    b.append(edge(q[2], q[3], "b"))
    b.append(loop(q[3], "b", up=True))
    b.append(edge(q[0], q[1], "[^a]", bend=-12, loff=14))
    b.append(edge(q[2], q[1], "[^b]", loff=18))
    b.append(edge(q[3], q[1], "[^b]", bend=12, loff=14))
    b.append(text(660, 110, "table (classes [^ab], a, b):", 11.5, anchor="start", weight="bold"))
    rows = ["0: (1, 2, 1)  start", "1: (1, 1, 1)  sink", "2: (1, 1, 3)", "3: (1, 1, 3)  accepting"]
    for i, r in enumerate(rows):
        b.append(text(660, 132 + i * 18, r, 11.5, anchor="start", mono=True))
    return svg(840, 300, b)


def product() -> str:
    b = []
    b.append(text(450, 24, "Product BFS for old \"ab*\" x new \"ab+\" (exact run: 3 pairs admitted)", 15, weight="bold"))
    P = {(0, 0): (110, 130), (2, 2): (380, 130), (2, 3): (650, 130), (1, 1): (380, 290)}
    def pair(xy, lab, note, kind):
        x, y = xy
        fill = {"start": "white", "removed": "#fdecea", "both": "#e8f5ee", "pruned": "#f1f3f5"}[kind]
        stroke = {"start": INK, "removed": RED, "both": GREEN, "pruned": LINE}[kind]
        dash = ' stroke-dasharray="5 4"' if kind == "pruned" else ""
        out = [f'<rect x="{x - 62}" y="{y - 26}" width="124" height="52" rx="26" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>']
        out.append(text(x, y - 3, lab, 14, weight="bold", mono=True))
        out.append(text(x, y + 14, note, 10.5, fill=MUTED))
        return "".join(out)
    b.append(pair(P[(0, 0)], "(0, 0)", "both reject", "start"))
    b.append(pair(P[(2, 2)], "(2, 2)", "old acc, new rej", "removed"))
    b.append(pair(P[(2, 3)], "(2, 3)", "both accept", "both"))
    b.append(pair(P[(1, 1)], "(1, 1)", "both dead", "pruned"))
    b.append(f'<line x1="14" y1="130" x2="46" y2="130" stroke="{INK}" marker-end="url(#ar)"/>')
    b.append(arrow(172, 130, 316, 130, "'a'", ly=-8))
    b.append(arrow(442, 130, 586, 130, "'b'", ly=-8))
    b.append(f'<path d="M690,104 C720,50 600,50 630,104" fill="none" stroke="{INK}" stroke-width="1.4" marker-end="url(#ar)"/>')
    b.append(text(660, 58, "'b' (already seen)", 11, fill=MUTED))
    b.append(arrow(140, 156, 340, 268, "[^ab], 'b'", color=MUTED, dash=True, lx=-30, ly=8))
    b.append(arrow(380, 156, 380, 262, "[^ab], 'a'", color=MUTED, dash=True, lx=36, ly=0))
    b.append(arrow(620, 156, 420, 268, "[^ab], 'a'", color=MUTED, dash=True, lx=34, ly=8))
    b.append(text(380, 336, "pruned: not stored, not counted (no unresolved direction reachable)", 11, fill=MUTED))
    b.append(f'<rect x="40" y="356" width="820" height="62" rx="8" fill="{PAPER}" stroke="{LINE}"/>')
    b.append(text(450, 378, "removed witness = path to (2,2) = \"a\"  (first pair where old accepts and new rejects)", 12.5, fill=RED, weight="bold"))
    b.append(text(450, 400, "added: queue empties with no pair where new accepts and old rejects -> proved empty -> relation narrowed", 12.5, fill=GREEN, weight="bold"))
    return svg(900, 432, b)


def worker_seq() -> str:
    b = []
    b.append(text(450, 24, "HTTP request life cycle (web.py + worker.py)", 15, weight="bold"))
    cols = [("Browser", 90), ("Guard middleware", 270), ("FastAPI route", 450), ("Runner / SLOT", 630), ("Spawned child", 810)]
    for name, x in cols:
        b.append(box(x - 75, 40, 150, 34, name, title_size=12.5))
        b.append(f'<line x1="{x}" y1="74" x2="{x}" y2="520" stroke="{LINE}" stroke-dasharray="4 4"/>')
    msgs = [
        (90, 270, 100, "POST /api/compare (JSON)"),
        (270, 270, 128, "Host? Origin? Sec-Fetch-Site? Content-Type? size <= 32 KiB?"),
        (270, 90, 156, "400 / 403 / 413 / 415 / 408 on failure"),
        (270, 450, 184, "replay body"),
        (450, 450, 212, "strict JSON: exact keys, strings (else 422 invalid_request)"),
        (450, 630, 240, "run_job(compare)"),
        (630, 450, 268, "SLOT busy -> WorkerBusy -> 429 Retry-After: 1"),
        (630, 810, 296, "start 'spawn' process, send job"),
        (810, 810, 324, "analyze_patterns (own 2 s Budget)"),
        (810, 630, 352, "result dict via pipe"),
        (630, 630, 380, "no result in 5 s -> terminate, join, kill, join"),
        (630, 450, 408, "outcome (COMPLETE / INCONCLUSIVE / INVALID / timeout)"),
        (450, 90, 436, "200 report | 422 INVALID | 200 INCONCLUSIVE 'worker timeout' | 500"),
    ]
    for x1, x2, y, lab in msgs:
        if x1 == x2:
            b.append(f'<rect x="{x1 - 6}" y="{y - 10}" width="12" height="20" fill="{PAPER}" stroke="{INK}"/>')
            anchor = "end" if x1 > 700 else "start"
            dx = -12 if anchor == "end" else 12
            b.append(text(x1 + dx, y + 4, lab, 11, anchor=anchor, fill=MUTED))
        else:
            col = RED if ("400" in lab or "429" in lab) else INK
            b.append(arrow(x1, y, x2, y, lab, color=MUTED if col == RED else INK, ly=-5, size=11))
    b.append(text(450, 470, "Slot is released in a finally block after the child is joined; one analysis runs at a time, nothing is queued.", 11.5, fill=MUTED))
    b.append(text(450, 490, "Security headers (CSP, nosniff, no-store, DENY, CORP/COOP) are added to every response; no CORS headers.", 11.5, fill=MUTED))
    return svg(900, 530, b)


def ui_nav() -> str:
    b = []
    b.append(text(450, 24, "UI navigation and states (static/js/app.js, view/*.js)", 15, weight="bold"))
    b.append(box(30, 50, 260, 70, "Pattern sheets", ["Old / New inputs (max 256), counters", "Examples menu, Swap (Alt+S)"]))
    b.append(box(320, 50, 260, 70, "Compare (Ctrl+Enter)", ["POST /api/compare", "stale notice if inputs change"]))
    b.append(box(610, 50, 260, 70, "Header tools", ["Dialect sheet (GET /api/dialect)", "Theme System/Light/Dark, Shortcuts (?)"]))
    b.append(arrow(290, 85, 320, 85))
    b.append(arrow(450, 120, 450, 150))
    b.append(box(130, 152, 640, 60, "Verdict band (aria-live)", ["Idle | Comparing | Proved: Equivalent / Expanded / Narrowed / Changed | Inconclusive | Not compared (invalid) | error"]))
    b.append(arrow(450, 212, 450, 240))
    tabs = [("Differences", ["added / removed rows", "witness, Copy, Trace this"]),
            ("Trace", ["POST /api/trace x2", "state per prefix"]),
            ("Automata", ["Old/New x NFA/DFA/Min", "SVG graph or table"]),
            ("Metrics", ["states per stage", "limits used"])]
    for i, (t, ls) in enumerate(tabs):
        x = 30 + i * 215
        b.append(box(x, 242, 195, 70, t, ls))
    b.append(edge((322, 312), (527, 312), "Show in Automata", bend=30, mono=False))
    b.append(box(130, 360, 640, 52, "Export bar", ["Download report JSON (always)  |  Download regression cases (COMPLETE only, POST /api/export)"]))
    return svg(900, 425, b)


FIGS = {
    "architecture.svg": architecture,
    "pipeline.svg": pipeline,
    "lexparse.svg": lexparse,
    "thompson.svg": thompson,
    "nfa_ab_star.svg": nfa_ab_star,
    "dfa_ab_star.svg": dfas_ab,
    "min_ab_plus.svg": min_ab_plus,
    "product.svg": product,
    "worker_seq.svg": worker_seq,
    "ui_nav.svg": ui_nav,
}

if __name__ == "__main__":
    for name, fn in FIGS.items():
        (OUT / name).write_text(fn(), encoding="utf-8")
        print("wrote", name)
