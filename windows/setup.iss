[Setup]
AppId=CodexModelMonitor.LocalPanel
AppName=Codex Model Monitor
AppVersion=0.2.0
DefaultDirName={localappdata}\Programs\CodexModelMonitor
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=no
DisableWelcomePage=yes
OutputDir=..\build\windows
OutputBaseFilename=CodexModelMonitor-Windows-x64
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\python\pythonw.exe
CloseApplications=no

[Files]
Source: "..\build\winpayload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{userprograms}\Codex Model Monitor"; Filename: "{app}\python\pythonw.exe"; Parameters: "-ISB ""{app}\panel.py"""; WorkingDir: "{app}"
Name: "{userdesktop}\Codex Model Monitor"; Filename: "{app}\python\pythonw.exe"; Parameters: "-ISB ""{app}\panel.py"""; WorkingDir: "{app}"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-ISB ""{app}\panel.py"""; WorkingDir: "{app}"; Flags: nowait skipifsilent
