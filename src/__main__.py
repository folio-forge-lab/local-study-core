# -*- coding: utf-8 -*-
"""local_study_core 主入口：python -m src [run|batch]。"""
import sys

from .session.cli import main

if __name__ == "__main__":
    sys.exit(main())
