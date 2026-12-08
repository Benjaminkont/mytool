"""Interactive setup for PostgreSQL on an SSH server."""

import getpass
import os
import re
import shlex
import socket
import subprocess
from dataclasses import replace

import psycopg

from mytool.cache_keys import cache_identity, generate_cache_identity
from mytool.cache_tunnel import CacheTunnel, SSHAuthenticationError
from mytool.commands.init import confirm
from mytool.config import save_settings, settings
from mytool.share_cache import CREATE_TRANSLATIONS_TABLE


def _ask(label: str, default: str, pattern: str, hint: str) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        value = input(f"{label}{suffix}：").strip() or default
        if re.fullmatch(pattern, value, re.ASCII):
            return value
        print(hint)


def _port(label: str, default: str) -> str:
    while True:
        port = _ask(label, default, r"[0-9]{1,5}", "请输入端口号（1–65535）。")
        if 1 <= int(port) <= 65535:
            return str(int(port))
        print("请输入端口号（1–65535）。")


def _ssh_defaults(host: str) -> dict[str, str]:
    try:
        result = subprocess.run(["ssh", "-G", "--", host], capture_output=True, text=True, check=True)
    except FileNotFoundError as error:
        raise RuntimeError("找不到 ssh 命令，请安装 OpenSSH 客户端") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("无法读取 SSH 配置，请检查主机名或 ~/.ssh/config") from error
    return dict(line.split(maxsplit=1) for line in result.stdout.splitlines() if line.startswith(("user ", "port ")))


def _prepare_ssh(tunnel: CacheTunnel, *, create_user: bool) -> CacheTunnel:
    try:
        tunnel.ensure_open(interactive=True, public_key_only=True)
        return tunnel
    except SSHAuthenticationError:
        pass

    saved = cache_identity(tunnel)
    if saved.is_file() and str(saved) != tunnel.identity_file:
        candidate = replace(tunnel, identity_file=str(saved))
        try:
            candidate.ensure_open(interactive=True, public_key_only=True)
            return candidate
        except SSHAuthenticationError:
            pass

    if not confirm("当前密钥未获授权。是否使用专用 SSH 密钥？", default=True):
        tunnel.ensure_open(interactive=True)
        return tunnel

    identity, public_key = generate_cache_identity(tunnel)
    tunnel = replace(tunnel, identity_file=str(identity))
    print(f"请用已有管理权限的终端，把下一行公钥追加到 {tunnel.user}@{tunnel.host} 的 ~/.ssh/authorized_keys。")
    if create_user:
        print("你选择了创建数据库账号，请为这把公钥保留执行远端 sudo 命令所需的 SSH 权限。")
    print(public_key)
    while confirm("公钥已授权，重试 SSH 连接？", default=True):
        try:
            tunnel.ensure_open(interactive=True, public_key_only=True)
            return tunnel
        except SSHAuthenticationError:
            print("服务器尚未接受公钥，请核对添加到的 SSH 用户和公钥内容。")
    raise RuntimeError("已取消 SSH 配置。再运行向导时可以复用刚才生成的密钥。")


