#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={{7C1F4B2E-9A53-4D7B-8E61-2F0A9C5D3B14}
AppName=JARVIS
AppVersion={#Version}
AppPublisher=arjun152
; installed per user: no administrator password, and JARVIS can save its settings beside itself
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\JARVIS
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=JARVIS-Setup
SetupIconFile=..\assets\jarvis_inverted.ico
UninstallDisplayIcon={app}\JARVIS.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "..\dist\JARVIS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\JARVIS"; Filename: "{app}\JARVIS.exe"
Name: "{userdesktop}\JARVIS"; Filename: "{app}\JARVIS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JARVIS.exe"; Description: "Open JARVIS"; Flags: nowait postinstall skipifsilent
