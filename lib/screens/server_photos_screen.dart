import 'dart:async';

import 'package:flutter/material.dart';

import '../models/server_photo.dart';
import '../services/sync_engine.dart';

/// Miroir local de la base de données photos du serveur / PC.
class ServerPhotosScreen extends StatefulWidget {
  final SyncEngine engine;

  const ServerPhotosScreen({super.key, required this.engine});

  @override
  State<ServerPhotosScreen> createState() => _ServerPhotosScreenState();
}

class _ServerPhotosScreenState extends State<ServerPhotosScreen> {
  List<ServerPhoto> _photos = [];
  bool _loading = true;
  StreamSubscription? _subscription;

  @override
  void initState() {
    super.initState();
    _load();
    _subscription = widget.engine.stateStream.listen((state) {
      if (!state.running) {
        _load();
      }
    });
  }

  @override
  void dispose() {
    _subscription?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    final photos = await widget.engine.storage.photos();
    if (mounted) {
      setState(() {
        _photos = photos;
        _loading = false;
      });
    }
  }

  Map<String, String> get _headers => {
        'Authorization': 'Bearer ${widget.engine.token ?? ''}',
      };

  void _open(ServerPhoto photo) {
    showDialog(
      context: context,
      builder: (context) => Dialog.fullscreen(
        child: Column(
          children: [
            AppBar(
              title: Text(photo.filename,
                  overflow: TextOverflow.ellipsis),
              leading: IconButton(
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.pop(context),
              ),
            ),
            Expanded(
              child: photo.isVideo
                  ? Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.video_file, size: 72),
                          const SizedBox(height: 12),
                          Text('Vidéo : ${photo.filename}'),
                          TextButton(
                            onPressed: () => Navigator.pop(context),
                            child: const Text('Fermer'),
                          ),
                        ],
                      ),
                    )
                  : InteractiveViewer(
                      child: Image.network(
                        widget.engine.api.fileUrl(photo),
                        headers: _headers,
                        fit: BoxFit.contain,
                        errorBuilder: (_, _, _) => const Center(
                          child: Icon(Icons.broken_image, size: 64),
                        ),
                      ),
                    ),
            ),
            Padding(
              padding: const EdgeInsets.all(16),
              child: Text(
                '${photo.deviceName} • ${photo.size ~/ 1024} Ko'
                '${photo.takenAt == null ? '' : ' • ${photo.takenAt!.toLocal().toString().split('.').first}'}',
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_photos.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.photo_outlined,
                size: 64, color: Theme.of(context).colorScheme.outline),
            const SizedBox(height: 12),
            const Text('Aucune photo sur le serveur pour cet appareil.'),
            const SizedBox(height: 6),
            Text(
              'Les nouvelles photos de la pellicule seront envoyées automatiquement.',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      );
    }

    return GridView.builder(
      padding: const EdgeInsets.all(8),
      itemCount: _photos.length,
      gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 3,
        crossAxisSpacing: 6,
        mainAxisSpacing: 6,
      ),
      itemBuilder: (context, index) {
        final photo = _photos[index];
        return GestureDetector(
          onTap: () => _open(photo),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: Stack(
              fit: StackFit.expand,
              children: [
                Image.network(
                  widget.engine.api.thumbUrl(photo),
                  headers: _headers,
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => Container(
                    color: Theme.of(context).colorScheme.surfaceContainerHighest,
                    child: Icon(
                      photo.isVideo ? Icons.videocam : Icons.image,
                      color: Theme.of(context).colorScheme.outline,
                    ),
                  ),
                ),
                if (photo.isVideo)
                  const Positioned(
                    right: 6,
                    bottom: 6,
                    child: Icon(Icons.play_circle_fill,
                        color: Colors.white, size: 24),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
