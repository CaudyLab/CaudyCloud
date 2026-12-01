# Agent de synchronisation Windows

L'agent PC CaudyClood surveille un ou plusieurs dossiers et envoie
automatiquement les nouvelles photos et vidéos au serveur.

## Démarrage rapide

1. Sur le serveur, ouvrez **Paramètres → Appareils → Ajouter un appareil**.
2. Copiez le **jeton d'appareil** affiché (il ne sera plus visible ensuite).
3. Lancez `desktop\run_agent.bat` (ou `CaudyCloodAgent.exe` après installation).
4. Renseignez l'adresse du serveur, le jeton et les dossiers à surveiller.
5. Cochez **Démarrer avec Windows** si souhaité, puis **Enregistrer**.

L'icône CaudyClood apparaît dans la zone de notification. Son menu permet de
synchroniser immédiatement, mettre en pause, ouvrir le dossier ou modifier la
configuration.

## Ligne de commande

```bat
python desktop\sync_agent.py                 :: icône de notification
python desktop\sync_agent.py --no-tray       :: console
python desktop\sync_agent.py --once          :: une seule passe
python desktop\sync_agent.py --settings      :: fenêtre de configuration
python desktop\sync_agent.py --config D:\caudy\agent.json
```

## Configuration

Fichier : `%LOCALAPPDATA%\CaudyCloodAgent\config.json`

```json
{
  "server_url": "https://192.168.1.10:8443",
  "token": "jeton-fourni-par-le-serveur",
  "folders": ["C:\\Users\\Alice\\Pictures"],
  "interval_seconds": 30,
  "include_subfolders": true,
  "auto_start": true,
  "verify_tls": false,
  "paused": false
}
```

- `verify_tls` : laissez `false` avec le certificat auto-signé par défaut.
  Passez à `true` si le serveur utilise un certificat reconnu (Let's Encrypt).
- L'état des fichiers déjà envoyés est conservé dans `state.json`. Supprimez ce
  fichier pour forcer un nouvel envoi (les doublons restent détectés par le
  serveur grâce au SHA-256).
- Les journaux sont dans `%LOCALAPPDATA%\CaudyCloodAgent\agent.log`.

## Démarrage automatique

L'option **Démarrer avec Windows** ajoute une entrée dans
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. Pour la retirer, décochez
l'option dans la fenêtre de configuration.
