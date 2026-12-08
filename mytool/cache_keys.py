"""Create and retain a client key for a cache server."""

import fcntl
import hashlib
import re
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from mytool.cache_tunnel import CacheTunnel, private_directory
from mytool.config import config_path


def cache_identity(tunnel: CacheTunnel) -> Path:
    server = (tunnel.user, tunnel.host, tunnel.ssh_port)
    name = hashlib.sha256(repr(server).encode()).hexdigest()[:20]
    return config_path().parent / "ssh" / name / "id_ed25519"


def generate_cache_identity(tunnel: CacheTunnel) -> tuple[Path, str]:
    """Return the private key path and the public key, reusing a complete pair."""
    identity = cache_identity(tunnel)
    pair = identity.parent
    root = pair.parent
    try:
        private_directory(root)
        with (root / f"{pair.name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not pair.exists() and not pair.is_symlink():
                with TemporaryDirectory(dir=root) as temporary:
                    staged = Path(temporary) / identity.name
                    print("正在生成专用 SSH 密钥。请按 ssh-keygen 提示设置私钥口令，或直接回车。", flush=True)
                    subprocess.run(
                        ["ssh-keygen", "-q", "-t", "ed25519", "-C", "mytool-cache", "-f", str(staged)],
                        check=True,
                    )
                    staged.chmod(0o600)
                    Path(temporary).rename(pair)
            private_directory(pair)
            public = identity.with_suffix(".pub")
            mode = identity.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077 or not stat.S_ISREG(public.lstat().st_mode):
                raise RuntimeError(f"SSH 密钥文件的类型或权限不安全：{pair}")
            fields = public.read_text(encoding="ascii").split()
            if len(fields) < 2 or fields[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/=]+", fields[1]):
                raise RuntimeError(f"SSH 公钥格式无效：{public}")
            return identity, f"ssh-ed25519 {fields[1]} mytool-cache"
    except (OSError, UnicodeError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"无法生成或读取专用 SSH 密钥：{pair}。请检查 ssh-keygen 和目录权限。") from error
