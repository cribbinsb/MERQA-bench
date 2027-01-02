"""One self-contained HTML page for a run."""
from collections import defaultdict
from html import escape

from .score import CATEGORY_FULL, SOURCE_MOST, alone, mean
from .taxonomy import AXES, CATEGORIES

MIN_N = 50
NAMES = {"cctv": "CCTV", "text": "text only", "tiny": "tiny, under 5 min", "small": "small, to 1 h", "medium": "medium, 1–10 h",
         "large": "large, 10–100 h", "huge": "huge, 100 h or more",
         "moments": "find moments", "options": "pick from options", "exact": "exact answer", "cant_tell": "can’t tell", "nothing": "nothing happened"}
CSS = """
:root{--s:#fff;--page:#f9f9f9;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--base:#c2c2c2;--c1:#257de0;--lo:#cce3fd}
@media(prefers-color-scheme:dark){:root{--s:#191919;--page:#0b0b0b;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--base:#474747;--c1:#338ced;--lo:#0e3d7e}}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,sans-serif}main{max-width:1000px;margin:auto;padding:24px 16px}
section{background:var(--s);border-radius:8px;padding:16px 20px;margin:16px 0;overflow-x:auto}h1{font-size:22px}h2{font-size:17px;margin:0 0 4px}
p,.n{color:var(--ink2);margin:4px 0 12px}.tiles{display:flex;flex-wrap:wrap;gap:32px}.tile b{display:block;font-size:32px;line-height:1.2}
.row{display:grid;grid-template-columns:170px 1fr 60px 90px;gap:10px;align-items:center;height:26px}.row:hover{background:var(--grid)}
.bar{position:relative;height:14px;border-left:1px solid var(--base)}.bar i{position:absolute;left:0;top:0;height:14px;background:var(--c1);border-radius:0 4px 4px 0}
.bar u{position:absolute;top:6px;height:2px;background:var(--ink)}.bar s{position:absolute;top:-3px;height:20px;width:2px;background:var(--ink2)}
.v{text-align:right;font-variant-numeric:tabular-nums}h3{font-size:14px;margin:16px 0 4px}
table{border-collapse:separate;border-spacing:2px}td,th{padding:7px 10px;text-align:center;font-weight:400}th{color:var(--ink2)}
td.x{color:var(--ink2);background:repeating-linear-gradient(45deg,var(--grid) 0 2px,transparent 2px 7px)}td.f{color:var(--ink2)}
svg text{fill:var(--ink2);font-size:12px}svg .d{fill:var(--ink)}"""


def name(v):
    return NAMES.get(v, str(v).replace("_", " "))


def pct(x):
    return "–" if x is None else f"{100 * x:.0f}"


def bars(cells, min_n):
    out = []
    for v, c in cells.items():
        if not c["n"]:
            continue
        few = c["n_in_range"] < min_n or c["score"] is None
        why = "not supported" if not c["n_in_range"] else "too few" if few else ""
        inner, tip = "", f"{name(v)}: {c['n']} questions, {c['groups']} recording groups"
        if not few:
            inner = f"<i style='width:{100 * c['score']:.1f}%'></i>"
            if c["range"]:
                lo, hi = c["range"]
                inner += f"<u style='left:{100 * lo:.1f}%;width:{100 * (hi - lo):.1f}%'></u>"
                tip += f"; 95% range {pct(lo)} to {pct(hi)}"
            if c["guess"]:
                inner += f"<s style='left:{100 * c['guess']:.1f}%'></s>"
                tip += f"; guessing {pct(c['guess'])}"
        out.append(f"<div class=row title='{escape(tip)}'><span>{escape(name(v))}</span><span class=bar>{inner}</span>"
                   f"<span class=v>{why and '–' or pct(c['score'])}</span><span class=n style='margin:0'>{why or str(c['n']) + ' qs'}</span></div>")
    return "".join(out)


def heat(rows, down, across, min_n):
    g = defaultdict(list)
    for r in rows:
        g[r[down], r[across]].append(r)
    out = ["<table><tr><th></th>" + "".join(f"<th>{escape(name(a))}</th>" for a in AXES[across]) + "</tr>"]
    for d in AXES[down]:
        out.append(f"<tr><th style='text-align:right'>{escape(name(d))}</th>")
        for a in AXES[across]:
            cell = g[d, a]
            inside = [r for r in cell if r["in_range"]]
            tip = f"title='{escape(name(d))}, {escape(name(a))}: {len(cell)} questions'"
            if cell and not inside:
                out.append(f"<td class=x {tip}>not supported</td>")
            elif len(inside) < min_n:
                out.append(f"<td class=f {tip}>{len(cell) or ''}{' qs' if cell else ''}</td>")
            else:
                s = mean([r["score"] for r in inside])
                strong = ";color:#fff" if s > 0.75 else ""
                out.append(f"<td {tip} style='background:color-mix(in oklab,var(--c1) {100 * s:.0f}%,var(--lo)){strong}'>{pct(s)}</td>")
        out.append("</tr>")
    return "".join(out) + "</table>"


