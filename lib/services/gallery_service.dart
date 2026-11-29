import 'dart:io';

import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:photo_gallery/photo_gallery.dart';

import '../config/app_config.dart';

/// Un média de la pellicule du téléphone.
class LocalMedia {
  final Medium medium;

  LocalMedia(this.medium);

  String get id => medium.id;
  String get name => medium.filename ?? 'IMG_${medium.id}';
  int get size => medium.size ?? 0;
  DateTime? get created => medium.creationDate;
  bool get isVideo => medium.mediumType == MediumType.video;
  String get mime =>
      medium.mimeType ?? (isVideo ? 'video/mp4' : 'image/jpeg');

  Future<File> getFile() => medium.getFile();
}

/// Accès à la galerie et réception des changements en temps réel
/// (PHPhotoLibraryChangeObserver sur iOS, ContentObserver MediaStore sur Android).
class GalleryService {
  Future<bool> ensurePermission() async {
    final photos = await Permission.photos.request();
    if (photos.isGranted) return true;
    if (Platform.isAndroid) {
      final storage = await Permission.storage.request();
      if (storage.isGranted) return true;
    }
    return false;
  }

  Stream<dynamic> get changes =>
      const EventChannel(AppConfig.galleryEventChannel).receiveBroadcastStream();

  Future<List<LocalMedia>> listRecent({
    int limit = AppConfig.maxGalleryItems,
  }) async {
    final imageAlbums = await PhotoGallery.listAlbums(
      mediumType: MediumType.image,
      newest: true,
    );
    final videoAlbums = await PhotoGallery.listAlbums(
      mediumType: MediumType.video,
      newest: true,
    );

    final seen = <String>{};
    final result = <LocalMedia>[];
    for (final album in [...imageAlbums, ...videoAlbums]) {
      final page = await album.listMedia(take: limit);
      for (final medium in page.items) {
        if (!seen.add(medium.id)) continue;
        result.add(LocalMedia(medium));
      }
      if (result.length >= limit) break;
    }

    result.sort((a, b) => (b.created?.millisecondsSinceEpoch ?? 0)
        .compareTo(a.created?.millisecondsSinceEpoch ?? 0));
    return result.take(limit).toList();
  }
}
