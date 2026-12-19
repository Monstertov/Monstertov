#!/usr/bin/env python3
# Monstertov - https://tov.monster/
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
IMG = Path(os.environ.get("PROFILE_IMG_DIR", HERE.parent.parent / "img"))
API = "https://api.github.com"
SIZE_WEIGHT = 0.1
COUNT_WEIGHT = 0.5
LANGS_PER_REPO = 10
LANGS_COUNT = 14
HIDE = {"cython"}

FONT = json.loads((HERE / "iosevka.json").read_text(encoding="utf-8"))
BLUE = "#0071bc"
# small text stays real text: outlined glyphs get no hinting and look blurry below about 20px
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
THEMES = {
    "dark": {"text": "#cfe6ff", "muted": "#7d96ae"},
    "light": {"text": "#162838", "muted": "#5a7189"},
}
TAGLINE = "Keep it running. Take it apart."
HEADINGS = ["inspect", "build", "inventory", "usage"]
LABELS = ["platforms", "languages", "network / ops", "hardware"]


def cut(name):
    return FONT["cuts"][name]


def advance(name):
    return cut(name)["advance"] / FONT["unitsPerEm"]


def text_width(s, size, font="display"):
    return len(s) * advance(font) * size


class Svg:
    def __init__(self, width, height, title):
        self.width = width
        self.height = height
        self.title = title
        self.used = {}
        self.body = []

    def plain(self, s, x, baseline, size, fill):
        self.body.append(
            '<text x="%d" y="%d" font-family="%s" font-size="%d" fill="%s">%s</text>'
            % (x, baseline, SANS, size, fill, escape(s))
        )

    def text(self, s, x, baseline, size, fill, font="display"):
        glyphs = cut(font)["glyphs"]
        step = cut(font)["advance"]
        prefix = font[0]
        uses = []
        for i, ch in enumerate(s):
            if ch == " ":
                continue
            if ch not in glyphs:
                raise ValueError("no glyph for %r in the %s cut" % (ch, font))
            gid = "%s%02x" % (prefix, ord(ch))
            self.used[gid] = glyphs[ch]
            uses.append('<use href="#%s" x="%d"/>' % (gid, i * step))
        scale = size / FONT["unitsPerEm"]
        self.body.append(
            '<g fill="%s" transform="translate(%s %s) scale(%s)">%s</g>'
            % (fill, num(x), num(baseline), num(scale), "".join(uses))
        )

    def raw(self, element):
        self.body.append(element)

    def render(self):
        defs = "<defs>%s</defs>\n" % "".join('<path id="%s" d="%s"/>' % (gid, d) for gid, d in sorted(self.used.items())) if self.used else ""
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" viewBox="0 0 %s %s" '
            'role="img" aria-labelledby="title">\n<title id="title">%s</title>\n%s%s\n</svg>\n'
            % (num(self.width), num(self.height), num(self.width), num(self.height),
               escape(self.title), defs, "\n".join(self.body))
        )


def num(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def tagline(theme):
    size = 34
    width = 760
    text = TAGLINE.upper()
    svg = Svg(width, 64, TAGLINE)
    svg.text(text, (width - text_width(text, size, "display")) / 2, 39, size,
             THEMES[theme]["text"], "display")
    svg.raw('<path d="M356 57H404" fill="none" stroke="%s" stroke-width="2"/>' % BLUE)
    return svg.render()


def heading(name, theme):
    size = 22
    text = name.upper()
    svg = Svg(math.ceil(text_width(text, size, "display")) + 2, 36, name)
    svg.text(text, 0, 22, size, THEMES[theme]["text"], "display")
    svg.raw('<path d="M1 33H25" fill="none" stroke="%s" stroke-width="2"/>' % BLUE)
    return svg.render()


def label(name, theme):
    size = 15
    svg = Svg(len(name) * 10, 22, name)
    svg.plain(name, 0, 16, size, THEMES[theme]["muted"])
    return svg.render()


def api_get(path, token):
    req = urllib.request.Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "profile-languages",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read(5_000_000))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GitHub API answered %d" % exc.code) from None


