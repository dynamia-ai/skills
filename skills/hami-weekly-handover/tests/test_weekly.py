import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect
import poster
from preview import build
from window import resolve_window
from offline_demo import synthetic_data, demo


class WeeklyTests(unittest.TestCase):
    def test_unknown_actor_is_not_a_known_person(self):
        data = synthetic_data()
        data['repositories'][0]['events'][1]['actor'] = None
        data['summary'] = collect.summarize(data['repositories'])
        self.assertIn('default-branch commits: 1 (non-bot 0, bot 0, unknown 1;', collect.digest(data))

    def test_transition_and_adjacent_window(self):
        start, end = resolve_window('2026-12-18', allow_future=True)
        self.assertEqual(start.isoformat(), '2026-12-11T15:00:00+08:00')
        self.assertEqual((end-start).total_seconds()/3600, 165)
        next_start, next_end = resolve_window('2026-12-25', allow_future=True)
        self.assertEqual(end, next_start)
        self.assertEqual(next_end-next_start, timedelta(days=7))

    def test_date_validation_and_manual_time_independence(self):
        for date in ['2026-12-17', '20261218', '2026-12-18T12:00', 'invalid']:
            with self.assertRaises(ValueError):
                resolve_window(date, allow_future=True)
        with self.assertRaises(ValueError):
            resolve_window('2026-12-18', now=datetime(2026, 12, 18, 3, 59, tzinfo=timezone.utc))
        a = resolve_window('2026-12-18', now=datetime(2026, 12, 18, 4, tzinfo=timezone.utc))
        b = resolve_window('2026-12-18', now=datetime(2027, 2, 1, tzinfo=timezone.utc))
        self.assertEqual(a, b)

    def test_event_boundaries_and_lookup_failure(self):
        start, end = resolve_window('2026-12-18', allow_future=True)
        repo = dict(full_name='Project-HAMi/SYNTHETIC', html_url='https://example.invalid', archived=False,
                    default_branch='main', stargazers_count=0, forks_count=0, has_discussions=False)
        def paged(path, params=None):
            if path.endswith('/commits'):
                return [dict(sha=str(i), commit={'committer': {'date': at.isoformat()}, 'message': 'SYNTHETIC'},
                             author={'login': 'synthetic-user'}, html_url='https://example.invalid')
                        for i, at in enumerate([start-timedelta(seconds=1), start, end-timedelta(seconds=1), end])]
            return []
        with patch.object(collect, 'gh', return_value='{"private":false,"visibility":"public"}'), patch.object(collect, 'paged', side_effect=paged), patch.object(collect, 'paged_until', return_value=[]):
            result, failures = collect.collect_repo(repo, start, end)
        self.assertFalse(failures)
        self.assertEqual([e['id'] for e in result['events']], ['commit:committed:1', 'commit:committed:2'])
        with patch.object(collect, 'gh', return_value='{"private":false,"visibility":"public"}'), patch.object(collect, 'paged', side_effect=LookupError('HTTP 404')), patch.object(collect, 'paged_until', return_value=[]):
            _, failures = collect.collect_repo(repo, start, end)
        self.assertTrue(any(f['step'] == 'commits' for f in failures))

    def test_partial_never_renders_zero_metrics(self):
        data = synthetic_data()
        data['failures'] = [{'repository': 'Project-HAMi/SYNTHETIC', 'step': 'commits', 'error': 'test failure'}]
        data['status'] = 'partial'
        text = collect.digest(data)
        self.assertIn('指标未知', text)
        self.assertNotIn('PRs merged', text)

    def test_offline_pipeline_and_preserve_existing_directory(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / 'bundle'
            # Any accidental gh/curl attempt fails; rsvg-convert is the sole allowed subprocess.
            original = __import__('subprocess').run
            def local_only(args, **kwargs):
                self.assertEqual(args[0], 'rsvg-convert')
                return original(args, **kwargs)
            with patch('subprocess.run', side_effect=local_only):
                demo(out)
            self.assertIn('一、社区', (out / 'report-preview.md').read_text(encoding="utf-8"))
            self.assertIn('二、Project-HAMi', (out / 'report-preview.md').read_text(encoding="utf-8"))
            self.assertIn('165', (out / 'report-preview.md').read_text(encoding="utf-8"))
            for lang in ('zh', 'en'):
                self.assertIn('12-11 15:00', (out / f'SYNTHETIC-{lang}.svg').read_text(encoding="utf-8"))
                self.assertIn('165', (out / f'SYNTHETIC-{lang}.svg').read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                build(synthetic_data(), out)

    def test_preview_rejects_inconsistent_summary(self):
        data = synthetic_data()
        data['summary']['active_people'] = 99
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                build(data, Path(root)/'bad')

    def test_poster_cli_checks_source_and_writes_both_languages(self):
        data = synthetic_data()
        spec = dict(issue=6, start='2026-12-11', end='2026-12-18',
                    numbers=dict(commits=1, merged=1, contributors=1, active_repos=1, repos=1),
                    contributors=[], zh={'highlights': []}, en={'highlights': []})
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path/'activity.json').write_text(json.dumps(data), encoding="utf-8")
            (path/'spec.json').write_text(json.dumps(spec), encoding="utf-8")
            argv = ['poster.py', str(path/'spec.json'), str(path/'out'), str(path/'activity.json')]
            with patch.object(sys, 'argv', argv), patch('subprocess.run') as run:
                poster.main()
                self.assertEqual(run.call_count, 2)
                self.assertEqual(len(list((path/'out').glob('*.svg'))), 2)
            spec['numbers']['commits'] = 42
            (path/'spec.json').write_text(json.dumps(spec), encoding="utf-8")
            with patch.object(sys, 'argv', argv):
                with self.assertRaisesRegex(ValueError, 'numbers'):
                    poster.main()
            spec['numbers']['commits'] = 1
            spec['contributors'] = ['not-in-source']
            (path/'spec.json').write_text(json.dumps(spec), encoding="utf-8")
            with patch.object(sys, 'argv', argv):
                with self.assertRaisesRegex(ValueError, 'contributors'):
                    poster.main()

    def test_poster_rejects_partial_source(self):
        data = synthetic_data()
        data['status'] = 'partial'
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path/'spec.json').write_text('{}', encoding="utf-8")
            (path/'activity.json').write_text(json.dumps(data), encoding="utf-8")
            with patch.object(sys, 'argv', ['poster.py', str(path/'spec.json'), str(path/'out'), str(path/'activity.json')]):
                with self.assertRaisesRegex(ValueError, 'complete'):
                    poster.main()


if __name__ == '__main__':
    unittest.main()
