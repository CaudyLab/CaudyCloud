; CaudyClood - script d'installation Inno Setup 6 / 7
; Compiler avec : ISCC installer\setup.iss  (ou lancer build.bat)
;
; L'installateur :
;   - installe le serveur et, en option, l'agent de synchronisation PC ;
;   - ajoute les raccourcis menu Démarrer / Bureau ;
;   - propose le démarrage automatique avec Windows ;
;   - crée une règle de pare-feu Windows pour le serveur (réseaux privés) ;
;   - arrête les processus CaudyClood avant une mise à jour ;
;   - laisse le choix, à la désinstallation, de conserver ou supprimer les photos.

#define MyAppName "CaudyClood"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "CaudyClood"
#define MyAppExeName "CaudyClood.exe"
#define MyAgentExeName "CaudyCloodAgent.exe"
#define MyAppId "{{8E1C5C7A-3F5B-4A62-9D5E-6B0C7D1A2F34}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppCopyright=Copyright (C) 2026 {#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
AllowNoIcons=yes
OutputDir=..\dist\installer
OutputBaseFilename=CaudyClood-Setup-{#MyAppVersion}
SetupIconFile=caudyclood.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
PrivilegesRequired=admin
; Les clés HKCU ne servent qu'au démarrage automatique de la session de
; l'utilisateur qui installe. L'installateur étant élevé, on assume ce choix.
UsedUserAreasWarning=no
MinVersion=10.0
UsePreviousAppDir=yes
UsePreviousTasks=yes
CloseApplications=no
RestartApplications=no
SetupLogging=yes
VersionInfoVersion=1.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} - sauvegarde de photos auto-hébergée
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCopyright=Copyright (C) 2026 {#MyAppPublisher}

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le Bureau"; GroupDescription: "Raccourcis :"; Flags: unchecked
Name: "agent"; Description: "Installer l'agent de synchronisation PC"; GroupDescription: "Composants :"; Flags: checkedonce
Name: "autostart"; Description: "Démarrer le serveur CaudyClood avec Windows"; GroupDescription: "Démarrage :"; Flags: unchecked
Name: "agentautostart"; Description: "Démarrer l'agent de synchronisation avec Windows"; GroupDescription: "Démarrage :"; Flags: unchecked
Name: "firewall"; Description: "Autoriser CaudyClood dans le pare-feu Windows (réseaux privés)"; GroupDescription: "Réseau :"; Flags: checkedonce

[Files]
Source: "..\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\{#MyAgentExeName}"; DestDir: "{app}"; Flags: ignoreversion; Tasks: agent
Source: "caudyclood.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme
Source: "..\desktop\README.md"; DestDir: "{app}\docs"; DestName: "Agent-PC.md"; Flags: ignoreversion; Tasks: agent

[InstallDelete]
; Si l'agent ou le raccourci Bureau ne sont plus sélectionnés lors d'une mise
; à jour, on retire les fichiers de l'installation précédente.
Type: files; Name: "{app}\{#MyAgentExeName}"; Tasks: not agent
Type: files; Name: "{app}\docs\Agent-PC.md"; Tasks: not agent
Type: files; Name: "{group}\Agent de synchronisation.lnk"; Tasks: not agent
Type: files; Name: "{autodesktop}\{#MyAppName}.lnk"; Tasks: not desktopicon

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "Serveur de sauvegarde de photos"
Name: "{group}\Agent de synchronisation"; Filename: "{app}\{#MyAgentExeName}"; Comment: "Surveille des dossiers et envoie les photos"; Tasks: agent
Name: "{group}\Documentation"; Filename: "{app}\README.md"; Tasks: not agent
Name: "{group}\Documentation (serveur et agent)"; Filename: "{app}\README.md"; Tasks: agent
Name: "{group}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; On supprime d'abord les anciennes entrées pour qu'une mise à jour sans la tâche
; « démarrage automatique » ne laisse pas un démarrage fantôme.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "CaudyClood"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "CaudyCloodAgent"; Flags: deletevalue

Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "CaudyClood"; ValueData: """{app}\{#MyAppExeName}"""; Tasks: autostart; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "CaudyCloodAgent"; ValueData: """{app}\{#MyAgentExeName}"""; Tasks: agentautostart and agent; Flags: uninsdeletevalue

[Run]
; Règle de pare-feu : on la remplace pour éviter les doublons lors d'une mise à jour.
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""CaudyClood"""; Flags: runhidden; Tasks: firewall
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""CaudyClood"" dir=in action=allow program=""{app}\{#MyAppExeName}"" enable=yes profile=private description=""CaudyClood - serveur de photos"""; Flags: runhidden; Tasks: firewall
; On lance les applications avec les droits de l'utilisateur (et non ceux de
; l'administrateur élevé) : les données serveur et les réglages de l'agent
; appartiennent ainsi à la bonne session.
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer CaudyClood"; Flags: nowait postinstall skipifsilent runasoriginaluser
Filename: "{app}\{#MyAgentExeName}"; Description: "Lancer l'agent de synchronisation"; Flags: nowait postinstall skipifsilent runasoriginaluser; Tasks: agent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#MyAgentExeName}"; Flags: runhidden; RunOnceId: "ArreterAgent"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "ArreterServeur"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""CaudyClood"""; Flags: runhidden; RunOnceId: "SupprimerPareFeu"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\docs"
Type: filesandordirs; Name: "{app}\logs"

[Code]
var
  RemoveUserData: Boolean;

{ Exécute un programme sans fenêtre. Le code de retour est ignoré : taskkill
  échoue normalement quand le processus n'est pas lancé. }
procedure RunHidden(const FileName, Params: String);
var
  ResultCode: Integer;
begin
  Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure StopCaudyCloodProcesses();
begin
  RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAgentExeName}');
  RunHidden(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}');
end;

function InitializeSetup(): Boolean;
begin
  { Windows 10+ et l'architecture sont déjà vérifiés par [Setup]. }
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { Avant de remplacer les exécutables, on ferme une éventuelle instance. }
  if CurStep = ssInstall then
    StopCaudyCloodProcesses();
end;

function InitializeUninstall(): Boolean;
var
  Response: Integer;
begin
  StopCaudyCloodProcesses();
  RemoveUserData := False;

  { En désinstallation silencieuse, on conserve toujours les données. }
  if UninstallSilent then
  begin
    Result := True;
    Exit;
  end;

  Response := MsgBox(
    'Voulez-vous aussi supprimer les photos, la base de données et les réglages de CaudyClood ?' + Chr(13) + Chr(10) +
    Chr(13) + Chr(10) +
    'Données du serveur : ' + ExpandConstant('{commonappdata}\CaudyClood') + Chr(13) + Chr(10) +
    'Réglages de l''agent : ' + ExpandConstant('{localappdata}\CaudyCloodAgent') + Chr(13) + Chr(10) +
    Chr(13) + Chr(10) +
    'Choisissez « Non » pour conserver vos photos (recommandé).' + Chr(13) + Chr(10) +
    'Si vous avez déplacé le dossier des photos, supprimez-le manuellement.',
    mbConfirmation, MB_YESNO or MB_DEFBUTTON2);

  RemoveUserData := (Response = IDYES);
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and RemoveUserData then
  begin
    DelTree(ExpandConstant('{commonappdata}\CaudyClood'), True, True, True);
    DelTree(ExpandConstant('{localappdata}\CaudyCloodAgent'), True, True, True);
  end;
end;
