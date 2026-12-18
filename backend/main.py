"""台账查找 - FastAPI 后端入口（Windows 部署 / PyInstaller 单文件 EXE）"""
import io
import os
import sys
import traceback

import uvicorn

from backend import config
from backend import updater_client
from backend.app import create_app

app = create_app()


if __name__ == "__main__":
    # 打包为无控制台 EXE 时 sys.stdout/stderr 可能为 None，会导致 uvicorn
    # 配置日志时 None.isatty() 报错，这里用哑字符串流兜底。
    if sys.stdin is None:
        sys.stdin = io.StringIO()
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()

    if sys.argv[1:] in (["--verify-update"], ["--version-marker"]):
        try:
            assert app.version and (getattr(config, "ADMIN_WEB_DIR", None) is not None or __import__("importlib").util.find_spec("bcrypt"))
            print("TZ-UPDATE-VERSION:" + app.version)
            sys.exit(0)
        except Exception:
            sys.exit(1)
    PORT_API = 0 if os.environ.get("TZ_LAUNCH_MODE") == "probe" else int(os.environ.get("PORT_API", 10600))
    print(f"[台账查找] 后端数据服务已启动: http://0.0.0.0:{PORT_API}")
    print(f"[台账查找] APK 登录时后端地址填: http://<电脑IP>:{PORT_API}")
    print("[台账查找] 安全提示: 默认管理员首次登录会被强制要求修改密码；")
    print("[台账查找]            可在环境变量 TZ_ALLOWED_IPS 设置客户端 IP 白名单。")
    try:
        uvicorn.run(app, host="127.0.0.1" if os.environ.get("TZ_LAUNCH_MODE") == "probe" else "0.0.0.0", port=PORT_API, log_level="info", log_config=None)
    except BaseException:
        # 无控制台 EXE 崩溃时看不到任何信息：把完整栈写进 data/backend-start.log，
        # 便于现场排错（启动失败 / 端口被占用 / 缺组件等情况都会落到这里）。
        try:
            (config.DATA_DIR / "backend-start.log").write_text(
                traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise
