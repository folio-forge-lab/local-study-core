# -*- coding: utf-8 -*-
"""Note Studio：local-study-core 的零门槛图形工作台（localhost:8768）。"""
from __future__ import annotations

from .config import StudioPaths, load_settings, repo_root, save_settings
from .server import create_studio_server, serve

__all__ = ["StudioPaths", "load_settings", "repo_root", "save_settings",
           "create_studio_server", "serve"]
