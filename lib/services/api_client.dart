import 'dart:convert';

import 'package:http/http.dart' as http;

import '../config/app_config.dart';
import '../models/server_photo.dart';

class ApiException implements Exception {
  final String message;
  final int? statusCode;
  final Object? detail;

  ApiException(this.message, {this.statusCode, this.detail});

  @override
  String toString() => message;
}

/// Client des routes `/api/device/*` et `/api/uploads/*` du serveur CaudyClood.
///
/// Essaie successivement l'adresse active puis les adresses de secours apprises
/// de `/api/device/me` (Wi-Fi → 4G → tunnel Cloudflare), exactement comme la PWA.
class ApiClient {
  final http.Client _client = http.Client();
  String baseUrl;
  String? token;
  List<String> endpoints = [];
  void Function(String base)? onBaseUsed;

  ApiClient({
    required this.baseUrl,
    this.token,
    this.endpoints = const [],
    this.onBaseUsed,
  });

  void dispose() => _client.close();

  /// Adresse locale : on peut envoyer des morceaux de 8 Mo sans risque.
  bool get isLan {
    final host = Uri.tryParse(candidates.isEmpty ? baseUrl : candidates.first)?.host
        .toLowerCase() ?? '';
    return host == 'localhost' ||
        host == '::1' ||
        host.startsWith('127.') ||
        host.startsWith('10.') ||
        host.startsWith('192.168.') ||
        host.startsWith('169.254.') ||
        RegExp(r'^172\.(1[6-9]|2\d|3[01])\.').hasMatch(host);
  }

  int get preferredChunkSize =>
      isLan ? AppConfig.chunkSize : AppConfig.remoteChunkSize;

  List<String> get candidates {
    final seen = <String>{};
    final result = <String>[];
    for (final raw in [baseUrl, ...endpoints]) {
      final base = raw.trim().replaceAll(RegExp(r'/+$'), '');
      if (base.isEmpty || !seen.add(base)) continue;
      result.add(base);
      if (result.length >= AppConfig.maxEndpoints) break;
    }
    return result;
  }

  Map<String, String> get _headers => {
        'Accept': 'application/json',
        if (token != null && token!.isNotEmpty)
          'Authorization': 'Bearer $token',
      };

  Uri _uri(String base, String path) =>
      Uri.parse('$base${path.startsWith('/') ? path : '/$path'}');

  Future<http.Response> _send(
    Future<http.Response> Function(String base) build,
  ) async {
    Object? lastError;
    for (final base in candidates) {
      try {
        final response = await build(base).timeout(AppConfig.requestTimeout);
        if (response.statusCode >= 500) {
          lastError = ApiException(
            'Erreur serveur (${response.statusCode}) sur $base',
            statusCode: response.statusCode,
          );
          continue;
        }
        onBaseUsed?.call(base);
        return response;
      } catch (e) {
        lastError = e;
      }
    }
    if (lastError is ApiException) throw lastError;
    throw ApiException('Serveur injoignable : $lastError');
  }

  Future<dynamic> _json(String method, String path, {Object? body}) async {
    final response = await _send((base) {
      final uri = _uri(base, path);
      final headers = <String, String>{..._headers};
      String? encoded;
      if (body != null) {
        headers['Content-Type'] = 'application/json';
        encoded = jsonEncode(body);
      }
      switch (method) {
        case 'POST':
          return _client.post(uri, headers: headers, body: encoded);
        case 'PATCH':
          return _client.patch(uri, headers: headers, body: encoded);
        case 'DELETE':
          return _client.delete(uri, headers: headers);
        default:
          return _client.get(uri, headers: headers);
      }
    });
    return _decode(response);
  }

