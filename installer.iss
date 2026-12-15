; SolarLink installer (Inno Setup 6). Built by .github/workflows/build-windows.yml.
; Installs for the current user, so no administrator prompt is needed.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{7C1E2B8A-5D4F-4E7B-9A31-2F6C8D0B5E14}
AppName=SolarLink
AppVersion={#AppVersion}
AppPublisher=Samir
DefaultDirName={localappdata}\Programs\SolarLink
DefaultGroupName=SolarLink
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename=SolarLink-Setup
SetupIconFile=solarlink\web\icon.ico
UninstallDisplayIcon={app}\SolarLink.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\SolarLink.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "installer\installed.flag"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\SolarLink"; Filename: "{app}\SolarLink.exe"
Name: "{group}\Uninstall SolarLink"; Filename: "{uninstallexe}"
Name: "{userdesktop}\SolarLink"; Filename: "{app}\SolarLink.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SolarLink.exe"; Description: "Start SolarLink now"; Flags: nowait postinstall skipifsilent
