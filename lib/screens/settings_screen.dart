import 'package:flutter/material.dart';

import '../config/app_config.dart';
import '../services/sync_engine.dart';

class SettingsScreen extends StatefulWidget {
  final SyncEngine engine;

  const SettingsScreen({super.key, required this.engine});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  bool _syncing = false;

  Future<void> _toggleDelete(bool value) async {
    if (value) {
      final confirm = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Supprimer les médias envoyés ?'),
          content: const Text(
            'Chaque photo ou vidéo sera supprimée de la pellicule du '
            'téléphone dès qu\'elle aura été reçue par le serveur. '
            'Les fichiers resteront accessibles 30 jours dans « Récemment '
            'supprimés ». Assurez-vous d\'avoir une sauvegarde.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Annuler'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Activer'),
            ),
          ],
        ),
      );
      if (confirm != true) return;
    }
    await widget.engine.setDeleteAfterUpload(value);
    if (mounted) setState(() {});
  }

  Future<void> _sync() async {
    setState(() => _syncing = true);
    await widget.engine.syncNow();
    if (mounted) setState(() => _syncing = false);
  }

  Future<void> _unpair() async {
    final confirm = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Déconnaître l\'appareil ?'),
        content: const Text(
          'Le jeton local et les données enregistrées sur ce téléphone '
          'seront supprimés. Les photos déjà envoyées restent sur le serveur.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Annuler'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Déconnaître'),
          ),
        ],
      ),
    );
    if (confirm == true) await widget.engine.unpair();
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return ListView(
      padding: const EdgeInsets.all(12),
      children: [
        FutureBuilder(
          future: widget.engine.fetchMe(),
          builder: (context, snapshot) {
            final me = snapshot.data;
            final server = me != null
                ? (me['server'] as Map?)?.cast<String, dynamic>() ?? {}
                : <String, dynamic>{};
            return Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        CircleAvatar(
                          backgroundColor: scheme.primaryContainer,
                          child: Icon(Icons.smartphone,
                              color: scheme.onPrimaryContainer),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                me?['name'] as String? ?? 'Appareil',
                                style: Theme.of(context).textTheme.titleMedium,
                              ),
                              Text(
                                'Serveur : ${server['name'] ?? AppConfig.appName} '
                                '${server['version'] ?? ''}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              Text(
                                '${me?['photo_count'] ?? '?'} photo(s) • '
                                '${me?['online'] == true ? 'en ligne' : 'hors ligne'}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            );
          },
        ),
        Card(
          child: Column(
            children: [
              SwitchListTile(
                secondary: const Icon(Icons.auto_mode),
                title: const Text('Synchronisation automatique'),
                subtitle: const Text(
                  'Envoie immédiatement les nouvelles photos détectées '
                  'dans la pellicule.',
                ),
                value: widget.engine.autoSync,
                onChanged: (value) async {
                  await widget.engine.setAutoSync(value);
                  setState(() {});
                },
              ),
              const Divider(height: 1),
              SwitchListTile(
                secondary: const Icon(Icons.photo_camera_front_outlined),
                title: const Text('Photos d\'abord'),
                subtitle: const Text(
                  'Envoie toutes les photos avant les vidéos.',
                ),
                value: widget.engine.photosFirst,
                onChanged: (value) async {
                  await widget.engine.setPhotosFirst(value);
                  setState(() {});
                },
              ),
              SwitchListTile(
                secondary: const Icon(Icons.flash_on_outlined),
                title: const Text('Transfert rapide'),
                subtitle: const Text(
                  'Empreinte calculée par le serveur : évite de relire '
                  'chaque fichier sur le téléphone.',
                ),
                value: widget.engine.fastUpload,
                onChanged: (value) async {
                  await widget.engine.setFastUpload(value);
                  setState(() {});
                },
              ),
              ListTile(
                leading: const Icon(Icons.account_tree_outlined),
                title: const Text('Envois simultanés'),
                subtitle: const Text(
                  'Comme Nextcloud : plusieurs fichiers envoyés en parallèle.',
                ),
                trailing: DropdownButton<int>(
                  value: widget.engine.concurrentUploads,
                  items: List.generate(
                    AppConfig.maxConcurrentUploads,
                    (index) => DropdownMenuItem<int>(
                      value: index + 1,
                      child: Text('${index + 1}'),
                    ),
                  ),
                  onChanged: (value) async {
                    if (value == null) return;
                    await widget.engine.setConcurrentUploads(value);
                    if (mounted) setState(() {});
                  },
                ),
              ),
              SwitchListTile(
                secondary: Icon(Icons.delete_forever_outlined,
                    color: Theme.of(context).colorScheme.error),
                title: Text('Supprimer après transfert',
                    style: TextStyle(
                        color: Theme.of(context).colorScheme.error)),
                subtitle: const Text(
                  'Efface la photo/vidéo du téléphone une fois envoyée. '
                  'Action irréversible.',
                ),
                value: widget.engine.deleteAfterUpload,
                onChanged: _toggleDelete,
              ),
              const Divider(height: 1),
              ListTile(
                leading: const Icon(Icons.sync),
                title: const Text('Synchroniser maintenant'),
                subtitle: const Text('Base photos + file d\'envoi'),
                trailing: _syncing
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : null,
                onTap: _syncing ? null : _sync,
              ),
            ],
          ),
        ),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    const Icon(Icons.dns_outlined),
                    const SizedBox(width: 12),
                    Text('Adresse active',
                        style: Theme.of(context).textTheme.titleMedium),
                  ],
                ),
                const SizedBox(height: 8),
                Text(widget.engine.baseUrl),
                if (widget.engine.endpoints.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Text('Adresses de secours',
                      style: Theme.of(context).textTheme.bodySmall),
                  ...widget.engine.endpoints.map(
                    (url) => Text('• $url',
                        style: Theme.of(context).textTheme.bodySmall),
                  ),
                ],
              ],
            ),
          ),
        ),
        Card(
          child: ListTile(
            leading: Icon(Icons.link_off, color: scheme.error),
            title: Text('Déconnaître cet appareil',
                style: TextStyle(color: scheme.error)),
            onTap: _unpair,
          ),
        ),
        const SizedBox(height: 12),
        Center(
          child: Text(
            'CaudyClood ${AppConfig.version} • photos hébergées chez vous',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      ],
    );
  }
}
