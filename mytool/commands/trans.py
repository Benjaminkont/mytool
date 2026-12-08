"""
看不懂英文输出，需通读中文全文
命令 | mytool trans
命令 | mytool trans --refresh	- 必须有管道输入。

- 提示词约束：忠实翻译为中文，保留命令名、子命令名、参数选项（如 -v、--help）原样不乱译，保持原有缩进排版。
- 命中本地缓存时瞬间输出；未命中时流式打印并在完成后写入缓存。
"""

from __future__ import annotations

from hashlib import sha256

from openai.types.chat import ChatCompletionMessageParam

from mytool import cache as sqlite_cache
from mytool.config import cache_mode, model_options, settings
from mytool.console import console

system_prompt = "给我翻译成中文"


class TransClient:
    def __init__(self, help: str):
        from mytool.config import create_client

        self.client = create_client()

        self.messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": help},
        ]

    def chat(self):
        response = self.client.chat.completions.create(
            **model_options(),
            messages=self.messages,
            stream=False,
        )

        answer = response.choices[0].message.content
        return answer


def translate(cmd: str | None, text: str, refresh: bool = False) -> str | None:
    if cache_mode(settings()) == "remote":
        try:
            from mytool import share_cache as cache
        except ImportError as exc:
            raise RuntimeError("PostgreSQL 缓存需要 psycopg 驱动") from exc
    else:
        cache = sqlite_cache

    key = cmd or "text:" + sha256(text.encode()).hexdigest()
    if not refresh:
        cached = cache.lookup(key, text)
        if cached is not None:
            console.print("缓存命中成功", style="bold green")
            return cached

    console.print("缓存命中失败，翻译中", style="bold white on red")
    answer = TransClient(text).chat()
    if answer is not None:
        cache.save(key, text, answer)
    return answer


if __name__ == "__main__":
    raise NotImplementedError("hello world")
