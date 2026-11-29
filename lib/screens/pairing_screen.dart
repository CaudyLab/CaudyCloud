import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import 'home_screen.dart';
import '../services/sync_engine.dart';

/// Première connexion : on scanne le QR code affiché par le serveur
/// (Paramètres → Appareils → QR / jeton) ou on saisit l'URL et le jeton.
class PairingScreen extends StatefulWidget {
  final SyncEngine engine;

  const PairingScreen({super.key, required this.engine});

  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  final _serverController = TextEditingController(
    text: 'https://192.168.1.10:8443',
  );
  final _tokenController = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _serverController.dispose();
    _tokenController.dispose();
    super.dispose();
  }

  Future<void> _scanQr() async {
    final value = await Navigator.of(context).push<String>(
      MaterialPageRoute(builder: (_) => const QrScannerScreen()),
    );
    if (value == null || value.isEmpty) return;
    _applyPairingText(value);
  }

  void _applyPairingText(String value) {
    var token = value.trim();
    Uri? uri;
    try {
      uri = Uri.parse(value);
    } catch (_) {}
    final scheme = uri?.scheme ?? '';
    final host = uri?.host ?? '';
    if (uri != null && scheme.isNotEmpty && host.isNotEmpty) {
      final port = uri.hasPort ? ':${uri.port}' : '';
      setState(() => _serverController.text = '$scheme://$host$port');
      final fragment = uri.fragment;
      final parts = Uri.splitQueryString(
        fragment.contains('?') ? fragment.split('?').last : fragment,
      );
      token = parts['pair'] ?? parts['token'] ?? token;
    } else {
      final match = RegExp(r'(?:#|\?)(?:pair|token)=([^&\s]+)').firstMatch(value);
      if (match != null) token = Uri.decodeComponent(match.group(1)!);
    }
    setState(() => _tokenController.text = token);
  }

  Future<void> _connect() async {
    if (_tokenController.text.trim().isEmpty) {
      setState(() => _error = 'Saisissez le jeton ou scannez le QR code.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.engine.pair(
        _serverController.text,
        _tokenController.text,
      );
      if (mounted && widget.engine.isPaired) {
        Navigator.of(context).pushReplacement(
          MaterialPageRoute(builder: (_) => HomeScreen(engine: widget.engine)),
        );
      }
    } catch (e) {
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 460),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Icon(Icons.photo_library_rounded,
                      size: 72, color: theme.colorScheme.primary),
                  const SizedBox(height: 12),
                  Text(
                    'CaudyClood',
                    textAlign: TextAlign.center,
                    style: theme.textTheme.headlineMedium
                        ?.copyWith(fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Sauvegarde automatique de vos photos sur votre PC',
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodyMedium
                        ?.copyWith(color: theme.colorScheme.onSurfaceVariant),
                  ),
                  const SizedBox(height: 32),
                  TextField(
                    controller: _serverController,
                    enabled: !_busy,
                    keyboardType: TextInputType.url,
                    decoration: const InputDecoration(
                      labelText: 'Adresse du serveur',
                      hintText: 'https://192.168.1.10:8443',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.dns_outlined),
                    ),
                  ),
                  const SizedBox(height: 16),
                  TextField(
                    controller: _tokenController,
                    enabled: !_busy,
                    decoration: const InputDecoration(
                      labelText: 'Jeton de l\'appareil',
                      hintText: 'Collez le jeton ou scannez le QR code',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.key_outlined),
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: theme.colorScheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(
                        _error!,
                        style: TextStyle(color: theme.colorScheme.onErrorContainer),
                      ),
                    ),
                  ],
                  const SizedBox(height: 22),
                  FilledButton.icon(
                    onPressed: _busy ? null : _scanQr,
                    icon: const Icon(Icons.qr_code_scanner),
                    label: const Text('Scanner le QR code'),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: _busy ? null : _connect,
                    icon: _busy
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.link),
                    label: Text(_busy ? 'Connexion…' : 'Connecter'),
                  ),
                  const SizedBox(height: 20),
                  Text(
                    'Créez un appareil dans l\'interface web du PC : '
                    'Paramètres → Appareils → Ajouter un appareil → QR / jeton.',
                    textAlign: TextAlign.center,
                    style: theme.textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class QrScannerScreen extends StatefulWidget {
  const QrScannerScreen({super.key});

  @override
  State<QrScannerScreen> createState() => _QrScannerScreenState();
}

class _QrScannerScreenState extends State<QrScannerScreen> {
  bool _done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Scanner le QR code')),
      body: MobileScanner(
        onDetect: (result) {
          final value = result.barcodes.isEmpty ? null : result.barcodes.first.rawValue;
          if (_done || value == null || value.isEmpty) return;
          _done = true;
          Navigator.of(context).pop(value);
        },
      ),
    );
  }
}
