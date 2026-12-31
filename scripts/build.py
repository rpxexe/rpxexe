"""Builds every picture in the profile README.

    python scripts/build.py static   hero, buttons, headings, toolbox, footer -> assets/
    python scripts/build.py live     project cards, stats, languages          -> dist/, and the project lists in README.md

Needs pillow, fonttools and brotli. `live` reads GitHub, with GITHUB_TOKEN when it is set.
The look follows github.com/yappologistic, with art from BloodLust (see assets/art/NOTICE.md).
"""
import base64
import datetime
import io
import json
import math
import os
import re
import sys
import urllib.request
from functools import lru_cache
from html import escape
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
DIST = ROOT / "dist"

# ---------------------------------------------------------------- what it says

USER = "rpxexe"
HERO = ["Full-stack apps", "with AI inside."]
HERO_LEDE = ["SaaS products, LLM agents and native Windows", "tools. TypeScript and Next.js on the web,",
             "Rust on the desktop."]
BUTTONS = [("projects", "Browse projects", True), ("portfolio", "Portfolio", False),
           ("linkedin", "LinkedIn", False), ("email", "Email", False)]
HEADINGS = [
    ("featured", "Featured projects", "Things I have built and still work on."),
    ("more", "More from the workshop", "Smaller apps and tools."),
    ("toolbox", "Toolbox", "What these are built with."),
    ("activity", "Activity", "Refreshed every day by a GitHub Action."),
]
TOOLBOX = [
    ("languages", "Languages", ["TypeScript", "JavaScript", "Rust", "Python", "C++", "Java"]),
    ("frameworks", "Frameworks", ["Next.js", "React", "Node.js", "Express", "Tailwind", "Prisma"]),
    ("systems", "Data and cloud", ["PostgreSQL", "MongoDB", "MySQL", "AWS", "Vercel", "Docker"]),
]
FOOTER = "Let's build something."
FOOTER_SIDES = [("Open to", ["Full-stack and AI-powered", "SaaS projects"]),
                ("Write to me", ["111rishwakarma@gmail.com", "Mumbai, India"])]

# repo, name on the card, description, tags. Pictures are assets/shots/<repo>.webp.
# A project whose repo is not public is left out, and comes back when it is public again.
NEWEST = ("bloodshare", "Bloodshare", "A native remote desktop for Windows, end-to-end encrypted, with a server "
          "you host yourself.", ["Rust", "Blood", "Windows"])
FEATURED = [
    ("AI-workforce-OS", "AI Workforce OS", "AI employees that talk to customers by phone, WhatsApp, web chat "
     "and email.", ["TypeScript", "LLM agents", "Voice"]),
    ("glide", "Glide", "One mouse and keyboard for several Windows PCs, with drag and drop between them.",
     ["Rust", "Windows"]),
    ("AssetsVista", "AssetsVista", "IT asset management: hardware, licenses, audits and offboarding.",
     ["Next.js", "MongoDB", "TypeScript"]),
    ("chatbot", "Footnote", "A help chatbot that answers from your own articles and cites the source.",
     ["Next.js", "Express", "PostgreSQL"]),
    ("BuckIt", "BuckIt", "Multi-tenant, S3-compatible storage with its own streaming gateway.",
     ["TypeScript", "Fastify", "Next.js"]),
    ("brainflow", "BrainFlow", "A visual builder for AI workflows: connect triggers, models and apps on a canvas.",
     ["Next.js", "React Flow", "Inngest"]),
    ("github-portfolio-sync", "PortfolioSync", "A GitHub App that keeps your portfolio in step with your public "
     "repositories.", ["Next.js", "Prisma", "Bun"]),
]
MORE = [
    ("Arcwire", "Arcwire", "A Windows messenger for local networks that works fully offline.",
     ["Electron", "React", "SQLite"]),
    ("CompareProject-app", "CompareProjects", "A real-estate app for India: discover, compare and post properties.",
     ["React Native", "Express", "MongoDB"]),
    ("upnotify", "Upnotify", "Daily work logs and GitHub pushes, turned into end-of-day reports.",
     ["Next.js", "Prisma", "Inngest"]),
    ("kalaconnect", "KalaConnect", "A marketplace where artisans and self-help groups show and sell their craft.",
     ["Java", "Android", "PostgreSQL"]),
]
# Markup, styling and scripts are not what a project is written in.
NOT_CODE = {"HTML", "CSS", "SCSS", "MDX", "Dockerfile", "Shell", "PowerShell", "Batchfile", "Makefile", "PLpgSQL"}

# --------------------------------------------------------------------- theme

