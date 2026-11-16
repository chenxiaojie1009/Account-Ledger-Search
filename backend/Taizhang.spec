# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 TaizhangBackend.exe"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

repo_root = Path(SPECPATH).resolve().parent  # SPECPATH = backend 目录，其父目录为项目根
admin_web_dir = Path(SPECPATH).resolve() / 'admin_web'
repo_www = repo_root / 'www'
datas = collect_data_files('fastapi') + [(str(admin_web_dir), 'admin_web'), (str(repo_www), 'www')]
hiddenimports = (
    collect_submodules('uvicorn')
    + collect_submodules('fastapi')
    + collect_submodules('sqlalchemy')
    + collect_submodules('bcrypt')
    + ['jwt', 'email_validator', 'fitz', 'pymupdf']
)
# windowed 打包下 sys.stdin/stdout/stderr 为 None，需在应用代码之前兜底，
# 否则 uvicorn 初始化日志时会沉默崩溃（双击后进程立刻退出、无任何提示）
runtime_hooks = [str(Path(SPECPATH).resolve() / 'rthook_stdio.py')]

a = Analysis(
    ['main.py'],
    pathex=[str(repo_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=runtime_hooks,
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='TaizhangBackend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # 说明：console=False（窗口子系统）在这台机器上打包后启动不稳定（解包阶段偶发
    # 直接退出/卡在不可见错误框），实测控制台子系统稳定。正常使用由前端 EXE
    # 以 CreateNoWindow=true 拉起，同样不会出现黑窗口；单独双击后端才会看到窗口。
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
