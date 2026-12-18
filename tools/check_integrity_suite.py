"""保持守护进程和更新状态机契约可验证，不把测试存根误称为端到端升级完成。"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deploy.upgrade_contract import Contract

c=Contract()
assert c.summary()['current']=='5.0.1'
assert c.rollback()['data_kept'] is True
print('Backward-compatible no-job rollback contract is marked data_kept=true only as a flag; data checks are separate.')
