# -*- coding: utf-8 -*-
"""阶段 2.5：本地上下文包（ASR 压缩 + 板书去重 + PDF 切片）。"""

from .bundle import ContextError, build_context

__all__ = ["ContextError", "build_context"]
