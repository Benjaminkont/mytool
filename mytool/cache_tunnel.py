"""OpenSSH connection settings for the PostgreSQL translation cache."""

import fcntl
import hashlib
import os
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryFile


class SSHAuthenticationError(RuntimeError):
    """The SSH server was reached, but public-key authentication failed."""


def private_directory(directory: Path) -> None:
    directory.mkdir(mode=0o700, exist_ok=True)
    metadata = directory.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid() or metadata.st_mode & 0o077:
        raise RuntimeError(f"SSH 配置目录的权限不安全：{directory}")


def _start_with_public_key(command: list[str]) -> None:
    # The background SSH master inherits stderr. A temporary file lets the parent
    # inspect startup errors without waiting for the master's stderr to close.
    with TemporaryFile() as errors:
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, stderr=errors,
            env=dict(os.environ, LC_ALL="C"), check=False,
        )
        if result.returncode == 0:
            return
        errors.seek(0)
        details = errors.read().decode(errors="replace").strip()
    if "Permission denied (" in details or "Too many authentication failures" in details:
        raise SSHAuthenticationError("SSH 服务器没有接受本机公钥")
    if details:
        print(details, file=sys.stderr)
    result.check_returncode()


@dataclass(frozen=True)
class CacheTunnel:
    host: str
    user: str
    ssh_port: int
    local_port: int
    database_port: int
    identity_file: str = field(default="", repr=False)

    def ssh(self) -> list[str]:
        command = ["ssh", "-o", "ConnectTimeout=8", "-p", str(self.ssh_port), "-l", self.user]
        if self.identity_file:
            command.extend(["-i", self.identity_file, "-o", "IdentitiesOnly=yes"])
        return command

    @classmethod
    def from_settings(cls, values: dict[str, str]) -> "CacheTunnel":
        try:
            tunnel = cls(
                host=values["MYTOOL_CACHE_SSH_HOST"],
                user=values["MYTOOL_CACHE_SSH_USER"],
                ssh_port=int(values["MYTOOL_CACHE_SSH_PORT"]),
                local_port=int(values["MYTOOL_CACHE_LOCAL_PORT"]),
                database_port=int(values["MYTOOL_CACHE_DB_PORT"]),
                identity_file=values.get("MYTOOL_CACHE_SSH_KEY", ""),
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

    def ensure_open(self, *, interactive: bool, public_key_only: bool = False) -> None:
        """Reuse a running SSH master or open one for the cache."""
        directory = Path("/tmp") / f"mytool-{os.getuid()}"
        # Keep the existing socket name for profiles that use OpenSSH's default keys.
        profile = f"{self!r}\0{self.identity_file}" if self.identity_file else repr(self)
        name = hashlib.sha256(profile.encode()).hexdigest()[:20]
        try:
            private_directory(directory)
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
                command.extend([
                    "-fNT", "-o", "ControlMaster=yes", "-o", "ControlPersist=600",
                    "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30",
                    "-o", "ServerAliveCountMax=3", "-o", f"BatchMode={'no' if interactive else 'yes'}",
                ])
                if public_key_only:
                    command.extend(["-o", "PreferredAuthentications=publickey"])
                command.extend(["-L", forwarding, "--", self.host])
                if public_key_only:
                    _start_with_public_key(command)
                else:
                    subprocess.run(command, stdin=subprocess.DEVNULL, check=True)
        except FileNotFoundError as error:
            raise RuntimeError("找不到 ssh 命令，请安装 OpenSSH 客户端") from error
        except (OSError, subprocess.CalledProcessError) as error:
            raise RuntimeError("无法建立缓存 SSH 隧道，请检查 SSH 登录权限和本地转发端口") from error
