# CaudyClood Mobile (iOS + Android)

Dépôt : https://github.com/CaudyLab/CaudyCloud

Client Flutter natif pour le serveur auto-hébergé **CaudyClood**. Il utilise
exactement les routes `/api/device/*` et `/api/uploads/*` du serveur.

## Fonctionnalités

- **Appairage par QR code** affiché dans l'interface web du PC
  (`Paramètres → Appareils → QR / jeton`) ou par saisie manuelle de l'URL et du jeton.
- **Envoi en temps réel des nouvelles photos** : observateur natif de la
  pellicule (`PHPhotoLibraryChangeObserver` sur iOS, `ContentObserver` MediaStore
  sur Android), avec rattrapage périodique toutes les 30 s.
- **File d'envoi persistante** (SQLite) : reprise après coupure, envoi par
  morceaux avec reprise exacte (`offset`), doublons SHA-256 côté serveur,
  bascule automatique LAN ↔ Internet via `server.endpoints`.
- **Synchronisation de la base photos** : miroir local de `/api/device/photos`,
  miniatures et aperçu plein écran, rafraîchi à chaque synchronisation.
- **Certificat auto-signé** accepté pour joindre le PC sur le réseau local.

## Build Android (APK)

```powershell
flutter pub get
flutter build apk --release
```

Résultat : `build\app\outputs\flutter-apk\app-release.apk`.

## Build iOS (IPA) depuis Windows

Procédure du skill `creation-ipa-iphone` (ios-builder + GitHub Actions + MobAI) :

1. `builder auth github`
2. `builder init` (génère `.github/workflows/` et `builder.json`)
3. Dans `builder.json`, mettre :
   ```json
   "ios": { "path": "ios", "bundleId": "com.caudylab.caudyclood", "configuration": "Release" }
   ```
   puis `git add builder.json`, `git commit`, `git push`.
4. `builder ios build` → IPA dans `dist\`.
5. Installation (chemin absolu) :
   ```powershell
   builder mobai ping
   builder dev flutter --ipa "<chemin-absolu>\dist\<ipa>.ipa"
   ```
   Au prompt `Resign app` répondre **Yes**. Sur l'iPhone : activer le Mode
   développeur puis faire confiance au profil dans Réglages → Général →
   VPN et gestion de l'appareil.

## Configuration

- Bundle ID iOS / applicationId Android : `com.caudylab.caudyclood`
- `CFBundleName` : `CaudyClood` (sans underscore, exigence Apple)
- Version : `1.0.0+1`
- Adresse par défaut : `https://192.168.1.10:8443`
- Dépendances : `http`, `shared_preferences`, `sqflite`, `photo_gallery`
  (copie locale corrigée pour AGP 8 / Kotlin intégré), `permission_handler` 12,
  `mobile_scanner`, `crypto`, `path_provider`.

## Sécurité

Le jeton d'appareil est stocké dans `SharedPreferences`. Le serveur ne peut pas
le réafficher : en cas de perte, révoquez puis régénérez l'appareil depuis
l'interface web. N'utilisez l'acceptation des certificats auto-signés que sur
un réseau de confiance.
