import random
import unittest

from mytool.router import DEFAULT_MAX_CHARS, is_long_text, split_roff_text, split_text


class IsLongTextTests(unittest.TestCase):
    def test_length_boundary(self):
        self.assertFalse(is_long_text("", 3))
        self.assertFalse(is_long_text("中文", 3))
        self.assertFalse(is_long_text("中文档", 3))
        self.assertTrue(is_long_text("中文文档", 3))

    def test_shared_default_threshold(self):
        source = "a" * DEFAULT_MAX_CHARS
        self.assertFalse(is_long_text(source))
        self.assertEqual(split_text(source), [source])
        self.assertTrue(is_long_text(source + "a"))

    def test_invalid_threshold(self):
        for threshold in (0, -1):
            with self.assertRaises(ValueError):
                is_long_text("", threshold)


class SplitTextTests(unittest.TestCase):
    splitter = staticmethod(split_text)

    def test_empty_and_short_text(self):
        self.assertEqual(self.splitter(""), [])
        self.assertEqual(self.splitter(".SH NAME\nhello\n", 15), [".SH NAME\nhello\n"])

    def test_invalid_budget(self):
        for budget in (0, -1):
            with self.assertRaises(ValueError):
                self.splitter("text", budget)

    def test_does_not_interpret_roff_macros(self):
        source = ".SH A\naaaa\n.SH B\nbbbb\ncccc\n"
        self.assertEqual(
            split_text(source, 22), [".SH A\naaaa\n.SH B\nbbbb\n", "cccc\n"]
        )

    def test_paragraph_boundary(self):
        for boundary in ("\n",):
            source = "aaaa\n" + boundary + "bbbb\ncccc\n"
            chunks = self.splitter(source, 15)
            self.assertEqual("".join(chunks), source)
            self.assertTrue(chunks[-1].endswith("bbbb\ncccc\n"))

    def test_long_line_stays_intact(self):
        line = ".B " + "x" * 50 + "\n"
        self.assertEqual(self.splitter("a\n" + line + "b", 10), ["a\n", line, "b"])

    def test_preserves_line_endings_and_no_final_newline(self):
        source = ".Sh NAME\r\n中文 \\fBtext\\fR\r\n\r\nlast"
        chunks = self.splitter(source, 15)
        self.assertEqual("".join(chunks), source)
        self.assertEqual(
            [line for chunk in chunks for line in chunk.splitlines(keepends=True)],
            source.splitlines(keepends=True),
        )

    def test_varied_documents_preserve_order_and_budget(self):
        rng = random.Random(0)
        for _ in range(200):
            lines = [
                rng.choice([".SH NAME\n", ".Pp\n", "\n", "中文\\-text\n", "a" * 80 + "\n"])
                for _ in range(rng.randrange(1, 100))
            ]
            source = "".join(lines)
            budget = rng.randrange(1, 100)
            chunks = self.splitter(source, budget)
            self.assertEqual("".join(chunks), source)
            self.assertTrue(all(chunks))
            for chunk in chunks:
                self.assertTrue(
                    len(chunk) <= budget or len(chunk.splitlines(keepends=True)) == 1
                )


class SplitRoffTextTests(SplitTextTests):
    splitter = staticmethod(split_roff_text)

    def test_prefers_section_boundary(self):
        for macro in (".SH", ".Sh", ".SS", ".Ss"):
            source = f"{macro} A\naaaa\n{macro} B\nbbbb\ncccc\n"
            self.assertEqual(
                self.splitter(source, 22),
                [f"{macro} A\naaaa\n", f"{macro} B\nbbbb\ncccc\n"],
            )

    def test_roff_paragraph_boundary(self):
        for macro in (".PP", ".P", ".LP", ".Pp"):
            source = f"aaaa\n{macro}\nbbbb\ncccc\n"
            self.assertEqual(
                self.splitter(source, 15), ["aaaa\n", f"{macro}\nbbbb\ncccc\n"]
            )


if __name__ == "__main__":
    unittest.main()
