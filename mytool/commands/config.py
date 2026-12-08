"""处理 mytool config 的两个位置参数，不读取业务管道。"""
import getpass
import json
import re
from urllib.parse import urlsplit

from mytool.config import (
    DEFAULT_BASE,
    DEFAULT_MODEL,
    save_settings,
    create_client,
    cache_mode,
    settings,
)

ITEMS = ("model", "show", "effort", "effect", "api", "base", "cache")


def _base(value: str) -> str:
    """检查 API 地址并去掉末尾的 /，便于比较；只检查格式，不测试连接。"""
    try:
        url = urlsplit(value)
        if (url.scheme in ("https", "http") and url.hostname and not url.netloc.endswith(":")
                and (url.port is None or url.port > 0) and url.username is None
                and not url.query and not url.fragment and not any(c.isspace() for c in value)):
            return value.rstrip("/")
    except ValueError:
        pass
    raise RuntimeError("base 需要 HTTP(S) 地址，不要包含凭据、查询参数或片段")


def config(item: str | None, value: str | None) -> None:
    """根据两个位置参数执行配置命令；查看操作打印到终端，修改操作写入 .env。

    例如 config cache remote 对应 item="cache"、value="remote"；
    config 和 config show 都只展示设置，不联网。
    """
    values = settings()
    model = values.get("MYTOOL_MODEL", DEFAULT_MODEL)
    base = values.get("BASE_URL") or DEFAULT_BASE
    if item is None or (item == "show" and value is None):
        try:
            display_base = _base(base)
        except RuntimeError:
            display_base = "地址格式无效（已隐藏）"
        print(f"base: {display_base}\napi: {'已配置' if values.get('DEEPSEEK_API_KEY') else '未配置'}\n"
              f"model: {model}\neffort: {values.get('MYTOOL_EFFORT', 'high（woman 使用服务默认）')}\n"
              f"cache (trans): {cache_mode(values)}")
        return
    if item == "cache" and value is None:
        print(f"cache (trans): {cache_mode(values)}")
        return
    if item == "api":
        if value is not None:
            raise RuntimeError("请使用 mytool config api，在隐藏提示中输入密钥")
        try:
            with open("/dev/tty", "w") as tty:
                secret = getpass.getpass("API 密钥：", stream=tty).strip()
        except (EOFError, OSError):
            raise RuntimeError("请在交互终端中设置密钥") from None
        if not secret:
            raise RuntimeError("密钥不能为空")
        save_settings({"DEEPSEEK_API_KEY": secret})
    elif not value or not value.strip() or not value.isprintable():
        raise RuntimeError(f"config {item} 需要一个非空值，详见 mytool config -h")
    elif item == "show" or (item == "model" and value == "ls"):
        # ls 与 show 共用模型列表：前者逐条打印摘要，后者找到指定模型就返回。
        for entry in create_client().models.list():
            details = entry.model_dump(exclude_none=True)
            if item == "show":
                if entry.id == value:
                    print(json.dumps(details, ensure_ascii=False, indent=2))
                    return
            else:
                levels = (details.get("effort") or {}).get("supported_levels")
                print(f"{'*' if entry.id == model else ' '} {entry.id}  思考档位："
                      + (', '.join(levels) if levels else '服务未提供'))
        if item == "show":
            raise RuntimeError(f"模型列表中未找到 {value}")
        return
    elif item == "base":
        new = _base(value)
        if new != base.rstrip('/'):
            # 地址变了就同时清掉旧密钥，避免下次把旧服务的凭据发给新服务。
            save_settings({"BASE_URL": new, "DEEPSEEK_API_KEY": ""})
            print("地址已更新，请用 mytool config api 为此地址设置密钥。")
            return
        save_settings({"BASE_URL": new})
    elif item == "model":
        changes = {"MYTOOL_MODEL": value}
        if value != model:
            # 新模型不一定支持旧档位，所以切换模型时让服务决定默认值。
            changes["MYTOOL_EFFORT"] = "default"
        save_settings(changes)
    elif item in ("effort", "effect"):
        if not re.fullmatch(r'[a-z][a-z0-9_-]*', value):
            raise RuntimeError("请使用 model ls 中的档位，或 default / none")
        save_settings({"MYTOOL_EFFORT": value})
    elif item == "cache":
        if value not in ("local", "remote"):
            raise RuntimeError("cache 只支持 local 或 remote")
        # 只记录 trans 今后读写哪个数据库；不迁移旧译文，也不改 woman 的手册文件。
        save_settings({"MYTOOL_CACHE": value})
        if value == "remote":
            if values.get("MYTOOL_CACHE_SSH_HOST"):
                print("远端缓存将使用已保存的 SSH 隧道和 PostgreSQL 配置。")
            else:
                print("远端连接读取 PostgreSQL 环境变量。也可以运行 mytool init -a 进行交互配置。")
    else:
        raise RuntimeError(f"未知设置：{item}")
    print("设置已保存。")
