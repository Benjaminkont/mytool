import sys

import psycopg

from mytool.cache_tunnel import CacheTunnel
from mytool.config import settings

CREATE_TRANSLATIONS_TABLE = """
    CREATE TABLE IF NOT EXISTS translations (
        command TEXT PRIMARY KEY,
        original_text TEXT NOT NULL,
        translated_text TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP::text)
    )
"""


def _connect():
    """打开 PostgreSQL 连接。手动配置仍由 PostgreSQL 驱动读取。"""
    values = settings()
    if values.get("MYTOOL_CACHE_SSH_HOST"):
        tunnel = CacheTunnel.from_settings(values)
        parameters = tunnel.connection_parameters(values)
        tunnel.ensure_open(interactive=sys.stderr.isatty())
        return psycopg.connect(connect_timeout=5, **parameters)
    return psycopg.connect(connect_timeout=5)

def init_db() -> None:
    """初始化远端翻译缓存表。"""
    try:
        with _connect() as db:
            db.execute(CREATE_TRANSLATIONS_TABLE)
    except psycopg.Error as error:
        raise RuntimeError(f"无法初始化共享翻译缓存：{error}") from error

def save(cmd: str, text: str, translation: str) -> None:
    """保存翻译结果；命令名冲突时只更新译文和时间。"""
    init_db()
    try:
        with _connect() as db:
            db.execute(
                """
                INSERT INTO translations (command, original_text, translated_text)
                VALUES (%s, %s, %s)
                ON CONFLICT (command) DO UPDATE SET
                    translated_text = EXCLUDED.translated_text,
                    updated_at = CURRENT_TIMESTAMP::text
                """,
                (cmd, text, translation),
            )
    except psycopg.Error as error:
        raise RuntimeError(f"无法保存共享翻译缓存：{error}") from error

def lookup(cmd: str, text: str) -> str | None:
    """优先按命令查找译文，未命中时按原文查找。"""
    init_db()
    try:
        with _connect() as db:
            row = db.execute(
                "SELECT translated_text FROM translations WHERE command = %s",
                (cmd,),
            ).fetchone()
            if row is not None:
                return row[0]

            row = db.execute(
                "SELECT translated_text FROM translations WHERE original_text = %s",
                (text,),
            ).fetchone()
            return row[0] if row is not None else None
    except psycopg.Error as error:
        raise RuntimeError(f"无法读取共享翻译缓存：{error}") from error

def clear_cache() -> None:
    """清空远端共享翻译缓存，保留表结构。"""
    init_db()
    try:
        with _connect() as db:
            db.execute("DELETE FROM translations")
    except psycopg.Error as error:
        raise RuntimeError(f"无法清空共享翻译缓存：{error}") from error
