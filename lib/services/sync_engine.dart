import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:photo_gallery/photo_gallery.dart';

import '../config/app_config.dart';
import '../models/server_photo.dart';
import '../models/upload_item.dart';
import 'api_client.dart';
import 'gallery_service.dart';
import 'storage_service.dart';

class SyncState {
  final bool running;
  final String message;
  final int pending;
  final int done;
  final int failed;
  final DateTime? lastSync;
  final String? error;

  const SyncState({
    this.running = false,
    this.message = 'Prêt',
    this.pending = 0,
    this.done = 0,
    this.failed = 0,
    this.lastSync,
    this.error,
  });

  SyncState copyWith({
    bool? running,
    String? message,
    int? pending,
    int? done,
    int? failed,
    DateTime? lastSync,
    Object? error = _sentinel,
  }) {
    return SyncState(
      running: running ?? this.running,
      message: message ?? this.message,
      pending: pending ?? this.pending,
      done: done ?? this.done,
      failed: failed ?? this.failed,
      lastSync: lastSync ?? this.lastSync,
      error: identical(error, _sentinel) ? this.error : error?.toString(),
    );
  }

  static const Object _sentinel = Object();
}

/// Orchestre la synchronisation complète :
///  - miroir local de la base photos du serveur ;
///  - détection temps réel des nouvelles photos/vidéos ;
///  - envoi par morceaux avec reprise et détection des doublons.
class SyncEngine {
  final StorageService storage;
  final GalleryService gallery;
  late final ApiClient api;

  final StreamController<SyncState> _stateController =
      StreamController<SyncState>.broadcast();
  StreamSubscription<dynamic>? _gallerySubscription;
  Timer? _pollTimer;
  Timer? _debounceTimer;

  SyncState _state = const SyncState();
  bool _running = false;
  bool _pending = false;
  bool _permissionGranted = false;
  final Set<String> _pendingChangedIds = <String>{};
  bool autoSync = true;
  bool deleteAfterUpload = false;
  bool photosFirst = true;
  bool fastUpload = true;
  int concurrentUploads = AppConfig.defaultConcurrentUploads;

  SyncEngine({required this.storage, required this.gallery});

  Stream<SyncState> get stateStream => _stateController.stream;
  SyncState get state => _state;
  bool get isPaired =>
      storage.token != null && storage.token!.isNotEmpty;
  String? get token => storage.token;
  String get baseUrl => storage.serverUrl;
  List<String> get endpoints => storage.serverUrls;

  Future<void> init() async {
    await storage.init();
    autoSync = storage.autoSync;
    deleteAfterUpload = storage.deleteAfterUpload;
    photosFirst = storage.photosFirst;
    fastUpload = storage.fastUpload;
    concurrentUploads = storage.concurrentUploads;
    api = ApiClient(
      baseUrl: storage.serverUrl,
      token: storage.token,
      endpoints: storage.serverUrls,
    );
    api.onBaseUsed = (base) {
      if (base != api.baseUrl) api.baseUrl = base;
    };

    _gallerySubscription = gallery.changes.listen(_onGalleryEvent);
    _pollTimer = Timer.periodic(AppConfig.syncInterval, (_) {
      if (autoSync && isPaired && !_running) syncNow();
    });

    final queues = await storage.uploads();
    _state = SyncState(
      lastSync: storage.lastSync,
      pending: queues.where((u) => !u.status.isFinished).length,
      done: queues.where((u) => u.status == UploadStatus.done).length,
      failed: queues.where((u) => u.status == UploadStatus.error).length,
      message: isPaired ? 'Prêt' : 'Appairage requis',
    );
    _emit();
  }

  Future<void> setAutoSync(bool enabled) async {
    autoSync = enabled;
    await storage.setAutoSync(enabled);
    _emit();
  }

  Future<void> setDeleteAfterUpload(bool enabled) async {
    deleteAfterUpload = enabled;
    await storage.setDeleteAfterUpload(enabled);
    _emit();
  }

