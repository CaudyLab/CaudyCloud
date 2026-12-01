import 'dart:async';
import 'dart:io';

import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite/sqflite.dart';

import '../config/app_config.dart';
import '../models/server_photo.dart';
import '../models/upload_item.dart';

/// Persistance locale : préférences d'appairage + miroir de la base photos
/// du serveur + file d'envoi (reprise après fermeture de l'application).
class StorageService {
  late final SharedPreferences _prefs;
  Database? _db;

  /// Les envois parallèles écrivent tous dans la même base : on sérialise les
  /// écritures pour éviter les conflits SQLITE_BUSY.
  Future<void> _lastWrite = Future.value();

  Future<T> _serialized<T>(Future<T> Function() action) async {
    final previous = _lastWrite;
    final completer = Completer<void>();
    _lastWrite = completer.future;
    await previous;
    try {
      return await action();
    } finally {
      if (!completer.isCompleted) completer.complete();
    }
  }

  Future<void> init() async {
    _prefs = await SharedPreferences.getInstance();
    await database();
  }

  Future<Database> database() async {
    if (_db != null) return _db!;
    final dir = await getApplicationDocumentsDirectory();
    final path = '${dir.path}${Platform.pathSeparator}caudyclood.db';
    _db = await openDatabase(
      path,
      version: 1,
      onCreate: (db, version) async {
        await db.execute('''
          CREATE TABLE photos (
            id INTEGER PRIMARY KEY,
            device_id INTEGER,
            device_name TEXT,
            filename TEXT,
            original_filename TEXT,
            sha256 TEXT,
            size INTEGER,
            mime TEXT,
            width INTEGER,
            height INTEGER,
            taken_at TEXT,
            uploaded_at TEXT,
            thumb_url TEXT,
            file_url TEXT,
            is_video INTEGER
          )
        ''');
        await db.execute('''
          CREATE TABLE uploads (
            id TEXT PRIMARY KEY,
            medium_id TEXT,
            filename TEXT,
            file_path TEXT,
            size INTEGER,
            mime TEXT,
            is_video INTEGER,
            sha256 TEXT,
            status TEXT,
            progress REAL,
            upload_id TEXT,
            received INTEGER,
            error TEXT,
            created_at TEXT
          )
        ''');
        await db.execute('''
          CREATE TABLE seen_media (
            medium_id TEXT PRIMARY KEY,
            sha256 TEXT,
            filename TEXT,
            synced_at TEXT
          )
        ''');
        await db.execute('CREATE INDEX idx_photos_sha ON photos(sha256)');
      },
    );
    return _db!;
  }

  // ---------- Préférences ----------

  String? get token => _prefs.getString(AppConfig.prefToken);
  String get serverUrl =>
      _prefs.getString(AppConfig.prefServerUrl) ?? AppConfig.defaultBaseUrl;
  List<String> get serverUrls => _prefs.getStringList(AppConfig.prefServerUrls) ?? [];
  String? get deviceName => _prefs.getString(AppConfig.prefDeviceName);
  bool get autoSync => _prefs.getBool(AppConfig.prefAutoSync) ?? true;
  DateTime? get lastSync =>
      DateTime.tryParse(_prefs.getString(AppConfig.prefLastSync) ?? '');

  bool get deleteAfterUpload =>
      _prefs.getBool(AppConfig.prefDeleteAfterUpload) ?? false;
  bool get photosFirst => _prefs.getBool(AppConfig.prefPhotosFirst) ?? true;
  bool get fastUpload => _prefs.getBool(AppConfig.prefFastUpload) ?? true;
  int get concurrentUploads =>
      _prefs.getInt(AppConfig.prefConcurrentUploads) ??
      AppConfig.defaultConcurrentUploads;

