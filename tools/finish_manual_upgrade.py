"""人工授权换版事务草案：必须显式 --yes；实际切换尚未开放，不能用于线上。
仅从固定根目录处理签名包、数据库备份与固定程序名；不自动结束监控。
"""
from __future__ import annotations
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.upgrade_common import api_health,file_digest,read_json,verified_package

# 保留明确边界，避免未完成的切换命令被误认为已交付。
if __name__=='__main__':
    print('人工升级切换尚未验收，只可进行清单与数据库只读预检。')
    raise SystemExit(2)
