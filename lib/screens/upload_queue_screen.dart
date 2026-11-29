import 'dart:async';

import 'package:flutter/material.dart';

import '../models/upload_item.dart';
import '../services/sync_engine.dart';

class UploadQueueScreen extends StatefulWidget {
  final SyncEngine engine;

  const UploadQueueScreen({super.key, required this.engine});

  @override
  State<UploadQueueScreen> createState() => _UploadQueueScreenState();
}

class _UploadQueueScreenState extends State<UploadQueueScreen> {
  List<UploadItem> _items = [];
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
    final items = await widget.engine.storage.uploads();
    if (mounted) {
      setState(() {
        _items = items;
        _loading = false;
      });
    }
  }

  IconData _icon(UploadStatus status) => switch (status) {
        UploadStatus.done => Icons.check_circle,
        UploadStatus.duplicate => Icons.copy_all,
        UploadStatus.error => Icons.error,
        UploadStatus.canceled => Icons.cancel,
        UploadStatus.uploading => Icons.cloud_upload,
        UploadStatus.hashing => Icons.fingerprint,
        UploadStatus.queued => Icons.schedule,
      };

  Color _color(UploadStatus status, ColorScheme scheme) => switch (status) {
        UploadStatus.done => Colors.green,
        UploadStatus.duplicate => Colors.blueGrey,
        UploadStatus.error => scheme.error,
        UploadStatus.canceled => scheme.outline,
        _ => scheme.primary,
      };

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    if (_loading) return const Center(child: CircularProgressIndicator());

    final pending = _items.where((i) => !i.status.isFinished).length;
    return Column(
      children: [
        Card(
          margin: const EdgeInsets.fromLTRB(12, 12, 12, 0),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Icon(Icons.cloud_sync, color: scheme.primary),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(
                    pending == 0
                        ? 'Tout est à jour'
                        : '$pending fichier(s) en attente d\'envoi',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                FilledButton.tonal(
                  onPressed: () => widget.engine.syncNow(),
                  child: const Text('Synchroniser'),
                ),
              ],
            ),
          ),
        ),
        Expanded(
          child: _items.isEmpty
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.inbox_outlined,
                          size: 64, color: scheme.outline),
                      const SizedBox(height: 12),
                      const Text('Aucun envoi enregistré.'),
                    ],
                  ),
                )
              : ListView.builder(
                  padding: const EdgeInsets.all(12),
                  itemCount: _items.length,
                  itemBuilder: (context, index) {
                    final item = _items[index];
                    final finished = item.status.isFinished;
                    return Card(
                      child: ListTile(
                        leading: Icon(_icon(item.status),
                            color: _color(item.status, scheme)),
                        title: Text(item.filename,
                            overflow: TextOverflow.ellipsis),
                        subtitle: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              item.error != null && item.error!.isNotEmpty
                                  ? '${item.status.label} : ${item.error}'
                                  : item.status.label,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                            if (!finished && item.status == UploadStatus.uploading)
                              LinearProgressIndicator(
                                value: item.progress.clamp(0.0, 1.0),
                              ),
                          ],
                        ),
                        trailing: finished
                            ? IconButton(
                                tooltip: 'Supprimer de l\'historique',
                                icon: const Icon(Icons.delete_outline),
                                onPressed: () async {
                                  await widget.engine.storage
                                      .deleteUpload(item.id);
                                  await widget.engine.refreshCounts();
                                  _load();
                                },
                              )
                            : PopupMenuButton<String>(
                                onSelected: (value) async {
                                  if (value == 'retry') {
                                    await widget.engine.retryUpload(item.id);
                                  } else {
                                    await widget.engine.cancelUpload(item.id);
                                  }
                                  _load();
                                },
                                itemBuilder: (_) => const [
                                  PopupMenuItem(
                                      value: 'retry',
                                      child: Text('Réessayer')),
                                  PopupMenuItem(
                                      value: 'cancel',
                                      child: Text('Annuler')),
                                ],
                              ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }
}
