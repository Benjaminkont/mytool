# 判断待翻译文本是否过长，如果过长进行切分,切分后再分别交给 agent 来进行修改


DEFAULT_MAX_CHARS = 12_000


def is_long_text(source: str, max_chars: int = DEFAULT_MAX_CHARS) -> bool:
    """字符数超过阈值时返回 True；等于阈值仍算短文档。

    按 Python 字符数判断，不代表模型实际使用的 token 数。
    """
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    return len(source) > max_chars

def split_frequency(source: str, max_chars: int = DEFAULT_MAX_CHARS) -> int:
    """计算文本切分后块的数量，按字符数预算。

    返回的块数按原文顺序排列，直接用 ``"".join`` 可还原原文。
    """
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    if not source:
        return 0
    return (len(source) + max_chars - 1) // max_chars


def split_text(source: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[str]:
    """切分普通文本（例如 --help 输出），优先空行，其次完整行。

    返回的块按原文排序，直接用 ``"".join`` 可还原原文。预算按字符
    而非 token 计算；超长单行单独成块，允许超过预算。空文本返回 []。
    """
    return _split_text(source, max_chars, roff=False)


def split_roff_text(source: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[str]:
    """切分 man 的 roff 源码，优先章节，其次段落，最后完整行。

    保留原文顺序与换行；预算和超长单行规则与 split_text 相同。
    切块只识别常用章节、段落宏，不保证每块是独立完整的 roff 文档。
    """
    return _split_text(source, max_chars, roff=True)


def _split_text(source: str, max_chars: int, *, roff: bool) -> list[str]:
    """共用保留原文的切块流程，由 roff 决定是否识别排版宏。"""
    if max_chars <= 0:
        raise ValueError("max_chars 必须大于 0")
    if not source:
        return []

    chunks: list[str] = []
    pending: list[str] = []
    size = 0
    section_boundary = 0
    paragraph_boundary = 0
    section_macros = {".SH", ".Sh", ".SS", ".Ss"} if roff else set()
    paragraph_macros = {".PP", ".P", ".LP", ".Pp"} if roff else set()

    def find_boundaries(lines: list[str]) -> tuple[int, int]:
        section = paragraph = 0
        for index, line in enumerate(lines):
            fields = line.split(maxsplit=1)
            macro = fields[0] if fields else ""
            if macro in section_macros:
                section = index
            elif macro in paragraph_macros:
                paragraph = index
            elif not line.strip():
                paragraph = index + 1
        return section, paragraph

    for line in source.splitlines(keepends=True):
        while pending and size + len(line) > max_chars:
            # 当前行若是新章节/段落，直接在它前面切，不拆开前面的内容。
            fields = line.split(maxsplit=1)
            macro = fields[0] if fields else ""
            if macro in section_macros or macro in paragraph_macros:
                cut = len(pending)
            else:
                cut = section_boundary or paragraph_boundary or len(pending)
            chunks.append("".join(pending[:cut]))
            pending = pending[cut:]
            size = sum(map(len, pending))
            section_boundary, paragraph_boundary = find_boundaries(pending)

        pending.append(line)
        size += len(line)
        fields = line.split(maxsplit=1)
        macro = fields[0] if fields else ""
        if macro in section_macros:
            section_boundary = len(pending) - 1
        elif macro in paragraph_macros:
            paragraph_boundary = len(pending) - 1
        elif not line.strip():
            paragraph_boundary = len(pending)

    if pending:
        chunks.append("".join(pending))
    return chunks