THEMES = {
    "dark": dict(ground="ground-marble", deep="#040405", light="#363638", slab="#131214", title="#f6e8d6",
                 ink="#efded0", soft="#b8a998", faint="#93867a", hair="#2b231f", line="#574a3f", blood="#d41a16",
                 glass=("#17100f", "#050304"), halo=.42),
    "light": dict(ground="ground-parchment", deep="#6e5836", light="#f7efde", slab="#f2ead8", title="#1b100d",
                  ink="#241814", soft="#56463d", faint="#625146", hair="#cdbfa2", line="#918069", blood="#9e0f1b",
                  glass=("#eae0c9", "#c9bb9b"), halo=.22),
}
BONE = "#fcf3e2"
W = 828
HALF = 411

FONTS = {"black": "GrenzeGotisch-Medium", "serif": "Alegreya-SemiBold",
         "sans": "AlegreyaSans-Regular", "caps": "AlegreyaSans-SmallCaps"}
CAPS_GAP = .075

# `.w` shows on a wide picture, `.n` on a narrow one, as on a phone.
CSS = """
.black{font-family:Fblack,serif}.serif{font-family:Fserif,serif}.sans{font-family:Fsans,sans-serif}
.caps{font-family:Fcaps,sans-serif;letter-spacing:.075em}
.n{display:none}
.rise{animation:rise 720ms cubic-bezier(.22,1,.36,1) both}
@keyframes rise{0%{opacity:0;transform:translateY(10px)}}
.flow{animation:flow 1600ms cubic-bezier(.22,1,.36,1) both}
@keyframes flow{0%{transform:translateX(var(--dry))}}
"""
NARROW = "@media (max-width:560px){.n{display:inline}.w{display:none}}"
STILL = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"

ICONS = {
    "star": "M7 1l1.8 3.7 4 .6-2.9 2.8.7 4L7 10.200 3.400 12.100l.7-4L1.200 5.300l4-.6z",
    "drop": "M7 1c2.300 3.300 4.500 5.500 4.500 8a4.500 4.500 0 0 1-9 0C2.500 6.500 4.700 4.300 7 1z",
    "people": "M5 2a2.200 2.200 0 1 1 0 4.400A2.200 2.200 0 0 1 5 2zM1 12.400c0-2.700 1.700-4.400 4-4.400s4 1.700 4 4.400z"
              "M9.500 2.200a2.100 2.100 0 1 1 0 4.100c.9-1.200.9-2.900 0-4.100zM10.400 12.400c0-1.700-.4-3.200-1.300-4.200 2.400-.3 4 1.500 4 4.200z",
    "box": "M7 1l5.600 3.100v5.800L7 13 1.400 9.900V4.100z",
}

# ---------------------------------------------------------------------- text


@lru_cache(maxsize=None)
def metrics(font):
    f = TTFont(ASSETS / "fonts" / f"{FONTS[font]}.woff2")
    return f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm


def width(font, words, size):
    cmap, advance, em = metrics(font)
    total = sum(advance[cmap.get(ord(ch), ".notdef")][0] for ch in words) * size / em
    return total + (len(words) * CAPS_GAP * size if font == "caps" else 0)


def wrap(words, size, room):
    lines = [""]
    for word in words.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and width("sans", longer, size) > room:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


def style(used, more=""):
    """The stylesheet, with each font cut down to the letters in `used` ({font: text})."""
    faces = []
    for font, letters in used.items():
        f = TTFont(ASSETS / "fonts" / f"{FONTS[font]}.woff2")
        options = subset.Options(layout_features=["kern", "liga", "calt"], name_IDs=[], notdef_outline=False)
        cutter = subset.Subsetter(options)
        cutter.populate(text=letters + " ")
        cutter.subset(f)
        f.flavor = "woff2"
        data = io.BytesIO()
        f.save(data)
        faces.append(f"@font-face{{font-family:F{font};src:url(data:font/woff2;base64,"
                     f"{base64.b64encode(data.getvalue()).decode()}) format('woff2')}}")
    return f"<style>{''.join(faces)}{CSS}{more}{STILL}</style>"


def text(font, words, x, y, size, fill, anchor="start", delay=None):
    if font == "caps":  # the gap after the last letter counts as width
        x += CAPS_GAP * size * {"start": 0, "middle": .5, "end": 1}[anchor]
    rise = "" if delay is None else f' style="animation-delay:{delay:.2f}s"'
    return (f'<text class="{font}{" rise" if rise else ""}"{rise} x="{x:.1f}" y="{y:.1f}" font-size="{size}" '
            f'text-anchor="{anchor}" fill="{fill}">{escape(words)}</text>')


def lines(rows, x, y, step, size, fill):
    return "".join(text("sans", row, x, y + i * step, size, fill) for i, row in enumerate(rows))


