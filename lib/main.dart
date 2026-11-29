import 'dart:io';

import 'package:flutter/material.dart';

import 'screens/home_screen.dart';
import 'screens/pairing_screen.dart';
import 'services/gallery_service.dart';
import 'services/storage_service.dart';
import 'services/sync_engine.dart';

/// Le serveur CaudyClood utilise par défaut un certificat auto-signé.
/// On accepte les certificats non reconnus pour pouvoir joindre le PC
/// directement sur le réseau local (aucun service tiers, aucun certificat
/// public nécessaire). À n'utiliser que sur un réseau de confiance.
class _LocalServerHttpOverrides extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    final client = super.createHttpClient(context);
    client.badCertificateCallback =
        (X509Certificate cert, String host, int port) => true;
    return client;
  }
}

void main() {
  HttpOverrides.global = _LocalServerHttpOverrides();
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const CaudyCloodApp());
}

class CaudyCloodApp extends StatelessWidget {
  const CaudyCloodApp({super.key});

  @override
  Widget build(BuildContext context) {
    const seed = Color(0xFF0F766E);
    return MaterialApp(
      title: 'CaudyClood',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: seed),
      ),
      darkTheme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: seed,
          brightness: Brightness.dark,
        ),
      ),
      themeMode: ThemeMode.system,
      home: const AppBoot(),
    );
  }
}

class AppBoot extends StatefulWidget {
  const AppBoot({super.key});

  @override
  State<AppBoot> createState() => _AppBootState();
}

class _AppBootState extends State<AppBoot> {
  late final SyncEngine engine;
  bool _ready = false;

  @override
  void initState() {
    super.initState();
    engine = SyncEngine(
      storage: StorageService(),
      gallery: GalleryService(),
    );
    engine.init().then((_) {
      if (mounted) setState(() => _ready = true);
    });
  }

  @override
  void dispose() {
    engine.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (!_ready) {
      return const Scaffold(
        body: Center(child: CircularProgressIndicator()),
      );
    }
    return StreamBuilder(
      stream: engine.stateStream,
      initialData: engine.state,
      builder: (context, snapshot) {
        final state = snapshot.data;
        if (state != null && state.message == 'Appairage requis') {
          return PairingScreen(engine: engine);
        }
        if (!engine.isPaired) return PairingScreen(engine: engine);
        return HomeScreen(engine: engine);
      },
    );
  }
}
