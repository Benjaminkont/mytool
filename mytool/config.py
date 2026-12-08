"""模型连接和运行设置。显式环境变量优先于本地配置。"""
import os
import tempfile
from pathlib import Path

from dotenv import dotenv_values, set_key
from openai import OpenAI

DEFAULT_BASE = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


def config_path() -> Path:
    """返回当前用户的配置文件路径；这里只拼路径，不创建或读取文件。"""
    return Path.home() / ".config" / "mytool" / ".env"


def ensure_env_file() -> bool:
    """没有 .env 时创建仅本人可读写的模板；返回 True 表示新建，False 表示保留原文件。"""
    path = config_path()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # O_EXCL 保证不会覆盖已有文件，0o600 从创建那一刻起限制权限。
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(f"DEEPSEEK_API_KEY=\nBASE_URL={DEFAULT_BASE}\n")
    except FileExistsError:
        if path.is_file():
            return False
        raise RuntimeError(f"配置路径不是普通文件：{path}")
    except OSError as exc:
        raise RuntimeError(f"无法创建配置文件：{path}") from exc
    return True


def save_settings(changes: dict[str, str]) -> None:
    """只更新 changes 指定的键，保留 .env 里的其他配置。例如 {"MYTOOL_CACHE": "local"}。"""
    path = config_path()
    # 如果终端环境已经指定了同名设置，改文件也不会生效，所以直接提示原因。
    for key in changes:
        if key in os.environ:
            raise RuntimeError(f"环境变量 {key} 优先于文件，请先 unset {key} 再修改")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # 在同一目录里改副本，全部写好后再替换原件，避免留下只改了一半的配置。
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            tmp = Path(file.name)
        try:
            if path.exists():
                tmp.write_bytes(path.read_bytes())
            for key, value in changes.items():
                set_key(str(tmp), key, value.replace("\\", "\\\\"))
            # .env 可能含密钥：0o600 表示只有文件所有者可读写。
            tmp.chmod(0o600)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(f"无法写入配置文件：{path}") from exc


def settings() -> dict[str, str]:
    """读取本次生效的设置：先读 .env，再用环境变量覆盖同名设置。"""
    # 只保留有赋值的条目；interpolate=False 让密钥中的 ${...} 按原文读取。
    values = {k: v for k, v in dotenv_values(config_path(), interpolate=False).items() if v is not None}
    # ** 把字典展开；同一个键出现两次时，右边的值胜出。
    return {**values, **os.environ}


def cache_mode(values: dict[str, str]) -> str:
    """返回 trans 使用的缓存位置；未配置时用 local，旧配置无需手动迁移。"""
    value = values.get("MYTOOL_CACHE", "local")
    mode = {"sqlite": "local", "postgres": "remote"}.get(value, value)
    if mode not in ("local", "remote"):
        raise RuntimeError("MYTOOL_CACHE 必须是 local 或 remote")
    return mode


def model_options(*, manual=False) -> dict:
    """把设置转成请求参数。调用方用 **model_options() 把字典展开为关键字参数。

    manual=True 表示请求来自 woman 手册翻译；只有用户没设过思考强度时，
    它才与其他命令不同：woman 交给服务决定，其他命令沿用 high。
    """
    values = settings()
    options = {"model": values.get("MYTOOL_MODEL", DEFAULT_MODEL)}
    effort = values.get("MYTOOL_EFFORT", "default" if manual else "high")
    # default 不发送强度参数；none 则显式发送，但不附加启用思考的指令。
    if effort != "default":
        options["reasoning_effort"] = effort
        if effort != "none":
            options["extra_body"] = {"thinking": {"type": "enabled"}}
    return options


def create_client() -> OpenAI:
    """用生效的密钥和地址创建客户端；此处不发请求，也不验证密钥是否有效。"""
    values = settings()
    if not values.get("DEEPSEEK_API_KEY"):
        raise RuntimeError("缺少 DEEPSEEK_API_KEY，请运行 mytool config api")
    return OpenAI(api_key=values["DEEPSEEK_API_KEY"], base_url=values.get("BASE_URL") or DEFAULT_BASE)
