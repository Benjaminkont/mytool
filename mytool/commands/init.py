import os
import shlex
import sys
from pathlib import Path

from mytool.cache import clear_cache, init_db
from mytool.config import config_path, ensure_env_file

HOOK_SCRIPT = """autoload -Uz add-zsh-hook

_mytool_preexec() {
    export MYTOOL_PIPELINE="$3"
    return 0
}

add-zsh-hook preexec _mytool_preexec
"""


def _init_zsh_hook(config_dir: Path) -> None:
    """保存钩子脚本，并让新 Zsh 会话自动加载；保留已有脚本。"""
    hook_path = config_dir / "hook.zsh"
    try:
        with hook_path.open("x", encoding="utf-8") as file:
            file.write(HOOK_SCRIPT)
    except FileExistsError:
        print(f"Zsh 钩子文件已存在：{hook_path}")
    else:
        print(f"Zsh 钩子文件已创建：{hook_path}")

    zsh_dir = Path(os.environ["ZDOTDIR"]) if "ZDOTDIR" in os.environ else Path.home()
    zshrc_path = zsh_dir / ".zshrc"
    zshrc_path.parent.mkdir(parents=True, exist_ok=True)
    existing = zshrc_path.read_text(encoding="utf-8") if zshrc_path.exists() else ""
    source_line = f"source {shlex.quote(str(hook_path))}"

    if source_line not in (line.strip() for line in existing.splitlines()):
        separator = "\n" if existing and not existing.endswith("\n") else ""
        with zshrc_path.open("a", encoding="utf-8") as file:
            file.write(f"{separator}\n# mytool: 加载命令捕获钩子\n{source_line}\n")
        print(f"Zsh 加载语句已添加：{zshrc_path}")
    else:
        print(f"Zsh 加载语句已存在：{zshrc_path}")

    print("新 Zsh 终端会自动注册钩子。当前终端请单独执行：")
    print(f"source {shlex.quote(str(zshrc_path))}")


def init():
    env_path = config_path()
    if ensure_env_file():
        print(f"配置文件已创建：{env_path}。请运行 mytool config api 设置密钥。")
    else:
        print(f"配置文件已存在：{env_path}")

    # 初始化数据库
    init_db()
    print("翻译数据库已准备好")
    _init_zsh_hook(env_path.parent)


def confirm(prompt: str, *, default: bool = False) -> bool:
    choices = "[Y/n]" if default else "[y/N]"
    while True:
        answer = input(f"{prompt} {choices} ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("请输入 y 或 n。")


def init_command(advanced: bool = False) -> None:
    interactive = sys.stdin.isatty()
    if advanced and not interactive:
        raise RuntimeError("mytool init -a 需要在交互式终端中运行")
    init()
    if interactive:
        try:
            if advanced or confirm("是否需要配置更多选项？"):
                try:
                    from mytool.commands.remote_init import configure_remote_cache
                except ImportError as error:
                    raise RuntimeError("远端缓存需要 psycopg 驱动") from error
                configure_remote_cache()
        except (EOFError, KeyboardInterrupt):
            raise RuntimeError("已取消高级初始化") from None


def reinit():
    """清空翻译缓存，保留已有配置；缺少配置时创建模板。"""
    init()
    clear_cache()
    print("翻译缓存已清空")
