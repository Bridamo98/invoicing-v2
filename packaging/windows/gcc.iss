; Instalador de GC&C (Inno Setup 6, 64 bits).
; Programa en C:\GCC\app (se reemplaza en cada actualización) y datos en C:\GCC\datos (nunca se tocan).
; Sin permisos de administrador: las actualizaciones silenciosas no muestran UAC.
; Compilar: ISCC /DAppVersion=0.1.0 packaging\windows\gcc.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1E2C3A-9B7D-4C1E-8A2F-5D3B9E7C1A40}
AppName=GCC Facturacion
AppVersion={#AppVersion}
AppVerName=GCC Facturacion {#AppVersion}
AppPublisher=Gamuzas, Cuero y Color
DefaultDirName={sd}\GCC\app
DisableDirPage=yes
DisableProgramGroupPage=yes
DefaultGroupName=GCC Facturacion
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\..\build\instalador
OutputBaseFilename=gcc-setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
CloseApplications=force
RestartApplications=no
SetupIconFile=..\..\build\gcc.ico
; Al terminar avisa a Windows que refresque los íconos: tras una actualización el escritorio muestra el ícono
; nuevo sin reiniciar (la caché del Explorador guardaba el de la versión anterior).
ChangesAssociations=yes
UninstallDisplayIcon={app}\gcc.exe
WizardStyle=modern
SetupLogging=yes
UsePreviousAppDir=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el escritorio"; Flags: checkedonce

[Dirs]
Name: "{code:DataDir}"; Flags: uninsneveruninstall

[InstallDelete]
; Restos de la versión anterior (librerías que ya no se usan). Los datos están fuera de {app}.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\build\dist\gcc\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\GCC Facturacion"; Filename: "{app}\gcc.exe"; IconFilename: "{app}\gcc.exe"; AppUserModelID: "GamuzasCueroColor.GCC"
Name: "{autodesktop}\GCC Facturacion"; Filename: "{app}\gcc.exe"; IconFilename: "{app}\gcc.exe"; AppUserModelID: "GamuzasCueroColor.GCC"; Tasks: desktopicon

[Run]
; Revisión de la impresora térmica con un clic: detecta, instala la cola (pide UAC solo si hace falta),
; configura e imprime una prueba. Marcada en instalaciones nuevas; en actualizaciones queda opcional.
Filename: "{app}\gcc.exe"; Parameters: "--impresora"; Description: "Revisar e instalar la impresora térmica"; Flags: postinstall skipifsilent waituntilterminated; Check: IsFirstInstall
Filename: "{app}\gcc.exe"; Parameters: "--impresora"; Description: "Revisar e instalar la impresora térmica"; Flags: postinstall skipifsilent waituntilterminated unchecked; Check: not IsFirstInstall
; Sin "skipifsilent": tras una actualización silenciosa el programa vuelve a abrirse solo.
Filename: "{app}\gcc.exe"; Description: "Abrir GCC Facturacion"; Flags: nowait postinstall; Check: not NoLaunch

[Code]
var
  FirstInstall: Boolean;

function InitializeSetup: Boolean;
begin
  FirstInstall := not RegKeyExists(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F1E2C3A-9B7D-4C1E-8A2F-5D3B9E7C1A40}_is1');
  Result := True;
end;

function IsFirstInstall: Boolean;
begin
  Result := FirstInstall;
end;

function DataDir(Param: String): String;
begin
  Result := ExtractFileDir(ExpandConstant('{app}')) + '\datos';
end;

function NoLaunch: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/NOLAUNCH') = 0 then
      Result := True;
end;
