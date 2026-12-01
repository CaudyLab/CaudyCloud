# Applications mobiles CaudyClood (iOS + Android)

Client Flutter natif pour le serveur CaudyClood. Il remplace la PWA par une vraie
application installable qui communique directement avec l'API du PC.

## Fonctionnalités

- **Appairage par QR code** affiché dans l'interface web du serveur
  (`Paramètres → Appareils → QR / jeton`) ou par saisie manuelle de l'URL et du jeton.
- **Envoi en temps réel des nouvelles photos** : un observateur natif surveille la
  pellicule (`PHPhotoLibraryChangeObserver` sur iOS, `ContentObserver` MediaStore sur
  Android) et déclenche une synchronisation dès qu'une photo ou vidéo est ajoutée.
  Un rattrapage périodique (30 s) couvre les cas où le système ne notifie pas.
- **File d'envoi persistante** dans une base SQLite locale : reprise après coupure,
  envoi par morceaux avec reprise exacte (`offset`), détection des doublons SHA-256
  côté serveur, bascule automatique entre les adresses LAN / Internet apprises du
  serveur (`/api/device/me` → `server.endpoints`).
- **Synchronisation de la base photos** : la liste complète des photos du serveur
  est téléchargée et stockée dans une table SQLite locale (`photos`), avec miniatures
  et aperçu plein écran. Le miroir est rafraîchi à chaque synchronisation et après
  chaque envoi.
- **Certificat auto-signé** : le client accepte les certificats non reconnus du
  serveur local (à n'utiliser que sur un réseau de confiance).

## Configuration

Les API utilisées sont exactement celles du serveur :

| Besoin | Route |
| --- | --- |
| Connexion / appairage | `GET /api/device/ping`, `GET /api/device/me` |
|doublon | `GET /api/device/photos/check?sha256=` |
| envoi | `POST /api/uploads/init`, `.../chunk?offset=`, `.../complete` |
| miroir photos | `GET /api/device/photos?page=&page_size=200` |

En-tête sur toutes les routes appareil : `Authorization: Bearer <jeton>`.

## Compilation

Depuis `CaudyClood/mobile_app/flutter_client` :

### Android (APK)

```powershell
flutter build apk --release
```

Résultat : `build\app\outputs\flutter-apk\app-release.apk`
(copier dans `dist\CaudyClood.apk` pour la distribution).

### iOS (IPA) — méthode Windows + ios-builder

La procédure complète est décrite dans le skill `creation-ipa-iphone`. En résumé :

1. **`builder.json`** est généré par `builder init` (ne pas le créer à la main).
   Vérifier ensuite qu'il contient bien :
   ```json
   "ios": { "path": "ios", "bundleId": "com.caudylab.caudyclood", "configuration": "Release" }
   ```
2. `CFBundleName` dans `ios/Runner/Info.plist` = `CaudyClood` (aucun underscore),
   avec `NSLocalNetworkUsageDescription`, `NSPhotoLibraryUsageDescription`,
   `NSCameraUsageDescription` et `NSAppTransportSecurity / NSAllowsArbitraryLoads`.
3. Le dépôt GitHub doit être **public** (runners macOS gratuits).
4. Commandes à taper **par l'utilisateur** (interactives, navigateur) :
   ```powershell
   builder auth github
   builder init
   builder ios build
   ```
5. IPA dans `.\dist\`. Installation avec MobAI (chemin **absolu**) :
   ```powershell
   builder mobai ping
   builder dev flutter --ipa "<chemin-absolu>\dist\<ipa>.ipa"
   ```
   Au prompt `Resign app` répondre **Yes**. Sur l'iPhone : activer le Mode
   développeur puis faire confiance au profil dans Réglages → Général →
   VPN et gestion de l'appareil.

## Identifiants

- Bundle ID iOS / applicationId Android : `com.caudylab.caudyclood`
- Version : `1.0.0+1`
- Dépendances principales : `http`, `shared_preferences`, `sqflite`,
  `photo_gallery` (copie locale corrigée pour AGP 8), `permission_handler` 12,
  `mobile_scanner`, `crypto`, `path_provider`.

## Sécurité

Le jeton d'appareil est stocké dans `SharedPreferences`. Le serveur ne peut pas le
réafficher : en cas de perte, révoquez puis régénérez l'appareil dans l'interface web.