  Future<void> setPhotosFirst(bool enabled) async {
    photosFirst = enabled;
    await storage.setPhotosFirst(enabled);
    _emit();
  }

  Future<void> setFastUpload(bool enabled) async {
    fastUpload = enabled;
    await storage.setFastUpload(enabled);
    _emit();
  }

  Future<void> setConcurrentUploads(int count) async {
    concurrentUploads = count.clamp(1, AppConfig.maxConcurrentUploads);
    await storage.setConcurrentUploads(concurrentUploads);
    _emit();
  }

  Future<void> pair(String serverUrl, String token) async {
    final base = serverUrl.trim().replaceAll(RegExp(r'/+$'), '');
    if (!base.startsWith('http://') && !base.startsWith('https://')) {
      throw ApiException('L\'adresse doit commencer par http:// ou https://');
    }
    api.baseUrl = base;
    api.token = token.trim();
    api.endpoints = const [];

    final me = await api.me();
    final endpoints = _endpointsFromMe(me);
    api.endpoints = endpoints;
    await storage.setPairing(
      token: api.token!,
      serverUrl: base,
      serverUrls: endpoints,
      deviceName: me['name'] as String?,
    );
    await syncNow();
  }

  Future<void> unpair() async {
    await storage.unpair();
    api.token = null;
    api.baseUrl = AppConfig.defaultBaseUrl;
    api.endpoints = const [];
    _permissionGranted = false;
    _state = const SyncState(message: 'Appairage requis');
    _emit();
  }

  Future<Map<String, dynamic>?> fetchMe() async {
    if (!isPaired) return null;
    try {
      return await api.me();
    } catch (_) {
      return null;
    }
  }

  Future<SyncState> syncNow({List<String>? changedIds}) async {
    if (!isPaired) {
      _set(message: 'Appairage requis');
      return _state;
    }
    if (_running) {
      _pending = true;
      if (changedIds != null) _pendingChangedIds.addAll(changedIds);
      return _state;
    }

    final targeted = changedIds != null && changedIds.isNotEmpty;
    _running = true;
    _set(running: true, message: 'Connexion au serveur…', error: null);
    try {
      final me = await api.me();
      await _learnFromMe(me);

      // Un changement ponctuel ne nécessite pas de retélécharger tout le miroir.
      if (!targeted) {
        _set(message: 'Synchronisation de la base photos…');
        await _pullServerPhotos();
      }

      if (autoSync && await _ensureGalleryPermission()) {
        _set(message: 'Recherche des nouvelles photos…');
        await _scanGallery(changedIds: targeted ? changedIds : null);
        final uploaded = await _processQueue();
        if (uploaded) {
          _set(message: 'Mise à jour du miroir…');
          await _pullServerPhotos();
        }
      }
      await storage.setLastSync(DateTime.now());
      _set(message: 'Synchronisé', running: false);
    } catch (e) {
      _set(message: 'Erreur de synchronisation', running: false, error: e);
    } finally {
      _running = false;
      await _refreshCounts();
    }

    if (_pending) {
      _pending = false;
      syncNow();
    }
    return _state;
  }

  void _onGalleryEvent(dynamic event) {
    if (event is List) {
      _pendingChangedIds.addAll(event.whereType<String>());
    }
    _scheduleSync();
  }

  void _scheduleSync() {
    if (!autoSync || !isPaired) return;
    _debounceTimer?.cancel();
    _debounceTimer = Timer(const Duration(seconds: 3), () {
      if (_running) {
        _pending = true;
        return;
      }
      final ids = _pendingChangedIds.toList();
      _pendingChangedIds.clear();
      syncNow(changedIds: ids.isEmpty ? null : ids);
    });
  }

  List<String> _endpointsFromMe(Map<String, dynamic> me) {
    final server = (me['server'] as Map?)?.cast<String, dynamic>() ?? {};
    final raw = server['endpoints'] as List? ?? [];
    return raw.map((e) => e.toString()).toList();
  }

