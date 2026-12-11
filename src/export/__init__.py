# -*- coding: utf-8 -*-
"""阶段 4：TeX 清洗、两遍编译、PDF 验收与跨讲合订本。"""

from .compendium import CompendiumError, build_compendium
from .compile import compile_pdf, parse_log
from .run import export_session
from .sanitizer import UnsafeTeX, sanitize, sanitize_file

__all__ = [
    "CompendiumError", "build_compendium",
    "compile_pdf", "parse_log", "export_session",
    "UnsafeTeX", "sanitize", "sanitize_file",
]
