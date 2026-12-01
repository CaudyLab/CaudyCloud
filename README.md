# CaudyClood

Sauvegarde de photos auto-hébergée pour Windows, avec interface web d'administration
en français, application mobile installable (PWA) et agent de synchronisation pour PC.

Vos photos restent chez vous : le serveur tourne sur votre PC, les téléphones et les
autres ordinateurs envoient les fichiers directement sur votre réseau (ou via
Cloudflare Tunnel si vous l'activez). Aucun service tiers n'est requis.

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Architecture](#architecture)
- [Prérequis](#prérequis)
- [Installation et démarrage](#installation-et-démarrage)
- [Première connexion](#première-connexion)
- [Appairer un téléphone](#appairer-un-téléphone)
- [Utiliser la PWA](#utiliser-la-pwa)
- [Agent de synchronisation PC](#agent-de-synchronisation-pc)
- [Paramètres du serveur](#paramètres-du-serveur)
- [HTTPS et certificats](#https-et-certificats)
- [Accès depuis Internet](#accès-depuis-internet)
- [Stockage et données](#stockage-et-données)
- [Sécurité](#sécurité)
- [Tests](#tests)
- [Construction des exécutables](#construction-des-exécutables)
- [API](#api)
- [Dépannage](#dépannage)
- [Limitations connues](#limitations-connues)

---

## Fonctionnalités

### Serveur

- Comptes utilisateurs avec mots de passe hachés (bcrypt) et sessions JWT.
- Appairage d'appareils par QR code ou jeton, révocable à tout moment.
- Jeton d'appareil stocké uniquement sous forme de hachage SHA-256 : il n'est
  affiché qu'à la création ou lors d'une réinitialisation.
- Envoi par morceaux avec reprise après coupure et vérification SHA-256.
- Bascule automatique réseau local ↔ Internet (tunnel Cloudflare ou WAN), sans
  changer l'adresse dans la PWA.
- Détection des doublons par empreinte SHA-256, appareil par appareil.
- Classement automatique : `<racine>/<appareil>/<année>/<mois>/`.
- Date de prise de vue EXIF conservée (et appliquée à la date du fichier).
- Miniatures JPEG pour les images décodables.
- Quota de stockage optionnel par appareil.
- HTTPS avec certificat auto-signé, certificat personnalisé / Let's Encrypt,
  ou Cloudflare Tunnel.
- Ouverture de port UPnP automatique, avec solution manuelle documentée.
- Journal des événements (connexions, appareils, envois, paramètres).
- Interface d'administration responsive, thème clair / sombre.

### Application mobile (PWA)

- Appairage par QR code ou saisie manuelle.
- Sélection multiple de photos et vidéos.
- File d'envoi persistante (IndexedDB) : reprise après fermeture ou perte de réseau.
- Envoi automatique dès que la connexion revient ; un fichier lent ne bloque
  pas les suivants.
- Bascule automatique entre l'adresse locale et les adresses Internet apprises
  du serveur (tunnel Cloudflare, WAN).
- Calcul SHA-256 en flux, sans charger le fichier entier en mémoire ; les
  grosses vidéos ne sont pas hachées sur le téléphone (le serveur le fait).
- Les fichiers déjà présents sont ignorés (« Déjà présent »).
- Historique des photos synchronisées, miniatures, aperçu plein écran.
- État de la connexion et statistiques d'utilisation.
- Installable sur Android et iPhone (écran d'accueil).

### Agent PC

- Surveillance d'un ou plusieurs dossiers (avec sous-dossiers en option).
- Envoi automatique des nouvelles photos et vidéos.
- Icône dans la zone de notification, mise en pause, synchronisation immédiate.
- Démarrage automatique avec Windows.

---

## Architecture

```
CaudyClood/
├─ app/                  Serveur FastAPI + interface web d'administration
│  ├─ main.py            Application, routes HTML, point d'entrée
│  ├─ config.py          Configuration JSON et emplacements des données
│  ├─ database.py        SQLite + création du compte administrateur
│  ├─ auth.py            Authentification admin et appareils
│  ├─ models.py          Tables SQLAlchemy
│  ├─ routers/           API REST (auth, appareils, envois, photos, réglages…)
│  ├─ services/          Stockage, miniatures, EXIF, réseau, événements
│  ├─ templates/         Pages Jinja2 (connexion, tableau de bord, galerie…)
│  └─ static/            CSS, JavaScript et icônes de l'interface
├─ pwa/                  Application mobile (HTML/CSS/JS + service worker)
├─ desktop/              Agent de synchronisation Windows
├─ scripts/              Test de fumée et génération des icônes
├─ tests/                Tests automatisés pytest
├─ installer/            Spécifications PyInstaller et Inno Setup
├─ run.bat               Démarrage rapide (crée le venv si nécessaire)
└─ build.bat             Construction des exécutables et de l'installateur
```

Le serveur et l'interface utilisent **Python 3.11+**, **FastAPI**, **Uvicorn**,
**SQLAlchemy** et **SQLite**. Aucun Node.js n'est nécessaire.

---

## Prérequis

- Windows 10 ou 11 (le serveur fonctionne aussi sous Linux/macOS, mais les
  scripts `.bat`, la zone de notification et l'installateur ciblent Windows).
- Python 3.11 ou plus récent, avec le lanceur `py` (installateur officiel
  python.org, option « Add Python to PATH »).
- Un PC allumé pendant les envois, connecté au même réseau que les téléphones.
- Facultatif : [Inno Setup 6.3+ ou 7](https://jrsoftware.org/isinfo.php) pour
  créer l'installateur Windows. `build.bat` détecte automatiquement Inno Setup 7
  et 6, en installation machine ou utilisateur ; vous pouvez aussi définir la
  variable `INNO_SETUP` vers `ISCC.exe`.
- Facultatif : [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
  pour l'accès depuis Internet via Cloudflare Tunnel.

---

## Installation et démarrage

### Méthode rapide

1. Double-cliquez sur **`run.bat`**.
2. Au premier lancement, le script crée `.venv`, installe les dépendances puis
   démarre CaudyClood dans la zone de notification et ouvre le navigateur.
3. L'icône CaudyClood apparaît près de l'horloge. Son menu permet d'ouvrir
   l'interface, de redémarrer ou d'arrêter le serveur.

Pour lancer en console (utile pour voir les journaux) :

```bat
run.bat --no-tray
```

### Méthode manuelle

```powershell
cd C:\Users\djalal\Documents\li\CaudyClood
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m app.main --no-tray
```

Options de ligne de commande :

| Option | Effet |
| --- | --- |
| `--no-tray` | Démarre sans icône de notification (mode console). |
| `--open-browser` | Ouvre l'interface web au démarrage. |
| `--host 0.0.0.0` | Adresse d'écoute (remplace la configuration). |
| `--port 8443` | Port d'écoute (remplace la configuration). |

Au premier démarrage, Windows Firewall peut demander l'autorisation : acceptez
pour les **réseaux privés**. Le serveur écoute par défaut sur `0.0.0.0:8443`
en HTTPS avec un certificat auto-signé.

---

## Première connexion

- Adresse locale : `https://127.0.0.1:8443`
- Adresse réseau : `https://<IP-du-PC>:8443` (affichée dans le tableau de bord)
- Identifiant : **`admin`**
- Mot de passe : **`admin`**

> **Changez immédiatement le mot de passe** dans **Paramètres → Sécurité**.
> Le serveur affiche un avertissement au premier démarrage pour le rappeler.

Pour définir un autre mot de passe initial avant la toute première création de
la base :

```powershell
$env:CAUDYCLOUD_ADMIN_PASSWORD = "un-mot-de-passe-solide"
python -m app.main --no-tray
```

Le mot de passe n'est utilisé qu'à la création du compte ; le modifier ensuite
se fait dans l'interface.

Comme le certificat est auto-signé, le navigateur affiche un avertissement de
sécurité. Acceptez l'exception (« Avancé » → « Continuer vers… ») ou installez
un certificat de confiance (voir [HTTPS et certificats](#https-et-certificats)).

---

## Appairer un téléphone

1. Sur le PC, ouvrez **Paramètres → Appareils → Ajouter un appareil**.
2. Donnez un nom à l'appareil (ex. « Téléphone d'Alice »). Le dossier de
   destination est dérivé du nom et peut être modifié.
3. Cliquez sur **QR / jeton** : un QR code et un jeton sont affichés.
   **Le jeton en clair n'est visible qu'à ce moment.**
4. Scannez le QR code avec l'appareil photo du téléphone, ou ouvrez l'adresse
   PWA affichée puis saisissez le jeton.
5. La PWA se connecte automatiquement et mémorise le jeton dans le navigateur.

L'URL d'appairage ressemble à :

```
https://192.168.1.10:8443/pwa/#pair=<jeton>
```

Le jeton est transmis dans le fragment d'URL, jamais envoyé au serveur dans
l'historique HTTP, puis effacé de la barre d'adresse après connexion.

Pour installer la PWA : ouvrez `/pwa/` dans le navigateur du téléphone, puis
**Android** : menu Chrome → « Installer l'application » ; **iPhone** : Safari →
Partager → « Sur l'écran d'accueil ».

En cas de perte ou de vol, révoquez l'appareil dans **Paramètres → Appareils →
Révoquer**. Le jeton devient immédiatement inutilisable. **QR / jeton** permet
aussi de générer un nouveau jeton pour un appareil existant.

---

## Utiliser la PWA

Ouvrez `https://<IP-du-PC>:8443/pwa/` sur le téléphone.

- **Envoyer** : « Choisir dans la galerie » ouvre le sélecteur de photos.
  Sélectionnez plusieurs fichiers ; ils sont ajoutés à la file d'envoi.
- **File d'envoi** : chaque fichier affiche sa progression, puis « Envoyé » ou
  « Déjà présent » si son empreinte SHA-256 existe déjà pour cet appareil.
- **Hors ligne** : les fichiers en attente sont conservés dans IndexedDB et
  repris automatiquement au retour du réseau ou à la réouverture de l'app.
- **Historique** : liste des photos déjà sur le serveur, avec miniatures et
  aperçu plein écran. Les fichiers sont récupérés avec le jeton de l'appareil.
- **Réglages** : test de connexion, synchronisation manuelle, thème, version,
  déconnexion de l'appareil. L'adresse active et les **adresses de secours**
  apprises du serveur sont affichées.

### Passage Wi-Fi ↔ Internet sans intervention

La PWA interroge `/api/device/me` : le serveur lui transmet toutes ses adresses
joignables (`server.endpoints`, réseau local puis tunnel Cloudflare/WAN). Elle
les mémorise et essaie la suivante dès que l'adresse courante ne répond plus.
Ainsi, si vous quittez le Wi-Fi pour la 4G/5G, le même jeton et la même file
d'envoi continuent via le tunnel. Au retour sur le Wi-Fi, l'adresse locale est
de nouveau préférée.

Pour que la bascule fonctionne hors du réseau local, activez **Paramètres →
Général → Tunnel Cloudflare** (ou la redirection de port) avant d'appairer le
téléphone, puis laissez la PWA se reconnecter : elle apprend les nouvelles
adresses automatiquement. Le tunnel est surveillé par un chien de garde qui
relance `cloudflared` si le processus enfant s'arrête.

La PWA ne peut pas parcourir toute la pellicule en arrière-plan : les
navigateurs mobiles imposent une sélection explicite. Sur les navigateurs
compatibles (File System Access API, surtout Chrome/Edge sur ordinateur), le
réglage « Surveiller un dossier » permet d'ajouter automatiquement les nouvelles
photos d'un dossier choisi.

---

## Agent de synchronisation PC

L'agent envoie automatiquement les photos d'un dossier Windows vers le serveur.

### Démarrage rapide

1. Créez un appareil dédié dans **Paramètres → Appareils** et copiez son jeton.
2. Lancez `desktop\run_agent.bat` (ou `CaudyCloodAgent.exe` après installation).
3. Renseignez l'adresse du serveur, le jeton et les dossiers à surveiller.
4. Cochez éventuellement **Démarrer avec Windows**, puis **Enregistrer**.

L'icône de l'agent permet de synchroniser immédiatement, mettre en pause,
ouvrir le dossier ou modifier la configuration.

### Ligne de commande

```bat
python desktop\sync_agent.py                 :: icône de notification
python desktop\sync_agent.py --no-tray       :: console
python desktop\sync_agent.py --once          :: une seule passe
python desktop\sync_agent.py --settings      :: fenêtre de configuration
python desktop\sync_agent.py --config D:\caudy\agent.json
```

Configuration : `%LOCALAPPDATA%\CaudyCloodAgent\config.json`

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
  fichier pour forcer un nouvel envoi (le serveur détecte quand même les
  doublons par SHA-256).
- Journaux : `%LOCALAPPDATA%\CaudyCloodAgent\agent.log`.
- Démarrage automatique : entrée dans
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.

---

## Paramètres du serveur

L'interface **Paramètres** comporte cinq onglets.

### Général

| Réglage | Description |
| --- | --- |
| Nom du serveur | Nom affiché dans l'interface et la PWA. |
| Port | Port d'écoute (8443 par défaut). |
| Adresse d'écoute | `0.0.0.0` pour tout le réseau, `127.0.0.1` pour le local seul. |
| Quota par appareil (Go) | `0` = illimité. |
| Dossier racine des photos | Destination des fichiers reçus. |
| Ouvrir l'interface au démarrage | Ouvre le navigateur avec le serveur. |
| HTTPS / certificat | Voir [HTTPS et certificats](#https-et-certificats). |
| UPnP | Ouverture automatique du port sur la box. |
| Cloudflare Tunnel | Accès depuis Internet via `cloudflared`. |

Les changements de port, d'adresse, de HTTPS ou de tunnel redémarrent le serveur
automatiquement (quelques secondes d'interruption).

### Appareils

Création, renommage, changement de dossier, quota individuel, génération de QR
code et de jeton, révocation, réactivation et suppression. Chaque appareil a
son propre dossier et son propre quota.

### Utilisateurs

Création de comptes administrateurs supplémentaires, changement de mot de passe
et suppression. Le dernier administrateur ne peut pas être supprimé.

### Sécurité

- Changement du mot de passe du compte connecté.
- État du certificat (mode, expiration, empreinte).
- Recommandations : mot de passe fort, HTTPS, révocation des appareils inutilisés.

### Journal

Derniers événements du serveur (connexions, appareils, envois, doublons,
paramètres), avec niveau et catégorie.

---

## HTTPS et certificats

Trois modes sont disponibles dans **Paramètres → Général**.

### 1. Auto-signé (par défaut)

CaudyClood génère automatiquement un certificat dans
`<données>\certs\server.crt` et sa clé. Il chiffre le trafic, mais les
navigateurs affichent un avertissement tant qu'il n'est pas approuvé.

Pour l'installer sur un téléphone : ouvrez le certificat sur l'appareil et
ajoutez-le aux autorités de confiance (varie selon Android/iOS). Sinon, acceptez
simplement l'avertissement dans le navigateur.

### 2. Certificat personnalisé / Let's Encrypt

Renseignez les chemins du certificat (`.pem`/`.crt`) et de la clé privée
(`.pem`/`.key`). Utile avec un certificat Let's Encrypt obtenu via un nom de
domaine, ou un certificat d'entreprise.

### 3. Cloudflare Tunnel

Activez le tunnel et fournissez soit un jeton de tunnel nommé, soit un nom
d'hôte public. `cloudflared` doit être installé et accessible dans le `PATH`
(l'application le cherche aussi dans ses emplacements d'installation usuels).
Cloudflare fournit alors un certificat valide et l'accès depuis Internet sans
redirection de port. Le processus est relancé automatiquement en cas d'arrêt,
et son URL publique est transmise à la PWA pour la bascule hors réseau local.

> L'installation d'une PWA (service worker) exige un contexte sécurisé. HTTPS
> auto-signé fonctionne après acceptation de l'exception sur la plupart des
> navigateurs, mais un certificat reconnu ou Cloudflare est plus fiable.

---

## Accès depuis Internet

### Option A — UPnP (automatique)

Activez **Ouvrir automatiquement le port via UPnP**. CaudyClood découvre la
passerelle UPnP du réseau (SSDP/SOAP, sans dépendance externe) et crée la
redirection. Le port externe peut être imposé (0 = même port que le serveur).

L'état est affiché dans **Paramètres → Général → État du serveur** et dans le
tableau de bord. Si aucune passerelle n'est détectée, utilisez l'option B.

### Option B — Redirection manuelle

1. Notez l'adresse IP locale du PC (tableau de bord) et le port (8443).
2. Dans l'interface de votre box, créez une redirection de port :
   `TCP <port externe> → <IP locale du PC>:8443`.
3. Autorisez Python/CaudyClood dans Windows Firewall (réseaux privés).
4. Testez depuis l'extérieur avec `https://<IP-publique>:<port>`.

Pour une adresse stable, utilisez un DNS dynamique ou Cloudflare Tunnel.

### Option C — Cloudflare Tunnel

Recommandé si vous ne voulez pas exposer directement votre IP. Voir
[HTTPS et certificats](#https-et-certificats).

> N'exposez jamais le serveur en HTTP simple sur Internet. Utilisez HTTPS, un
> mot de passe fort et des jetons d'appareil dédiés.

---

## Stockage et données

### Emplacements

| Élément | Emplacement par défaut |
| --- | --- |
| Données du serveur | `%PROGRAMDATA%\CaudyClood` |
| Configuration | `%PROGRAMDATA%\CaudyClood\config.json` |
| Base SQLite | `%PROGRAMDATA%\CaudyClood\caudyclood.db` |
| Certificats | `%PROGRAMDATA%\CaudyClood\certs\` |
| Envois en cours | `%PROGRAMDATA%\CaudyClood\uploads\` |
| Miniatures | `%PROGRAMDATA%\CaudyClood\thumbnails\` |
| Clé JWT | `%PROGRAMDATA%\CaudyClood\jwt.key` |
| Photos | `%PROGRAMDATA%\CaudyClood\photos\` (modifiable) |
| Agent PC | `%LOCALAPPDATA%\CaudyCloodAgent\` |

Pour déplacer toutes les données (tests, clé USB, autre disque), définissez la
variable d'environnement `CAUDYCLOUD_DATA` avant le démarrage :

```powershell
$env:CAUDYCLOUD_DATA = "D:\CaudyClood"
python -m app.main --no-tray
```

### Classement des photos

```
<racine>/
└─ Téléphone_Alice/
   ├─ 2025/
   │  ├─ 07/
   │  │  ├─ IMG_1234.jpg
   │  │  └─ IMG_1234_1.jpg   (nom déjà utilisé)
   │  └─ 08/
   └─ 2026/
      └─ 01/
```

Le dossier de l'appareil est dérivé de son nom (caractères interdits remplacés)
et peut être personnalisé. L'année et le mois proviennent de la date EXIF de
prise de vue ; à défaut, de la date du fichier reçu.

### Sauvegarde

Copiez le dossier racine des photos **et** le dossier de données
(`config.json`, `caudyclood.db`, `jwt.key`, `certs/`). Sans `jwt.key`, les
sessions existantes sont invalidées ; sans la base, les comptes, appareils et
métadonnées sont perdus (les fichiers restent lisibles).

Les miniatures sont régénérables : elles peuvent être supprimées sans perte.

---

## Sécurité

- Changez le mot de passe `admin` par défaut dès la première connexion.
- Utilisez HTTPS partout, surtout hors du réseau local.
- Un jeton d'appareil donne accès aux envois et aux photos de cet appareil :
  traitez-le comme un mot de passe.
- Les jetons ne sont stockés que hachés (SHA-256) ; le serveur ne peut pas les
  réafficher. En cas de perte, révoquez puis régénérez.
- Révoquez immédiatement un appareil perdu ou revendu.
- Limitez l'accès réseau : réseau Wi-Fi de confiance, pare-feu Windows, pas de
  redirection de port inutile.
- Le serveur ne chiffre pas les fichiers au repos. Utilisez BitLocker ou un
  disque chiffré si nécessaire.
- Les journaux peuvent contenir des noms d'appareils et de fichiers ; protégez
  le dossier de données.

---

## Tests

### Tests unitaires et d'intégration

```powershell
python -m pytest -q
```

La suite couvre l'authentification, les appareils et jetons, les envois par
morceaux, les doublons par appareil, les dates EXIF, les miniatures, la galerie,
les filtres, les paramètres, les utilisateurs et les pages web. Les tests
utilisent une base temporaire (`CAUDYCLOUD_DATA` + `CAUDYCLOUD_TESTING=1`) et
ne touchent pas vos données réelles.

### Test de fumée réel (HTTP et HTTPS)

```powershell
python scripts/smoke_test.py
```

Ce script démarre le **vrai serveur** dans un dossier temporaire, puis vérifie
de bout en bout :

- santé, connexion administrateur, session ;
- création d'appareil, QR code, URL d'appairage ;
- envoi par morceaux, finalisation, date EXIF, miniature ;
- détection de doublon et classement `<appareil>/<année>/<mois>` ;
- galerie, téléchargement du fichier et de la miniature, tableau de bord ;
- pages françaises, PWA et manifeste ;
- révocation d'appareil et rejet du jeton.

Chaque protocole (HTTP puis HTTPS) exécute 47 vérifications.

---

## Construction des exécutables

```bat
build.bat
```

Le script :

1. crée le `.venv` si nécessaire et installe `requirements-build.txt` ;
2. génère les icônes (`scripts/make_icons.py`) ;
3. construit `dist\CaudyClood.exe` (serveur) avec PyInstaller ;
4. construit `dist\CaudyCloodAgent.exe` (agent PC) ;
5. compile `installer\setup.iss` avec Inno Setup 7 ou 6.3+ s'il est installé,
   sinon indique où récupérer les exécutables.

Résultats :

```
dist\CaudyClood.exe
dist\CaudyCloodAgent.exe
dist\installer\CaudyClood-Setup-1.0.0.exe   (si Inno Setup est présent)
```

L'installateur (français) propose :

- le serveur CaudyClood et, en option, l'agent de synchronisation PC ;
- les raccourcis menu Démarrer et, en option, Bureau ;
- le démarrage automatique avec Windows, séparément pour le serveur et l'agent ;
- une règle de pare-feu Windows pour le serveur, limitée aux réseaux privés ;
- l'arrêt automatique des processus avant une mise à jour ;
- à la désinstallation, le choix de conserver (par défaut) ou supprimer les
  photos, la base et les réglages.

Les données restent dans `%PROGRAMDATA%\CaudyClood` (serveur) et
`%LOCALAPPDATA%\CaudyCloodAgent` (agent) : une mise à jour ne les touche pas.
Une désinstallation silencieuse (`/VERYSILENT`) conserve toujours les données.

Installation silencieuse dans un dossier précis :

```bat
CaudyClood-Setup-1.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="D:\CaudyClood"
```

---

## API

Documentation interactive : `https://127.0.0.1:8443/api/docs`

Principaux points d'entrée :

| Méthode | Chemin | Rôle |
| --- | --- | --- |
| `POST` | `/api/auth/login` | Connexion administrateur (cookie de session). |
| `GET` | `/api/auth/me` | Utilisateur connecté. |
| `POST` | `/api/auth/change-password` | Changement de mot de passe. |
| `GET` | `/api/dashboard` | Données du tableau de bord. |
| `GET` | `/api/devices` | Liste des appareils. |
| `POST` | `/api/devices` | Création d'un appareil + jeton + QR. |
| `PATCH` | `/api/devices/{id}` | Renommage, dossier, quota. |
| `POST` | `/api/devices/{id}/reset-token` | Nouveau jeton. |
| `POST` | `/api/devices/{id}/revoke` | Révocation. |
| `GET` | `/api/photos` | Galerie paginée et filtrée. |
| `GET` | `/api/photos/{id}/file` | Fichier original. |
| `GET` | `/api/photos/{id}/thumb` | Miniature. |
| `DELETE` | `/api/photos/{id}` | Suppression. |
| `POST` | `/api/uploads/init` | Début d'envoi (ou doublon). |
| `POST` | `/api/uploads/{id}/chunk?offset=` | Morceau binaire. |
| `POST` | `/api/uploads/{id}/complete` | Finalisation et vérification SHA-256. |
| `GET` | `/api/settings` | Configuration (jeton Cloudflare masqué). |
| `PATCH` | `/api/settings` | Modification, redémarrage si nécessaire. |
| `GET` | `/api/events` | Journal. |
| `GET` | `/api/health` | Santé du serveur (public). |

Les routes `/api/device/*` et `/api/uploads/*` attendent un en-tête
`Authorization: Bearer <jeton>`.

---

## Dépannage

| Problème | Solution |
| --- | --- |
| « Impossible de démarrer le serveur » | Le port est probablement utilisé. Changez-le dans la configuration ou avec `--port`. |
| Le téléphone ne joint pas le PC | Vérifiez le même Wi-Fi, l'adresse IP, le pare-feu Windows (réseaux privés) et l'isolation des clients sur la box. Hors du Wi-Fi, activez le tunnel Cloudflare et laissez la PWA actualiser ses adresses de secours (Réglages). |
| La PWA reste sur l'ancienne adresse IP | Ouvrez **Réglages → Test de connexion** : elle réapprend `server.endpoints` depuis `/api/device/me`. Vérifiez que le tunnel est actif. |
| Avertissement de certificat | Normal avec un certificat auto-signé. Acceptez l'exception ou utilisez un certificat reconnu / Cloudflare. |
| La PWA ne s'installe pas | Le service worker exige HTTPS. Acceptez le certificat, utilisez un certificat valide ou Cloudflare Tunnel. |
| UPnP indisponible | La box ne propose pas UPnP ou l'isolation est active. Créez une redirection de port manuelle. |
| `cloudflared` introuvable | Installez cloudflared et ajoutez-le au `PATH`, ou utilisez une redirection de port. |
| Un fichier est ignoré comme doublon | Son SHA-256 existe déjà pour cet appareil. C'est normal ; le même fichier peut être envoyé par un autre appareil. |
| Les photos ne sont pas dans le bon mois | Vérifiez la date EXIF du fichier. À défaut, la date de réception est utilisée. |
| Mot de passe admin oublié | Arrêtez le serveur, sauvegardez la base, puis supprimez le compte via SQLite ou recréez une base. En dernier recours, renommez `caudyclood.db` (les fichiers restent intacts, les comptes et appareils sont perdus). |
| Les journaux sont illisibles dans la console | Lancez avec `run.bat --no-tray` et vérifiez l'encodage du terminal, ou consultez **Paramètres → Journal**. |

---

## Limitations connues

- La PWA ne peut pas synchroniser silencieusement toute la pellicule : une
  sélection explicite est nécessaire (contrainte des navigateurs mobiles).
- L'agent PC surveille des dossiers, pas la pellicule d'un téléphone.
- Les vidéos sont acceptées, mais les miniatures ne sont générées que pour les
  images décodables (pas de transcodage vidéo).
- Les formats image non décodables par Pillow (certains HEIC sans plugin) sont
  conservés sans miniature ni dimensions.
- Le serveur est prévu pour un usage personnel ou familial ; il n'existe pas
  encore de partage entre utilisateurs ni de quotas globaux.
- L'installation d'une PWA sur iPhone nécessite Safari et un contexte HTTPS
  considéré comme sûr par iOS.