  Future<void> _learnFromMe(Map<String, dynamic> me) async {
    final endpoints = _endpointsFromMe(me);
    if (endpoints.isNotEmpty) {
      api.endpoints = endpoints.take(AppConfig.maxEndpoints).toList();
      await storage.setServerUrls(api.endpoints);
    }
    final name = me['name'] as String?;
    if (name != null && name.isNotEmpty) await storage.setDeviceName(name);
  }

  Future<bool> _ensureGalleryPermission() async {
    if (_permissionGranted) return true;
    _permissionGranted = await gallery.ensurePermission();
    return _permissionGranted;
  }

  Future<void> _pullServerPhotos() async {
    final all = <ServerPhoto>[];
    for (var page = 1; page <= AppConfig.maxServerPages; page++) {
      final data = await api.photos(page: page, pageSize: 200);
      final items = (data['items'] as List?) ?? const [];
      for (final item in items) {
        if (item is Map) {
          all.add(ServerPhoto.fromJson(item.cast<String, dynamic>()));
        }
      }
      final pages = (data['pages'] as num?)?.toInt() ?? 1;
      if (page >= pages || items.isEmpty) break;
    }
    await storage.replacePhotos(all);
  }

  Future<void> _scanGallery({List<String>? changedIds}) async {
    // Ne jamais exporter/hasher les fichiers ici : cela forced le plugin iOS à
    // copier toutes les photos en mémoire dès qu'un changement est signalé.
    // Les fichiers ne sont ouverts que dans la file d'envoi, un par un.
    final media = changedIds == null
        ? await gallery.listRecent()
        : await gallery.mediaByIds(changedIds);
    final existing = <String, UploadItem>{
      for (final item in await storage.uploads()) item.mediumId: item,
    };

    for (final medium in media) {
      if (await storage.isSeen(medium.id)) continue;
      final previous = existing[medium.id];
      if (previous != null &&
          (previous.status == UploadStatus.uploading ||
              previous.status == UploadStatus.hashing ||
              previous.status == UploadStatus.queued)) {
        continue;
      }
      // La taille peut être inconnue (métadonnées indisponibles avec l'accès
      // complet) : elle sera calculée depuis le fichier exporté dans la file.
      await storage.saveUpload(UploadItem(
        mediumId: medium.id,
        filename: medium.name,
        filePath: '',
        size: medium.size,
        mime: medium.mime,
        isVideo: medium.isVideo,
      ));
    }
  }

  /// Traite la file avec plusieurs envois simultanés (principe Nextcloud).
  /// Retourne true si au moins un fichier a été envoyé.
  Future<bool> _processQueue() async {
    final items = (await storage.uploads())
        .where((item) => !item.status.isFinished)
        .toList();
    if (photosFirst) {
      // Les photos passent avant les vidéos, même si ces dernières ont été
      // ajoutées à la file en premier.
      items.sort((a, b) {
        final type = (a.isVideo ? 1 : 0).compareTo(b.isVideo ? 1 : 0);
        return type != 0 ? type : a.createdAt.compareTo(b.createdAt);
      });
    }
    if (items.isEmpty) return false;

    final workerCount = concurrentUploads.clamp(1, AppConfig.maxConcurrentUploads);
    final workers = List.generate(workerCount, (_) => <UploadItem>[]);
    for (var i = 0; i < items.length; i++) {
      workers[i % workerCount].add(items[i]);
    }

    final results = await Future.wait(workers.map((batch) async {
      var any = false;
      for (final item in batch) {
        if (await _uploadOne(item)) any = true;
      }
      return any;
    }));
    return results.any((value) => value);
  }

