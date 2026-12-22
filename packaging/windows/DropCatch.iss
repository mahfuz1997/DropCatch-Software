; Inno Setup script for the DropCatch installer.
; Built by .github/workflows/release.yml:  iscc /DAppVersion=0.3.0 packaging\windows\DropCatch.iss
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0E8F2A-4C1D-4F7B-9A57-3D2C1E8B5A90}
AppName=DropCatch
AppVersion={#AppVersion}
AppPublisher=DropCatch Software
AppPublisherURL=https://github.com/mahfuz1997/DropCatch-Software
DefaultDirName={autopf}\DropCatch
DefaultGroupName=DropCatch
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=DropCatch-{#AppVersion}-setup
SetupIconFile=dropcatch.ico
UninstallDisplayIcon={app}\DropCatch.exe
LicenseFile=..\..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start DropCatch when I sign in to Windows (keeps scheduled windows running)"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\..\dist\DropCatch\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DropCatch"; Filename: "{app}\DropCatch.exe"
Name: "{group}\Read me"; Filename: "{app}\README.txt"
Name: "{group}\Uninstall DropCatch"; Filename: "{uninstallexe}"
Name: "{autodesktop}\DropCatch"; Filename: "{app}\DropCatch.exe"; Tasks: desktopicon

[Registry]
; The same setting as "Start when I sign in" in the tray menu.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DropCatch"; ValueData: """{app}\DropCatch.exe"" --background"; Tasks: startup; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "DropCatch"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\DropCatch.exe"; Description: "Start DropCatch now"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Files that updates from inside the app added.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\*.txt"
Type: files; Name: "{app}\*.exe"

; Your data (%APPDATA%\DropCatch) is left in place on uninstall, so a reinstall keeps
; your accounts and history. Delete that folder by hand to remove it.
