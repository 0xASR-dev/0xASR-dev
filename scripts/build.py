"""Draws every SVG in assets/. Needs only Python and a logged-in gh CLI, both present on GitHub runners.

    python scripts/build.py

Every glyph gets its own x coordinate, so the art lines up in any monospace font. All motion is CSS
inside the SVG (GitHub strips scripts). Each picture also has a -still version for reduced motion.
"""
import json
import math
import re
import subprocess
import xml.dom.minidom
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from random import Random
from xml.sax.saxutils import escape

USER = "0xASR-dev"
WAKATIME = "https://wakatime.com/badge/user/f9369397-0e98-4447-88ab-5cc069cc602f.svg"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
THEMES = {
    "dark": dict(ink="#F5F5F7", muted="#8B949E", signal="#3DF5B0", hot="#FFFFFF"),
    "light": dict(ink="#1D1D1F", muted="#59636E", signal="#007A59", hot="#00B884"),
}
FONT = "ui-monospace,SFMono-Regular,'Cascadia Mono',Menlo,Consolas,'DejaVu Sans Mono',monospace"
W = 880

# 5x7 bitmap letters: the name banner and the MNIST card.
BITS = {
    "A": "01110 10001 10001 11111 10001 10001 10001", "V": "10001 10001 10001 10001 10001 01010 00100",
    "N": "10001 11001 11101 10111 10011 10001 10001", "E": "11111 10000 10000 11110 10000 10000 11111",
    "S": "01111 10000 10000 01110 00001 00001 11110", "H": "10001 10001 10001 11111 10001 10001 10001",
    "I": "11111 00100 00100 00100 00100 00100 11111", "G": "01111 10000 10000 10111 10001 10001 01111",
    "2": "01110 10001 00001 00110 01000 10000 11111", "3": "11110 00001 00001 01110 00001 00001 11110",
    "5": "11111 10000 11110 00001 00001 10001 01110", "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110", " ": "00000 " * 7,
}


# ---------- drawing ----------

def num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def text(s, x, y, cw, cls=""):
    """One line of text, one x per glyph. Spaces are skipped, not drawn."""
    put = [(num(x + i * cw), c) for i, c in enumerate(s) if c != " "]
    if not put:
        return ""
    c = f' class="{cls}"' if cls else ""
    return f'<text{c} y="{num(y)}" x="{" ".join(p for p, _ in put)}">{escape("".join(c for _, c in put))}</text>'


def rows_of(cells, x, y, cw, ch):
    """cells: {(row, col): char} -> one <text> per row."""
    out = []
    for r in sorted({r for r, _ in cells}):
        line = sorted((c, g) for (rr, c), g in cells.items() if rr == r)
        xs = " ".join(num(x + c * cw) for c, _ in line)
        out.append(f'<text y="{num(y + r * ch)}" x="{xs}">{escape("".join(g for _, g in line))}</text>')
    return "".join(out)


def shimmer(lines, x, y, cw, ch, tone, swap, seed, band):
    """ASCII art that pops in as noise and then never sits still.

    Glyphs are dealt into 8 groups by diagonal, with some random spill between neighbours, and the
    groups pulse in order. That reads as light rippling across the art and costs only 8 animations.
    About one glyph in six also flips between two characters.
    """
    rnd = Random(seed)
    groups = {}
    for r, line in enumerate(lines):
        for c, g in enumerate(line):
            if g == " ":
                continue
            k, t = int((c + r * 1.2) / band + rnd.choice((0, 0, 0, 1, 1, 2, 3))) % 8, tone(g, r, c)
            if rnd.random() < 0.16:
                f = rnd.randrange(3)
                groups.setdefault((k, t, f"a f{f}"), {})[r, c] = g
                groups.setdefault((k, t, f"b f{f}"), {})[r, c] = swap(g, rnd)
            else:
                groups.setdefault((k, t, ""), {})[r, c] = g
    out = []
    for k in range(8):
        inner = "".join(
            f'<g class="t{t}{" " + f if f else ""}">{rows_of(cells, x, y, cw, ch)}</g>'
            for (kk, t, f), cells in sorted(groups.items()) if kk == k)
        out.append(f'<g class="w w{k}">{inner}</g>')
    return "".join(out)


