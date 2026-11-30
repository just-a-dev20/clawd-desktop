; Inno Setup script for the Windows installer. Built by packaging/build.py, which passes
; /DAppVersion=<version> and expects the PyInstaller output in dist\Clawd.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E0C5B7A-3F1D-4C8E-9A2B-C1A4D7E0F5B3}
AppName=Clawd
AppVersion={#AppVersion}
AppVerName=Clawd {#AppVersion}
DefaultDirName={autopf}\Clawd
DefaultGroupName=Clawd
DisableProgramGroupPage=yes
; Per-user install by default, no admin prompt; the user can pick "all users" instead.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Clawd-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\Clawd.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Clawd runs hidden in the tray, so stop it ourselves (see [Code]) instead of the Restart Manager.
CloseApplications=no

[Tasks]
Name: "startup"; Description: "Start Clawd when I sign in"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\dist\Clawd\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Drop files from an older version's bundle before copying the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Clawd"; Filename: "{app}\Clawd.exe"
Name: "{autodesktop}\Clawd"; Filename: "{app}\Clawd.exe"; Tasks: desktopicon
Name: "{autostartup}\Clawd"; Filename: "{app}\Clawd.exe"; Tasks: startup

[Run]
Filename: "{app}\Clawd.exe"; Description: "Start Clawd now"; Flags: nowait postinstall skipifsilent

[Code]
// Stop this user's running Clawd so its files can be replaced or removed.
procedure StopClawd;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'),
    ExpandConstant('/f /im Clawd.exe /fi "USERNAME eq {username}"'),
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopClawd;
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopClawd;
end;
