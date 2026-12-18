"""Verify that a separate Windows process cannot acquire the transaction lock; unique test name."""
import ctypes
from ctypes import wintypes
from watchdog_guard import WatchLock
import os
import subprocess

k = ctypes.WinDLL('kernel32', use_last_error=True)
k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k.CreateMutexW.restype = wintypes.HANDLE
k.GetCurrentProcess.argtypes = []
k.GetCurrentProcess.restype = wintypes.HANDLE
k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k.CloseHandle.argtypes = [wintypes.HANDLE]
k.CloseHandle.restype = wintypes.BOOL
remote = "import ctypes,os,sys; k=ctypes.windll.kernel32; k.CreateMutexW.restype=ctypes.c_void_p; h=k.CreateMutexW(None,False,sys.argv[1]); print(k.WaitForSingleObject(ctypes.c_void_p(h),0),flush=True)"
name = 'Local\\LedgerContractProbe-' + str(os.getpid())
p = subprocess.Popen(['python', '-u', '-c', remote, name], stdout=subprocess.PIPE)
print('child first wait', p.stdout.readline().strip())
h = k.CreateMutexW(None, False, name)
print('parent wait in process', k.WaitForSingleObject(h,0))
print('parent close', k.CloseHandle(h))
r = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                    "$client=New-Object Threading.Mutex($false,'"+name+"'); $client.WaitOne(0); $client.ReleaseMutex()"],
                   capture_output=True, timeout=10)
print('PS first attempt output', r.returncode, r.stderr.decode('utf-8','replace')[:300])
print('Child progress', p.stdout.readline())
p.wait(10)
with WatchLock('Local\\LedgerContractProbe-WatchLock-' + str(os.getpid())):
    print('WatchLock acquired')
    cmd = "$m=[Threading.Mutex]::new($false,'Global\\LedgerContractProbe-PS'); Write-Output ($m.WaitOne(0)); $m.ReleaseMutex()"
    p = subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],stdout=subprocess.PIPE)
    g = k.CreateMutexW(None,False,'Global\\LedgerContractProbe-PS')
    print('PS held',p.stdout.readline().strip())
    print('Python second wait',k.WaitForSingleObject(g,0))
    p.wait(10)
    print('Python after PS release',k.WaitForSingleObject(g,0))
    k.CloseHandle(g)
