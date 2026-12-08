"""用本地样本文档检查阅读器，不打开用户的浏览器或下载渲染器。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mytool.commands.read import read


class ReaderTests(unittest.TestCase):
    def test_browser_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            path = home / '两张图.md'
            path.write_text('# 标题\n\n![图片](a.svg)\n\n<svg><circle/></svg>\n\n'
                            '```mermaid\ngraph LR; A-->B\n```\n\n<script>alert(1)</script>', encoding='utf-8')
            with patch('pathlib.Path.home', return_value=home), patch('webbrowser.open') as launch:
                read(str(path), browser=True)
            preview, = (home / '.cache/mytool/read').glob('*.html')
            html = preview.read_text(encoding='utf-8')
            launch.assert_called_once_with(preview.as_uri())
            for fragment in ('<h1>标题</h1>', 'src="a.svg"', 'data:image/svg+xml;base64,',
                             'sandbox="allow-scripts"', '联网加载 Mermaid', '&lt;script&gt;alert'):
                self.assertIn(fragment, html)
            self.assertNotIn('<script>alert(1)</script>', html)

    def test_missing_document(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(RuntimeError):
            read(str(Path(directory) / 'missing.md'))
