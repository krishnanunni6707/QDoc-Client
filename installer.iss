#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppName=QDoc Local Printer Engine
AppVersion={#AppVersion}
DefaultDirName={autopf}\QDoc
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=QDoc-logo-.ico
OutputDir=installer_out
OutputBaseFilename=QDoc-Setup-{#AppVersion}
AppMutex=QDocLocalPrinterEngineMutex
CloseApplications=yes

#ifexist "LICENSE"
LicenseFile=LICENSE
#endif
#ifexist "Before_installation.txt"
InfoBeforeFile=Before_installation.txt
#endif
#ifexist "after_installation.txt"
InfoAfterFile=after_installation.txt
#endif

[Files]
Source: "dist\qdoc_client.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "vendor\SumatraPDF-LICENSE.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Tasks]
Name: "autostart"; Description: "Start QDoc when Windows starts"; Flags: unchecked

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "QDoc"; ValueData: """{app}\qdoc_client.exe"""; Tasks: autostart; Flags: uninsdeletevalue

[Icons]
Name: "{autoprograms}\QDoc Local Printer Engine"; Filename: "{app}\qdoc_client.exe"

[Run]
Filename: "{app}\qdoc_client.exe"; Description: "Launch QDoc Local Printer Engine"; Flags: postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
begin
  if CurUninstallStep = usUninstall then
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM qdoc_client.exe /T', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);

  if CurUninstallStep = usPostUninstall then
    if MsgBox('Delete QDoc settings, license, and logs from %APPDATA%\QDoc?', mbConfirmation, MB_YESNO) = IDYES then
      DelTree(ExpandConstant('{userappdata}\QDoc'), True, True, True);
end;
