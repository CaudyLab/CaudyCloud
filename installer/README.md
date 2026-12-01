# Installateur Windows

Ce dossier contient la fabrication des exécutables et de l'installateur
Windows de CaudyClood.

| Fichier | Rôle |
| --- | --- |
| `CaudyClood.spec` | Spécification PyInstaller du serveur (`dist\CaudyClood.exe`). |
| `CaudyCloodAgent.spec` | Spécification PyInstaller de l'agent PC (`dist\CaudyCloodAgent.exe`). |
| `setup.iss` | Script Inno Setup de l'installateur français. |
| `caudyclood.ico` | Icône utilisée par les exécutables, les raccourcis et l'installateur. |

## Prérequis

- Python 3.11 ou plus récent ;
- [Inno Setup 6.3+ ou 7](https://jrsoftware.org/isinfo.php) pour créer
  l'installateur (facultatif : les exécutables se construisent sans).

`build.bat` cherche `ISCC.exe` dans cet ordre :

1. variable d'environnement `INNO_SETUP` (chemin complet vers `ISCC.exe`) ;
2. `PATH` ;
3. `%ProgramFiles%\Inno Setup 7` puis `Inno Setup 6` ;
4. `%ProgramFiles(x86)%\Inno Setup 7` puis `Inno Setup 6` ;
5. `%LocalAppData%\Programs\Inno Setup 7` puis `Inno Setup 6`.

Exemple avec une installation dans un dossier particulier :

```bat
set INNO_SETUP=C:\Outils\Inno Setup 7\ISCC.exe
build.bat
```

## Construction

```bat
build.bat
```

ou, si les exécutables existent déjà :

```bat
"C:\Program Files\Inno Setup 7\ISCC.exe" installer\setup.iss
```

Résultat : `dist\installer\CaudyClood-Setup-1.0.0.exe`.

## Ce que fait l'installateur

- installe le serveur dans `%ProgramFiles%\CaudyClood` ;
- installe l'agent de synchronisation PC (tâche cochée par défaut) ;
- crée les raccourcis du menu Démarrer et, en option, du Bureau ;
- propose le démarrage automatique avec Windows, séparément pour le serveur
  et pour l'agent ;
- crée une règle de pare-feu Windows `CaudyClood` pour le serveur, limitée aux
  réseaux privés ;
- arrête les processus CaudyClood avant une mise à jour ;
- lance le serveur (et l'agent si installé) à la fin, avec les droits de
  l'utilisateur et non ceux de l'administrateur élevé.

## Données

| Élément | Emplacement |
| --- | --- |
| Photos, base SQLite, certificats, journaux du serveur | `%PROGRAMDATA%\CaudyClood` |
| Configuration, état et journal de l'agent | `%LOCALAPPDATA%\CaudyCloodAgent` |

Une mise à jour ne touche pas à ces dossiers.

## Désinstallation

La désinstallation interactive demande s'il faut aussi supprimer les photos,
la base et les réglages. La réponse par défaut est **Non** (on conserve les
photos). Une désinstallation silencieuse conserve toujours les données.

```bat
CaudyClood-Setup-1.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

Pour installer sans interaction dans un dossier précis :

```bat
CaudyClood-Setup-1.0.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR="D:\CaudyClood"
```

La règle de pare-feu et les entrées de démarrage automatique sont supprimées
avec l'application. Les données ne le sont que si vous l'avez demandé.
