from __future__ import annotations

import argparse
import sys
from typing import NoReturn

from openai import APIError
from rich.console import Console

from mytool.commands.coder import code
from mytool.commands.config import ITEMS, config
from mytool.commands.explain import explain
from mytool.commands.how import how
from mytool.commands.init import init_command, reinit
from mytool.commands.log import log
from mytool.commands.namer import name
from mytool.commands.read import read
from mytool.commands.trans import translate
from mytool.commands.woman import woman
from mytool.hook import hook_fetch


class MytoolParser(argparse.ArgumentParser):
    # 格式化错误信息
    def error(self, message: str) -> NoReturn:
        sys.stderr.write(f"error: {message}\n\n")
        self.print_help(sys.stderr)
        self.exit(2)


# 添加子命令
def add_command(
    sub_parser,
    name: str,
    help: str,
    description: str,
    epilog: str,
) -> MytoolParser:
    return sub_parser.add_parser(
        name,
        help=help,
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )


# 启动！
def build_parser() -> tuple[MytoolParser, dict[str, MytoolParser]]:
    parser = MytoolParser(
        prog="mytool",
        usage="mytool <命令> [<参数>]",
        description="把终端里的文本通过管道交给 DeepSeek，进行翻译、总结或问答。",
        epilog=(
            "首次使用请先运行 mytool init。\n"
            "运行 'mytool help <命令>' 或 'mytool <命令> -h' 查看某个命令的用法。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    sub_parser = parser.add_subparsers(
        dest="command", title="可用命令", metavar="<命令>", prog="mytool"
    )

    trans_parser = add_command(
        sub_parser,
        "trans",
        help="把输入的文本翻译成中文",
        description="把通过管道传入的文本翻译成中文。译文会缓存在本机，再次执行同一条命令时直接复用。",
        epilog="示例:\n  docker --help | mytool trans\n  docker --help | mytool trans --refresh",
    )
    trans_parser.set_defaults(func=translate)
    trans_parser.add_argument(
        "--refresh",
        action="store_true",
        help="跳过缓存并重新翻译",
    )

    init_parser = add_command(
        sub_parser,
        "init",
        help="创建配置文件、翻译数据库并安装 Zsh 钩子",
        description=(
            "创建配置模板和本地翻译数据库，安装 Zsh 钩子。"
            "在交互终端中可以继续配置远端缓存。"
        ),
        epilog="示例:\n  mytool init\n  mytool init -a",
    )
    init_parser.add_argument("-a", "--advanced", action="store_true", help="直接进入远端缓存向导")
    init_parser.set_defaults(func=init_command)

    reinit_parser = add_command(
        sub_parser,
        "reinit",
        help="清空翻译缓存，保留已有 API 配置",
        description="重新执行 init 的准备工作，然后清空翻译缓存。已有的 API 配置会保留。",
        epilog="示例:\n  mytool reinit",
    )
    reinit_parser.set_defaults(func=reinit)

    help_parser = add_command(
        sub_parser,
        "help",
        help="显示 mytool 或某个命令的帮助",
        description="不带参数时显示 mytool 的帮助；带上命令名时显示该命令的帮助。",
        epilog="示例:\n  mytool help\n  mytool help find",
    )
    help_parser.add_argument("topic", nargs="?", metavar="命令", help="要查看的命令名")

    woman_parser = add_command(
        sub_parser,
        "woman",
        help="在终端中查看 man 手册",
        description="按手册名称查看 man 手册；默认翻译并缓存中文译文，也可以查看英文原文。",
        epilog=(
            "示例:\n"
            "  mytool woman ls\n"
            "  mytool woman 3 printf\n"
            "  mytool woman ls --refresh\n"
            "  mytool woman ls --original"
        ),
    )
    woman_parser.set_defaults(func=woman)
    woman_parser.add_argument("section", nargs="?", help="指定手册章节号")
    woman_parser.add_argument("manual_name", help="要查看的手册名称")
    woman_mode = woman_parser.add_mutually_exclusive_group()
    woman_mode.add_argument("--refresh", action="store_true", help="跳过缓存并重新翻译")
    woman_mode.add_argument(
        "--original", action="store_true", help="显示原始 man 手册，不进行翻译"
    )

    how_parser = add_command(
        sub_parser,
        "how",
        help="根据命令帮助文本回答用法问题（侧重命令行工具）",
        description=(
            "把某个命令的帮助文本通过管道传入，再用参数提出问题，回答该命令怎么用。"
            "如果没有管道输入，则直接根据当前系统环境给出可复制的命令与一句话解释。"
        ),
        epilog='示例:\n  docker --help | mytool how "怎么用 compose"\n  mytool how "怎么看 8080 端口被谁占了"',
    )

    how_parser.set_defaults(func=how)
    how_parser.add_argument("question", help="想问的问题，含空格时记得加引号")

    explain_parser = add_command(
        sub_parser,
        "explain",
        help="逐段拆解命令字符串并解释各个参数的含义",
        description=(
            "把用户提供的命令字符串逐段拆解，并用大白话解释每个参数的含义。"
            "如果命令中有潜在风险（如删除文件、覆盖数据、修改系统权限等），会醒目标注。"
        ),
        epilog='示例:\n  mytool explain "find . -mtime +7 -exec rm -rf {} \\;"',
    )
    explain_parser.set_defaults(func=explain)
    explain_parser.add_argument(
        "command_text",
        help="要解释的命令字符串，含空格时记得加引号",
    )

    log_parser = add_command(
        sub_parser,
        "log",
        help="分析管道传入的命令输出或日志",
        description=(
            "必须通过管道传入日志。没有问题时自动总结异常；提供问题时针对该问题分析。"
        ),
        epilog=(
            "示例:\n"
            "  journalctl -n 100 | mytool log\n"
            '  docker ps -a | mytool log "为什么退出了"'
        ),
    )
    log_parser.set_defaults(func=log)
    log_parser.add_argument(
        "question",
        nargs="?",
        help="想问的问题，含空格时记得加引号",
    )
    log_mode = log_parser.add_mutually_exclusive_group()
    log_mode.add_argument(
        "--filter",
        dest="apply_filter",
        action="store_true",
        help="强制使用本地压缩后的日志证据",
    )
    log_mode.add_argument(
        "--no-filter",
        dest="no_filter",
        action="store_true",
        help="强制把完整日志传给模型",
    )

    name_parser = add_command(
        sub_parser,
        "name",
        help="根据文件用途和项目上下文，提供专业的英文命名方案",
        description=(
            "根据用户描述的文件用途、所属语言或项目上下文，提供地道、专业的文件英文命名方案，并深入解释命名背后的逻辑。"
        ),
        epilog=(
            "示例:\n"
            '  mytool name "一个用于解析 JSON 配置文件的 Python 模块"\n'
            '  mytool name "一个用于处理用户认证的 Node.js 中间件"\n'
            '  mytool name "一个用于生成 HTML 报告的 Java 类"\n'
        ),
    )
    name_parser.set_defaults(func=name)
    name_parser.add_argument(
        "idea",
        help="描述文件用途、所属语言或项目上下文的文本，含空格时记得加引号",
    )
    name_parser.add_argument(
        "--verbose",
        action="store_true",
        help="使用简单命名模式",
    )

    code_parser = add_command(
        sub_parser,
        "code",
        help="根据功能描述，提供专业的代码实现方案",
        description=(
            "根据用户描述的功能需求，提供地道、专业的代码实现方案，并深入解释实现背后的逻辑。"
        ),
        epilog=(
            "示例:\n"
            '  mytool code "一个用于解析 JSON 配置文件的 Python 模块"\n'
            '  mytool code "一个用于处理用户认证的 Node.js 中间件"\n'
            '  mytool code "一个用于生成 HTML 报告的 Java 类"\n'
        ),
    )
    code_parser.set_defaults(func=code)
    code_parser.add_argument(
        "question",
        help="描述功能需求的文本，含空格时记得加引号",
    )
    code_parser.add_argument(
        "--verbose",
        action="store_true",
        help="默认为遗忘模式，使用该参数可切换为完全不知道模式",
    )

    read_parser = add_command(
        sub_parser, "read", help="阅读 Markdown 文档",
        description="在终端排版 Markdown；需要图形时用浏览器预览。",
        epilog="示例：mytool read README.md --browser",
    )
    read_parser.add_argument("filename", metavar="文件", help="UTF-8 Markdown 文件路径")
    read_parser.add_argument("--browser", action="store_true", help="浏览器预览本地 SVG 和 Mermaid 图")
    read_parser.set_defaults(func=read)

    config_parser = add_command(
        sub_parser,
        "config",
        help="查看或修改 mytool 设置",
        description="使用 show 或省略参数来查看当前设置。使用位置参数选择设置和取值。",
        epilog="示例：\n  mytool config show\n  mytool config model ls\n  mytool config show <模型名>\n"
               "  mytool config model <模型名>\n  mytool config effort default\n"
               "  mytool config api\n  mytool config base <地址>\n"
               "  mytool config cache [--local | --remote]  # 不带选项查看当前值，仅影响 trans",
    )
    config_parser.add_argument("item", nargs="?", choices=ITEMS, help="设置名或操作名")
    config_parser.add_argument("value", nargs="?", help="设置值或模型名")
    cache_flags = config_parser.add_mutually_exclusive_group()
    cache_flags.add_argument("--local", dest="cache_flag", action="store_const", const="local",
                             help="config cache：使用本地 SQLite（默认）")
    cache_flags.add_argument("--remote", dest="cache_flag", action="store_const", const="remote",
                             help="config cache：使用远端 PostgreSQL")
    config_parser.set_defaults(func=config)

    return parser, sub_parser.choices


def verify(text: str) -> bool:
    return len(text.strip()) == 0


def main() -> None:
    parser, commands = build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    if args.command == "help":
        if args.topic is None:
            parser.print_help()
        elif args.topic in commands:
            commands[args.topic].print_help()
        else:
            parser.error(f"'{args.topic}' 不是 mytool 的命令")
        return

    result: str | None = None

    try:
        if args.command == "read":
            args.func(args.filename, browser=args.browser)
            return

        if args.command == "config":
            if args.cache_flag and (args.item != "cache" or args.value is not None):
                commands["config"].error("--local / --remote 仅用于 config cache，不能同时指定位置值")
            args.func(args.item, args.cache_flag or args.value)
            return

        if args.command == "init":
            args.func(advanced=args.advanced)
            return

        if args.command == "reinit":
            args.func()
            return

        # woman 不读管道，但翻译时会调用模型，所以也放在 try 里
        if args.command == "woman":
            args.func(
                args.manual_name,
                section=args.section,
                refresh=args.refresh,
                original=args.original,
            )
            return

        if args.command == "name":
            args.func(
                args.idea,
                args.verbose,
            )
            return

        if args.command == "code":
            args.func(
                args.question,
                args.verbose,
            )
            return

        command_parser = commands[args.command]

        cmd = hook_fetch()

        # 只有标准输入不是终端时才读取，避免无管道运行时一直等待输入。
        has_stdin = not sys.stdin.isatty()
        text: str | None = None

        if has_stdin:
            text = sys.stdin.read()
            if verify(text):
                command_parser.error("管道传入的文本为空")
        elif args.command not in ("how", "explain"):
            command_parser.error("没有收到管道输入")

        if args.command == "how":
            result = args.func(text, args.question, command=cmd)

        elif args.command == "explain":
            result = args.func(args.command_text)

        elif args.command == "trans":
            result = args.func(cmd, text, refresh=args.refresh)

        elif args.command == "log":
            result = args.func(
                text,
                question=args.question,
                command=cmd,
                apply_filter=args.apply_filter,
                no_filter=args.no_filter,
            )


    except RuntimeError as error:
        parser.exit(1, f"error: {error}\n")

    except APIError as error:
        parser.exit(1, f"error: API 请求失败（{type(error).__name__}）: {error}\n")

    if result is None:
        parser.exit(1, "error: 模型没有返回文本\n")

    if(args.command in ("how", "explain", "log")):
        console = Console()
        console.print(result)
        return
    else:
        print(result)


if __name__ == "__main__":
    main()
