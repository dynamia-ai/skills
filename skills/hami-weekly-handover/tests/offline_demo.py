"""Synthetic local end-to-end exercise. Never contacts any service."""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from collect import summarize
from preview import build
import poster
from window import resolve_window


def synthetic_data():
    start, end = resolve_window('2026-12-18', allow_future=True)
    events = []
    for kind, action in [('pr', 'merged'), ('commit', 'committed')]:
        events.append(dict(id=f'{kind}:SYNTHETIC', kind=kind, action=action,
            at=start.isoformat(), actor={'login': 'synthetic-user', 'is_bot': False},
            url='https://example.invalid/SYNTHETIC', title='SYNTHETIC test item', number=1))
    repo = dict(name='Project-HAMi/SYNTHETIC', archived=False, events=events, objects=[])
    return dict(schema_version=3, organization='Project-HAMi', scope='SYNTHETIC',
        period={'start': start.isoformat(), 'end_exclusive': end.isoformat(), 'timezone': 'Asia/Shanghai'},
        collection_started_at=end.isoformat(), collection_finished_at=end.isoformat(),
        status='complete', failures=[], repositories=[repo], summary=summarize([repo]))


def demo(out):
    data = synthetic_data()
    build(data, out, '## 合成演练\n\nSYNTHETIC：不是实际社区报告，来源 https://example.invalid/ 。\n')
    spec = dict(issue=6, start='2026-12-11', end='2026-12-18',
        numbers=dict(commits=1, merged=1, contributors=1, active_repos=1, repos=1), contributors=[])
    for lang in ('zh', 'en'):
        spec[lang] = {'highlights': [dict(tag='SYNTHETIC', line1='本地演练' if lang == 'zh' else 'Offline exercise',
                                            line2='非真实周报' if lang == 'zh' else 'Not a real report', sub='example.invalid')]}
    (out / 'poster.json').write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    # No avatars in the synthetic spec, so rendering has no network calls.
    for lang in ('zh', 'en'):
        svg = out / f'SYNTHETIC-{lang}.svg'
        svg.write_text(poster.render(spec, lang), encoding="utf-8")
        if shutil.which('rsvg-convert'):
            subprocess.run(['rsvg-convert', str(svg), '-o', str(svg.with_suffix('.png'))], check=True)
    print(f'SYNTHETIC local bundle: {out}; remote calls: none')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, required=True)
    demo(ap.parse_args().out)
