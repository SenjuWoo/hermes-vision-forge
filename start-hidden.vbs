' Start the Hermes vision server hidden (no console window).
' Used by the logon autostart shortcut and by START-VISION users who
' double-click the .vbs instead of the .bat.
Dim shell, fso, folder
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder
' 0 = hidden window, False = do not wait for exit
On Error Resume Next
shell.Run "pythonw hermes_vision.py start", 0, False
If Err.Number <> 0 Then
  shell.Run "python hermes_vision.py start", 0, False
End If