def curve(rows):
    """Nested questions only: the same wording asked over growing scopes."""
    g = defaultdict(list)
    for r in rows:
        if r["nest"] and r["in_range"]:
            g[r["haystack"]].append(r["score"])
    pts = [(h, mean(g[h]), len(g[h])) for h in AXES["haystack"] if g[h]]
    if len(pts) < 2:
        return ""
    x, y = lambda i: 60 + i * 150, lambda s: 190 - 170 * s
    w = x(len(pts) - 1) + 80
    s = "".join(f"<line x1=40 x2={w - 40} y1={y(t)} y2={y(t)} stroke='var(--grid)'/><text x=32 y={y(t) + 4} text-anchor=end>{int(100 * t)}</text>" for t in (0, .5, 1))
    s += f"<polyline fill=none stroke='var(--c1)' stroke-width=2 points='{' '.join(f'{x(i)},{y(p[1])}' for i, p in enumerate(pts))}'/>"
    for i, (h, v, n) in enumerate(pts):
        s += (f"<g><title>{escape(name(h))}: {pct(v)} on {n} questions</title><circle cx={x(i)} cy={y(v)} r=14 fill=transparent />"
              f"<circle cx={x(i)} cy={y(v)} r=5 fill='var(--c1)' stroke='var(--s)' stroke-width=2 /></g><text class=d x={x(i)} y={y(v) - 12} text-anchor=middle>{pct(v)}</text>"
              f"<text x={x(i)} y=212 text-anchor=middle>{escape(name(h))}</text><text x={x(i)} y=228 text-anchor=middle>{n} qs</text>")
    return ("<section><h2>Haystack curve</h2><p>The same questions asked over more and more footage. "
            f"Each point averages the questions at that size.</p><svg width={w} height=236 role=img aria-label='Score by haystack size'>{s}</svg></section>")


def tile(label, value, rng=None, unit=""):
    r = f"<span class=n>95% range {pct(rng[0])} to {pct(rng[1])}</span>" if rng else ""
    return f"<div class=tile><span class=n>{label}</span><b>{pct(value)}{unit if value is not None else ''}</b>{r}</div>"


def conversations(title, about, sq):
    if not sq["n"]:
        return ""
    return (f"<section><h2>{title}</h2><p>{sq['n']} {about} {sq['n_in_range']} are within the system's limits. They're scored apart, and aren't in any other number here.</p><div class=tiles>"
            f"{tile('Every part right', sq['score'], sq['range'])}{tile('First parts', sq['first_parts'])}{tile('Later parts', sq['later_parts'])}{tile('All parts', sq.get('all_parts'))}</div></section>")


def alerts(x):
    if not x or not x["n"]:
        return ""
    rate = lambda v: "–" if v is None else f"{v:,.0f}" if v >= 10 else f"{v:.2g}"
    rng = x["false_range"]
    plain = lambda label, value, note="": f"<div class=tile><span class=n>{label}</span><b>{value}</b><span class=n>{note}</span></div>"
    return (f"<section><h2>Standing alerts</h2><p>{x['n']} rules given before the footage plays. {x['n_in_range']} are within the system's limits, and {x['answered']} of those had a valid reply. They're scored apart, and aren't in any other number here.</p><div class=tiles>"
            f"{tile('Events told of, out of 100', x['told'], x['told_range'])}{plain('False alerts an hour of footage', rate(x['false_per_hour']), f'95% range {rate(rng[0])} to {rate(rng[1])}' if rng else '')}"
            f"{plain('Typical delay', rate(x['delay']) + (' s' if x['delay'] is not None else ''), 'median, for the events told of')}{tile('Rules that never come true, kept quiet', x['never_quiet'])}</div>"
            f"<p>{x['late']} alerts came more than a minute late, and counted neither way. Nothing here proves that the system didn't look ahead.</p></section>")


def transcripts(x):
    if not x or not x["n"]:
        return ""
    names = {"one_text": "As one text", "by_speaker": "Each speaker apart", "long": "Three minutes or more"}
    rows = "".join(f"<tr><th style='text-align:left'>{names[k]}</th><td>{v['n']}</td><td>{v['words']:,}</td><td>{pct(v['score'])}</td><td>{pct(v['error_rate'])}%</td></tr>" for k, v in x["kinds"].items() if v["n"])
    return (f"<section><h2>Transcription</h2><p>{x['n']} questions that ask for every word said in part of a recording. {x['n_in_range']} are within the system's limits, and {x['answered']} of those had a valid reply. They're scored apart, and aren't in any other number here.</p><div class=tiles>"
            f"{tile('Average score', x['score'], x['range'])}{tile('Word error rate, all words together (lower is better)', x['error_rate'], x['error_range'], '%')}</div>"
            f"<table><tr><th></th><th>questions</th><th>words</th><th>score</th><th>word error rate</th></tr>{rows}</table></section>")