# Portrait only: ramp position 1-9 also sets opacity, so shadows really fall away.
PORTRAIT_TONES = "".join(f".tp{i}{{fill-opacity:{.16 + .84 * ((i - 1) / 8) ** 1.1:.2f}}}" for i in range(1, 10))

CSS = """
text{font-family:%s;font-variant-ligatures:none;white-space:pre}
.ink{fill:%s}.mut{fill:%s}.sig{fill:%s}.b{font-weight:700}
.t0{fill-opacity:.38}.t1{fill-opacity:.52}.t2{fill-opacity:.7}.t3{fill-opacity:.86}.t4{fill-opacity:1}
%s\ng.b,.fr{visibility:hidden}.fr.f0{visibility:visible}
@keyframes pop{0%%{opacity:0}33.3%%{opacity:.8}66.6%%{opacity:.25}100%%{opacity:1}}
@keyframes tw{50%%{fill-opacity:.45}}
@keyframes on{0%%{visibility:visible}50%%,100%%{visibility:hidden}}
@keyframes off{0%%{visibility:hidden}50%%,100%%{visibility:visible}}
@keyframes cur{0%%{visibility:visible}50%%,100%%{visibility:hidden}}
"""


def svg(name, h, theme, label, body, css="", w=W, moves=True):
    c = THEMES[theme]
    style = CSS % (FONT, c["ink"], c["muted"], c["signal"], PORTRAIT_TONES)
    motion = "".join(
        f".s{k}{{animation:pop .7s {k * .16:.2f}s steps(2) both,tw 4s {1.6 + k * .5:.2f}s steps(2) infinite}}"
        for k in range(8))
    motion += "".join(f"g.a.f{f}{{animation:on {p}s steps(1) infinite}}g.b.f{f}{{animation:off {p}s steps(1) infinite}}"
                      for f, p in enumerate((.8, 1.6, 2.4)))
    motion += ".cur{animation:cur .8s steps(1) infinite}" + css
    # Chrome ignores prefers-reduced-motion inside an <img> SVG, so the README also picks a "-still" file.
    files = (("", f"@media (prefers-reduced-motion:no-preference){{{motion}}}"), ("-still", "")) if moves else (("", ""),)
    for suffix, extra in files:
        doc = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
               f'aria-label="{escape(label, {chr(34): "&quot;"})}"><style>{style}{extra}</style>{body}</svg>')
        xml.dom.minidom.parseString(doc)  # malformed output must fail the build, not the profile
        (ASSETS / f"{name}-{theme}{suffix}.svg").write_text(doc.replace("\n", ""), encoding="utf8", newline="\n")


def wave(theme, art_id, base, peak):
    """The ripple for one piece of shimmer() art: a scrambled entrance, then a pulse from base to peak colour.

    Thousands of glyphs are slow to repaint, so every hero effect changes on one shared 0.4 s tick
    (3.2 s loop, 8 groups one tick apart). Keep new hero timings on multiples of 0.4 s.
    """
    c = THEMES[theme]
    mid = "#" + "".join(f"{(int(c[base][i:i + 2], 16) + int(c[peak][i:i + 2], 16)) // 2:02X}" for i in (1, 3, 5))
    return (f"@keyframes wv{art_id}{{0%,25%{{fill:{mid}}}12.5%{{fill:{c[peak]}}}37.5%,100%{{fill:{c[base]}}}}}"
            + "".join(f"#{art_id} .w{k}{{animation:pop 1.2s {k // 2 * .4:.1f}s steps(1) both,"
                      f"wv{art_id} 3.2s {2.8 + k * .4:.1f}s steps(1) infinite}}" for k in range(8)))


# ---------- hero: name, portrait, neofetch ----------

