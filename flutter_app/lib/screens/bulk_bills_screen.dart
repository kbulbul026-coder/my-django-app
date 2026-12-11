import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';

class BulkBillsScreen extends StatefulWidget {
  final RentalService service;

  const BulkBillsScreen({super.key, required this.service});

  @override
  State<BulkBillsScreen> createState() => _BulkBillsScreenState();
}

class _BulkBillsScreenState extends State<BulkBillsScreen> {
  final _monthCtrl = TextEditingController(text: formatCurrentMonth());
  String _monthYearLabel = '';
  List<TenantItem> _pendingTenants = [];
  final Map<int, bool> _selected = {};
  final Map<int, TextEditingController> _rentCtrls = {};
  final Map<int, TextEditingController> _unitsCtrls = {};
  final Map<int, TextEditingController> _rateCtrls = {};
  bool _loading = true;
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    _loadPending();
  }

  @override
  void dispose() {
    _monthCtrl.dispose();
    _clearRowControllers();
    super.dispose();
  }

  void _clearRowControllers() {
    for (final c in _rentCtrls.values) {
      c.dispose();
    }
    for (final c in _unitsCtrls.values) {
      c.dispose();
    }
    for (final c in _rateCtrls.values) {
      c.dispose();
    }
    _rentCtrls.clear();
    _unitsCtrls.clear();
    _rateCtrls.clear();
    _selected.clear();
  }

  Future<void> _loadPending() async {
    setState(() => _loading = true);
    try {
      final data = await widget.service.fetchBulkPending(monthInput: _monthCtrl.text.trim());
      if (!mounted) return;
      _clearRowControllers();
      final list = data['pending_tenants'] as List<TenantItem>;
      for (final t in list) {
        _selected[t.id] = true;
        _rentCtrls[t.id] = TextEditingController(text: t.propertyRent);
        _unitsCtrls[t.id] = TextEditingController(text: '0');
        _rateCtrls[t.id] = TextEditingController(text: '8');
      }
      setState(() {
        _monthYearLabel = data['month_year'] as String;
        _pendingTenants = list;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _submit() async {
    final bills = <Map<String, dynamic>>[];
    for (final t in _pendingTenants) {
      if (_selected[t.id] == true) {
        bills.add({
          'tenant_id': t.id,
          'rent_amount': _rentCtrls[t.id]!.text.trim(),
          'units': int.tryParse(_unitsCtrls[t.id]!.text.trim()) ?? 0,
          'rate': _rateCtrls[t.id]!.text.trim(),
        });
      }
    }
    if (bills.isEmpty) {
      showAppSnackBar(context, 'Select at least one tenant.', isError: true);
      return;
    }

    setState(() => _submitting = true);
    try {
      final count = await widget.service.bulkGenerateBills(
        monthInput: _monthCtrl.text.trim(),
        bills: bills,
      );
      if (!mounted) return;
      showAppSnackBar(context, 'Generated $count bill(s) for $_monthYearLabel.');
      Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      showAppSnackBar(context, e.toString(), isError: true);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Bulk Generate Bills')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(12),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _monthCtrl,
                    decoration: const InputDecoration(
                      labelText: 'Month (YYYY-MM)',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                FilledButton(onPressed: _loadPending, child: const Text('Load')),
              ],
            ),
          ),
          if (_monthYearLabel.isNotEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text(
                  'Pending tenants for $_monthYearLabel: ${_pendingTenants.length}',
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
            ),
          const Divider(),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _pendingTenants.isEmpty
                    ? const Center(child: Text('All active tenants already have bills for this month.'))
                    : ListView.builder(
                        padding: const EdgeInsets.all(12),
                        itemCount: _pendingTenants.length,
                        itemBuilder: (_, idx) {
                          final t = _pendingTenants[idx];
                          return Card(
                            child: Padding(
                              padding: const EdgeInsets.all(10),
                              child: Column(
                                children: [
                                  CheckboxListTile(
                                    contentPadding: EdgeInsets.zero,
                                    value: _selected[t.id] ?? false,
                                    onChanged: (v) => setState(() => _selected[t.id] = v ?? false),
                                    title: Text(t.name, style: const TextStyle(fontWeight: FontWeight.bold)),
                                    subtitle: Text('${t.propertyName} • Billing day ${t.billingDay}'),
                                  ),
                                  Row(
                                    children: [
                                      Expanded(
                                        child: TextField(
                                          controller: _rentCtrls[t.id],
                                          decoration: const InputDecoration(labelText: 'Rent ₹', isDense: true),
                                          keyboardType: const TextInputType.numberWithOptions(decimal: true),
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: TextField(
                                          controller: _unitsCtrls[t.id],
                                          decoration: const InputDecoration(labelText: 'Units', isDense: true),
                                          keyboardType: TextInputType.number,
                                        ),
                                      ),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: TextField(
                                          controller: _rateCtrls[t.id],
                                          decoration: const InputDecoration(labelText: 'Rate ₹', isDense: true),
                                          keyboardType: const TextInputType.numberWithOptions(decimal: true),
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
          ),
        ],
      ),
      bottomNavigationBar: _pendingTenants.isNotEmpty
          ? SafeArea(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: FilledButton(
                  onPressed: _submitting ? null : _submit,
                  child: _submitting
                      ? const SizedBox(
                          height: 20,
                          width: 20,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Text('Generate Selected Bills'),
                ),
              ),
            )
          : null,
    );
  }
}
