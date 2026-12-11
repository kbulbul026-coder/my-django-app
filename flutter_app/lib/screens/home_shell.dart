import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import 'dashboard_screen.dart';
import 'expenses_screen.dart';
import 'inactive_tenants_screen.dart';
import 'properties_screen.dart';
import 'tenant_portal_screen.dart';

class HomeShell extends StatefulWidget {
  final RentalService service;
  final UserProfile user;
  final VoidCallback onLogout;

  const HomeShell({
    super.key,
    required this.service,
    required this.user,
    required this.onLogout,
  });

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _selectedIndex = 0;

  @override
  Widget build(BuildContext context) {
    if (!widget.user.canViewRental) {
      if (widget.user.role == 'tenant') {
        return TenantPortalScreen(
          service: widget.service,
          onLogout: widget.onLogout,
        );
      }
      return Scaffold(
        appBar: AppBar(
          title: const Text('किराया प्रबंधन'),
          actions: [
            IconButton(icon: const Icon(Icons.logout), onPressed: widget.onLogout),
          ],
        ),
        body: const Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Text(
              'No Owner, View Only, or Tenant profile is assigned to this account.',
              textAlign: TextAlign.center,
            ),
          ),
        ),
      );
    }

    final pages = [
      DashboardScreen(service: widget.service, user: widget.user),
      PropertiesScreen(service: widget.service, user: widget.user),
      ExpensesScreen(service: widget.service, user: widget.user),
      InactiveTenantsScreen(service: widget.service, user: widget.user),
    ];

    const titles = [
      'किराया प्रबंधन',
      'Properties',
      'Expenses (खर्च)',
      'Previous Tenants',
    ];

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            Flexible(child: Text(titles[_selectedIndex])),
            if (widget.user.isViewer) ...[
              const SizedBox(width: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(
                  color: Colors.lightBlue.shade100,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  'View Only',
                  style: TextStyle(fontSize: 11, color: Colors.blue.shade900),
                ),
              ),
            ],
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Logout',
            icon: const Icon(Icons.logout),
            onPressed: widget.onLogout,
          ),
        ],
      ),
      body: IndexedStack(
        index: _selectedIndex,
        children: pages,
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedIndex,
        onDestinationSelected: (idx) => setState(() => _selectedIndex = idx),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.dashboard_outlined), label: 'Dashboard'),
          NavigationDestination(icon: Icon(Icons.home_work_outlined), label: 'Properties'),
          NavigationDestination(icon: Icon(Icons.receipt_long_outlined), label: 'Expenses'),
          NavigationDestination(icon: Icon(Icons.history_outlined), label: 'Previous'),
        ],
      ),
    );
  }
}
