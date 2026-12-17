#!/usr/bin/env python3
"""Render the weekly poster (Chinese and English) from a JSON spec.

usage: poster.py spec.json outdir activity.json   ->  outdir/HAMi-Weekly-Issue-NN-{Chinese,English}.{svg,png}

spec: {"issue": 3, "start": "2026-11-20", "end": "2026-11-27",
       "numbers": {"commits": 0, "merged": 0, "contributors": 0, "active_repos": 0, "repos": 0},
       "contributors": ["login", "..."],                # up to 12 GitHub logins; shown as avatars, never as text
       "zh": {"highlights": [{"tag": "", "line1": "", "line2": "", "sub": ""} x4]},
       "en": {"highlights": [ ... x4 ]}}
Keep line1/line2 within about 12 Chinese characters or 24 Latin characters, sub within 22 / 42.
"""
import base64
import json
import subprocess
import sys
from html import escape
from pathlib import Path
from window import resolve_window

HERE = Path(__file__).resolve().parent
ZH_NUM = "零一二三四五六七八九十"
TEXT = {
    "zh": {"lang": "zh", "name": "Chinese", "issue": lambda n: f"第{zh_num(n)}期", "window": "周五 12:00 至周五 12:00 · 北京时间",
           "kicker": "HAMi 社区每周动态", "title": "HAMi 社区周报", "panel": "GitHub 本周动态",
           "labels": ["提交", "合并 PR", "贡献者", "活跃仓库"], "cover": "覆盖 {repos} 个公开仓库",
           "people": "本期贡献者 · 部分", "foot": "研发进展按合并计 · 公开 GitHub 动态"},
    "en": {"lang": "en", "name": "English", "issue": lambda n: f"Issue {n:02d}", "window": "Fri 12:00 to Fri 12:00 · UTC+8",
           "kicker": "HAMi COMMUNITY WEEKLY", "title": "HAMi Community Weekly", "panel": "GitHub Activity",
           "labels": ["Commits", "PRs merged", "Contributors", "Active repos"], "cover": "{repos} public repositories",
           "people": "Contributors · selected", "foot": "Merged highlights · Public GitHub activity"},
}


def zh_num(n):
    if n >= 100:
        return str(n)
    if n <= 10:
        return ZH_NUM[n]
    tens, ones = divmod(n, 10)
    return ("" if tens == 1 else ZH_NUM[tens]) + "十" + (ZH_NUM[ones] if ones else "")


def logins(spec):
    return [l.strip() for item in spec["contributors"] for l in item.split("·") if l.strip()]


_avatars = {}


def avatar(login):
    """The account's GitHub avatar as a data URI (136 px JPEG)."""
    if login not in _avatars:
        raw = subprocess.run(["curl", "-fsSL", "--retry", "3", "--max-time", "30", f"https://github.com/{login}.png?size=160"],
                             check=True, capture_output=True).stdout
        jpg = subprocess.run(["magick", "-", "-resize", "136x136^", "-gravity", "center", "-extent", "136x136",
                              "-background", "white", "-flatten", "-quality", "88", "jpg:-"],
                             input=raw, check=True, capture_output=True).stdout
        _avatars[login] = "data:image/jpeg;base64," + base64.b64encode(jpg).decode()
    return _avatars[login]