  Future<void> setPairing({
    required String token,
    required String serverUrl,
    List<String> serverUrls = const [],
    String? deviceName,
  }) async {
    await _prefs.setString(AppConfig.prefToken, token);
    await _prefs.setString(AppConfig.prefServerUrl, serverUrl);
    await _prefs.setStringList(AppConfig.prefServerUrls, serverUrls.toList());
    if (deviceName != null) {
      await _prefs.setString(AppConfig.prefDeviceName, deviceName);
    }
  }

  Future<void> setServerUrls(List<String> urls) =>
      _prefs.setStringList(AppConfig.prefServerUrls, urls);

  Future<void> setDeviceName(String name) =>
      _prefs.setString(AppConfig.prefDeviceName, name);

  Future<void> setAutoSync(bool enabled) =>
      _prefs.setBool(AppConfig.prefAutoSync, enabled);

  Future<void> setLastSync(DateTime time) =>
      _prefs.setString(AppConfig.prefLastSync, time.toIso8601String());

  Future<void> setDeleteAfterUpload(bool enabled) =>
      _prefs.setBool(AppConfig.prefDeleteAfterUpload, enabled);

  Future<void> setPhotosFirst(bool enabled) =>
      _prefs.setBool(AppConfig.prefPhotosFirst, enabled);

  Future<void> setFastUpload(bool enabled) =>
      _prefs.setBool(AppConfig.prefFastUpload, enabled);

  Future<void> setConcurrentUploads(int count) =>
      _prefs.setInt(AppConfig.prefConcurrentUploads, count);

  Future<void> unpair() async {
    await _prefs.remove(AppConfig.prefToken);
    await _prefs.remove(AppConfig.prefDeviceName);
    await _prefs.remove(AppConfig.prefServerUrls);
    final db = await database();
    await db.delete('photos');
    await db.delete('uploads');
    await db.delete('seen_media');
  }

  // ---------- Miroir de la base du serveur ----------

  Future<void> replacePhotos(List<ServerPhoto> photos) =>
      _serialized(() async {
        final db = await database();
        final batch = db.batch();
        batch.delete('photos');
        for (final photo in photos) {
          batch.insert('photos', photo.toMap());
        }
        await batch.commit(noResult: true);
      });

  Future<List<ServerPhoto>> photos() async {
    final db = await database();
    final rows = await db.query('photos', orderBy: 'uploaded_at DESC');
    return rows.map(ServerPhoto.fromMap).toList();
  }

  // ---------- File d'envoi ----------

  Future<void> saveUpload(UploadItem item) =>
      _serialized(() async {
        final db = await database();
        await db.insert(
          'uploads',
          item.toMap(),
          conflictAlgorithm: ConflictAlgorithm.replace,
        );
      });

  Future<List<UploadItem>> uploads() async {
    final db = await database();
    final rows = await db.query('uploads', orderBy: 'created_at ASC');
    return rows.map(UploadItem.fromMap).toList();
  }

  Future<void> deleteUpload(String id) => _serialized(() async {
        final db = await database();
        await db.delete('uploads', where: 'id = ?', whereArgs: [id]);
      });

  Future<void> clearFinishedUploads() async {
    final db = await database();
    await db.delete('uploads', where: 'status IN (?, ?, ?, ?)',
        whereArgs: [
          UploadStatus.done.name,
          UploadStatus.duplicate.name,
          UploadStatus.canceled.name,
          UploadStatus.error.name,
        ]);
  }

  // ---------- Médias déjà vus ----------

  Future<bool> isSeen(String mediumId) async {
    final db = await database();
    final rows = await db.query(
      'seen_media',
      columns: ['medium_id'],
      where: 'medium_id = ?',
      whereArgs: [mediumId],
      limit: 1,
    );
    return rows.isNotEmpty;
  }

  Future<void> markSeen(String mediumId, String sha256, String filename) =>
      _serialized(() async {
        final db = await database();
        await db.insert(
          'seen_media',
          {
            'medium_id': mediumId,
            'sha256': sha256,
            'filename': filename,
            'synced_at': DateTime.now().toIso8601String(),
          },
          conflictAlgorithm: ConflictAlgorithm.replace,
        );
      });
}
