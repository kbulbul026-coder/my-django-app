import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';
import 'tenant_bills_screen.dart';

class InactiveTenantsScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;

  const InactiveTenantsScreen({
    super.key,
    required this.service,
    required this.user,
  });

  @override
  State<InactiveTenantsScreen> createState() => _InactiveTenantsScreenState();
}

class _InactiveTenantsScreenState extends State<InactiveTenantsScreen> {
  List<TenantItem> _tenants = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final list = await widget.service.fetchTenants(active: false);
      if (!mounted) return;
      setState(() {
        _tenants = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _reactivate(TenantItem tenant) async {
    try {
      await widget.service.reactivateTenant(tenant.id);
      if (mounted) showAppSnackBar(context, '${tenant.name} reactivated.');
      await _load();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: _load,
      child: _loading && _tenants.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : _tenants.isEmpty
              ? ListView(
                  children: const [
                    SizedBox(height: 120),
                    Center(child: Text('No previous / moved-out tenants.')),
                  ],
                )
              : ListView.builder(
                  padding: const EdgeInsets.all(12),
                  itemCount: _tenants.length,
                  itemBuilder: (_, idx) {
                    final t = _tenants[idx];
                    return Card(
                      child: ListTile(
                        title: Text(t.name, style: const TextStyle(fontWeight: FontWeight.bold)),
                        subtitle: Text(
                          '${t.propertyName} • Move out: ${t.moveOutDate ?? '-'}\n'
                          'Security: ₹${t.advanceSecurity} • Refunded: ₹${t.securityRefunded}'
                          '${t.moveOutNote.isNotEmpty ? '\nNote: ${t.moveOutNote}' : ''}',
                        ),
                        isThreeLine: true,
                        onTap: () => Navigator.push<void>(
                          context,
                          MaterialPageRoute(
                            builder: (_) => TenantBillsScreen(
                              service: widget.service,
                              user: widget.user,
                              tenantId: t.id,
                            ),
                          ),
                        ),
                        trailing: widget.user.isOwner
                            ? TextButton(
                                onPressed: () => _reactivate(t),
                                child: const Text('Reactivate'),
                              )
                            : null,
                      ),
                    );
                  },
                ),
    );
  }
}
