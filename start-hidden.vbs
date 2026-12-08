' Start the Hermes vision server with no console window (used by the logon
' autostart shortcut). Output and errors go to logs\hermes-vision.log.
Dim shell, fso, folder, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder
cmd = """" & folder & "\hermes_vision.py"" start"
On Error Resume Next
shell.Run "pythonw " & cmd, 0, False
If Err.Number <> 0 Then
  Err.Clear
  shell.Run "pyw -3 " & cmd, 0, False
  If Err.Number <> 0 Then
    Err.Clear
    shell.Run "python " & cmd, 0, False
  End If
End If