def hero(theme, stats):
    c = THEMES[theme]
    h = 618

    name = "AVNEESH SINGH"
    fill = "0xASR"
    banner = []
    for r in range(7):
        bits = "0".join(BITS[ch].split()[r] for ch in name)
        wide = "".join(b * 2 for b in bits)
        banner.append("".join(fill[(i + r * 3) % len(fill)] if b == "1" else " " for i, b in enumerate(wide)))
    cw = W / len(banner[0])
    name_art = shimmer(banner, 0, 12, cw, cw * 2, lambda g, r, col: 4,
                       lambda g, rnd: rnd.choice("#%@&$"), 1, 14)

    ramp = " .:-=+*#%@"
    face = (ROOT / "scripts" / f"portrait-{theme}.txt").read_text(encoding="utf8").splitlines()
    pw, ph = 5.7, 10
    face_art = shimmer(face, 0, 112, pw, ph, lambda g, r, col: "p%d" % ramp.index(g),
                       lambda g, rnd: ramp[max(1, min(9, ramp.index(g) + rnd.choice((-1, 1))))], 2, 9)

    # Two columns of facts, padded with dot leaders. None = blank line, str = divider.
    since = datetime.fromisoformat(stats["createdAt"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    months = (now.year - since.year) * 12 + now.month - since.month - (now.day < since.day)
    panel = [
        "avneesh@0xASR",
        ("Role", "Full-stack AI Engineer"),
        ("Host", "Gwalior, India (UTC+5:30)"),
        ("Uptime", f"{months // 12} years, {months % 12} months on GitHub"),
        ("Kernel", "BS Data Science, IIT Madras"),
        ("Firmware", "B.Tech IoT, MITS Gwalior"),
        ("Process", "Freelance + open source"),
        ("Learning", "Deep learning, edge AI, security"),
        ("Depends", "water.exe"),
        None,
        "Stack",
        ("AI", "PyTorch, TensorFlow, sklearn"),
        ("Web", "Next.js, React, Three.js"),
        ("API", "FastAPI, Flask, Node.js"),
        ("Data", "PostgreSQL, MongoDB, Redis"),
        ("Metal", "ESP32, Arduino, Raspberry Pi"),
        None,
        "GitHub",
        ("Repos", f"{stats['repos']} public"),
        ("Activity", f"{stats['total']} contributions this past year"),
        ("Best week", f"{max(sum(w) for w in stats['weeks'])} contributions"),
    ]
    px, tw, lh, cols = 470, 7.8, 21, 52
    y, out = 142, []
    for i, row in enumerate(panel):
        d = f'style="animation-delay:{1.2 + i // 3 * .4:.1f}s"'
        if isinstance(row, str):
            line = text(row, px, y, tw, "sig b") + text("-" * (cols - len(row) - 1), px + (len(row) + 1) * tw, y, tw, "mut t0")
        elif row:
            k, v = row
            dots = cols - len(k) - len(v) - 2
            assert dots >= 2, f"panel row too long: {row}"
            line = (text(k, px, y, tw, "sig") + text("." * dots, px + (len(k) + 1) * tw, y, tw, "mut t0")
                    + text(v, px + (cols - len(v)) * tw, y, tw, "ink"))
        else:
            line = ""
        out.append(f'<g class="ln" {d}>{line}</g>')
        y += lh
    y += 8
    out.append(f'<g class="ln" style="animation-delay:{1.2 + len(panel) // 3 * .4:.1f}s">'
               + text("$", px, y, tw, "sig b") + text("open to work: freelance, internships, full-time", px + 2 * tw, y, tw, "ink")
               + f'<rect class="cur sig" x="{px + 50 * tw}" y="{y - 11}" width="{tw}" height="14"/></g>')

    body = (f'<g id="nm" font-size="{num(cw * 1.8)}" font-weight="700" fill="{c["signal"]}">{name_art}</g>'
            f'<g id="fc" font-size="9.5" font-weight="700" fill="{c["ink"]}">{face_art}</g>'
            f'<g font-size="13">{"".join(out)}</g>')
    css = (wave(theme, "nm", "signal", "hot") + wave(theme, "fc", "ink", "signal")
           + "@keyframes ln{from{opacity:0}}.ln{animation:ln .4s steps(1) both}")
    svg("hero", h, theme, "Avneesh Singh, full-stack AI engineer. ASCII portrait beside a neofetch-style summary; "
        "the same facts are written out as text on this page.", body, css)


# ---------- skyline: one building per week, one window per day ----------

def skyline(theme, stats):
    c = THEMES[theme]
    weeks, first = stats["weeks"], stats["days"]
    cw, ch, top = 5.5, 11, 16  # top = tallest building in rows
    totals = [sum(w) for w in weeks]
    best = max(totals) or 1
    ground = 21
    x0 = (W - len(weeks) * 3 * cw) / 2
    cells = {}
    for i, week in enumerate(weeks):
        tall = 1 + round((top - 1) * math.log1p(totals[i]) / math.log1p(best)) if totals[i] else 1
        for up in range(tall):
            for side in (0, 1):
                n = week[(up * 2 + side) % len(week)]
                level = 0 if n == 0 else 1 if n < 2 else 2 if n < 4 else 3 if n < 8 else 4
                cells.setdefault(level, {})[ground - 1 - up, i * 3 + side] = ":+*#@"[level]
        if totals[i]:
            for side in (0, 1):
                cells.setdefault(1, {})[ground - 1 - tall, i * 3 + side] = "_"
        if totals[i] == best:
            for up in (1, 2):
                cells.setdefault(4, {})[ground - 1 - tall - up, i * 3] = "|"
    taken = {rc for level in cells.values() for rc in level}

    rnd = Random(7)
    parts = []
    # Lit windows twinkle; dark ones stay still.
    for level, grid in sorted(cells.items()):
        if level == 0:
            parts.append(f'<g class="mut t0">{rows_of(grid, x0, 14, cw, ch)}</g>')
            continue
        split = {}
        for rc, g in grid.items():
            split.setdefault(rnd.randrange(8), {})[rc] = g
        for k, part in split.items():
            parts.append(f'<g class="s s{k} sig t{level}">{rows_of(part, x0, 14, cw, ch)}</g>')
    stars = {}
    for _ in range(80):
        rc = rnd.randrange(0, 15), rnd.randrange(0, len(weeks) * 3)
        if not any((rc[0] + dr, rc[1] + dc) in taken for dr in range(-1, 3) for dc in (-1, 0, 1)):
            stars.setdefault(rnd.randrange(8), {})[rc] = rnd.choice("...''+*")
    for k, part in stars.items():
        parts.append(f'<g class="s s{k} mut">{rows_of(part, x0, 14, cw, ch)}</g>')
    parts.append(f'<g class="comet sig">{text(".--==*", -60, 40, cw)}</g>')

    y = 14 + ground * ch
    parts.append(f'<g class="mut t1">{text("=" * (len(weeks) * 3), x0, y, cw)}</g>')
    seen, last = None, -9
    for i, d in enumerate(first):
        if d.month != seen and i - last >= 3:
            parts.append(text(d.strftime("%b").lower(), x0 + i * 3 * cw, y + 15, 6, "mut"))
            last = i
        seen = d.month
    b = totals.index(best)
    cap = f"{stats['total']} contributions in the last year. Tallest tower: {best}, week of {first[b].day} {first[b]:%b}."
    parts.append(f'<g font-size="13" font-weight="400">{text(cap, (W - len(cap) * 7.8) / 2, y + 44, 7.8, "ink")}</g>')
    css = ("@keyframes comet{0%{transform:translate(0,0);opacity:1}25%,100%{transform:translate(960px,70px);opacity:1}}"
           ".comet{animation:comet 12s 3s steps(12) infinite both}")
    svg("skyline", y + 56, theme, f"ASCII city drawn from GitHub activity, one building per week. {cap}",
        f'<style>.comet{{opacity:0}}</style><g font-size="10" font-weight="700">{"".join(parts)}</g>', css)


# ---------- project cards ----------

AW, AH = 22, 9  # art size in glyphs


def blank():
    return [[" "] * AW for _ in range(AH)]


def stamp(a, r, c, s):
    for i, g in enumerate(s):
        if 0 <= r < AH and 0 <= c + i < AW:
            a[r][c + i] = g


def art_wave(f, n):  # SUNWAI: a voice being heard
    a = blank()
    for c in range(AW):
        amp = math.sin(math.pi * (c + .5) / AW) * (0.35 + 0.65 * abs(math.sin(c * 0.9 + 2 * math.pi * f / n) * math.cos(c * 0.37)))
        half = round(amp * 4)
        for d in range(-half, half + 1):
            a[4 + d][c] = "|" if abs(d) == half else "#" if abs(d) < 2 else "+"
        if half == 0:
            a[4][c] = "-"
    return a


def art_candles(f, n):  # FinBot: a price tape scrolling left
    rnd = Random(11)
    walk = [4]
    for _ in range(n - 1):
        walk.append(max(2, min(6, walk[-1] + rnd.choice((-2, -1, 1, 1, 2)))))
    a = blank()
    for i in range(7):
        now, prev = walk[(i + f) % n], walk[(i + f - 1) % n]
        lo, hi = sorted((now, prev))
        c = i * 3 + 1
        for r in range(AH):
            up = AH - 1 - r
            if lo <= up <= hi:
                stamp(a, r, c, "##" if now >= prev else "::")
            elif lo - 1 <= up <= hi + 1:
                stamp(a, r, c, "|")
    return a


def art_stupa(f, n):  # Monastery360: a full turn around a stupa
    a = blank()
    for r, s in enumerate(["|", "/#\\", "/###\\", "_/_____\\_", "|  o o  |", "(=========)", "/___________\\"]):
        stamp(a, r + 1, 11 - len(s) // 2, s)
    for k in range(5):
        t = 2 * math.pi * (f / n + k * .035)
        r, c = round(4.5 + 3.6 * math.sin(t)), round(10.5 + 10 * math.cos(t))
        if a[r][c] == " ":
            a[r][c] = ".:+*@"[k]
    return a


def art_roles(f, n):  # IESCP: sponsor, influencer and admin passing requests
    a = blank()
    stamp(a, 0, 7, "[admin]")
    stamp(a, 8, 0, "[brand]")
    stamp(a, 8, 13, "[creator]")
    path = [(7 - i, 3 + i) for i in range(7)] + [(1 + i, 12 + i) for i in range(7)] + [(8, c) for c in range(12, 6, -1)]
    for i, (r, c) in enumerate(path):
        a[r][c] = "."
    for k in range(3):
        for off in (0, len(path) // 2):
            r, c = path[(round(f * len(path) / n) + k + off) % len(path)]
            a[r][c] = "-+@"[k]
    return a


def art_digit(f, n):  # MNIST: handwriting, one digit at a time
    a = blank()
    for r, bits in enumerate(BITS["72538"[f]].split()):
        for c, b in enumerate(bits):
            stamp(a, r + 1, 6 + c * 2, "%@" if b == "1" else "..")
    return a


def art_parking(f, n):  # Parky Spot: sensors watching the bays
    a = blank()
    stamp(a, 4, 0, "- " * 11)
    full = [0b110101, 0b110111, 0b010111, 0b011110, 0b111100, 0b101101][f]
    for i in range(6):
        c, r = (i % 3) * 7, 0 if i < 3 else 6
        for d in range(3):
            stamp(a, r + d, c, "|")
            stamp(a, r + d, c + 7, "|")
        if full >> i & 1:
            stamp(a, r, c + 2, ".--.")
            stamp(a, r + 1, c + 2, "|##|")
            stamp(a, r + 2, c + 2, "o--o")
        else:
            stamp(a, r + 1, c + 2, "free")
    return a


# name, art, frames, seconds per loop, title, tag, description lines, stack
CARDS = [
    ("sunwai", art_wave, 8, 2, "SUNWAI", "AI for public policy",
     ["Turns citizen requests in 8", "languages into ranked spending", "priorities for 314 districts."], "Python / FastAPI / NLP"),
    ("finbot", art_candles, 12, 6, "FinBot Analyst", "AI analyst chatbot",
     ["Answers plain-English questions", "about funds and trades, only", "from the data. Never guesses."], "Python / Pandas / Flask"),
    ("monastery360", art_stupa, 20, 5, "Monastery360", "Virtual heritage",
     ["360-degree tours and audio", "guides for 200+ monasteries", "across Sikkim."], "React / A-Frame / Postgres"),
    ("mnist", art_digit, 5, 5, "MNIST Classifier", "Deep learning",
     ["Draw a digit in the browser.", "A CNN reads your handwriting", "in real time."], "TensorFlow / Keras / Canvas"),
    ("parky-spot", art_parking, 6, 6, "Parky Spot", "Smart parking",
     ["ESP32 sensors watch each bay.", "A live map shows what is free", "and lets drivers book it."], "IoT / Flask / Socket.IO"),
    ("iescp", art_roles, 20, 5, "IESCP-V2", "Campaign platform",
     ["Sponsors, influencers and", "admins run campaigns in one", "role-based workspace."], "Flask / SQLAlchemy"),
]


def card(theme, name, art, frames, secs, title, tag, desc, stack):
    w, h, bw = 432, 172, 7.2
    cols = int(w / bw)
    edge = "+" + "-" * (cols - 2) + "+"
    body = [f'<g font-size="12" class="mut t1">{text(edge, 0, 12, bw)}{text(edge, 0, h - 6, bw)}']
    body += [text("|" + " " * (cols - 2) + "|", 0, 12 + 14.1 * i, bw) for i in range(1, 11)]
    body.append("</g>")
    cw, ch = 6.3, 13
    body.append('<g font-size="10.5" font-weight="700" class="sig">')
    for f in range(frames):
        a = art(f, frames)
        cells = {(r, c): g for r in range(AH) for c, g in enumerate(a[r]) if g != " "}
        d = "" if f == 0 else f' style="animation-delay:{(f / frames - 1) * secs:.3f}s"'
        body.append(f'<g class="fr{" f0" if f == 0 else ""}"{d}>{rows_of(cells, 18, 39, cw, ch)}</g>')
    body.append("</g>")
    tx, tw = 178, 7.5
    body.append(f'<g font-size="17">{text(title, tx, 44, 10.2, "ink b")}</g><g font-size="12.5">{text(tag, tx, 63, tw, "sig")}')
    body += [text(line, tx, 88 + i * 17, tw, "ink t3") for i, line in enumerate(desc)]
    body.append(text(stack, tx, 146, tw, "mut") + "</g>")
    assert max(map(len, [*desc, stack, tag])) * tw <= w - tx - 12, f"{name}: text runs past the card edge"
    cut = math.floor(10000 / frames) / 100 - .01  # rounded down, or two frames overlap on the first paint
    css = (f"@keyframes fr{{0%{{visibility:visible}}{cut:.2f}%,100%{{visibility:hidden}}}}"
           f".fr{{animation:fr {secs}s steps(1) infinite}}")
    svg(f"card-{name}", h, theme, f"{title}: {' '.join(desc)} {stack}", "".join(body), css, w)


# ---------- social buttons ----------

ICONS = {
    "portfolio": ("Portfolio", ["..#####..", ".#..#..#.", "#...#...#", "#########", "#...#...#", ".#..#..#.", "..#####.."]),
    "linkedin": ("LinkedIn", ["##.......", "##.......", ".........", "##.#####.", "##.##..##", "##.##..##", "##.##..##"]),
    "x": ("X", ["##.....##", ".##...##.", "..##.##..", "...###...", "..##.##..", ".##...##.", "##.....##"]),
    "instagram": ("Instagram", [".#######.", "#......##", "#..###..#", "#.#...#.#", "#..###..#", "#.......#", ".#######."]),
    "email": ("Email", ["#########", "##.....##", "#.#...#.#", "#..#.#..#", "#...#...#", "#.......#", "#########"]),
}


def button(theme, name, label, icon):
    w, h, bw = 164, 60, 6
    cols = 27
    edge = "+" + "-" * (cols - 2) + "+"
    cells = {(r, c): "#" for r, line in enumerate(icon) for c, b in enumerate(line) if b == "#"}
    body = [f'<g font-size="10" class="mut t1">{text(edge, 1, 9, bw)}{text(edge, 1, h - 4, bw)}']
    body += [text("|" + " " * (cols - 2) + "|", 1, 9 + 11.7 * i, bw) for i in range(1, 4)]
    body.append(f'</g><g font-size="8" font-weight="700" class="sig">{rows_of(cells, 15, 19, 4.6, 4.9)}</g>')
    body.append(f'<g font-size="13" font-weight="700">{text(label, 68, 36, 7.8, "ink")}</g>')
    svg(f"link-{name}", h, theme, label, "".join(body), w=w, moves=False)


# ---------- languages and habits ----------

def numbers(theme, stats):
    tw, lh, bar = 7.8, 22, 26
    out = []
    left = [(n, f"{p:.1f}%", p) for n, p in stats["langs"]]
    top = left[0][2]
    out.append(text("Languages", 0, 16, tw, "sig b") + text("-" * 40, 10 * tw, 16, tw, "mut t0"))
    for i, (name, pct, p) in enumerate(left):
        y = 16 + (i + 1) * lh
        n = max(1, round(bar * p / top))
        out.append(text(name, 0, y, tw, "ink") + text("." * bar, 12 * tw, y, tw, "mut t0")
                   + text(pct, (50 - len(pct)) * tw, y, tw, "ink"))
        # The bar fills in glyph blocks, left to right.
        for k in range(0, n, 2):
            out.append(f'<g class="gr" style="animation-delay:{.4 + k * .1:.1f}s">'
                       + text("#" * min(2, n - k), (12 + k) * tw, y, tw, "sig b") + "</g>")
    right = [
        ("Coding time", stats["waka"]),
        ("Longest streak", f"{stats['longest']} days this past year"),
        ("Active days", f"{stats['active']} this past year"),
        ("Busiest day", f"{stats['busiest'][1]:%d %b %Y}, {stats['busiest'][0]} contributions"),
        ("Favourite weekday", stats["weekday"]),
        ("Last 30 days", f"{stats['month']} contributions"),
    ]
    x, cols = 456, 54
    out.append(text("Habits", x, 16, tw, "sig b") + text("-" * (cols - 7), x + 7 * tw, 16, tw, "mut t0"))
    for i, (k, v) in enumerate(right):
        y = 16 + (i + 1) * lh
        dots = cols - len(k) - len(v) - 2
        assert dots >= 2, f"habits row too long: {k}"
        out.append(text(k, x, y, tw, "sig") + text("." * dots, x + (len(k) + 1) * tw, y, tw, "mut t0")
                   + text(v, x + (cols - len(v)) * tw, y, tw, "ink"))
    label = ("Languages by share of code: " + ", ".join(f"{n} {p}" for n, p, _ in left) + ". "
             + ". ".join(f"{k}: {v}" for k, v in right))
    svg("numbers", 16 + 6 * lh + 12, theme, label, f'<g font-size="13">{"".join(out)}</g>',
        "@keyframes gr{from{opacity:0}}.gr{animation:gr .2s steps(1) both}")


# ---------- data ----------

def fetch():
    q = """{user(login:"%s"){createdAt repositories(privacy:PUBLIC,ownerAffiliations:OWNER){totalCount}
    own:repositories(first:100,privacy:PUBLIC,isFork:false,ownerAffiliations:OWNER){nodes{languages(first:20){edges{size node{name}}}}}
    contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}""" % USER
    raw = subprocess.run(["gh", "api", "graphql", "-f", f"query={q}"], capture_output=True, text=True, check=True, timeout=60).stdout
    u = json.loads(raw)["data"]["user"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [w["contributionDays"] for w in cal["weeks"]]
    daily = [(d["contributionCount"], date.fromisoformat(d["date"])) for w in weeks for d in w]

    by_day = Counter()
    for n, d in daily:
        by_day[f"{d:%A}"] += n

    size = Counter()
    for repo in u["own"]["nodes"]:
        for e in repo["languages"]["edges"]:
            size[e["node"]["name"]] += e["size"]
    whole = sum(size.values())

    # WakaTime publishes the all-time total as a badge, no key needed. If it is down the build stops
    # and yesterday's art stays up.
    badge = subprocess.run(["curl", "-sSf", "--retry", "3", "-m", "20", WAKATIME], capture_output=True, text=True, check=True).stdout
    waka = re.search(r"([\d,]+) hrs", badge)[1]

    return dict(createdAt=u["createdAt"], repos=u["repositories"]["totalCount"], total=cal["totalContributions"],
                weeks=[[d["contributionCount"] for d in w] for w in weeks],
                days=[date.fromisoformat(w[0]["date"]) for w in weeks],
                weekday=by_day.most_common(1)[0][0], month=sum(n for n, _ in daily[-30:]),
                waka=f"{waka} hours on WakaTime",
                langs=[(n, 100 * v / whole) for n, v in size.most_common(6)],
                longest=longest_streak([n for n, _ in daily]), active=sum(n > 0 for n, _ in daily), busiest=max(daily))


def longest_streak(counts):
    best = run = 0
    for n in counts:
        run = run + 1 if n else 0
        best = max(best, run)
    return best


if __name__ == "__main__":
    assert longest_streak([1, 0, 2, 3, 1, 0, 1]) == 3 and longest_streak([0]) == 0
    stats = fetch()
    ASSETS.mkdir(exist_ok=True)
    for theme in THEMES:
        hero(theme, stats)
        skyline(theme, stats)
        numbers(theme, stats)
        for name, (label, icon) in ICONS.items():
            button(theme, name, label, icon)
        for spec in CARDS:
            card(theme, *spec)
    for f in sorted(ASSETS.glob("*.svg")):
        print(f"{f.stat().st_size / 1024:7.1f} KB  {f.name}")
