/// Constantes partagées par le client mobile CaudyClood.
class AppConfig {
  static const appName = 'CaudyClood';
  static const version = '1.0.0';

  /// Valeurs par défaut du serveur (les mêmes que le serveur CaudyClood).
  static const defaultScheme = 'https';
  static const defaultPort = 8443;
  static const defaultBaseUrl = 'https://192.168.1.10:8443';

  /// Sur le LAN, de gros morceaux réduisent fortement le nombre de requêtes.
  static const chunkSize = 8 * 1024 * 1024;

  /// En 4G/WAN, on reste prudent (reprise plus fine en cas de coupure).
  static const remoteChunkSize = 2 * 1024 * 1024;

  /// Au-delà de cette taille, le hash est calculé par le serveur
  /// (comportement identique à la PWA officielle).
  static const clientHashLimit = 25 * 1024 * 1024;

  /// Les fichiers de cette taille sont lus en flux, jamais chargés en mémoire.
  static const hashBlockSize = 4 * 1024 * 1024;

  static const galleryEventChannel = 'com.caudylab.caudyclood/gallery_changes';
  static const requestTimeout = Duration(seconds: 25);
  static const syncInterval = Duration(seconds: 30);
  static const maxEndpoints = 10;

  /// Comme l'app iOS Nextcloud : plusieurs fichiers envoyés en parallèle.
  static const maxConcurrentUploads = 5;
  static const defaultConcurrentUploads = 5;
  static const maxGalleryItems = 200;
  static const maxServerPages = 100;

  static const prefToken = 'cc.deviceToken';
  static const prefServerUrl = 'cc.serverUrl';
  static const prefServerUrls = 'cc.serverUrls';
  static const prefDeviceName = 'cc.deviceName';
  static const prefAutoSync = 'cc.autoSync';
  static const prefLastSync = 'cc.lastSync';
  static const prefDeleteAfterUpload = 'cc.deleteAfterUpload';
  static const prefPhotosFirst = 'cc.photosFirst';
  static const prefFastUpload = 'cc.fastUpload';
  static const prefConcurrentUploads = 'cc.concurrentUploads';
}
