; Inno Setup script for LUX — compile with Inno Setup 6 (free):
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Produces Output\LUX-Setup-1.0.0.exe with a proper uninstaller.
; User data in %APPDATA%\LUX (config, memory, voice models) is kept on
; uninstall so reinstalling does not lose memory.

#define AppName "LUX"
#define AppVersion "1.0.0"
#define AppPublisher "Frannzi"
#define AppExeName "LUX.exe"

[Setup]
AppId={{8F3A2C41-6B7D-4E9A-A1C2-1A2B3C4D5E6F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputBaseFilename=LUX-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=assets\lux.ico
UninstallDisplayIcon={app}\{#AppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "autostart"; Description: "Start LUX automatically when Windows starts"; GroupDescription: "Startup:"

[Files]
Source: "dist\LUX\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; Optional auto-start (current user). The in-app Settings toggle manages
; the same value afterwards.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
  ValueType: string; ValueName: "LUX"; \
  ValueData: """{app}\{#AppExeName}"" --minimized"; \
  Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Launch LUX now"; \
  Flags: nowait postinstall skipifsilent
