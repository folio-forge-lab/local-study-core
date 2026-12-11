# -*- coding: utf-8 -*-
"""公共能力：配置、工具链探测、哈希、原子写入、文件锁、结构化日志。"""

from .config import get, load_config, repo_root, resolve_path
from .hashing import sha256_bytes, sha256_file
from .atomic import atomic_write_bytes, atomic_write_text
from .locking import FileLock, LockTimeout
from .logging import JsonlLogger, setup_console

__all__ = [
    "get", "load_config", "repo_root", "resolve_path",
    "sha256_bytes", "sha256_file",
    "atomic_write_bytes", "atomic_write_text",
    "FileLock", "LockTimeout",
    "JsonlLogger", "setup_console",
]