  /// Envoie un seul fichier. Chaque worker est séquentiel, mais plusieurs
  /// workers envoient des fichiers différents en parallèle.
  Future<bool> _uploadOne(UploadItem item) async {
    try {
      _set(message: 'Préparation de ${item.filename}…');
      final file = await _resolveFile(item);
      final size = item.size > 0 ? item.size : await file.length();
      item.size = size;

      // Mode rapide : le serveur recalcule toujours le SHA-256 à la
      // finalisation. On évite ainsi une lecture complète du fichier ici.
      if (!fastUpload &&
          item.sha256 == null &&
          size <= AppConfig.clientHashLimit) {
        item.status = UploadStatus.hashing;
        await storage.saveUpload(item);
        item.sha256 = await _hashFile(file);
      }

      _set(message: 'Envoi de ${item.filename}…');
      final init = await api.initUpload(
        filename: item.filename,
        size: size,
        sha256: item.sha256,
        mime: item.mime,
        chunkSize: api.preferredChunkSize,
      );

      if (init['duplicate'] == true) {
        await _markDuplicate(item, init['photo'] as Map?);
        return true;
      }

      final uploadId = init['upload_id'] as String;
      var received = (init['received'] as num?)?.toInt() ?? 0;
      final chunkSize =
          (init['chunk_size'] as num?)?.toInt() ?? api.preferredChunkSize;
      item.uploadId = uploadId;
      item.received = received;
      item.status = UploadStatus.uploading;
      item.error = null;
      await storage.saveUpload(item);

      var retries = 0;
      while (received < size) {
        final end = received + chunkSize > size ? size : received + chunkSize;
        final bytes = await _readRange(file, received, end);
        try {
          final result = await api.uploadChunk(
            uploadId: uploadId,
            offset: received,
            bytes: bytes,
          );
          received = (result['received'] as num?)?.toInt() ?? end;
          retries = 0;
        } on ApiException catch (e) {
          final detail = e.detail;
          if (e.statusCode == 409 &&
              detail is Map &&
              detail['received'] is num &&
              retries < 5) {
            received = (detail['received'] as num).toInt();
            item.received = received;
            await storage.saveUpload(item);
            retries++;
            continue;
          }
          rethrow;
        }
        item.received = received;
        item.progress = size == 0 ? 1 : received / size;
        await storage.saveUpload(item);
      }

      final completed = await api.completeUpload(uploadId, item.sha256);
      if (completed['duplicate'] == true) {
        await _markDuplicate(item, completed['photo'] as Map?);
      } else {
        item.status = UploadStatus.done;
        item.progress = 1;
        final photo = completed['photo'] as Map?;
        if (photo != null) {
          item.sha256 = photo['sha256'] as String? ?? item.sha256;
        }
        await storage.saveUpload(item);
        await _afterSuccess(item);
      }
      return true;
    } catch (e) {
      item.status = UploadStatus.error;
      item.error = e.toString();
      await storage.saveUpload(item);
      return false;
    }
  }

  /// Marque le média comme connu et, si l'option est activée, le supprime de
  /// la pellicule et de la file locale (le serveur a déjà sa copie).
  Future<void> _afterSuccess(UploadItem item) async {
    if (item.sha256 != null) {
      await storage.markSeen(item.mediumId, item.sha256!, item.filename);
    }
    if (!deleteAfterUpload) return;
    try {
      await gallery.deleteMedium(item.mediumId, isVideo: item.isVideo);
    } catch (_) {
      // Le média a peut-être déjà été supprimé : on nettoie quand même la file.
    }
    await storage.deleteUpload(item.id);
  }

  Future<void> _markDuplicate(UploadItem item, Map? photo) async {
    item.status = UploadStatus.duplicate;
    item.progress = 1;
    if (photo != null) {
      item.sha256 = photo['sha256'] as String? ?? item.sha256;
    }
    await storage.saveUpload(item);
    await _afterSuccess(item);
  }

