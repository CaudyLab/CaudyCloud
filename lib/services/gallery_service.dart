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

/// Accès à la galerie et réception des changements en temps réel.
///
/// Sur iOS, l'observateur natif envoie la liste des identifiants modifiés.
/// Un événement vide signifie qu'un rescan complet est nécessaire.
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

  /// Supprime définitivement un média de la pellicule (option utilisateur).
  /// Chemin direct d'une vidéo, sans copie dans le cache de l'application.
  Future<String?> videoPath(String mediumId) =>
      PhotoGallery.getVideoPath(mediumId: mediumId);

  Future<void> deleteMedium(String mediumId, {bool isVideo = false}) =>
      PhotoGallery.deleteMedium(
        mediumId: mediumId,
        mediumType: isVideo ? MediumType.video : MediumType.image,
      );

  /// Ne récupère que les médias concernés par un changement signalé par iOS.
  Future<List<LocalMedia>> mediaByIds(List<String> ids) async {
    final result = <LocalMedia>[];
    for (final id in ids) {
      try {
        final medium = await PhotoGallery.getMedium(mediumId: id);
        result.add(LocalMedia(medium));
      } catch (_) {
        // Le média a pu être supprimé entre le signalement et la lecture.
      }
    }
    return result;
  }

  /// Liste des médias récents. On n'interroge que l'album « Tous » de chaque
  /// type (au lieu de tous les albums), ce qui évite les doublons et réduit
  /// fortement le travail à chaque synchronisation.
  Future<List<LocalMedia>> listRecent({
    int limit = AppConfig.maxGalleryItems,
  }) async {
    final result = <LocalMedia>[];
    for (final type in [MediumType.image, MediumType.video]) {
      final albums = await PhotoGallery.listAlbums(
        mediumType: type,
        newest: true,
      );
      if (albums.isEmpty) continue;
      final all = albums.firstWhere(
        (album) => album.id == '__ALL__',
        orElse: () => albums.first,
      );
      final page = await all.listMedia(take: limit);
      for (final medium in page.items) {
        result.add(LocalMedia(medium));
      }
    }

    final seen = <String>{};
    result.removeWhere((item) => !seen.add(item.id));
    result.sort((a, b) => (b.created?.millisecondsSinceEpoch ?? 0)
        .compareTo(a.created?.millisecondsSinceEpoch ?? 0));
    return result.take(limit).toList();
  }
}
