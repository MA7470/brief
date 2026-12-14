#!/usr/bin/env python3
"""Render Mohammed's Daily Brief into the public page + PDF.

Source: the brief repo's clean files (Documents/GitHub/daily-brief/out/<date>.md);
falls back to the cron audit file (~/.hermes/cron/output/<job>/<stamp>.md, "## Response").

Output (docs/, published by GitHub Pages):
  index.html, briefs/<date>.html, briefs/<date>.pdf, latest.pdf, index.json
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
HERMES = Path.home() / "AppData/Local/hermes"
BRIEF_REPO_OUT = Path("C:/Users/qtr_q/Documents/GitHub/daily-brief/out")
JOB = "6eeba6f51b2c"
EDGE = Path(r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
DOCS = HERE / "docs"
try:
    TZ = ZoneInfo("Asia/Qatar")
except Exception:  # no tzdata on this Windows Python; Qatar has no DST, so a fixed offset is exact
    from datetime import timedelta, timezone
    TZ = timezone(timedelta(hours=3))

ICONS = {
    "doha weather": "🌤",
    "prayer times": "🕌",
    "calendar": "🗓",
    "fyi": "⚠️",
    "qatar and gulf": "🌍",
    "ai": "🤖",
    "tech": "💻",
    "hardware": "🖥",
    "gaming": "🎮",
    "audio": "🎧",
    "reading": "📚",
    "not checked": "🔍",
}


# ------------------------------------------------------------------ sources
def clean_briefs() -> list[Path]:
    if not BRIEF_REPO_OUT.exists():
        return []
    return sorted(p for p in BRIEF_REPO_OUT.glob("*.md")
                  if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem))


def latest_source() -> Path:
    clean = clean_briefs()
    if clean:
        return clean[-1]
    files = sorted((HERMES / "cron" / "output" / JOB).glob("*.md"))
    if not files:
        sys.exit(f"no briefs in {BRIEF_REPO_OUT} and no cron output for job {JOB}")
    return files[-1]


def response_text(path: Path) -> tuple[str, str]:
    raw = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    if "\n## Response\n" in raw:
        body = raw.split("\n## Response\n", 1)[1]
        body = re.split(r"\n---\n(?=\*\*|_|Run )", body)[0]
        m = re.search(r"\*\*Run Time:\*\* (\d{4}-\d{2}-\d{2})", raw)
        day = m.group(1) if m else date.today().isoformat()
    else:
        body = raw
        day = path.stem if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem) else date.today().isoformat()
    return body.strip(), day


# ------------------------------------------------------------------ inline md
def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = text.replace("(single source)", '<span class="one">single source</span>')
    text = re.sub(r"^Source: (.+)$", r'<span class="src">Source: \1</span>', text)
    return text


NUM = re.compile(r"^(?P<label>.*?)\s*(?P<value>-?\d+(?:[.,]\d+)?)\s*(?P<unit>%|ms|GB|MB|K|M|B|x|×|tok/s|t/s)?$")


def chart_svg(spec: str) -> str:
    """`Chart: GPT-6.3 61% vs GPT-6.2 54%` -> small horizontal bar chart."""
    items = []
    for part in re.split(r"\s+vs\s+", spec.strip(), flags=re.I):
        m = NUM.match(part.strip())
        if not m:
            return ""
        val = float(m.group("value").replace(",", "."))
        items.append((m.group("label").strip(" :-—"), val, (m.group("unit") or "").strip()))
    if not (2 <= len(items) <= 4):
        return ""
    top = max(v for _, v, _ in items) or 1
    bars = []
    for i, (label, val, unit) in enumerate(items):
        width = max(3.0, val / top * 100)
        num = f"{val:g}{unit}"
        bars.append(
            f'<div class="cbar"><span class="clab">{html.escape(label)}</span>'
            f'<span class="ctrack"><span class="cfill{" dim" if i else ""}" style="width:{width:.1f}%"></span></span>'
            f'<span class="cval">{html.escape(num)}</span></div>')
    return f'<div class="chart">{"".join(bars)}</div>'


def blocks(lines: list[str]) -> str:
    out, para, items = [], [], []

    def emit_paragraph(text: str) -> None:
        """A paragraph that opens with a bold lead becomes a story card."""
        m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", text)
        if m and len(m.group(1)) <= 90:
            title, rest = m.group(1).rstrip(" ."), m.group(2).strip()
            body = f"<p>{inline(rest)}</p>" if rest else ""
            out.append(f'<article class="story"><h3>{inline(title)}</h3>{body}</article>')
        else:
            out.append("<p>" + inline(text) + "</p>")

    def flush_para():
        nonlocal para
        if para:
            emit_paragraph(" ".join(para))
            para = []

    def flush_list():
        nonlocal items
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
            items = []

    for line in lines:
        s = line.strip()
        if not s:
            flush_para(); flush_list()
        elif s.startswith("- "):
            flush_para(); items.append(s[2:].strip())
        elif s.lower().startswith("chart:") or s.lower().startswith("chart "):
            flush_para(); flush_list()
            out.append(chart_svg(s.split(":", 1)[-1] if ":" in s else s[5:]))
        elif s.startswith("Source: ") or s.startswith(">"):
            flush_para(); flush_list()
            out.append(f'<p class="srcline">{inline(s.lstrip("> ").strip())}</p>')
        else:
            flush_list(); para.append(s)
    flush_para(); flush_list()
    return "\n".join(out)


# ------------------------------------------------------------------ numbers
def weather_stats(text: str) -> dict[str, str]:
    return {m.group(2): m.group(1) for m in re.finditer(r"(-?\d+)°C (high|low|now)", text)}


def weather_cards(text: str) -> str:
    v = weather_stats(text)
    cond = ""
    m = re.match(r"^([A-Za-z ,\-/]+);", text)
    if m:
        cond = m.group(1).strip()
    cells = [("Now", v.get("now"), "°"), ("High", v.get("high"), "°"), ("Low", v.get("low"), "°")]
    cells = [(k, val, suf) for k, val, suf in cells if val]
    return ('<div class="stats">' + "".join(
        f'<div class="stat"><div class="big">{val}{suf}</div><div class="lab">{k}</div></div>'
        for k, val, suf in cells) +
        (f'<div class="stat cond"><div class="bigsm">{html.escape(cond)}</div><div class="lab">Condition</div></div>'
         if cond else "") + "</div>")


def prayer_pairs(text: str) -> list[tuple[str, str]]:
    return re.findall(r"([A-Z][a-z]+)\s+(\d{1,2}:\d{2})", text)


def prayer_cards(text: str, now: datetime, is_today: bool) -> str:
    pairs = prayer_pairs(text)
    if len(pairs) < 4:
        return ""
    nxt = None
    if is_today:
        for name, t in pairs:
            h, mnt = map(int, t.split(":"))
            if (h, mnt) > (now.hour, now.minute):
                nxt = name
                break
    cells = "".join(
        f'<div class="pr{" next" if name == nxt else ""}">'
        f'<div class="pname">{html.escape(name)}</div>'
        f'<div class="ptime">{t}</div></div>' for name, t in pairs)
    return f'<div class="prayers">{cells}</div>'


def next_prayer_label(pairs: list[tuple[str, str]], now: datetime) -> str:
    for name, t in pairs:
        h, mnt = map(int, t.split(":"))
        if (h, mnt) > (now.hour, now.minute):
            return f"{name} {t}"
    return f"Fajr {pairs[0][1]}" if pairs else ""


# ------------------------------------------------------------------ assembly
def parse(md: str) -> tuple[str, str, list[tuple[str, list[str]]]]:
    date_line, summary, sections, cur = "", "", [], None
    for ln in md.split("\n"):
        s = ln.strip()
        if s.startswith("## "):
            cur = [s[3:].strip(), []]
            sections.append(cur)
            continue
        if cur is None:
            # utility lines that sit above the news, no heading needed
            m = re.match(r"^(?:Doha\s+)?[Ww]eather:\s*(.+)$", s)
            if m:
                sections.append(["Doha weather", [m.group(1)]])
                continue
            m = re.match(r"^Prayer times[^:]*:\s*(.+)$", s, re.I)
            if m:
                sections.append(["Prayer times (Qatar, UTC+3)", [m.group(1)]])
                continue
            if s.lower().startswith("daily brief"):
                continue
            if s:
                summary = (summary + " " + s).strip()
        else:
            cur[1].append(ln)
    m = re.match(r"^([A-Z][a-z]+day, [A-Z][a-z]+ \d{1,2}, \d{4}):\s*(.*)$", summary)
    if m:
        date_line, summary = m.group(1), m.group(2)
    return date_line, summary, sections


def collect_links(md: str) -> list[tuple[str, str]]:
    seen, out = set(), []
    for label, url in re.findall(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", md):
        if url not in seen:
            seen.add(url)
            out.append((label, url))
    return out


def reading_time(md: str) -> int:
    return max(1, round(len(md.split()) / 220))


CSS = """
:root{--bg:#08080a;--panel:#121215;--panel2:#17171b;--line:#26262c;--ink:#f5f5f3;--dim:#9a9aa4;--accent:#ffd76a;--cool:#8fb8ff}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.62 ui-sans-serif,system-ui,'Segoe UI',Roboto,Helvetica,Arial;-webkit-font-smoothing:antialiased}
.wrap{max-width:780px;margin:0 auto;padding:34px 24px 80px}
.bar{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:40px}
.brand{display:flex;align-items:center;gap:9px;font-weight:650;letter-spacing:.16em;text-transform:uppercase;font-size:12px;color:var(--ink)}
.brand .dot{width:8px;height:8px;border-radius:50%;background:var(--accent);box-shadow:0 0 12px var(--accent)}
.acts{display:flex;gap:8px}
.acts button,.acts a{appearance:none;background:var(--panel);border:1px solid var(--line);color:var(--ink);font:inherit;font-size:13px;padding:8px 13px;border-radius:999px;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;gap:6px}
.acts button:hover,.acts a:hover{border-color:#3a3a44;background:var(--panel2)}
.kicker{color:var(--accent);font-size:12px;letter-spacing:.18em;text-transform:uppercase;font-weight:600;margin:0 0 12px}
h1{font-size:clamp(40px,7.5vw,60px);line-height:.98;letter-spacing:-.035em;margin:0 0 16px;font-weight:700}
.lede{font-size:21px;line-height:1.45;color:#e6e6e1;margin:0 0 18px;letter-spacing:-.005em}
.meta{display:flex;flex-wrap:wrap;gap:8px;color:var(--dim);font-size:13px;margin:0 0 26px}
.chip{border:1px solid var(--line);border-radius:999px;padding:5px 11px;background:var(--panel)}
nav.jump{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 34px;padding-bottom:22px;border-bottom:1px solid var(--line)}
nav.jump a{color:var(--dim);text-decoration:none;font-size:13px;padding:5px 10px;border-radius:999px;border:1px solid transparent}
nav.jump a:hover{color:var(--ink);border-color:var(--line)}
section{margin:40px 0 0}
h2{display:flex;align-items:center;gap:10px;font-size:12px;letter-spacing:.17em;text-transform:uppercase;color:#cfcfd6;font-weight:650;margin:0 0 14px}
h2 .ico{font-size:15px;filter:saturate(.85)}
p{margin:0 0 14px}
ul{margin:0 0 14px;padding-left:20px}
li{margin:0 0 7px}
a{color:var(--cool);text-decoration:underline;text-decoration-color:#2f3d55;text-underline-offset:3px}
a:hover{text-decoration-color:var(--cool)}
.src,.srcline{color:var(--dim);font-size:13px;margin:2px 0 16px}
.one{display:inline-block;margin-left:6px;padding:1px 8px;border:1px solid #4a3d16;color:var(--accent);border-radius:999px;font-size:11px;letter-spacing:.04em;vertical-align:1px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:0 0 16px}
.story{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:18px 20px 6px;margin:0 0 12px}
.story h3{font-size:18px;line-height:1.3;letter-spacing:-.01em;margin:0 0 8px;font-weight:640}
.story p{color:#dcdcd6;margin:0 0 12px}
.story .srcline{margin:0 0 12px}
.glance{display:flex;flex-wrap:wrap;gap:8px 20px;align-items:baseline;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:13px 16px;margin:0 0 22px;font-size:14px;color:var(--dim)}
.glance b{color:var(--ink);font-weight:620}
.glance .top{color:#e8e8e2}
.chart{background:#0f0f12;border:1px solid var(--line);border-radius:14px;padding:12px 14px;margin:0 0 14px}
.cbar{display:grid;grid-template-columns:minmax(70px,auto) 1fr auto;gap:10px;align-items:center;padding:4px 0}
.clab{color:var(--dim);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ctrack{height:9px;background:#1d1d22;border-radius:99px;overflow:hidden}
.cfill{display:block;height:100%;background:linear-gradient(90deg,#ffd76a,#ffb84d);border-radius:99px}
.cfill.dim{background:#3a3a44}
.cval{font-size:12.5px;font-variant-numeric:tabular-nums;color:var(--ink)}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:15px 16px}
.big{font-size:32px;font-weight:650;letter-spacing:-.03em;line-height:1}
.bigsm{font-size:20px;font-weight:600;letter-spacing:-.01em;line-height:1.15;padding-top:5px}
.lab{color:var(--dim);font-size:11px;letter-spacing:.13em;text-transform:uppercase;margin-top:7px}
.prayers{display:grid;grid-template-columns:repeat(3,1fr);gap:9px;margin:0 0 16px}
.pr{background:var(--panel);border:1px solid var(--line);border-radius:13px;padding:11px 13px}
.pr.next{border-color:#5a4a1c;background:#171307}
.pname{color:var(--dim);font-size:11px;letter-spacing:.12em;text-transform:uppercase}
.ptime{font-size:21px;font-weight:600;font-variant-numeric:tabular-nums;margin-top:1px}
.warn{background:#181305;border:1px solid #443a17;border-radius:16px;padding:16px 18px;color:#f0e3bd;font-size:15px;margin-top:40px}
.warn h2{margin:0 0 8px;color:var(--accent)}
.sources{margin-top:44px;border-top:1px solid var(--line);padding-top:20px}
.sources ol{margin:8px 0 0;padding-left:20px;color:var(--dim);font-size:14px}
.sources li{margin:0 0 6px}
.sources a{color:#b9c6d8}
.foot{margin-top:40px;color:var(--dim);font-size:13px;display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center}
.foot a{color:var(--dim)}
.toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%) translateY(20px);background:#1d1d22;border:1px solid var(--line);color:var(--ink);padding:9px 16px;border-radius:999px;font-size:13px;opacity:0;transition:.25s;pointer-events:none}
.toast.on{opacity:1;transform:translateX(-50%) translateY(0)}
@media(max-width:560px){.stats{grid-template-columns:repeat(3,1fr);gap:8px}.stat{padding:12px 10px}.big{font-size:26px}.cond{grid-column:span 3}.bigsm{font-size:17px;padding-top:2px}.prayers{grid-template-columns:1fr 1fr}.wrap{padding:24px 18px 64px}.acts .word{display:none}}
@media print{
  @page{margin:14mm 12mm}
  html,body{background:#fff !important;color:#111 !important}
  .wrap{max-width:100%;padding:0}
  .acts,.toast,nav.jump{display:none !important}
  .brand{color:#111 !important}.brand .dot{display:none}
  .kicker{color:#7a5c00 !important}
  .lede,.meta,.glance,.stats,.story p,.story .srcline{color:#111 !important}
  .glance,.stat,.pr,.story,.chart{border-color:#d8d8d8 !important;background:#fff !important}
  .glance,.glance span,.glance b{color:#111 !important}
  .chip{background:#fff !important;border-color:#d8d8d8 !important;color:#444 !important}
  h2,h2 .ico{color:#666 !important}
  .lab,.pname,.clab,.cval,.src,.srcline,.meta{color:#555 !important}
  .ctrack{background:#eee !important}.cfill{background:#c9971e !important}.cfill.dim{background:#bbb !important}
  .one{color:#7a5c00 !important;border-color:#d8b75c !important}
  a{color:#0b4a9b !important}
  .warn{background:#fff8e6 !important;border-color:#e0c97a !important;color:#111 !important}
  .foot{color:#555 !important;border-color:#d8d8d8 !important}
  .story,section{break-inside:avoid;page-break-inside:avoid}
  h1,h2,h3{break-after:avoid;page-break-after:avoid}
}
"""

JS = """
function toast(msg){var t=document.getElementById('toast');t.textContent=msg;t.classList.add('on');setTimeout(function(){t.classList.remove('on')},1600)}
function copyLink(){navigator.clipboard.writeText(location.href).then(function(){toast('Link copied')},function(){toast('Copy failed')})}
function share(){if(navigator.share){navigator.share({title:document.title,url:location.href}).catch(function(){})}else{copyLink()}}
"""


def render(md: str, day: str, prev_days: list[str]) -> str:
    date_line, summary, sections = parse(md)
    links = collect_links(md)
    now = datetime.now(TZ)
    is_today = day == now.date().isoformat()
    try:
        d = datetime.strptime(day, "%Y-%m-%d")
        pretty = d.strftime("%a %d %b %Y")
    except ValueError:
        pretty = day

    # glance strip: now temp, next prayer, top story
    joined = "\n".join("\n".join(b) for _, b in sections)
    temps = weather_stats(joined)
    prayer_txt = next(("\n".join(b) for n, b in sections if n.lower().startswith("prayer")), "")
    pairs = prayer_pairs(prayer_txt)
    glance = []
    if temps.get("now"):
        glance.append(f"<span><b>{temps['now']}°</b> now</span>")
    if pairs and is_today:
        glance.append(f"<span>next <b>{html.escape(next_prayer_label(pairs, now))}</b></span>")
    top_story = ""
    for name, blines in sections:
        if name.lower().startswith(("doha", "prayer", "calendar", "not checked")):
            continue
        for ln in blines:
            m = re.match(r"^\*\*(.+?)\*\*", ln.strip())
            if m:
                top_story = m.group(1).rstrip(" .")
                break
        if top_story:
            break
    if top_story:
        short = top_story if len(top_story) <= 70 else top_story[:67].rsplit(" ", 1)[0] + "…"
        glance.append(f'<span class="top">{html.escape(short)}</span>')
    glance_html = f'<div class="glance">{"".join(glance)}</div>' if glance else ""

    parts, jump = [], []
    for name, body_lines in sections:
        low = name.lower()
        anchor = re.sub(r"[^a-z0-9]+", "-", low).strip("-")
        jump.append(f'<a href="#{anchor}">{html.escape(name.split(" (")[0])}</a>')
        inner = blocks(body_lines)
        body_text = "\n".join(body_lines).strip()
        cls = ' class="warn"' if low.startswith("not checked") else ""
        extra = ""
        if low.startswith("doha weather"):
            extra = weather_cards(body_text)
            if extra:  # the cards already carry the numbers; keep what they do not
                segs = [p.strip() for p in re.split(r";|\n", body_text) if p.strip()]
                segs = [p for p in segs if not re.search(r"\d+°C\s+(high|low|now)", p)]
                if segs and len(segs[0]) < 40 and "°" not in segs[0] and "Source" not in segs[0]:
                    segs = segs[1:]  # condition word, shown in its own tile
                body_lines = ["; ".join(p.rstrip(".") for p in segs) + "."]
                inner = blocks(body_lines)
        elif low.startswith("prayer"):
            extra = prayer_cards(body_text, now, is_today)
            if extra:
                body_lines = [ln for ln in body_lines if not re.match(r"^\s*(Fajr|Sunrise|Dhuhr)\b", ln)]
                inner = blocks(body_lines)
        ico = next((v for k, v in ICONS.items() if low.startswith(k)), "•")
        parts.append(f'<section id="{anchor}"{cls}><h2><span class="ico">{ico}</span>'
                     f'{html.escape(name)}</h2>{extra}{inner}</section>')

    src_html = ""
    if links:
        items = "".join(f'<li><a href="{u}">{html.escape(l)}</a></li>' for l, u in links)
        src_html = (f'<div class="sources"><h2><span class="ico">📎</span>Sources · {len(links)}</h2>'
                    f'<ol>{items}</ol></div>')

    hist = "".join(f'<a href="{d}.html">{d}</a> ' for d in prev_days[:7])
    date_attr = f'<p class="kicker">{html.escape(date_line)}</p>' if date_line else ""
    meta = [f'<span class="chip">Doha</span>', f'<span class="chip">{reading_time(md)} min read</span>']
    if links:
        meta.append(f'<span class="chip">{len(links)} sources</span>')

    desc = re.sub(r"\s+", " ", summary)[:180]
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily Brief · {pretty}</title>
<meta name="description" content="{html.escape(desc)}">
<meta property="og:type" content="article">
<meta property="og:title" content="Daily Brief · {pretty}">
<meta property="og:description" content="{html.escape(desc)}">
<meta name="theme-color" content="#08080a">
<link rel="alternate" type="application/pdf" href="briefs/{day}.pdf">
<style>{CSS}</style></head>
<body><div class="wrap">
<div class="bar">
  <span class="brand"><span class="dot"></span>Daily Brief</span>
  <span class="acts">
    <button onclick="share()">↗ <span class="word">Share</span></button>
    <button onclick="copyLink()">⧉ <span class="word">Copy link</span></button>
    <button onclick="window.print()">⤓ <span class="word">PDF</span></button>
  </span>
</div>
{date_attr}
<h1>Daily Brief</h1>
{f'<p class="lede">{inline(summary)}</p>' if summary else ''}
{glance_html}
<p class="meta">{''.join(meta)}</p>
<nav class="jump">{''.join(jump)}</nav>
{''.join(parts)}
{src_html}
<div class="foot">Generated {now.strftime('%H:%M')} Doha · private copy</div>
</div><div class="toast" id="toast"></div>
<script>{JS}</script></body></html>"""


def make_pdf(html_path: Path, pdf_path: Path) -> bool:
    if not EDGE.exists():
        return False
    html_path = html_path.resolve()
    pdf_path = pdf_path.resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf_path}", html_path.as_uri()],
                       capture_output=True, text=True, timeout=120)
    return r.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 10_000


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", help="a brief .md (default: every clean brief in the repo)")
    ap.add_argument("--out", default=str(DOCS))
    args = ap.parse_args()

    import secure

    sources = [Path(args.src)] if args.src else (clean_briefs() or [latest_source()])
    out = Path(args.out)
    (out / "d").mkdir(parents=True, exist_ok=True)
    (HERE / "build").mkdir(exist_ok=True)

    key_file = HERE / "secret.key"
    if not key_file.exists():
        key_file.write_text(secure.make_passphrase() + "\n", encoding="utf-8")
        print(f"new passphrase written to {key_file}")
    passphrase = key_file.read_text(encoding="utf-8").strip()

    days = []
    for src in sources:
        md, day = response_text(src)
        page = render(md, day, [])
        (HERE / "build" / f"{day}.html").write_text(page, encoding="utf-8")
        payload = secure.encrypt(page, passphrase)
        (out / "d" / f"{day}.json").write_text(json.dumps(payload), encoding="utf-8")
        days.append(day)

    days = sorted(set(days), reverse=True)
    (out / "index.html").write_text(secure.shell(days), encoding="utf-8")
    (out / "index.json").write_text(json.dumps({"latest": days[0], "days": days}, indent=1), encoding="utf-8")
    print(f"encrypted {len(days)} brief(s), latest {days[0]}: {len(days)} payloads, key in secret.key")


if __name__ == "__main__":
    main()
