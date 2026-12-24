; Turns dist\ExplainMyMove into a Windows installer, with Inno Setup 6.3 or newer:
;
;     iscc /DVersion=3.0.0 packaging\ExplainMyMove.iss
;
; The result is dist\ExplainMyMove-Setup.exe. It installs for the current user, so
; it needs no administrator rights.

#ifndef Version
  #error Pass the version, for example /DVersion=3.0.0
#endif

[Setup]
; Windows finds an older version by this id. Never change it.
AppId={{68618E13-98EB-4CE5-994D-9BBC0CDD64E7}
AppName=Explain My Move
AppVersion={#Version}
AppVerName=Explain My Move {#Version}
AppPublisher=Ammar
AppPublisherURL=https://github.com/aymarri/Explain-My-Move-
AppSupportURL=https://github.com/aymarri/Explain-My-Move-/issues
AppUpdatesURL=https://github.com/aymarri/Explain-My-Move-/releases
VersionInfoVersion={#Version}
SourceDir=..
OutputDir=dist
OutputBaseFilename=ExplainMyMove-Setup
SetupIconFile=packaging\icon.ico
UninstallDisplayIcon={app}\ExplainMyMove.exe
UninstallDisplayName=Explain My Move
DefaultDirName={autopf}\Explain My Move
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Set by the app while it runs, see window.py. Files in use cannot be replaced.
AppMutex=ExplainMyMove
ChangesAssociations=yes
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktop"; Description: "Put an icon on the desktop"
Name: "pgn"; Description: "Open chess games (.pgn files) with Explain My Move"; Check: not OthersOpenPgn
Name: "pgninstead"; Description: "Open chess games (.pgn files) with Explain My Move instead of the current app"; Flags: unchecked; Check: OthersOpenPgn

[InstallDelete]
; Files of an older version that the new one no longer has.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\ExplainMyMove\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Explain My Move"; Filename: "{app}\ExplainMyMove.exe"; AppUserModelID: "Ammar.ExplainMyMove"; Comment: "Reviews your chess games and explains every move"
Name: "{autodesktop}\Explain My Move"; Filename: "{app}\ExplainMyMove.exe"; AppUserModelID: "Ammar.ExplainMyMove"; Tasks: desktop

[Registry]
; What a .pgn file is and how the app opens it. This also lists the app under
; "Open with", whatever was chosen above.
Root: HKA; Subkey: "Software\Classes\ExplainMyMove.pgn"; ValueType: string; ValueData: "Chess game"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\ExplainMyMove.pgn"; ValueType: string; ValueName: "AppUserModelID"; ValueData: "Ammar.ExplainMyMove"
Root: HKA; Subkey: "Software\Classes\ExplainMyMove.pgn\DefaultIcon"; ValueType: string; ValueData: "{app}\ExplainMyMove.exe,0"
Root: HKA; Subkey: "Software\Classes\ExplainMyMove.pgn\shell\open\command"; ValueType: string; ValueData: """{app}\ExplainMyMove.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pgn\OpenWithProgids"; ValueType: string; ValueName: "ExplainMyMove.pgn"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\.pgn"; ValueType: string; ValueData: "ExplainMyMove.pgn"; Tasks: pgn pgninstead

[Run]
Filename: "{app}\ExplainMyMove.exe"; Description: "Open Explain My Move"; Flags: nowait postinstall skipifsilent

[Code]
const
  Pgn = 'Software\Classes\.pgn';
  Ours = 'ExplainMyMove.pgn';

function OthersOpenPgn: Boolean;
var
  Current: String;
begin
  Result := RegQueryStringValue(HKEY_CLASSES_ROOT, '.pgn', '', Current)
    and (Current <> '') and (Current <> Ours);
end;

procedure RemoveData;
var
  Data: String;
begin
  Data := ExpandConstant('{localappdata}\ExplainMyMove');
  if not DirExists(Data) then
    Exit;
  { Things the app can make again are always removed. }
  DelTree(Data + '\window', True, True, True);
  DelTree(Data + '\stockfish', True, True, True);
  DelTree(Data + '\app.*', False, True, False);
  DeleteFile(Data + '\window.json');
  { The games are the user's own. They stay unless the user says otherwise. }
  if not UninstallSilent and (SuppressibleMsgBox('Do you also want to delete your reviewed games and settings?' + #13#10 + #13#10 +
      'Choose No to keep them. They will be there if you install the app again.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then
    DelTree(Data, True, True, True)
  else
    RemoveDir(Data);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Current: String;
begin
  if Step <> usPostUninstall then
    Exit;
  { Another app may have taken over .pgn files since. Leave that alone. }
  if RegQueryStringValue(HKEY_CURRENT_USER, Pgn, '', Current) and (Current = Ours) then
    RegDeleteValue(HKEY_CURRENT_USER, Pgn, '');
  RegDeleteKeyIfEmpty(HKEY_CURRENT_USER, Pgn + '\OpenWithProgids');
  RegDeleteKeyIfEmpty(HKEY_CURRENT_USER, Pgn);
  RemoveData;
end;
