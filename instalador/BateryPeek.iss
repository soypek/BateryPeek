; Instalador de BateryPeek (Inno Setup 6). Se arma con construir_instalador.bat o con el workflow de GitHub.
; Antes hay que tener dist\BateryPeek.exe (construir_exe.bat).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{D59A4335-2ED1-42B8-9CC0-4850AD522191}
AppName=BateryPeek
AppVersion={#AppVersion}
AppVerName=BateryPeek {#AppVersion}
AppPublisher=BateryPeek
DefaultDirName={autopf}\BateryPeek
DisableProgramGroupPage=yes
; Se instala solo para tu usuario (sin pedir permisos de administrador).
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=BateryPeek-Setup
SetupIconFile=..\BateryPeek.ico
UninstallDisplayIcon={app}\BateryPeek.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; Muestra el selector de idioma solo si Windows no esta en espanol ni en ingles.
ShowLanguageDialog=auto

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
spanish.AutoStart=Iniciar BateryPeek con Windows
english.AutoStart=Start BateryPeek with Windows
spanish.DeleteData=¿Querés borrar también tus ajustes e historial de BateryPeek?
english.DeleteData=Do you also want to delete your BateryPeek settings and history?
spanish.AutoHide=Ocultar la pastilla automáticamente con juegos o videos a pantalla completa
english.AutoHide=Hide the pill automatically when a game or video is full screen
spanish.OpcionesBP=Opciones de BateryPeek:
english.OpcionesBP=BateryPeek options:

[Tasks]
; Las dos opciones vienen tildadas de fábrica (se pueden destildar en el instalador).
Name: "autostart"; Description: "{cm:AutoStart}"; GroupDescription: "{cm:OpcionesBP}"
Name: "autohide"; Description: "{cm:AutoHide}"; GroupDescription: "{cm:OpcionesBP}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\BateryPeek.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\BateryPeek"; Filename: "{app}\BateryPeek.exe"
Name: "{autodesktop}\BateryPeek"; Filename: "{app}\BateryPeek.exe"; Tasks: desktopicon

[Registry]
; Mismo valor que usa la opción "Iniciar con Windows" de la app.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BateryPeek"; ValueData: """{app}\BateryPeek.exe"""; Tasks: autostart; Check: AplicarAutoinicio; Flags: uninsdeletevalue

[Run]
Filename: "{app}\BateryPeek.exe"; Description: "{cm:LaunchProgram,BateryPeek}"; Flags: nowait postinstall skipifsilent
; Instalacion silenciosa (la usa la actualizacion automatica): vuelve a abrir la app sola.
Filename: "{app}\BateryPeek.exe"; Flags: nowait runasoriginaluser skipifnotsilent

[Code]
const
  RUN_KEY = 'Software\Microsoft\Windows\CurrentVersion\Run';

function CfgPath: String;
begin
  Result := ExpandConstant('{userappdata}\BateryPeek\config.json');
end;

function AplicarAutoinicio(): Boolean;
begin
  Result := True;
  // Actualizacion silenciosa (la hace la propia app): si ya tenias el programa instalado y habias apagado
  // "Iniciar con Windows", no se vuelve a prender solo.
  if WizardSilent and FileExists(CfgPath) then
    Result := RegValueExists(HKCU, RUN_KEY, 'BateryPeek');
end;

procedure AplicarOcultar(Valor: Boolean);
var
  Raw: AnsiString;
  Txt, Quiero, Otro: String;
  P: Integer;
begin
  if Valor then
  begin
    Quiero := '"hide_fullscreen": true';
    Otro := '"hide_fullscreen": false';
  end else
  begin
    Quiero := '"hide_fullscreen": false';
    Otro := '"hide_fullscreen": true';
  end;

  if not FileExists(CfgPath) then
  begin
    // instalacion nueva: se crea el archivo de ajustes con la opcion elegida
    ForceDirectories(ExtractFileDir(CfgPath));
    SaveStringToFile(CfgPath, AnsiString('{' + Quiero + '}'), False);
    Exit;
  end;

  if WizardSilent then Exit;   // actualizacion automatica: no se tocan tus ajustes
  if not LoadStringFromFile(CfgPath, Raw) then Exit;
  Txt := String(Raw);
  if StringChangeEx(Txt, Otro, Quiero, True) > 0 then
    SaveStringToFile(CfgPath, AnsiString(Txt), False)
  else if (not Valor) and (Pos(Quiero, Txt) = 0) then
  begin
    // el ajuste no estaba escrito (la app lo toma como activado): se agrega apagado
    P := Pos('{', Txt);
    if P > 0 then
    begin
      Delete(Txt, P, 1);
      if Trim(Txt) = '}' then
        Txt := '{' + Quiero + '}'
      else
        Txt := '{' + Quiero + ', ' + Txt;
      SaveStringToFile(CfgPath, AnsiString(Txt), False);
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    AplicarOcultar(WizardIsTaskSelected('autohide'));
end;

procedure CerrarApp;
var
  R: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM BateryPeek.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CerrarApp;   // si BateryPeek esta abierto, se cierra para poder actualizar el archivo
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  CerrarApp;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // si la persona activo "Iniciar con Windows" desde la app, tambien se limpia
    RegDeleteValue(HKCU, RUN_KEY, 'BateryPeek');
    if not UninstallSilent then
      if MsgBox(CustomMessage('DeleteData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(ExpandConstant('{userappdata}\BateryPeek'), True, True, True);
  end;
end;
