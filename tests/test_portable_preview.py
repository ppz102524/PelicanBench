import os
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import preview


class PortablePreviewTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        temp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.project = temp / 'portable package'
        self.cache = temp / 'codex cache'
        self.node = temp / 'system node'
        self.node.touch()
        stack.enter_context(patch.multiple(preview, BASE=self.project, NODE_DIR=self.cache))
        stack.enter_context(patch.dict(os.environ, {}, clear=True))

    def make_package(self, root):
        package = root / 'node_modules/playwright'
        package.mkdir(parents=True)
        (package / 'package.json').write_text('{}', encoding='utf-8')
        return package

    def test_prefers_project_install_and_path_node(self):
        local = self.make_package(self.project)
        self.make_package(self.cache)
        browser = self.project / 'chrome'
        with patch.object(preview.shutil, 'which', return_value=str(self.node)):
            with patch.object(preview, '_system_browser', return_value=browser):
                self.assertEqual(preview.runtime(), (self.node, local, browser))

    def test_falls_back_to_cached_runtime_without_system_browser(self):
        package = self.make_package(self.cache)
        cached_node = self.cache / 'bin' / ('node.exe' if sys.platform == 'win32' else 'node')
        cached_node.parent.mkdir()
        cached_node.touch()
        with patch.object(preview.shutil, 'which', return_value=str(self.node)):
            with patch.object(preview, '_system_browser', return_value=None):
                self.assertEqual(preview.runtime(), (cached_node, package, None))

    def test_explicit_managed_browser_and_restricted_child_environment(self):
        package = self.make_package(self.project)
        os.environ.update(
            PLAYWRIGHT_BROWSERS_PATH='browser cache', API_TOKEN='fixture-only',
            NODE_OPTIONS='--require=fixture-only', HTTP_PROXY='http://fixture.invalid',
            BENCH_BROWSER='untrusted inherited value', TMPDIR='temporary directory')
        with patch.object(preview.shutil, 'which', return_value=str(self.node)):
            with patch.object(preview, '_system_browser') as system_browser:
                _, playwright, browser = preview.runtime()
                system_browser.assert_not_called()
        self.assertEqual(playwright, package)
        self.assertIsNone(browser)
        self.assertEqual(preview.runtime_env(playwright, browser), {
            'BENCH_PLAYWRIGHT': str(package),
            'PLAYWRIGHT_BROWSERS_PATH': str(self.project / 'browser cache'),
            'TMPDIR': 'temporary directory',
        })

    def test_uninstalled_runtime_reports_setup_command(self):
        with patch.object(preview.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(ValueError, 'npm ci'):
                preview.runtime()


if __name__ == '__main__':
    unittest.main()