  Future<File> _resolveFile(UploadItem item) async {
    if (item.filePath.isNotEmpty) {
      final cached = File(item.filePath);
      if (await cached.exists()) {
        try {
          await cached.length(); // vérifie que le fichier est lisible
          return cached;
        } catch (_) {
          // chemin périmé ou inaccessible : on retombe sur la galerie
        }
      }
    }

    // Vidéos : lire le fichier d'origine sans copier toute la vidéo dans le
    // cache de l'application (opération très coûteuse sur iOS).
    if (item.isVideo) {
      final directPath = await gallery.videoPath(item.mediumId);
      if (directPath != null && directPath.isNotEmpty) {
        final direct = File(directPath);
        try {
          if (await direct.exists()) {
            await direct.length();
            item.filePath = directPath;
            await storage.saveUpload(item);
            return direct;
          }
        } catch (_) {
          // iCloud ou chemin protégé : on utilisera getFile() ci-dessous.
        }
      }
    }

    final file = await PhotoGallery.getFile(
      mediumId: item.mediumId,
      mediumType: item.isVideo ? MediumType.video : MediumType.image,
    );
    item.filePath = file.path;
    await storage.saveUpload(item);
    return file;
  }

  Future<String> _hashFile(File file) async {
    Digest? digest;
    final sink = sha256.startChunkedConversion(
      _DigestSink((value) => digest = value),
    );
    await for (final chunk in file.openRead()) {
      sink.add(chunk);
    }
    sink.close();
    return digest?.toString() ?? sha256.convert(const <int>[]).toString();
  }

  Future<List<int>> _readRange(File file, int start, int end) async {
    final raf = await file.open(mode: FileMode.read);
    try {
      await raf.setPosition(start);
      final builder = BytesBuilder(copy: false);
      var remaining = end - start;
      while (remaining > 0) {
        final bytes = await raf.read(remaining > 64 * 1024 ? 64 * 1024 : remaining);
        if (bytes.isEmpty) break;
        builder.add(bytes);
        remaining -= bytes.length;
      }
      return builder.takeBytes();
    } finally {
      await raf.close();
    }
  }

  Future<void> retryUpload(String id) async {
    final items = await storage.uploads();
    final index = items.indexWhere((u) => u.id == id);
    if (index < 0) return;
    final item = items[index];
    item.status = UploadStatus.queued;
    item.received = 0;
    item.progress = 0;
    item.uploadId = null;
    item.error = null;
    await storage.saveUpload(item);
    await syncNow();
  }

  Future<void> cancelUpload(String id) async {
    final items = await storage.uploads();
    final index = items.indexWhere((u) => u.id == id);
    if (index < 0) return;
    final item = items[index];
    if (item.uploadId != null) {
      try {
        await api.deleteUpload(item.uploadId!);
      } catch (_) {
        // Le serveur nettoie de toute façon les envois inachevés après 24 h.
      }
    }
    item.status = UploadStatus.canceled;
    item.error = null;
    await storage.saveUpload(item);
    await _refreshCounts();
  }

  Future<void> refreshCounts() => _refreshCounts();

  Future<void> _refreshCounts() async {
    final items = await storage.uploads();
    _state = _state.copyWith(
      lastSync: storage.lastSync,
      pending: items.where((u) => !u.status.isFinished).length,
      done: items.where((u) => u.status == UploadStatus.done).length,
      failed: items.where((u) => u.status == UploadStatus.error).length,
    );
    _emit();
  }

  static const Object _noError = Object();

  void _set({
    bool? running,
    String? message,
    Object? error = _noError,
  }) {
    _state = _state.copyWith(running: running, message: message, error: error);
    _emit();
  }

  void _emit() {
    if (!_stateController.isClosed) _stateController.add(_state);
  }

  void dispose() {
    _pollTimer?.cancel();
    _debounceTimer?.cancel();
    _gallerySubscription?.cancel();
    _stateController.close();
    api.dispose();
  }
}

class _DigestSink implements Sink<Digest> {
  final void Function(Digest) onDigest;

  _DigestSink(this.onDigest);

  @override
  void add(Digest data) => onDigest(data);

  @override
  void close() {}
}
