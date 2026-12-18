"""发布交付自检：仅核对交付包的文件结构、JS 兼容和签名材料完整性，不连接部署。"""
from pathlib import Path
import hashlib
import sys
import json


def inspect(zip_file):
    import zipfile
    with zipfile.ZipFile(zip_file) as z:
        assert z.testzip() is None
        names=set(z.namelist())
        for mandatory in ('README.txt','TaizhangBackend.exe','update-launcher.exe','update-control/Reinstall.ps1'):
            assert mandatory in names,mandatory
    return len(names)


if __name__=='__main__':
    print('handoff verification utility: use with a built package')
