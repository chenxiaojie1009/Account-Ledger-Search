Option Explicit
' 台账查找人工升级入口：仅打开独立运行环境中的预检程序，不替换文件、不停止服务、不回滚。
Dim shell, fso, base, py, script, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)
py = base & "\tools\runtime\python.exe"
script = base & "\tools\update_manual.py"
If Not fso.FileExists(py) Or Not fso.FileExists(script) Then
  MsgBox "未检测到人工升级辅助程序的独立运行环境；本部署尚未启用自动升级。", 48, "台账查找"
  WScript.Quit 1
End If
cmd = """" & py & """ """ & script & """ --root """ & base & """ status"
shell.Run cmd, 1, False
