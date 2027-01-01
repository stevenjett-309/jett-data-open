#ifndef BundleDir
  #error BundleDir is required
#endif
[Setup]
AppId={{804B5BD6-596F-4C90-90C9-EF7A789BD2A1}
AppName=JETT DATA
AppVersion=1.1.1
AppVerName=JETT DATA 1.1.1 Windows Preview
VersionInfoVersion=1.1.1.0
AppPublisher=JETT
DefaultDirName={localappdata}\Programs\JETT DATA
DefaultGroupName=JETT DATA
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
MinVersion=10.0.22000
OutputDir={#OutputDir}
OutputBaseFilename=JETT-DATA-Windows-x64-Setup
SetupIconFile={#IconPath}
UninstallDisplayIcon={app}\JETT DATA.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
DisableProgramGroupPage=yes
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\JETT DATA"; Filename: "{app}\JETT DATA.exe"
Name: "{autodesktop}\JETT DATA"; Filename: "{app}\JETT DATA.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\JETT DATA.exe"; Description: "Open JETT DATA"; Flags: nowait postinstall skipifsilent
