"""OpenSSH connection settings for the PostgreSQL translation cache."""

import fcntl
import hashlib
import os
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CacheTunnel:
    host: str
    user: str
    ssh_port: int
    local_port: int
    database_port: int

    def ssh(self) -> list[str]:
        return ["ssh", "-o", "ConnectTimeout=8", "-p", str(self.ssh_port), "-l", self.user]

    @classmethod
    def from_settings(cls, values: dict[str, str]) -> "CacheTunnel":
        try:
            tunnel = cls(
                host=values["MYTOOL_CACHE_SSH_HOST"],
                user=values["MYTOOL_CACHE_SSH_USER"],
                ssh_port=int(values["MYTOOL_CACHE_SSH_PORT"]),
                local_port=int(values["MYTOOL_CACHE_LOCAL_PORT"]),
                database_port=int(values["MYTOOL_CACHE_DB_PORT"]),
            )
            if not tunnel.host or not tunnel.user or any(
                not 1 <= port <= 65535 for port in (tunnel.ssh_port, tunnel.local_port, tunnel.database_port)
            ):
                raise ValueError
            return tunnel
        except (KeyError, ValueError) as error:
            raise RuntimeError("远端缓存的 SSH 配置无效，请重新运行 mytool init -a") from error

    def connection_parameters(self, values: dict[str, str]) -> dict:
        try:
            return {
                "host": "127.0.0.1",
                "hostaddr": "127.0.0.1",
                "port": self.local_port,
                "dbname": values["MYTOOL_CACHE_DB_NAME"],
                "user": values["MYTOOL_CACHE_DB_USER"],
                "password": values["MYTOOL_CACHE_DB_PASSWORD"],
            }
        except KeyError as error:
            raise RuntimeError("远端缓存的数据库配置不完整，请重新运行 mytool init -a") from error

    def ensure_open(self, *, interactive: bool) -> None:
        """Reuse a running SSH master or open one for the cache."""
        directory = Path("/tmp") / f"mytool-{os.getuid()}"
        name = hashlib.sha256(repr(self).encode()).hexdigest()[:20]
        try:
            directory.mkdir(mode=0o700, exist_ok=True)
            metadata = directory.lstat()
            if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
                raise RuntimeError(f"SSH 隧道目录的权限不安全：{directory}")
            command = self.ssh() + ["-S", str(directory / name)]
            with (directory / f"{name}.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                status = subprocess.run(
                    command + ["-O", "check", "--", self.host],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                )
                if status.returncode == 0:
                    return
                forwarding = f"127.0.0.1:{self.local_port}:127.0.0.1:{self.database_port}"
                subprocess.run(
                    command + [
                        "-fNT", "-o", "ControlMaster=yes", "-o", "ControlPersist=600",
                        "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
                        "-o", "ServerAliveCountMax=3", "-o", f"BatchMode={'no' if interactive else 'yes'}",
                        "-L", forwarding, "--", self.host,
                    ],
                    stdin=subprocess.DEVNULL, check=True,
                )
        except FileNotFoundError as error:
            raise RuntimeError("找不到 ssh 命令，请安装 OpenSSH 客户端") from error
        except (OSError, subprocess.CalledProcessError) as error:
            raise RuntimeError("无法建立缓存 SSH 隧道，请检查 SSH 登录权限和本地转发端口") from error
