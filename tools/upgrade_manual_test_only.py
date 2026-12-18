"""演示标准 API 与真实数据库写入跟踪，不启用自动换版。"""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from tools.verify_manual_transaction import main as original_main
