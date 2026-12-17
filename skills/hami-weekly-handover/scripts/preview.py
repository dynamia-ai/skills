"""Build a local review bundle. No network or remote-write capabilities."""
import argparse
import json
from pathlib import Path
from collect import digest, summarize
from window import resolve_window


def build(data, out, community=None):
    start, end = resolve_window(data['period']['end_exclusive'][:10], allow_future=True)
    if data['period']['start'] != start.isoformat() or data['period']['end_exclusive'] != end.isoformat():
        raise ValueError('Activity window does not match the requested convention')
    if data['summary'] != summarize(data['repositories']):
        raise ValueError('Source summary does not match events')
    out.mkdir(parents=True, exist_ok=False)
    date = end.date().isoformat()
    raw = out / f'HAMi-public-activity-{date}.json'
    raw.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / 'digest.md').write_text(digest(data), encoding="utf-8")
    transition = '\n过渡期为 165 小时，与此前周五 15:00 窗口不可直接环比。\n' if date == '2026-12-18' else ''
    community = community or '## 待补充\n\n- 请提供本期会议纪要和录像链接。\n- 请提供国内线下活动、社交媒体和项目活动的来源链接及时间。\n- 尚未开展社区来源检索，不能据此声称本周没有活动。\n'
    report = (f'# HAMi社区周报-{date.replace("-", "")}\n\n本地预览，尚未发布。\n'
              f'GitHub 窗口：[{start.isoformat()}, {end.isoformat()})。\n{transition}\n'
              '# 一、社区动态草稿\n\n'+community+'\n# 二、Project-HAMi GitHub 周报\n\n'
              '以下为采集摘要；交付前按 SKILL.md 编写中文管理报告、核对来源并加入双语海报。\n\n'+digest(data))
    (out / 'report-preview.md').write_text(report, encoding="utf-8")
    (out / 'manifest.json').write_text(json.dumps({'mode': 'local-preview', 'remote_writes': False,
        'status': data['status'], 'source_attachment': raw.name,
        'pending': ['community source review', 'Chinese editorial report', 'bilingual posters', 'Feishu safe update and readback']}, indent=2), encoding="utf-8")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', required=True)
    ap.add_argument('--community', help='Optional reviewed Chinese community Markdown')
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    build(json.loads(Path(args.activity).read_text(encoding="utf-8")), Path(args.out),
          Path(args.community).read_text(encoding="utf-8") if args.community else None)
