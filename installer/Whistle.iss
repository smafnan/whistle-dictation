; Windows installer for Whistle (Inno Setup 6). Build it with scripts\BuildInstaller.ps1, which
; passes the version, the unpacked release folder and where the Setup program goes.
;
; Whistle keeps its settings (data\) and its speech models (models\) beside Whistle.exe. It must
; therefore be installed where the user may write: always for the current user, never under
; Program Files, and without administrator rights.

#ifndef AppVersion
  #error Pass /DAppVersion=<version>, as scripts\BuildInstaller.ps1 does
#endif
#ifndef FileVersion
  #define FileVersion AppVersion + ".0"
#endif
#ifndef PayloadDir
  #error Pass /DPayloadDir=<the unpacked release folder that holds Whistle.exe>
#endif
#ifndef OutputDir
  #define OutputDir "..\releases"
#endif
#ifndef OutputName
  #define OutputName "Whistle-v" + AppVersion + "-windows-x64-setup"
#endif

#define AppName "Whistle"
#define AppExe "Whistle.exe"
; The three names below are the app's own (src\whistle\system.py and src\whistle\win32.py).
; Keep them equal, or Settings shows "Start with Windows" and the Start menu entry as off.
#define RunValue "Whistle"
#define AppUserModelId "Whistle.App"
#define InstanceMutex "WhistleDictation.SingleInstance"
#define Tagline "Dictate into any text field with one key"

[Setup]
; Never change AppId: it is how a later version finds and replaces this one.
AppId={{F6EE4263-5235-48AB-BF88-EEC6B5AB28C4}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
VersionInfoVersion={#FileVersion}
VersionInfoProductName={#AppName}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
ShowLanguageDialog=no
SetupIconFile=..\assets\whistle.ico
; Drawn by scripts\make_installer_art.py from the app's own mark. Without them Setup shows its stock pictures.
#ifdef ArtDir
WizardImageFile={#ArtDir}\wizard-100.bmp,{#ArtDir}\wizard-150.bmp,{#ArtDir}\wizard-200.bmp
WizardSmallImageFile={#ArtDir}\wizard-small-100.bmp,{#ArtDir}\wizard-small-150.bmp,{#ArtDir}\wizard-small-200.bmp
#endif
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
; The speech models are most of the payload and hardly shrink, so the middle setting is enough.
Compression=lzma2/normal
SolidCompression=no
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
; A running copy holds the files Setup replaces, and two copies would both take the dictation
; key. Setup and the uninstaller ask to quit Whistle first; nothing is closed behind its back.
CloseApplications=no
#ifndef NoRunningCheck
AppMutex={#InstanceMutex}
#endif

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
; Whistle has no window to close: it sits in the tray. Say where, and what the menu entry is called.
SetupAppRunningError=%1 is running.%n%nQuit it first: right-click the %1 icon next to the clock (it may be behind the ^ arrow) and choose Quit.%n%nThen click OK to continue, or Cancel to exit.
UninstallAppRunningError=%1 is running.%n%nQuit it first: right-click the %1 icon next to the clock (it may be behind the ^ arrow) and choose Quit.%n%nThen click OK to continue, or Cancel to exit.
FinishedLabel=[name] is installed. It stays in the tray next to the clock; Windows may keep its icon behind the ^ arrow.%n%nTo dictate, click into any text field, hold Right Ctrl and speak.
FinishedLabelNoIcons=[name] is installed. It stays in the tray next to the clock; Windows may keep its icon behind the ^ arrow.%n%nTo dictate, click into any text field, hold Right Ctrl and speak.

[Tasks]
; Both are offered on a first installation only, so an update changes neither: a desktop icon
; that was deleted stays away, and the start with Windows stays as the tick under
; Settings > Advanced left it.
Name: "desktopicon"; Description: "Put a Whistle icon on the desktop"; Check: FirstInstallation
Name: "autostart"; Description: "Start Whistle when Windows starts, in the tray (the dictation key only works while Whistle runs)"; Check: FirstInstallation

[InstallDelete]
; A new version brings its own runtime; files of the old one must not stay beside it.
Type: filesandordirs; Name: "{app}\_internal"; Check: ReplacesOldCopy

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Comment: "{#Tagline}"; AppUserModelID: "{#AppUserModelId}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Comment: "{#Tagline}"; Tasks: desktopicon

[Registry]
; Removed again by the uninstaller in [Code], and only when it still starts this copy.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#RunValue}"; ValueData: """{app}\{#AppExe}"" --hidden"; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start Whistle now"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

var
  Prepared, WasInstalled, RemoveUserFiles: Boolean;

function StartCommand(): String;
begin
  Result := '"' + ExpandConstant('{app}\{#AppExe}') + '" --hidden';
end;

function FirstInstallation(): Boolean;
begin
  if Prepared then
    Result := not WasInstalled
  else begin
    try
      Result := not FileExists(AddBackslash(WizardDirValue) + '{#AppExe}');
    except
      Result := True;
    end;
  end;
end;

function ReplacesOldCopy(): Boolean;
begin
  Result := WasInstalled;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  WasInstalled := FileExists(ExpandConstant('{app}\{#AppExe}'));
  Prepared := True;
  Result := '';
end;

function HasSwitch(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

{ The uninstaller removes what Setup installed. Settings, history and the models downloaded later
  are the user's: they stay unless the user says otherwise (or /PURGE is given to a silent run). }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Command, Folder: String;
begin
  Folder := ExpandConstant('{app}');
  if CurUninstallStep = usUninstall then begin
    if RegQueryStringValue(HKCU, RunKey, '{#RunValue}', Command) and
       (CompareText(Trim(Command), StartCommand()) = 0) then
      RegDeleteValue(HKCU, RunKey, '{#RunValue}');
    if UninstallSilent then
      RemoveUserFiles := HasSwitch('/PURGE')
    else if DirExists(Folder + '\data') then
      RemoveUserFiles := MsgBox(
        'Do you also want to delete your Whistle settings, history and downloaded speech models?' + #13#10 + #13#10 +
        'Choose No to keep them for a later installation. They stay in:' + #13#10 + Folder,
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES
    else
      RemoveUserFiles := False;
  end;
  if (CurUninstallStep = usPostUninstall) and RemoveUserFiles then begin
    DelTree(Folder + '\data', True, True, True);
    DelTree(Folder + '\models', True, True, True);
    RemoveDir(Folder);
  end;
end;
