# -*- coding: utf-8 -*-
"""PyInstaller 运行时钩子：在应用代码之前修好标准流。

`--windowed`（console=False）打包时，PyInstaller 会把 sys.stdin/stdout/stderr
置为 None。任何在替换之前就碰标准流的库（uvicorn 的日志、rich、traceback 等）
都会因此抛异常，表现为「双击后进程立刻退出且没有任何提示」。
这里在最早时机兜底，避免这类沉默崩溃。
"""
import io
import sys

if getattr(sys, "stdin", "missing") is None:
    sys.stdin = io.StringIO()
if getattr(sys, "stdout", "missing") is None:
    sys.stdout = io.StringIO()
if getattr(sys, "stderr", "missing") is None:
    sys.stderr = io.StringIO()
