import 'package:flutter/material.dart';

import 'models/rental_models.dart';
import 'screens/home_shell.dart';
import 'screens/login_screen.dart';
import 'services/api_client.dart';
import 'services/rental_service.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const KirayaFlutterApp());
}

class KirayaFlutterApp extends StatefulWidget {
  final ApiClient? apiClient;

  const KirayaFlutterApp({super.key, this.apiClient});

  @override
  State<KirayaFlutterApp> createState() => _KirayaFlutterAppState();
}

class _KirayaFlutterAppState extends State<KirayaFlutterApp> {
  late final ApiClient _apiClient;
  late final RentalService _service;
  UserProfile? _user;
  bool _initializing = true;

  @override
  void initState() {
    super.initState();
    _apiClient = widget.apiClient ?? ApiClient();
    _service = RentalService(_apiClient);
    _bootstrap();
  }

  Future<void> _bootstrap() async {
    await _apiClient.init();
    UserProfile? activeUser = _apiClient.currentUser;
    if (_apiClient.isAuthenticated) {
      try {
        activeUser = await _service.fetchMe();
      } catch (_) {
        await _apiClient.clearSession();
        activeUser = null;
      }
    }
    if (!mounted) return;
    setState(() {
      _user = activeUser;
      _initializing = false;
    });
  }

  Future<void> _logout() async {
    await _apiClient.clearSession();
    if (!mounted) return;
    setState(() => _user = null);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'किराया प्रबंधन',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorSchemeSeed: Colors.indigo,
        useMaterial3: true,
      ),
      home: _initializing
          ? const Scaffold(body: Center(child: CircularProgressIndicator()))
          : _user == null
              ? LoginScreen(
                  apiClient: _apiClient,
                  onLoggedIn: (user) => setState(() => _user = user),
                )
              : HomeShell(
                  service: _service,
                  user: _user!,
                  onLogout: _logout,
                ),
    );
  }
}