def _create_database_user(tunnel: CacheTunnel, database: str, user: str) -> None:
    # Database, user and port were validated before constructing SQL or the remote command.
    statements = [
        f'CREATE ROLE "{user}" LOGIN',
        "SET LOCAL password_encryption = 'scram-sha-256'",
        f"\\password {user}",
        "SET LOCAL search_path = public",
        CREATE_TRANSLATIONS_TABLE,
        f'GRANT CONNECT ON DATABASE "{database}" TO "{user}"',
        f'GRANT USAGE, CREATE ON SCHEMA public TO "{user}"',
        f'GRANT SELECT, INSERT, UPDATE ON TABLE public.translations TO "{user}"',
    ]
    psql = [
        "sudo", "-u", "postgres", "psql", "-X", "--no-password", "--single-transaction",
        "--set=ON_ERROR_STOP=1", "--port", str(tunnel.database_port), "--dbname", database,
    ]
    for statement in statements:
        psql.extend(["--command", statement])
    try:
        subprocess.run(
            tunnel.ssh() + ["-t", "-o", "ClearAllForwardings=yes", "--", tunnel.host, shlex.join(psql)],
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("无法创建数据库账号。请检查 SSH、sudo 权限和数据库名称；已有账号可选择复用。") from error


def _verify_database(tunnel: CacheTunnel, values: dict[str, str]) -> None:
    try:
        with psycopg.connect(connect_timeout=5, **tunnel.connection_parameters(values)) as db:
            db.execute(CREATE_TRANSLATIONS_TABLE)
            (can_read_and_write,) = db.execute("""
                SELECT has_table_privilege('translations', 'SELECT')
                   AND has_table_privilege('translations', 'INSERT')
                   AND has_table_privilege('translations', 'UPDATE')
            """).fetchone()
            if not can_read_and_write:
                raise RuntimeError("数据库账号需要读取、插入和更新 translations 的权限")
    except psycopg.Error as error:
        reason = error.diag.message_primary or str(error).strip().partition("\n")[0] or type(error).__name__
        raise RuntimeError(f"PostgreSQL 验证失败：{reason}") from error


def configure_remote_cache() -> None:
    existing = settings()
    host = _ask(
        "SSH 主机或别名", existing.get("MYTOOL_CACHE_SSH_HOST", ""),
        r"[a-zA-Z0-9_:][a-zA-Z0-9_.:%-]*", "请输入主机名、IP 地址或 SSH 别名。",
    )
    ssh_defaults = _ssh_defaults(host)
    same_host = host == existing.get("MYTOOL_CACHE_SSH_HOST")
    ssh_user = _ask(
        "SSH 用户",
        (existing.get("MYTOOL_CACHE_SSH_USER") if same_host else None) or ssh_defaults.get("user", "ubuntu"),
        r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", "请输入有效的 SSH 用户名。",
    )
    ssh_port = _port(
        "SSH 端口", (existing.get("MYTOOL_CACHE_SSH_PORT") if same_host else None) or ssh_defaults.get("port", "22"),
    )
    database_port = _port(
        "PostgreSQL 端口（SSH 主机的本机地址）", existing.get("MYTOOL_CACHE_DB_PORT", "5432"),
    )
    local_port = _port("本地隧道端口", existing.get("MYTOOL_CACHE_LOCAL_PORT", "15432"))
    machine = re.sub(r"[^a-z0-9_]", "_", socket.gethostname().split(".")[0].lower())[:40] or "client"
    database = _ask(
        "数据库名", existing.get("MYTOOL_CACHE_DB_NAME", "mytooldb"), r"[a-z_][a-z0-9_]{0,62}",
        "请输入由小写字母、数字和下划线组成的数据库名，开头须为字母或下划线。",
    )
    user = _ask(
        "数据库账号", existing.get("MYTOOL_CACHE_DB_USER", f"mytool_{machine}"), r"[a-z_][a-z0-9_]{0,62}",
        "请输入由小写字母、数字和下划线组成的账号，开头须为字母或下划线。",
    )
    same_ssh_account = (
        same_host
        and ssh_user == existing.get("MYTOOL_CACHE_SSH_USER")
        and ssh_port == existing.get("MYTOOL_CACHE_SSH_PORT")
    )
    values = {
        "MYTOOL_CACHE": "remote",
        "MYTOOL_CACHE_SSH_HOST": host,
        "MYTOOL_CACHE_SSH_USER": ssh_user,
        "MYTOOL_CACHE_SSH_PORT": ssh_port,
        "MYTOOL_CACHE_SSH_KEY": existing.get("MYTOOL_CACHE_SSH_KEY", "") if same_ssh_account else "",
        "MYTOOL_CACHE_LOCAL_PORT": local_port,
        "MYTOOL_CACHE_DB_PORT": database_port,
        "MYTOOL_CACHE_DB_NAME": database,
        "MYTOOL_CACHE_DB_USER": user,
        "MYTOOL_CACHE_DB_PASSWORD": "",
    }
    for key in values:
        if key in os.environ:
            raise RuntimeError(f"环境变量 {key} 优先于文件，请先 unset {key} 再运行向导")

    tunnel = CacheTunnel.from_settings(values)
    create_user = confirm(
        f"在 {ssh_user}@{host} 上为 {database} 创建账号 {user} 并授予缓存读写权限？选择 n 可使用已有账号。",
    )
    tunnel = _prepare_ssh(tunnel, create_user=create_user)
    values["MYTOOL_CACHE_SSH_KEY"] = tunnel.identity_file
    if create_user:
        print("请按远端提示输入 sudo 密码（如需），并设置新数据库密码。", flush=True)
        _create_database_user(tunnel, database, user)
    values["MYTOOL_CACHE_DB_PASSWORD"] = getpass.getpass(f"{user} 的数据库密码（存入本机 mytool 配置）：")
    _verify_database(tunnel, values)
    save_settings(values)
    print("PostgreSQL 缓存验证通过，已启用远端缓存。")
