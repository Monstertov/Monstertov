#!/usr/bin/env python3
# Monstertov - https://tov.monster/
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
IMG = Path(os.environ.get("PROFILE_IMG_DIR", HERE.parent.parent / "img"))
LANGS_URL = os.environ.get(
    "LANGS_URL",
    "https://stats.tov.monster/api/top-langs/?username=monstertov&langs_count=14"
    "&size_weight=0.1&count_weight=0.5&layout=compact&hide=Cython&disable_animations=true",
)

FONT = json.loads((HERE / "iosevka.json").read_text(encoding="utf-8"))
ADVANCE = FONT["advance"] / FONT["unitsPerEm"]
BLUE = "#0071bc"
THEMES = {
    "dark": {"text": "#cfe6ff", "muted": "#7d96ae"},
    "light": {"text": "#162838", "muted": "#5a7189"},
}
HEADINGS = ["inspect", "build", "inventory"]
LABELS = ["platforms", "languages", "network / ops", "hardware"]


def glyph_id(ch):
    return "g%02x" % ord(ch)


class Svg:
    def __init__(self, width, height, title):
        self.width = width
        self.height = height
        self.title = title
        self.used = set()
        self.body = []

    def text(self, s, x, baseline, size, fill, upper=False):
        if upper:
            s = s.upper()
        uses = []
        for i, ch in enumerate(s):
            if ch == " ":
                continue
            self.used.add(ch)
            uses.append('<use href="#%s" x="%d"/>' % (glyph_id(ch), i * FONT["advance"]))
        scale = size / FONT["unitsPerEm"]
        self.body.append(
            '<g fill="%s" transform="translate(%s %s) scale(%s)">%s</g>'
            % (fill, num(x), num(baseline), num(scale), "".join(uses))
        )

    def raw(self, element):
        self.body.append(element)

    def render(self):
        defs = "".join(
            '<path id="%s" d="%s"/>' % (glyph_id(ch), FONT["glyphs"][ch]) for ch in sorted(self.used)
        )
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" viewBox="0 0 %s %s" '
            'role="img" aria-labelledby="title">\n<title id="title">%s</title>\n<defs>%s</defs>\n%s\n</svg>\n'
            % (num(self.width), num(self.height), num(self.width), num(self.height),
               escape(self.title), defs, "\n".join(self.body))
        )


def num(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def text_width(s, size):
    return len(s) * ADVANCE * size


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def heading(name, theme):
    size = 22
    svg = Svg(text_width(name, size) + 2, 36, name)
    svg.text(name, 0, 22, size, THEMES[theme]["text"], upper=True)
    svg.raw('<path d="M1 33H25" fill="none" stroke="%s" stroke-width="2"/>' % BLUE)
    return svg.render()


def label(name, theme):
    size = 15
    svg = Svg(text_width(name, size) + 2, 22, name)
    svg.text(name, 0, 15, size, THEMES[theme]["muted"])
    return svg.render()


def fetch_languages():
    req = urllib.request.Request(LANGS_URL, headers={"User-Agent": "profile-languages"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            raise RuntimeError("stats service answered %d" % resp.status)
        body = resp.read(1_000_000).decode("utf-8", "replace")
    found = re.findall(r'data-testid="lang-name"[^>]*>\s*([^<]+?)\s*</text>', body)
    langs = []
    for item in found:
        m = re.fullmatch(r"(.+?)\s+(\d{1,3}(?:\.\d+)?)%", html.unescape(item).strip())
        if not m:
            continue
        name, share = m.group(1), float(m.group(2))
        if len(name) > 24 or not all(ch == " " or ch in FONT["glyphs"] for ch in name):
            continue
        if not 0 < share <= 100:
            continue
        langs.append((name, share))
    if not 2 <= len(langs) <= 20:
        raise RuntimeError("expected 2 to 20 languages from the stats service, got %d" % len(langs))
    return langs


def language_column(rows, top, name_w, theme):
    size = 14
    row_h = 24
    bar_max = 168
    bar_h = 6
    width = name_w + bar_max + 80
    height = row_h * (len(rows) - 1) + 18
    svg = Svg(width, height, ", ".join("%s %.1f%%" % (n, s) for n, s in rows))
    colors = THEMES[theme]
    for i, (name, share) in enumerate(rows):
        base = i * row_h + 14
        svg.text(name, 0, base, size, colors["text"])
        w = max(bar_h / 2, bar_max * share / top)
        y = base - 5 - bar_h / 2
        r = bar_h / 2
        svg.raw(
            '<path d="M%s %sH%sA%s %s 0 0 1 %s %sH%sZ" fill="%s"/>'
            % (num(name_w), num(y), num(name_w + w - r), num(r), num(r),
               num(name_w + w - r), num(y + bar_h), num(name_w), BLUE)
        )
        svg.text("%.1f%%" % share, name_w + w + 8, base, size, colors["muted"])
    return svg.render()


def main():
    outputs = {}
    for theme in THEMES:
        for name in HEADINGS:
            outputs["head-%s-%s.svg" % (slug(name), theme)] = heading(name, theme)
        for name in LABELS:
            outputs["label-%s-%s.svg" % (slug(name), theme)] = label(name, theme)
    try:
        langs = fetch_languages()
    except Exception as exc:
        print("languages: %s" % exc, file=sys.stderr)
        return 1
    top = max(s for _, s in langs)
    split = (len(langs) + 1) // 2
    name_w = max(132, max(text_width(n, 14) for n, _ in langs) + 13)
    for theme in THEMES:
        outputs["langs-1-%s.svg" % theme] = language_column(langs[:split], top, name_w, theme)
        outputs["langs-2-%s.svg" % theme] = language_column(langs[split:], top, name_w, theme)
    IMG.mkdir(exist_ok=True)
    for fname, content in outputs.items():
        tmp = IMG / (fname + ".tmp")
        tmp.write_text(content, encoding="utf-8", newline="\n")
        os.replace(tmp, IMG / fname)
    return 0


if __name__ == "__main__":
    sys.exit(main())
