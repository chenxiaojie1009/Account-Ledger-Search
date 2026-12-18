"""小型契约测试：不启动真实进程、不碰数据；检查浏览器/部署边界。"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from deploy.upgrade_contract import Contract,Package


def test_contract():
    c=Contract(); assert not c.prepare('bad','A'*64); assert not c.prepare('5.2.0','bad')
    assert c.prepare('5.2.0','a'*64);assert not c.prepare('5.2.1','b'*64)
    assert c.fail('stop rollout')=='stop rollout';assert c.current.version=='5.0.1' and c.active_job['state']=='failed'
    assert c.rollback()['data_kept'];print('contract checks passed')


if __name__=='__main__':test_contract()
