#define MyAppName "VPGScout"
#define MyAppPublisher "Taxents"
#define MyAppURL "https://github.com/Taxents/VPGScout"
#define MyAppExeName "VPGScout.exe"
#ifndef AppVersion
  #define AppVersion "3.0.0"
#endif
#ifndef ExePath
  #define ExePath "..\out\VPGScout.exe"
#endif
#ifndef RuntimeDir
  #define RuntimeDir "..\out\runtime"
#endif

[Setup]
AppId={{8E9B7F4A-5C21-4E2A-9D31-7A6F5E1B8C90}
AppName={#MyAppName}
AppVersion={#AppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputBaseFilename=VPGScoutSetup
SetupIconFile=..\siege-studio\assets\vpgscout.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#ExePath}"; DestDir: "{app}"; DestName: "{#MyAppExeName}"; Flags: ignoreversion
Source: "{#RuntimeDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