def svg(w, h, label, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label="{escape(label)}">{body}</svg>\n')


# ----------------------------------------------------------------------- art
# The art has two pixels to every point, and so has everything made from it.


@lru_cache(maxsize=None)
def art(name):
    return Image.open(ASSETS / "art" / f"{name}.png").convert("RGBA")


def px(points):
    return round(points * 2)


def blank(w, h):
    return Image.new("RGBA", (px(w), px(h)))


def sized(im, w, h):
    return im.resize((px(w), px(h)), Image.LANCZOS)


def put(sheet, im, x, y):
    sheet.alpha_composite(im, (px(x), px(y)))


def repeat(im, w, h):
    """Fills w by h pixels. Every second copy is mirrored, which hides the seams."""
    out = Image.new("RGBA", (w, h))
    for row, y in enumerate(range(0, h, im.height)):
        for col, x in enumerate(range(0, w, im.width)):
            copy = ImageOps.mirror(im) if col % 2 else im
            out.paste(ImageOps.flip(copy) if row % 2 else copy, (x, y))
    return out


def nine(name, w, h, cx, cy):
    """A frame of any size: corners kept, sides repeated, middle stretched."""
    im, w, h = art(name), px(w), px(h)
    out = Image.new("RGBA", (w, h))
    xs = [(0, cx, 0, cx), (cx, im.width - cx, cx, w - cx), (im.width - cx, im.width, w - cx, w)]
    ys = [(0, cy, 0, cy), (cy, im.height - cy, cy, h - cy), (im.height - cy, im.height, h - cy, h)]
    for col, (x0, x1, to_x, end_x) in enumerate(xs):
        for row, (y0, y1, to_y, end_y) in enumerate(ys):
            if x1 <= x0 or y1 <= y0:
                continue
            part, size = im.crop((x0, y0, x1, y1)), (end_x - to_x, end_y - to_y)
            out.paste(part.resize(size, Image.LANCZOS) if col == row == 1 else repeat(part, *size), (to_x, to_y))
    return out


def picture(im, x, y, w, h, quality=82, more=""):
    data = io.BytesIO()
    im.save(data, "WEBP", quality=quality, alpha_quality=85, method=6)
    return (f'<image x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" {more} '
            f'href="data:image/webp;base64,{base64.b64encode(data.getvalue()).decode()}"/>')


def ground(c, x, y, w, h):
    grey = ImageOps.fit(art(c["ground"]).convert("L"), (w, h), Image.LANCZOS)
    return picture(ImageOps.colorize(grey, c["deep"], c["light"]), x, y, w, h, 90)


def panel(w, h, y=0):
    return picture(nine("panel-side", w, h - y, 92, 92), 0, y, w, h - y)


def slab(c, w, h, y=0):
    return f'<rect x="12" y="{y + 12}" width="{w - 24}" height="{h - y - 25}" fill="{c["slab"]}"/>'


def gem(x, y, r, fill):
    return f'<path d="M{x:.1f} {y - r:.1f}l{r} {r}-{r} {r}-{r}-{r}z" fill="{fill}"/>'


def blade(w, k):
    """An empty blade: the layer under the blood, the layer over it, and where the blood runs."""
    under, over = blank(w, 64 * k), blank(w, 64 * k)
    left, mouth, tip = 52 * k, 77 * k, w - 46 * k

    def part(name, pw, ph):
        return sized(art(name), pw * k, ph * k)

    def strip(sheet, im):
        sheet.alpha_composite(repeat(im, px(tip - left), im.height), (px(left), (sheet.height - im.height) // 2))

    put(under, part("blade-glass", 32, 32), 17 * k, 16 * k)
    strip(under, part("blade-empty", 400, 11))
    strip(over, part("blade-rail", 200, 15))
    for i in (1, 2, 3):
        put(over, part("blade-clasp", 8, 22), mouth + (tip - mouth) * i / 4 - 4 * k, 21 * k)
    put(over, part("blade-tip", 52, 28), w - 52 * k, 18 * k)
    put(over, part("blade-hilt-0", 96, 64), 0, 0)
    return under, over, mouth, tip


def blood(mouth, tip, k):
    """The blood in a full blade, with a brighter, slanted front."""
    y, h, long = 26.5 * k, 11 * k, 400 * k
    return (picture(sized(art("blade-blood"), long, h), tip - long - 4 * k, y, long, h)
            + f'<path d="M{tip - 26 * k:.1f} {y:.1f}H{tip:.1f}l{-7 * k:.1f} {h:.1f}H{tip - 26 * k:.1f}z" fill="#e0241c"/>')


# ------------------------------------------------------------- static pictures


def window(w, h):
    out = blank(w, h)
    beam = repeat(art("frame-beam"), px(w / 2), art("frame-beam").height)
    put(out, ImageOps.mirror(beam), 0, 13)
    put(out, beam, w / 2, 13)
    for name, x in (("frame-side-left", 3), ("frame-side-right", w - 13)):
        put(out, repeat(art(name), art(name).width, px(h - 42)), x, 28)
    put(out, repeat(art("frame-foot"), px(w - 28), art("frame-foot").height), 14, h - 11)
    for name, x, y in (("frame-top-left", 0, 0), ("frame-top-right", w - 74, 0), ("frame-bottom-left", 0, h - 50),
                       ("frame-bottom-right", w - 50, h - 50), ("frame-crest", w / 2 - 134, 0)):
        put(out, art(name), x, y)
    return out


def tide(level, size):
    """A wave two globes wide, so sliding it by one globe loops without a jump."""
    crest = " ".join(f"{x} {level + 5 * math.sin(x / size * math.tau):.1f}" for x in range(0, int(size * 2) + 7, 6))
    return f"M{crest}V{size:.1f}H0z"


def orb(c, x, y, size):
    k = size / 600
    d = 374 * k  # the glass, inside its setting
    level = d * .4
    front, back = tide(level + 12, d), tide(level - 6, d)
    css = (f".sway{{animation:sway 7s linear infinite}}.slow{{animation-duration:11s;animation-direction:reverse}}"
           f"@keyframes sway{{to{{transform:translateX(-{d:.1f}px)}}}}"
           ".glow{animation:glow 4.6s ease-in-out infinite alternate}@keyframes glow{0%{opacity:.15}to{opacity:.75}}")
    defs = f"""<radialGradient id="glass" cy=".3" r=".75"><stop stop-color="{c['glass'][0]}"/><stop offset="1" stop-color="{c['glass'][1]}"/></radialGradient>
<linearGradient id="skin" gradientUnits="userSpaceOnUse" x2="0" y1="{level - 8:.1f}" y2="{level + 20:.1f}"><stop stop-color="#140102"/><stop offset="1" stop-color="#b3151a"/></linearGradient>
<radialGradient id="lamp" cy=".78"><stop stop-color="#ff3a24" stop-opacity=".55"/><stop offset="1" stop-color="#ff2a18" stop-opacity="0"/></radialGradient>
<clipPath id="ball"><circle cx="{d / 2:.1f}" cy="{d / 2:.1f}" r="{d / 2:.1f}"/></clipPath>
<clipPath id="tide"><path class="sway" d="{front}"/></clipPath>"""
    box = f'width="{d:.1f}" height="{d:.1f}"'
    body = f"""<g transform="translate({x + 112.5 * k:.1f} {y + 112.5 * k:.1f})"><g clip-path="url(#ball)">
<rect {box} fill="url(#glass)"/><path class="sway slow" d="{back}" fill="url(#skin)"/>
<g clip-path="url(#tide)">{picture(art('orb-blood').convert('RGB'), 0, 0, d, d, 84)}<rect class="glow" {box} fill="url(#lamp)"/></g>
<path class="sway" d="{front}" fill="none" stroke="#e8402c" stroke-opacity=".7"/></g></g>
{picture(sized(art('orb-light'), 480 * k, 480 * k), x + 60 * k, y + 60 * k, 480 * k, 480 * k)}
{picture(sized(art('orb-setting'), size, size), x, y, size, size, 84)}"""
    return css, defs, body


def hero(c):
    h, x = 392, 54
    command = f"gh repo list {USER} --source"
    well = round(width("sans", "$ " + command, 15) + 36)
    css, defs, globe = orb(c, W - 350, 52, 316)
    used = {"black": USER + "".join(HERO), "sans": "".join(HERO_LEDE) + "$ " + command}
    return svg(W, h, f"{USER}. {' '.join(HERO + HERO_LEDE)}", f"""<defs>{style(used, css + NARROW)}{defs}</defs>
{ground(c, 8, 28, W - 16, h - 36)}{globe}{picture(window(W, h), 0, 0, W, h)}
{text('black', USER, W / 2, 35, 20, BONE, 'middle')}
<g class="w">{text('black', HERO[0], x, 126, 50, c['title'], delay=.05)}{text('black', HERO[1], x, 176, 50, c['title'], delay=.12)}
{''.join(text('sans', row, x, 218 + i * 24, 17.5, c['soft'], delay=.2 + i * .05) for i, row in enumerate(HERO_LEDE))}
<g class="rise" style="animation-delay:.38s">{picture(nine('kit-well', well, 40, 28, 28), x - 2, 296, well, 40)}
<text class="sans" x="{x + 16}" y="321.5" font-size="15" fill="#93867a">$ <tspan fill="#efded0">{command}</tspan></text></g></g>
<g class="n">{text('black', HERO[0], x - 14, 190, 57, c['title'])}{text('black', HERO[1], x - 14, 254, 57, c['title'])}</g>""")


def button(label, lit):
    w, h = round(width("serif", label, 17) + 76), 46
    plate = sized(art("kit-enamel" if lit else "kit-lacquer"), w, h)
    plate.alpha_composite(nine("kit-holder", w, h, 56, 43))
    return svg(w, h, label, f"<defs>{style({'serif': label})}</defs>{picture(plate, 0, 0, w, h, 84)}"
               + text("serif", label, w / 2, 28.5, 17, BONE, "middle"))


def heading(c, title, lede):
    x = W / 2 - width("black", title, 36) / 2 - 52
    thorn = (f'<g transform="translate({x:.1f} 29)">{picture(art("line-end"), 0, 0, 34, 14, 90)}'
             '<path d="M-170 7H2" stroke="url(#fade)"/></g>')
    return svg(W, 92, f"{title}. {lede}", f"""<defs>{style({'black': title, 'sans': lede}, NARROW)}
<linearGradient id="fade" gradientUnits="userSpaceOnUse" x1="-170" x2="0"><stop stop-color="{c['line']}" stop-opacity="0"/><stop offset="1" stop-color="{c['line']}"/></linearGradient></defs>
<g class="w">{thorn}<g transform="matrix(-1 0 0 1 {W} 0)">{thorn}</g>
{text('black', title, W / 2, 47, 36, c['title'], 'middle')}{text('sans', lede, W / 2, 78, 17, c['soft'], 'middle')}</g>
<g class="n">{text('black', title, W / 2, 66, 66, c['title'], 'middle')}</g>""")


def toolbox(c, title, items):
    w, h, top = 272, 218, 14
    rows = ""
    for i, item in enumerate(items):
        x, y = 33 + i % 2 * 106, 92 + i // 2 * 30
        rows += gem(x, y - 5, 3.2, c["blood"]) + text("sans", item, x + 11, y, 16, c["ink"])
    return svg(w, h, f"{title}: {', '.join(items)}", f"""<defs>{style({'caps': title, 'sans': ''.join(items)})}</defs>
{slab(c, w, h, top)}{panel(w, h, top)}{picture(art('panel-crest'), w / 2 - 40, 1, 80, 36, 84)}
{text('caps', title, w / 2, 57, 17, c['soft'], 'middle')}{rows}""")


def footer(c):
    """A rose window that turns like a wheel, half sunk behind the frame, with a word on each side."""
    h, size, foot = 312, 452, 298
    stones = art("rose-stones")
    grey = ImageOps.autocontrast(stones.convert("L"), cutoff=(1, .2))
    glow = ImageOps.colorize(grey, "#2c0305", "#ff7a66", mid="#a90e10")
    glow.putalpha(stones.getchannel("A"))
    inner = size * 720 / 820
    x, y = (W - size) / 2, foot - size / 2
    eye, rim = size * 48 / 340, size * 135 / 340
    css = (".wake{animation:wake 5s ease-in-out infinite alternate}@keyframes wake{0%{opacity:.55}to{opacity:1}}"
           f".turn{{transform-origin:{W / 2}px {foot}px;animation:turn 90s linear infinite}}"
           "@keyframes turn{to{transform:rotate(360deg)}}")
    sides = ""
    for i, (head, rows) in enumerate(FOOTER_SIDES):
        at, anchor = (W - 40, "end") if i else (40, "start")
        sides += text("caps", head, at, 112, 17, c["title"], anchor, .1 + i * .1)
        sides += "".join(text("sans", row, at, 138 + n * 23, 17, c["soft"], anchor, .2 + i * .1) for n, row in enumerate(rows))
    words = [word for head, rows in FOOTER_SIDES for word in (head, *rows)]
    used = {"black": FOOTER, "caps": "".join(head for head, _ in FOOTER_SIDES), "sans": "".join(words)}
    return svg(W, h, f"{FOOTER} {', '.join(words)}", f"""<defs>{style(used, css + NARROW)}
<radialGradient id="halo" gradientUnits="userSpaceOnUse" cx="{W / 2}" cy="{h}" r="400"><stop stop-color="#e02a1c" stop-opacity="{c['halo']}"/><stop offset="1" stop-color="#e02a1c" stop-opacity="0"/></radialGradient>
<clipPath id="above"><rect width="{W}" height="{foot}"/></clipPath></defs>
{ground(c, 12, 12, W - 24, h - 25)}<rect class="wake" x="12" y="12" width="{W - 24}" height="{h - 25}" fill="url(#halo)"/>
<path d="M{W / 2 - rim:.1f} {foot}a{rim:.1f} {rim:.1f} 0 0 1 {rim * 2:.1f} 0h{eye - rim:.1f}a{eye:.1f} {eye:.1f} 0 0 0-{eye * 2:.1f} 0z" fill="#1c0304"/>
<g clip-path="url(#above)"><g class="turn"><g class="wake">{picture(sized(glow, inner, inner), (W - inner) / 2, foot - inner / 2, inner, inner, 74)}</g>
{picture(sized(art('rose-tracery'), size, size), x, y, size, size, 74)}</g></g>{panel(W, h)}
<g class="w">{text('black', FOOTER, W / 2, 56, 34, c['title'], 'middle')}{sides}</g>
<g class="n">{text('black', FOOTER, W / 2, 62, 52, c['title'], 'middle')}</g>""")


def static():
    for slug, label, lit in BUTTONS:
        yield f"btn-{slug}.svg", button(label, lit)
    for theme, c in THEMES.items():
        yield f"hero-{theme}.svg", hero(c)
        yield f"footer-{theme}.svg", footer(c)
        for slug, title, lede in HEADINGS:
            yield f"h-{slug}-{theme}.svg", heading(c, title, lede)
        for slug, title, items in TOOLBOX:
            yield f"toolbox-{slug}-{theme}.svg", toolbox(c, title, items)


# --------------------------------------------------------------- live pictures


def github(path, query=None):
    headers = {"User-Agent": "profile-readme"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    body = json.dumps({"query": query}).encode() if query else None
    with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, body, headers), timeout=30) as r:
        return json.load(r)


def read_github():
    repos, page = [], 1
    while batch := github(f"/users/{USER}/repos?per_page=100&page={page}"):
        repos += batch
        page += 1
    own = [r for r in repos if not r["fork"] and not r["archived"] and r["name"] != USER]
    languages = {}
    for repo in own:
        for name, size in github(f"/repos/{USER}/{repo['name']}/languages").items():
            if name not in NOT_CODE:
                languages[name] = languages.get(name, 0) + size
    year = None
    if os.environ.get("GITHUB_TOKEN"):  # GraphQL refuses anonymous calls
        found = github("/graphql", f'{{user(login:"{USER}"){{contributionsCollection{{contributionCalendar{{totalContributions}}}}}}}}')
        year = found["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    public = {r["name"] for r in repos if not r["private"]}
    assert public, "GitHub listed no public repos, so every project would be hidden"
    return dict(public=public, stars={r["name"]: r["stargazers_count"] for r in own}, repos=len(own), languages=languages, year=year,
                followers=github(f"/users/{USER}")["followers"])


def short(n):
    if n is None:
        return "—"
    return str(n) if n < 1000 else f"{n / 1000:.1f}k".replace(".0k", "k")


def star_count(c, n, right, y):
    x = right - width("sans", short(n), 16) - 19
    return (f'<path transform="translate({x:.1f} {y - 12})" d="{ICONS["star"]}" fill="{c["blood"]}"/>'
            + text("sans", short(n), right, y, 16, c["ink"], "end"))


def tag_row(c, tags, x, y):
    out = ""
    for i, tag in enumerate(tags):
        out += (gem(x - 9, y - 4.5, 2.6, c["blood"]) if i else "") + text("sans", tag, x, y, 15, c["faint"])
        x += width("sans", tag, 15) + 18
    return out


def project(repo, name, about, tags, stars):
    label = f"{name}: {about} {short(stars)} stars"
    return label, about + "".join(tags) + short(stars)


def newest(c, repo, name, about, tags, stars):
    h, x, shot_w, shot_h, k = 326, 560, 525, 290, .62
    label, letters = project(repo, name, about, tags, stars)
    rows = wrap(about, 17, W - x - 28)
    blade_w, blade_h = W - x - 26, 64 * k
    under, over, mouth, tip = blade(blade_w, k)
    shot = Image.open(ASSETS / "shots" / f"{repo}.webp")
    return svg(W, h, label, f"""<defs>{style({'black': name, 'sans': letters}, NARROW)}
<clipPath id="run"><rect x="{mouth:.1f}" width="{tip - mouth:.1f}" height="{blade_h:.1f}"/></clipPath>
<linearGradient id="dusk" x2="0" y2="1"><stop offset=".25" stop-color="#050304" stop-opacity="0"/><stop offset=".8" stop-color="#050304" stop-opacity=".94"/></linearGradient></defs>
{slab(c, W, h)}
<g class="w">{picture(shot, 18, 18, shot_w, shot_h, 80, 'id="shot"')}
<rect x="18.5" y="18.5" width="{shot_w - 1}" height="{shot_h - 1}" fill="none" stroke="{c['line']}"/>
{text('black', name, x, 66, 38, c['title'])}{star_count(c, stars, W - 28, 63)}
{lines(rows, x, 98, 23, 17, c['soft'])}{tag_row(c, tags, x, 112 + len(rows) * 23)}
<g transform="translate({x - 2} {h - 70})">{picture(under, 0, 0, blade_w, blade_h, 84)}
<g clip-path="url(#run)"><g class="flow" style="--dry:-{tip - mouth:.0f}px">{blood(mouth, tip, k)}</g></g>
{picture(over, 0, 0, blade_w, blade_h, 84)}</g></g>
<g class="n"><svg x="18" y="18" width="{W - 36}" height="{shot_h}"><use href="#shot" transform="translate(-28 -28) scale(1.56)"/></svg>
<rect x="18" y="18" width="{W - 36}" height="{shot_h}" fill="url(#dusk)"/>{text('black', name, 50, 276, 82, BONE)}</g>
{panel(W, h)}""")


def card(c, repo, name, about, tags, stars, shot=True):
    """A project, with its picture on top when it has one."""
    label, letters = project(repo, name, about, tags, stars)
    h, title_y, size, about_y, tags_y = (366, 262, 23, 288, 341) if shot else (142, 42, 20, 67, 118)
    rows = wrap(about, 16.5, HALF - 48)
    assert len(rows) <= 2, f"{repo}: the description needs {len(rows)} lines, there is room for 2"
    view = ""
    if shot:
        view = (picture(Image.open(ASSETS / "shots" / f"{repo}.webp"), 17, 17, HALF - 34, 212, 78)
                + f'<rect x="17.5" y="17.5" width="{HALF - 35}" height="211" fill="none" stroke="{c["line"]}"/>')
    return svg(HALF, h, label, f"""<defs>{style({'serif': name, 'sans': letters})}</defs>
{slab(c, HALF, h)}{panel(HALF, h)}{view}{text('serif', name, 24, title_y, size, c['title'])}
{star_count(c, stars, HALF - 24, title_y - 1)}{lines(rows, 24, about_y, 21, 16.5, c['soft'])}{tag_row(c, tags, 24, tags_y)}""")


def stats(c, data):
    h, mid = 352, HALF / 2
    now = datetime.datetime.now(datetime.timezone.utc)
    updated = f"Updated {now.day} {now:%B %Y}"
    cells = [("star", short(sum(data["stars"].values())), "Stars earned"), ("drop", short(data["year"]), "Contributions this year"),
             ("people", short(data["followers"]), "Followers"), ("box", short(data["repos"]), "Public projects")]
    body = ""
    for i, (icon, value, label) in enumerate(cells):
        x, y = HALF * (.27 + .46 * (i % 2)), 88 + i // 2 * 134
        body += (f'<path transform="translate({x - 9:.1f} {y - 48}) scale(1.28)" d="{ICONS[icon]}" fill="{c["blood"]}"/>'
                 + text("serif", value, x, y + 12, 42, c["title"], "middle")
                 + text("sans", label, x, y + 36, 15.5, c["soft"], "middle"))
    used = {"serif": "".join(cell[1] for cell in cells), "sans": updated + "".join(cell[2] for cell in cells)}
    return svg(HALF, h, ", ".join(f"{label}: {value}" for _, value, label in cells), f"""<defs>{style(used)}</defs>
{slab(c, HALF, h)}{panel(HALF, h)}<path d="M32 158H{HALF - 32}M{mid} 32V{h - 64}" stroke="{c['hair']}"/>
{picture(art('kit-knob-on'), mid - 15, 143, 30, 30, 88)}{body}{text('sans', updated, mid, h - 30, 14.5, c['faint'], 'middle')}""")


def top_languages(sizes, count=5):
    """[(name, share)] of the biggest, then everything else as Other."""
    total = sum(sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda item: -item[1])[:count]
    shares = [(name, size / total) for name, size in top]
    rest = total - sum(size for _, size in top)
    return shares + ([("Other", rest / total)] if len(sizes) > count else [])


def languages(c, data):
    h, k, w = 352, .5, HALF - 46
    title, note = "Languages", "By bytes of code across my public projects"
    shares = top_languages(data["languages"])
    under, over, mouth, tip = blade(w, k)
    rows = ""
    for i, (name, share) in enumerate(shares):
        full = (tip - mouth) * share
        rows += f"""<g transform="translate(23 {87 + i * 41})"><use href="#under"/>
<g clip-path="url(#run)"><g transform="translate({full - (tip - mouth):.1f} 0)"><g class="flow" style="--dry:-{full:.0f}px;animation-delay:{.2 + i * .07:.2f}s"><use href="#blood"/></g></g></g>
<use href="#over"/>{text('sans', name, mouth + 4, 7, 15.5, c['ink'])}{text('sans', f'{share:.1%}', w - 2, 7, 15.5, c['soft'], 'end')}</g>"""
    used = {"caps": title, "sans": note + "".join(name for name, _ in shares) + "0123456789.%"}
    label = "Languages by bytes of code: " + ", ".join(f"{name} {share:.1%}" for name, share in shares)
    return svg(HALF, h, label, f"""<defs>{style(used)}<clipPath id="run"><rect x="{mouth:.1f}" width="{tip - mouth:.1f}" height="{64 * k:.0f}"/></clipPath>
{picture(under, 0, 0, w, 64 * k, 84, 'id="under"')}{picture(over, 0, 0, w, 64 * k, 84, 'id="over"')}<g id="blood">{blood(mouth, tip, k)}</g></defs>
{slab(c, HALF, h)}{panel(HALF, h)}{text('caps', title, HALF / 2, 42, 17, c['soft'], 'middle')}
{text('sans', note, HALF / 2, 63, 14.5, c['faint'], 'middle')}{rows}""")


def shown(public):
    """[(kind of card, its projects)], with only the projects whose repo is public."""
    return [(kind, [item for item in items if item[0] in public])
            for kind, items in (("newest", [NEWEST]), ("card", FEATURED), ("mini", MORE))]


def readme(page, public):
    """The page with its project lists written again between their markers."""
    raw = f"https://raw.githubusercontent.com/{USER}/{USER}/output/"

    def themed(base, alt, w):
        return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">'
                f'<img src="{base}-light.svg" alt="{escape(alt)}" width="{w}"></picture>')

    rows = {}
    for kind, items in shown(public):
        wide = kind == "newest"
        links = [f'<a href="https://github.com/{USER}/{repo}">'
                 + themed(raw + (kind if wide else f"{kind}-{repo}"), f"{name}: {about}", W if wide else HALF) + "</a>"
                 for repo, name, about, _ in items]
        rows[kind] = ["&nbsp;".join(links[i:i + 2]) for i in range(0, len(links), 2)]
    for slug, blocks in (("featured", rows["newest"] + rows["card"]), ("more", rows["mini"])):
        title = next(title for key, title, _ in HEADINGS if key == slug)
        if blocks:
            blocks = [themed(f"assets/h-{slug}", title, W), *blocks, "<br>"]
        start, end = f"<!-- {slug} -->", f"<!-- /{slug} -->"
        page, found = re.subn(f"{start}.*?{end}", lambda _: "\n\n".join([start, *blocks, end]), page, flags=re.S)
        assert found == 1, f"README.md needs one {start} ... {end}"
    return page


def live():
    data = read_github()
    page = ROOT / "README.md"
    page.write_text(readme(page.read_text(encoding="utf-8"), data["public"]), encoding="utf-8", newline="\n")
    for theme, c in THEMES.items():
        for kind, items in shown(data["public"]):
            for item in items:
                stars = data["stars"].get(item[0], 0)
                if kind == "newest":
                    yield f"newest-{theme}.svg", newest(c, *item, stars)
                else:
                    yield f"{kind}-{item[0]}-{theme}.svg", card(c, *item, stars, shot=kind == "card")
        yield f"stats-{theme}.svg", stats(c, data)
        yield f"languages-{theme}.svg", languages(c, data)


def check():
    """The arithmetic that a wrong picture would not make obvious."""
    assert [short(n) for n in (None, 0, 999, 1000, 1250)] == ["—", "0", "999", "1k", "1.2k"]
    shares = top_languages({"a": 50, "b": 20, "c": 10, "d": 10, "e": 5, "f": 5})
    assert shares[-1] == ("Other", .05) and abs(sum(s for _, s in shares) - 1) < 1e-9
    assert top_languages({}) == []
    empty = "a<!-- featured --><!-- /featured -->b<!-- more --><!-- /more -->c"
    everything = {item[0] for item in [NEWEST, *FEATURED, *MORE]}
    full = readme(empty, everything)
    assert all(f"/{USER}/{repo}\"" in full for repo in everything)
    assert readme(full, everything) == full
    hidden = FEATURED[0][0]
    assert f"/{USER}/{hidden}\"" not in readme(full, everything - {hidden})
    assert readme(readme(full, everything - {hidden}), everything) == full
    assert "<a " not in readme(full, set()) and "h-more" not in readme(full, set())


if __name__ == "__main__":
    if sys.argv[1:] not in (["static"], ["live"]):
        sys.exit(__doc__)
    check()
    make, folder = (static, ASSETS) if sys.argv[1] == "static" else (live, DIST)
    folder.mkdir(exist_ok=True)
    for file, content in make():
        (folder / file).write_text(content, encoding="utf-8", newline="\n")
        print(file, len(content) // 1024, "KB")