def text(x, y, cls, size, fill, weight, s, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" class="{cls}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
            f'text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


def render(spec, lang):
    t, n = TEXT[lang], spec["numbers"]
    issue = t["issue"](spec["issue"])
    span = f'{spec["start"].replace("-", ".")} – {spec["end"][5:].replace("-", ".")}'
    start, end = resolve_window(spec["end"], allow_future=True)
    if spec["start"] != start.date().isoformat():
        raise ValueError("Poster start does not match reporting window")
    window_label = f"{start:%m-%d %H:%M} → {end:%m-%d %H:%M} UTC+8"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1200" viewBox="0 0 1600 1200" xml:lang="{t["lang"]}">',
         f'<title>{escape(t["title"])} · {escape(issue)}</title>',
         f'<desc>{start.isoformat()} to {end.isoformat()} (exclusive). Project-HAMi public GitHub activity. '
         'Engineering highlights are merged changes; release availability varies. Source: activity.json.</desc>',
         '<defs><linearGradient id="background" x1="0" y1="0" x2="1" y2="0.8"><stop offset="0" stop-color="#0b211b"/>'
         '<stop offset="0.55" stop-color="#0b0f14"/><stop offset="1" stop-color="#0b0f14"/></linearGradient><style>'
         '.display { font-family: "Space Grotesk", "Avenir Next", "Segoe UI", "PingFang SC", sans-serif; }'
         '.body { font-family: "Source Sans 3", "Noto Sans", "Segoe UI", "PingFang SC", sans-serif; }'
         '.mono { font-family: "IBM Plex Mono", "SFMono-Regular", Consolas, monospace; }</style></defs>',
         '<rect width="1600" height="1200" fill="url(#background)"/>',
         text(78, 110, "display", 64, "#10d05d", 750, "HAMi"),
         '<path d="M354 46 V128" stroke="#2a3442" stroke-width="1"/>',
         text(1520, 85, "display", 26, "#b1bfce", 400, f"{issue} · {span}", "end"),
         text(1520, 123, "body", 21, "#9eb0c0", 400, window_label, "end"),
         '<rect x="80" y="171" width="48" height="5" rx="2.5" fill="#10d05d"/>',
         text(151, 184, "body", 23, "#39c6f4", 700, t["kicker"], extra='letter-spacing="3"'),
         text(78, 271, "display", 66, "#f5f7fa", 750, t["title"]),
         '<rect x="945" y="340" width="575" height="416" rx="28" fill="#111a23" fill-opacity="0.88" stroke="#2a3442" stroke-width="1.5"/>',
         '<rect x="975" y="368" width="5" height="30" rx="2" fill="#10d05d"/>',
         text(998, 393, "display", 32, "#f5f7fa", 700, t["panel"])]
    if spec["end"] == "2026-12-18":
        notice = "过渡期 165 小时，与上期不可直接比较" if lang == "zh" else "165-hour transition: not directly comparable with the previous window"
        o.append(text(80, 315, "body", 22, "#ffc46b", 600, notice))
    for i, h in enumerate(spec[lang]["highlights"][:4]):
        y = 369 + 175 * i
        o += [f'<rect x="80" y="{y}" width="62" height="62" rx="17" fill="#0b281b" stroke="#10d05d" stroke-opacity="0.75"/>',
              text(111, y + 42, "mono", 29, "#10d05d", 700, f"{i + 1:02d}", "middle"),
              text(182, y + 13, "body", 22, "#39c6f4", 650, h["tag"]),
              text(181, y + 58, "display", 35, "#f5f7fa", 700, h["line1"]),
              text(181, y + 99, "display", 35, "#f5f7fa", 700, h.get("line2", "")),
              text(182, y + 136, "body", 21, "#a9bac8", 400, h.get("sub", ""))]
    values = [n["commits"], n["merged"], n["contributors"], n["active_repos"]]
    for i, (v, label) in enumerate(zip(values, t["labels"])):
        x, y = 970 + 275 * (i % 2), 426 + 150 * (i // 2)
        o += [f'<rect x="{x}" y="{y}" width="250" height="130" rx="18" fill="#171e27" stroke="#2a3442"/>',
              text(x + 25, y + 69, "display", 64, "#10d05d", 750, v), text(x + 26, y + 108, "body", 23, "#c2cfdb", 400, label)]
    o += [text(975, 737, "body", 20, "#9eb0c0", 400, t["cover"].format(repos=n["repos"])),
          '<rect x="945" y="787" width="575" height="258" rx="28" fill="#101820" fill-opacity="0.9" stroke="#2a3442" stroke-width="1.5"/>',
          text(977, 838, "body", 27, "#39c6f4", 650, t["people"])]
    o.append('<defs><clipPath id="avatar" clipPathUnits="objectBoundingBox"><circle cx="0.5" cy="0.5" r="0.5"/></clipPath></defs>')
    for i, login in enumerate(logins(spec)[:12]):
        x, y = 977 + 88.6 * (i % 6), 862 + 86 * (i // 6)
        o += [f'<image x="{x:.1f}" y="{y}" width="68" height="68" clip-path="url(#avatar)" href="{avatar(login)}"/>',
              f'<circle cx="{x + 34:.1f}" cy="{y + 34}" r="34" fill="none" stroke="#2a3442" stroke-width="1.5"/>']
    o += ['<path d="M80 1093 H1520" stroke="#2a3442" stroke-width="1.5"/>',
          text(80, 1137, "mono", 21, "#a9bac8", 400, "project-hami.io · github.com/Project-HAMi"),
          text(1520, 1137, "body", 20, "#9eb0c0", 400, t["foot"], "end"), "</svg>"]
    return "\n".join(o) + "\n"


def main():
    spec, out = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
    data = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
    if data.get("status") != "complete" or data.get("failures"):
        raise ValueError("Posters require complete source data")
    c, summary = data["summary"]["counts"], data["summary"]
    expected = dict(commits=c.get("commit_committed_events", 0), merged=c.get("pr_merged_events", 0),
                    contributors=len(summary["code_authors"]), active_repos=summary["active_repositories"],
                    repos=len(data["repositories"]))
    if spec["numbers"] != expected:
        raise ValueError("Poster numbers differ from source data")
    if spec["start"] != data["period"]["start"][:10] or spec["end"] != data["period"]["end_exclusive"][:10]:
        raise ValueError("Poster dates differ from source data")
    if not set(logins(spec)) <= set(summary["code_authors"]):
        raise ValueError("Poster contains contributors outside source data")
    out.mkdir(parents=True, exist_ok=False)
    for lang in ("zh", "en"):
        svg = out / f'HAMi-Weekly-Issue-{spec["issue"]:02d}-{TEXT[lang]["name"]}.svg'
        svg.write_text(render(spec, lang), encoding="utf-8")
        subprocess.run(["rsvg-convert", "-w", "1600", str(svg), "-o", str(svg.with_suffix(".png"))], check=True)
        print(svg.with_suffix(".png"))


if __name__ == "__main__":
    main()
