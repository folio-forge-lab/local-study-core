# -*- coding: utf-8 -*-
"""多后端无头 Agent 调度（CLI 主备 + 可选 API 兜底）。"""

from .api import run_api
from .classify import classify_api, classify_cli
from .detect import Slot, api_config, plan, resolve_slot
from .headless import run_slot
from .routes import AgentRouter

__all__ = [
    "run_api", "classify_api", "classify_cli",
    "Slot", "api_config", "plan", "resolve_slot",
    "run_slot", "AgentRouter",
]
