import importlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


woman_commands = importlib.import_module("mytool.commands.woman")


class TranslationBoundaryTests(unittest.TestCase):
    def test_chunk_boundaries_keep_macros_on_separate_lines(self):
        for ending in ("", "\n", "\n\n"):
            with self.subTest(ending=repr(ending)), TemporaryDirectory() as directory:
                cached = Path(directory) / "test.1"
                translations = {
                    "first": '.TH TEST 1\n.SH NAME\ntest\n.RS' + ending,
                    "second": ".P\n正文\n.RE\n",
                }
                with (
                    patch.object(woman_commands, "is_long_text", return_value=True),
                    patch.object(woman_commands, "split_roff_text", return_value=list(translations)),
                    patch.object(woman_commands, "WomanClient") as client,
                ):
                    client.return_value.chat.side_effect = translations.__getitem__
                    # 使用真实 mandoc 检查；模型请求全部模拟。
                    woman_commands.build_translation("source", cached)

                expected_ending = ending or "\n"
                self.assertEqual(
                    cached.read_text(),
                    translations["first"] + ("" if ending else "\n") + translations["second"],
                )
                self.assertIn(".RS" + expected_ending + ".P\n", cached.read_text())


if __name__ == "__main__":
    unittest.main()
