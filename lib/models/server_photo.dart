/// Une photo telle que renvoyée par `/api/device/photos` ou `/api/uploads/complete`.
class ServerPhoto {
  final int id;
  final int deviceId;
  final String deviceName;
  final String filename;
  final String? originalFilename;
  final String sha256;
  final int size;
  final String? mime;
  final int? width;
  final int? height;
  final DateTime? takenAt;
  final DateTime? uploadedAt;
  final String thumbUrl;
  final String fileUrl;
  final bool isVideo;

  const ServerPhoto({
    required this.id,
    required this.deviceId,
    required this.deviceName,
    required this.filename,
    this.originalFilename,
    required this.sha256,
    required this.size,
    this.mime,
    this.width,
    this.height,
    this.takenAt,
    this.uploadedAt,
    required this.thumbUrl,
    required this.fileUrl,
    this.isVideo = false,
  });

  factory ServerPhoto.fromJson(Map<String, dynamic> json) {
    final photoId = (json['id'] as num?)?.toInt() ?? 0;
    return ServerPhoto(
      id: photoId,
      deviceId: (json['device_id'] as num?)?.toInt() ?? 0,
      deviceName: (json['device_name'] as String?) ?? '',
      filename: (json['filename'] as String?) ?? '',
      originalFilename: json['original_filename'] as String?,
      sha256: (json['sha256'] as String?) ?? '',
      size: (json['size'] as num?)?.toInt() ?? 0,
      mime: json['mime'] as String?,
      width: (json['width'] as num?)?.toInt(),
      height: (json['height'] as num?)?.toInt(),
      takenAt: _parseDate(json['taken_at'] as String?),
      uploadedAt: _parseDate(json['uploaded_at'] as String?),
      thumbUrl: (json['thumb_url'] as String?) ?? '/api/photos/$photoId/thumb',
      fileUrl: (json['file_url'] as String?) ?? '/api/photos/$photoId/file',
      isVideo: json['is_video'] as bool? ?? false,
    );
  }

  static DateTime? _parseDate(String? value) {
    if (value == null || value.isEmpty) return null;
    return DateTime.tryParse(value);
  }

  Map<String, dynamic> toMap() => {
        'id': id,
        'device_id': deviceId,
        'device_name': deviceName,
        'filename': filename,
        'original_filename': originalFilename,
        'sha256': sha256,
        'size': size,
        'mime': mime,
        'width': width,
        'height': height,
        'taken_at': takenAt?.toIso8601String(),
        'uploaded_at': uploadedAt?.toIso8601String(),
        'thumb_url': thumbUrl,
        'file_url': fileUrl,
        'is_video': isVideo ? 1 : 0,
      };

  factory ServerPhoto.fromMap(Map<String, dynamic> map) => ServerPhoto(
        id: (map['id'] as num?)?.toInt() ?? 0,
        deviceId: (map['device_id'] as num?)?.toInt() ?? 0,
        deviceName: (map['device_name'] as String?) ?? '',
        filename: (map['filename'] as String?) ?? '',
        originalFilename: map['original_filename'] as String?,
        sha256: (map['sha256'] as String?) ?? '',
        size: (map['size'] as num?)?.toInt() ?? 0,
        mime: map['mime'] as String?,
        width: (map['width'] as num?)?.toInt(),
        height: (map['height'] as num?)?.toInt(),
        takenAt: _parseDate(map['taken_at'] as String?),
        uploadedAt: _parseDate(map['uploaded_at'] as String?),
        thumbUrl: (map['thumb_url'] as String?) ?? '/api/photos/${map['id']}/thumb',
        fileUrl: (map['file_url'] as String?) ?? '/api/photos/${map['id']}/file',
        isVideo: (map['is_video'] as num?)?.toInt() == 1,
      );
}