  dynamic _decode(http.Response response) {
    dynamic data;
    if (response.body.isNotEmpty) {
      try {
        data = jsonDecode(response.body);
      } catch (_) {
        data = response.body;
      }
    }
    if (response.statusCode >= 400) {
      Object? detail;
      String message = 'Erreur ${response.statusCode}';
      if (data is Map) {
        detail = data['detail'];
        if (detail is String) {
          message = detail;
        } else if (detail is Map && detail['message'] is String) {
          message = detail['message'] as String;
        }
      } else if (data is String && data.isNotEmpty) {
        message = data;
      }
      throw ApiException(message,
          statusCode: response.statusCode, detail: detail);
    }
    return data;
  }

  Future<Map<String, dynamic>> ping() async =>
      (await _json('GET', '/api/device/ping') as Map).cast<String, dynamic>();

  Future<Map<String, dynamic>> me() async =>
      (await _json('GET', '/api/device/me') as Map).cast<String, dynamic>();

  Future<bool> checkHash(String sha256) async {
    final data = await _json(
          'GET',
          '/api/device/photos/check?sha256=${Uri.encodeComponent(sha256)}',
        ) as Map;
    return data['exists'] as bool? ?? false;
  }

  Future<Map<String, dynamic>> initUpload({
    required String filename,
    required int size,
    String? sha256,
    String? mime,
    int chunkSize = AppConfig.chunkSize,
  }) async {
    final body = <String, dynamic>{
      'filename': filename,
      'size': size,
      'chunk_size': chunkSize,
    };
    if (sha256 != null) body['sha256'] = sha256;
    if (mime != null) body['mime'] = mime;
    final data = await _json('POST', '/api/uploads/init', body: body) as Map;
    return data.cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> uploadStatus(String uploadId) async {
    final data = await _json(
          'GET',
          '/api/uploads/${Uri.encodeComponent(uploadId)}',
        ) as Map;
    return data.cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> uploadChunk({
    required String uploadId,
    required int offset,
    required List<int> bytes,
  }) async {
    final response = await _send((base) async {
      final uri = _uri(
        base,
        '/api/uploads/${Uri.encodeComponent(uploadId)}/chunk?offset=$offset',
      );
      final headers = <String, String>{
        ..._headers,
        'Content-Type': 'application/octet-stream',
      };
      final request = http.StreamedRequest('POST', uri);
      request.headers.addAll(headers);
      request.contentLength = bytes.length;
      request.sink.add(bytes);
      request.sink.close();
      final streamed = await _client.send(request);
      return http.Response.fromStream(streamed);
    });
    return (_decode(response) as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> completeUpload(
    String uploadId,
    String? sha256,
  ) async {
    final body = <String, dynamic>{};
    if (sha256 != null) body['sha256'] = sha256;
    final data = await _json(
      'POST',
      '/api/uploads/${Uri.encodeComponent(uploadId)}/complete',
      body: body,
    ) as Map;
    return data.cast<String, dynamic>();
  }

  Future<void> deleteUpload(String uploadId) async {
    await _json('DELETE', '/api/uploads/${Uri.encodeComponent(uploadId)}');
  }

  Future<List<dynamic>> pendingUploads() async =>
      (await _json('GET', '/api/uploads/pending') as List?) ?? [];

  Future<Map<String, dynamic>> photos({
    int page = 1,
    int pageSize = 200,
    String? query,
    String? media,
  }) async {
    final params = <String, String>{
      'page': '$page',
      'page_size': '$pageSize',
    };
    if (query != null && query.isNotEmpty) params['q'] = query;
    if (media != null) params['media'] = media;
    final uri = Uri.parse('/api/device/photos').replace(queryParameters: params);
    final data = await _json('GET', uri.toString()) as Map;
    return data.cast<String, dynamic>();
  }

  /// URL absolue d'une miniature ou d'un fichier, avec le jeton d'appareil.
  String absoluteUrl(String relativePath) {
    final base = candidates.isNotEmpty ? candidates.first : baseUrl;
    return '$base${relativePath.startsWith('/') ? relativePath : '/$relativePath'}';
  }

  String thumbUrl(ServerPhoto photo) => absoluteUrl(photo.thumbUrl);
  String fileUrl(ServerPhoto photo) => absoluteUrl(photo.fileUrl);
}
