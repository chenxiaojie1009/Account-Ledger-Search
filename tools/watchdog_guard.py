"""Use the same Windows session mutex as the watchdog. Integration tests acquire the lock before stopping the API."""
from pathlib import Path
import ctypes as c
from ctypes import wintypes

k = c.WinDLL('kernel32', use_last_error=True)
k.CreateMutexW.argtypes = [c.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k.CreateMutexW.restype = wintypes.HANDLE
k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
k.OpenMutexW.restype = wintypes.HANDLE
k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k.ReleaseMutex.argtypes = [wintypes.HANDLE]
k.CloseHandle.argtypes = [wintypes.HANDLE]


class WatchLock:
    def __init__(self, name):
        self.name = name
        self.handle = None

    def __enter__(self):
        self.handle = k.CreateMutexW(None, False, self.name)
        if not self.handle:
            raise OSError(c.get_last_error(), 'CreateMutexW')
        r = k.WaitForSingleObject(self.handle, 0)
        if r not in (0, 0x80):
            k.CloseHandle(self.handle)
            self.handle = None
            raise TimeoutError(f'watchdog transaction lock not acquired ({r})')
        return self

    def __exit__(self, *args):
        if self.handle:
            k.ReleaseMutex(self.handle)
            k.CloseHandle(self.handle)
            self.handle = None