def owned_repos(token):
    repos = []
    page = 1
    while True:
        query = urllib.parse.urlencode({
            "affiliation": "owner", "visibility": "all", "per_page": 100, "page": page,
        })
        batch = api_get("/user/repos?" + query, token)
        repos.extend(batch)
        if len(batch) < 100:
            return repos
        page += 1


def fetch_languages(token):
    totals = {}
    counts = {}
    repos = [r for r in owned_repos(token) if not r["fork"]]
    if not repos:
        raise RuntimeError("the token sees no repositories of its own")
    if not any(r["private"] for r in repos):
        raise RuntimeError("the token sees public repositories only, set its repository access "
                           "to all repositories")
    for repo in repos:
        sizes = api_get("/repos/%s/languages" % repo["full_name"], token)
        ranked = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)[:LANGS_PER_REPO]
        for name, size in ranked:
            totals[name] = totals.get(name, 0) + size
            counts[name] = counts.get(name, 0) + 1
    scores = {
        name: totals[name] ** SIZE_WEIGHT * counts[name] ** COUNT_WEIGHT
        for name in totals
    }
    top = [n for n in sorted(scores, key=scores.get, reverse=True) if n.strip().lower() not in HIDE]
    top = top[:LANGS_COUNT]
    if len(top) < 2:
        raise RuntimeError("expected at least 2 languages, got %d" % len(top))
    total = sum(scores[n] for n in top)
    return [(n, 100 * scores[n] / total) for n in top]


def language_column(rows, top, name_w, theme):
    size = 14
    row_h = 24
    bar_max = 160
    bar_h = 6
    width = name_w + bar_max + 8 + 72
    height = row_h * (len(rows) - 1) + 18
    svg = Svg(width, height, ", ".join("%s %.1f%%" % (n, s) for n, s in rows))
    colors = THEMES[theme]
    for i, (name, share) in enumerate(rows):
        base = i * row_h + 14
        svg.plain(name, 0, base, size, colors["text"])
        r = bar_h // 2
        w = max(r, round(bar_max * share / top))
        y = base - 5 - r
        svg.raw(
            '<path d="M%s %sH%sA%s %s 0 0 1 %s %sH%sZ" fill="%s"/>'
            % (num(name_w), num(y), num(name_w + w - r), num(r), num(r),
               num(name_w + w - r), num(y + bar_h), num(name_w), BLUE)
        )
        svg.plain("%.1f%%" % share, name_w + w + 8, base, size, colors["muted"])
    return svg.render()


def main():
    token = os.environ.get("LANGS_TOKEN", "").strip()
    if not token:
        print("languages: LANGS_TOKEN is not set. Store a fine-grained token with read-only "
              "Metadata on all repositories as the LANGS_TOKEN repository secret.", file=sys.stderr)
        return 1
    try:
        langs = fetch_languages(token)
    except Exception as exc:
        print("languages: %s" % exc, file=sys.stderr)
        return 1
    outputs = {}
    for theme in THEMES:
        outputs["tagline-%s.svg" % theme] = tagline(theme)
        for name in HEADINGS:
            outputs["head-%s-%s.svg" % (slug(name), theme)] = heading(name, theme)
        for name in LABELS:
            outputs["label-%s-%s.svg" % (slug(name), theme)] = label(name, theme)
    top = max(s for _, s in langs)
    split = (len(langs) + 1) // 2
    name_w = max(140, max(len(n) for n, _ in langs) * 8)
    try:
        for theme in THEMES:
            outputs["langs-1-%s.svg" % theme] = language_column(langs[:split], top, name_w, theme)
            outputs["langs-2-%s.svg" % theme] = language_column(langs[split:], top, name_w, theme)
    except ValueError as exc:
        print("languages: %s" % exc, file=sys.stderr)
        return 1
    IMG.mkdir(exist_ok=True)
    for fname, content in outputs.items():
        tmp = IMG / (fname + ".tmp")
        tmp.write_text(content, encoding="utf-8", newline="\n")
        os.replace(tmp, IMG / fname)
    # this log is public: no repository names or counts
    print("languages: %s" % ", ".join("%s %.1f" % (n, s) for n, s in langs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
