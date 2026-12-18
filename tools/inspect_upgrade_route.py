"""Small isolated contract probe for generated router layout and unmanaged defaults."""
from __future__ import annotations
from backend.app import create_app

a=create_app()
for r in a.router.routes:
    if type(r).__name__ == '_IncludedRouter':
        print('include',getattr(r,'prefix',None),[getattr(x,'path',None) for x in getattr(r,'routes',[])])
