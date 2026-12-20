; Inno Setup 6 script for RGB Sync: per-user install, no admin rights.
;   1. pyinstaller packaging/rgbsync.spec --noconfirm --distpath dist --workpath build
;   2. iscc packaging/installer.iss            (optional: /DAppVersion=2.1.0)
; Output: dist\RGB-Sync-Setup-<version>.exe

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
#define AppName "RGB Sync"
#define AppExe "RGB Sync.exe"
#define BuildDir "..\dist\RGB Sync"

[Setup]
AppId={{76754B27-8657-44BA-94D0-175C2F06C401}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=RGB Sync contributors
AppPublisherURL=https://github.com/BishaThemis/rgb-sync
DefaultDirName={userpf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=RGB-Sync-Setup-{#AppVersion}
SetupIconFile=..\launcher\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
en.AutoStart=Start RGB Sync with Windows (runs hidden in the background)
tr.AutoStart=RGB Sync'i Windows ile başlat (arka planda gizli çalışır)
en.Extra=Additional options:
tr.Extra=Ek seçenekler:
en.OpenSettings=Open RGB Sync settings
tr.OpenSettings=RGB Sync ayarlarını aç
en.Settings=RGB Sync Settings
tr.Settings=RGB Sync Ayarları

[Tasks]
Name: "autostart"; Description: "{cm:AutoStart}"; GroupDescription: "{cm:Extra}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{cm:Settings}"; Filename: "{app}\{#AppExe}"; Parameters: "--settings"; IconFilename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "--settings"; Tasks: desktopicon

[Registry]
; Autostart: HKCU Run, the windowed exe has no console, so it starts hidden. Removed on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; \
  ValueData: """{app}\{#AppExe}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--settings"; Description: "{cm:OpenSettings}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM ""{#AppExe}"""; Flags: runhidden; RunOnceId: "StopRGBSync"

[UninstallDelete]
; The settings-window browser profile (cache only). User settings in %APPDATA%\RGB Sync are kept.
Type: filesandordirs; Name: "{localappdata}\RGB Sync\webview"

[Code]
procedure StopRunningApp();
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM "{#AppExe}"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningApp();  { an older copy may be running from autostart; its files must be replaceable }
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { When the user unticks autostart on an upgrade, remove a value left by an earlier install. }
  if (CurStep = ssPostInstall) and not WizardIsTaskSelected('autostart') then
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#AppName}');
end;
