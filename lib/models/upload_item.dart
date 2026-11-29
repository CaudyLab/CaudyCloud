enum UploadStatus {
  queued,
  hashing,
  uploading,
  done,
  duplicate,
  error,
  canceled;

  String get label => switch (this) {
        UploadStatus.queued => 'En attente',
        UploadStatus.hashing => 'Empreinte…',
        UploadStatus.uploading => 'Envoi',
        UploadStatus.done => 'Envoyé',
        UploadStatus.duplicate => 'Déjà présent',
        UploadStatus.error => 'Erreur',
        UploadStatus.canceled => 'Annulé',
      };

  bool get isFinished => this == UploadStatus.done ||
      this == UploadStatus.duplicate ||
      this == UploadStatus.canceled;

  static UploadStatus fromString(String? value) =>
      UploadStatus.values.firstWhere(
        (s) => s.name == value,
        orElse: () => UploadStatus.queued,
      );
}

/// Un fichier de la galerie en attente d'envoi (file d'envoi persistante).
class UploadItem {
  String id;
  final String mediumId;
  final String filename;
  String filePath;
  int size;
  final String mime;
  final bool isVideo;
  String? sha256;
  UploadStatus status;
  double progress;
  String? uploadId;
  int received;
  String? error;
  final DateTime createdAt;

  UploadItem({
    String? id,
    required this.mediumId,
    required this.filename,
    required this.filePath,
    required this.size,
    this.mime = 'application/octet-stream',
    this.isVideo = false,
    this.sha256,
    this.status = UploadStatus.queued,
    this.progress = 0,
    this.uploadId,
    this.received = 0,
    this.error,
    DateTime? createdAt,
  })  : id = id ?? DateTime.now().microsecondsSinceEpoch.toString(),
        createdAt = createdAt ?? DateTime.now();

  Map<String, dynamic> toMap() => {
        'id': id,
        'medium_id': mediumId,
        'filename': filename,
        'file_path': filePath,
        'size': size,
        'mime': mime,
        'is_video': isVideo ? 1 : 0,
        'sha256': sha256,
        'status': status.name,
        'progress': progress,
        'upload_id': uploadId,
        'received': received,
        'error': error,
        'created_at': createdAt.toIso8601String(),
      };

  factory UploadItem.fromMap(Map<String, dynamic> map) => UploadItem(
        id: map['id'] as String?,
        mediumId: (map['medium_id'] as String?) ?? '',
        filename: (map['filename'] as String?) ?? '',
        filePath: (map['file_path'] as String?) ?? '',
        size: (map['size'] as num?)?.toInt() ?? 0,
        mime: (map['mime'] as String?) ?? 'application/octet-stream',
        isVideo: (map['is_video'] as num?)?.toInt() == 1,
        sha256: map['sha256'] as String?,
        status: UploadStatus.fromString(map['status'] as String?),
        progress: (map['progress'] as num?)?.toDouble() ?? 0,
        uploadId: map['upload_id'] as String?,
        received: (map['received'] as num?)?.toInt() ?? 0,
        error: map['error'] as String?,
        createdAt: DateTime.tryParse((map['created_at'] as String?) ?? '') ??
            DateTime.now(),
      );
}
