"""手动升级的API工作进程：仅执行已启动器指定的角色。使用既有业务后端或其独立试验入口。"""
from __future__ import annotations
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))

def serve_api(port:int):
    import uvicorn
    from backend.app import create_app
    app=create_app()
    uvicorn.run(app,host='127.0.0.1',port=port,log_level='warning',log_config=None)

if __name__=='__main__':
    serve_api(int(os.environ['PORT_API']))
