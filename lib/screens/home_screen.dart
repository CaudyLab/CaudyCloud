import 'package:flutter/material.dart';

import '../services/sync_engine.dart';
import 'server_photos_screen.dart';
import 'settings_screen.dart';
import 'upload_queue_screen.dart';

class HomeScreen extends StatefulWidget {
  final SyncEngine engine;

  const HomeScreen({super.key, required this.engine});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _index = 0;

  @override
  void initState() {
    super.initState();
    widget.engine.syncNow();
  }

  @override
  Widget build(BuildContext context) {
    return StreamBuilder(
      stream: widget.engine.stateStream,
      initialData: widget.engine.state,
      builder: (context, snapshot) {
        final state = snapshot.data;
        final error = state?.error;
        return Scaffold(
          appBar: AppBar(
            title: const Text('CaudyClood'),
            actions: [
              IconButton(
                tooltip: 'Synchroniser maintenant',
                icon: state?.running == true
                    ? const SizedBox(
                        width: 20,
                        height: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync),
                onPressed: state?.running == true
                    ? null
                    : () => widget.engine.syncNow(),
              ),
            ],
          ),
          body: Column(
            children: [
              if (error != null && error.isNotEmpty)
                Material(
                  color: Theme.of(context).colorScheme.errorContainer,
                  child: ListTile(
                    leading: Icon(Icons.warning_amber_rounded,
                        color: Theme.of(context).colorScheme.onErrorContainer),
                    title: Text(
                      error,
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.onErrorContainer,
                        fontSize: 13,
                      ),
                    ),
                  ),
                ),
              Expanded(
                child: IndexedStack(
                  index: _index,
                  children: [
                    ServerPhotosScreen(engine: widget.engine),
                    UploadQueueScreen(engine: widget.engine),
                    SettingsScreen(engine: widget.engine),
                  ],
                ),
              ),
            ],
          ),
          bottomNavigationBar: NavigationBar(
            selectedIndex: _index,
            onDestinationSelected: (index) => setState(() => _index = index),
            destinations: const [
              NavigationDestination(
                icon: Icon(Icons.photo_library_outlined),
                selectedIcon: Icon(Icons.photo_library),
                label: 'Serveur',
              ),
              NavigationDestination(
                icon: Icon(Icons.cloud_upload_outlined),
                selectedIcon: Icon(Icons.cloud_upload),
                label: 'Envois',
              ),
              NavigationDestination(
                icon: Icon(Icons.settings_outlined),
                selectedIcon: Icon(Icons.settings),
                label: 'Réglages',
              ),
            ],
          ),
        );
      },
    );
  }
}