def render(res, title="MERQA-bench run", min_n=MIN_N):
    ct, rows, sq = res["cant_tell"], alone(res["rows"]), res.get("sequences") or {"n": 0}
    more = [("Answer and evidence both right", res["both"]), ("Find questions, with exact boundaries", res["bounded"]),
            ("Right moment in the first 5 ranges", res["top5"]), ("Right moment in the first 12 ranges", res["top12"]),
            ("Above guessing (0 is guessing, 100 is perfect)", res["above_guessing"]),
            (f"Said “can’t tell” when it was right ({ct['n']} questions)", ct["said_when_right"]),
            ("Said “can’t tell” when it was wrong", ct["said_wrongly"])]
    rk, tr, sv = res["ranked"], res["trained"], res["surveillance"]
    if rk["n"]:
        more += [(f"Find-all lists ({rk['n']} questions): average precision", rk["ap"]), ("… events found in the first 5 ranges", rk["found5"]), ("… in the first 12", rk["found12"]),
                 ("… in the first 50", rk["found50"]), ("… lists that find at least half the events", rk["reached_half"])]
    axes = {"category": "Camera category", "understanding": "Understanding", "reasoning": "Reasoning", "devices": "Devices",
            "haystack": "Haystack size", "similar_haystack": "Footage from the same kind of camera", "left_to_search": "Footage left to search, once the question has said where", "asked_with": "What the question is asked with", "verification": "Verification of the answers", "format": "Answer format", "type": "Question type",
            "answer_kind": "Kind of answer", "source": "Source"}
    prof = "".join(f"<h3>{t}</h3>{bars(res['axes'][a], min_n)}" for a, t in axes.items() if a in res["axes"])
    warn = f"<p>{res['missing_or_invalid']} replies were missing, late or invalid, and scored 0.</p>" if res["missing_or_invalid"] else ""
    multi = (conversations("Hard set", "conversations of three to five linked questions, most needing several cameras.", res.get("hard") or {"n": 0})
             + conversations("Multi-part questions", "sequences of two or more parts, asked one at a time. The hard set isn't among them.", sq) + alerts(res.get("alerts")) + transcripts(res.get("transcripts")))
    limits = {k: v for k, v in res["profile"].items() if k not in ("system", "trained_on", "camera_layout")}
    seen = (f"<p><b>Declared training footage:</b> {tr['n']} of these questions use footage the system was trained on. In-range score on those: {pct(tr['score'])}. On the rest: {pct(tr['score_without'])}.</p>"
            if res["profile"].get("trained_on") else "")
    said = f"<p>Declared limits: {escape(', '.join(f'{k} {v}' for k, v in limits.items()))}</p>" if limits else ""
    wrong = f"<p>Wrong ranges per hour of footage before half the events were found, on the lists that got that far: {rk['wrong_per_hour']:.2g}</p>" if rk["wrong_per_hour"] is not None else ""
    less = [f"{name(c)} at {100 * v['weight']:.0f}%" for c, v in res["counts_as"].items() if v["weight"] < 1]
    weights = (f"No source counts as more than {SOURCE_MOST} questions of its category, and a category left with fewer than {CATEGORY_FULL} counts for proportionally less"
               f"{': here, ' + ', '.join(less) if less else ''}. The bars below are plain averages. Scoring rule {res['rule']}.")
    return f"""<!DOCTYPE html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>{escape(title)}</title><style>{CSS}</style><main>
<h1>{escape(title)}</h1><section><div class=tiles>{tile('MERQA score', res['merqa'], res['merqa_range'])}{tile('In-range score', res['in_range'], res['in_range_range'])}{tile('Surveillance (CCTV and indoor), in range', sv['score'], sv['range']) if sv['n'] else ''}{tile('Questions covered', res['coverage'], None, '%')}</div>
<p>{res['n']} questions. The MERQA score averages the camera categories present, and counts unsupported questions as 0. {weights}</p>{said}{seen}{warn}</section>{multi}
<section><h2>Profile</h2><p>Bar: score out of 100 on supported questions. Thin line: 95% range. Upright mark: score from guessing. Groups under {min_n} questions aren't scored.</p>{prof}</section>
<section><h2>Understanding by reasoning</h2><p>Score out of 100. Small cells show only the number of questions.</p>{heat(rows, 'understanding', 'reasoning', min_n)}</section>
<section><h2>Devices by understanding</h2>{heat(rows, 'devices', 'understanding', min_n)}</section>{curve(rows)}
<section><h2>Other measures</h2><table>{''.join(f"<tr><th style='text-align:left'>{k}</th><td>{pct(v)}</td></tr>" for k, v in more)}</table>{wrong}</section></main></html>"""
