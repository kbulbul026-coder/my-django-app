import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';

class PropertiesScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;

  const PropertiesScreen({
    super.key,
    required this.service,
    required this.user,
  });

  @override
  State<PropertiesScreen> createState() => _PropertiesScreenState();
}

class _PropertiesScreenState extends State<PropertiesScreen> {
  List<PropertyItem> _properties = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.service.fetchProperties();
      if (!mounted) return;
      setState(() {
        _properties = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  Future<void> _openPropertyForm({PropertyItem? existing}) async {
    final nameCtrl = TextEditingController(text: existing?.propertyName ?? '');
    final addrCtrl = TextEditingController(text: existing?.address ?? '');
    final rentCtrl = TextEditingController(text: existing?.monthlyRent ?? '');
    final formKey = GlobalKey<FormState>();

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: Text(existing == null ? 'Add Property' : 'Edit Property'),
        content: SingleChildScrollView(
          child: Form(
            key: formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  controller: nameCtrl,
                  decoration: const InputDecoration(labelText: 'Property / Room Name'),
                  validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: addrCtrl,
                  decoration: const InputDecoration(labelText: 'Address'),
                  maxLines: 2,
                  validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: rentCtrl,
                  decoration: const InputDecoration(labelText: 'Monthly Rent (₹)'),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  validator: (v) {
                    final n = double.tryParse((v ?? '').trim());
                    if (n == null || n < 0) return 'Enter valid amount';
                    return null;
                  },
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogCtx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () async {
              if (!formKey.currentState!.validate()) return;
              try {
                if (existing == null) {
                  await widget.service.createProperty(
                    propertyName: nameCtrl.text.trim(),
                    address: addrCtrl.text.trim(),
                    monthlyRent: rentCtrl.text.trim(),
                  );
                } else {
                  await widget.service.updateProperty(
                    existing.id,
                    propertyName: nameCtrl.text.trim(),
                    address: addrCtrl.text.trim(),
                    monthlyRent: rentCtrl.text.trim(),
                  );
                }
                if (dialogCtx.mounted) Navigator.pop(dialogCtx, true);
              } catch (e) {
                if (dialogCtx.mounted) {
                  showAppSnackBar(dialogCtx, e.toString(), isError: true);
                }
              }
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );

    nameCtrl.dispose();
    addrCtrl.dispose();
    rentCtrl.dispose();

    if (saved == true) {
      if (mounted) showAppSnackBar(context, 'Property saved.');
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading && _properties.isEmpty
            ? const Center(child: CircularProgressIndicator())
            : _error != null && _properties.isEmpty
                ? ListView(
                    children: [
                      const SizedBox(height: 120),
                      Center(child: Text(_error!)),
                      Center(child: FilledButton(onPressed: _load, child: const Text('Retry'))),
                    ],
                  )
                : _properties.isEmpty
                    ? ListView(
                        children: const [
                          SizedBox(height: 120),
                          Center(child: Text('No properties added yet.')),
                        ],
                      )
                    : ListView.builder(
                        padding: const EdgeInsets.all(12),
                        itemCount: _properties.length,
                        itemBuilder: (_, idx) {
                          final p = _properties[idx];
                          return Card(
                            child: ListTile(
                              leading: const CircleAvatar(child: Icon(Icons.home_work)),
                              title: Text(
                                p.propertyName,
                                style: const TextStyle(fontWeight: FontWeight.bold),
                              ),
                              subtitle: Text(
                                '${p.address}\nRent: ₹${p.monthlyRent} • Active Tenants: ${p.activeTenantsCount}',
                              ),
                              isThreeLine: true,
                              trailing: widget.user.isOwner
                                  ? IconButton(
                                      icon: const Icon(Icons.edit_outlined),
                                      onPressed: () => _openPropertyForm(existing: p),
                                    )
                                  : null,
                            ),
                          );
                        },
                      ),
      ),
      floatingActionButton: widget.user.isOwner
          ? FloatingActionButton.extended(
              heroTag: 'add_property_fab',
              onPressed: () => _openPropertyForm(),
              icon: const Icon(Icons.add_home),
              label: const Text('Add Property'),
            )
          : null,
    );
  }
}
