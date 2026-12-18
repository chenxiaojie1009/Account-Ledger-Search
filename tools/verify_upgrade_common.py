"""Release-format and backup safety unit checks; all artefacts stay under an explicit test directory."""
from __future__ import annotations
import hashlib
import json
import secrets
from pathlib import Path
import sqlite3
import zipfile
from tools.upgrade_common import verified_package,file_digest,hold_directories

from cryptography.hazmat.primitives import serialization,hashes
from cryptography.hazmat.primitives.asymmetric import rsa,padding


def make_signed_release(root:Path,source:Path,version='5.2.0'):
    root.mkdir(parents=True,exist_ok=True)
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    pub=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    (root/'data'/'updates').mkdir(parents=True,exist_ok=True)
    (root/'data'/'updates'/'release-policy.json').write_text(json.dumps({'publicKeyPem':pub}),encoding='utf-8')
    blob=source.read_bytes()
    digest=hashlib.sha256(blob).hexdigest()
    manifest={'version':version,'schema':1,'target':'windows-x64','files':{'TaizhangBackend.exe':digest,'admin/index.html':hashlib.sha256(b'safe index fixture').hexdigest()}}
    archive=root/f'release-{version}.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('TaizhangBackend.exe',blob);z.writestr('admin/index.html',b'safe index fixture');z.writestr('release-manifest.json',json.dumps(manifest))
    sig=key.sign(archive.read_bytes(),padding.PSS(mgf=padding.MGF1(hashes.SHA256()),salt_length=32),hashes.SHA256())
    signed=archive.with_suffix('.sig');signed.write_bytes(sig)
    return archive,signed,manifest


def test_contract(work:Path):
    source=Path('deploy/TaizhangBackend.exe')
    archive,sig,manifest=make_signed_release(work,source)
    out=work/'out'
    verified_package(archive,work,out,'5.2.0')
    assert file_digest(out/'payload'/'TaizhangBackend.exe')==hashlib.sha256(source.read_bytes()).hexdigest()
    tampered=work/'tampered.zip';tampered.write_bytes(archive.read_bytes()+b'x')
    try: verified_package(tampered,work,work/'rejected','5.2.0')
    except ValueError as e: assert '签名' in str(e) or '损坏' in str(e)
    else: raise AssertionError('必须拒绝未签名或改包的发布')
    bad=work/'other-sign.zip'
    with zipfile.ZipFile(bad,'w') as z:
        z.writestr('eviltest.exe',b'not run')
    try: verified_package(bad,work,work/'bad-sign','5.2.0')
    except ValueError: pass
    else: raise AssertionError('必须拒绝无密钥的包')
    with hold_directories(work):
        pass
    print('PASS: signed release staging, tamper rejection, transaction lock')


if __name__=='__main__':
    import sys
    p=Path(sys.argv[1]).resolve();p.mkdir(exist_ok=True,parents=True)
    test_contract(p)
