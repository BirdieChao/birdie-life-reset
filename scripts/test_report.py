"""Offline checks for the two-page map. Run with Python 3.9+ from any directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name('render_report.py')


def render(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True)


class ReportTest(unittest.TestCase):
    def test_map(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            data = json.loads(render('--example').stdout)
            data['player'] = '示例</script>'
            plan = folder / 'plan.json'
            plan.write_text(json.dumps(data), encoding='utf-8')
            for theme in 'ABCD':
                page = folder / (theme + '.html')
                cmd = [plan, page, '--theme', theme, '--stage', '2']
                self.assertEqual(render(*cmd).returncode, 0)
                html = page.read_text(encoding='utf-8')
                self.assertNotIn(data['player'], html)
                self.assertIn('"step": 1', html)
                self.assertNotEqual(render(*cmd).returncode, 0)
            self.assertEqual(render(plan, folder / 'map.auto', '--theme', 'choose').returncode, 0)
            text = (folder / 'map.md').read_text(encoding='utf-8')
            self.assertIn('1 / 2', text)
            self.assertIn('2 / 2', text)
            self.assertIn(data['stages'][0]['action'], text)
            self.assertNotEqual(render(plan, folder / 'bad.md', '--stage', '0').returncode, 0)


if __name__ == '__main__':
    unittest.main()
