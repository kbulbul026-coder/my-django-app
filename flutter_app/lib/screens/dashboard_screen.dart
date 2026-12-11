import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';
import 'bulk_bills_screen.dart';
import 'tenant_bills_screen.dart';

class DashboardScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;

  const DashboardScreen({
    super.key,
    required this.service,
    required this.user,
  });

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  final _searchCtrl = TextEditingController();
  String _statusFilter = '';
  String _propertyFilter = '';
  bool _dueOnly = false;
  DashboardData? _data;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.service.fetchDashboard(
        query: _searchCtrl.text,
        status: _statusFilter,
        propertyId: _propertyFilter,
        dueOnly: _dueOnly,
      );
      if (!mounted) return;
      setState(() {
        _data = res;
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

  Future<void> _openAddTenantDialog(List<PropertyItem> properties) async {
    if (properties.isEmpty) {
      showAppSnackBar(context, 'Please add a property first.', isError: true);
      return;
    }
    final nameCtrl = TextEditingController();
    final phoneCtrl = TextEditingController();
    final secCtrl = TextEditingController(text: '0');
    final dayCtrl = TextEditingController(text: '1');
    int selectedPropId = properties.first.id;
    final formKey = GlobalKey<FormState>();

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: const Text('Add New Tenant'),
        content: SingleChildScrollView(
          child: Form(
            key: formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  controller: nameCtrl,
                  decoration: const InputDecoration(labelText: 'Tenant Name'),
                  validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: phoneCtrl,
                  decoration: const InputDecoration(labelText: 'Phone Number'),
                  keyboardType: TextInputType.phone,
                  validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<int>(
                  initialValue: selectedPropId,
                  decoration: const InputDecoration(labelText: 'Property'),
                  items: properties
                      .map((p) => DropdownMenuItem(
                            value: p.id,
                            child: Text('${p.propertyName} (₹${p.monthlyRent})'),
                          ))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) selectedPropId = v;
                  },
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: secCtrl,
                  decoration: const InputDecoration(labelText: 'Advance Security (₹)'),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: dayCtrl,
                  decoration: const InputDecoration(labelText: 'Billing Day (1-28)'),
                  keyboardType: TextInputType.number,
                  validator: (v) {
                    final n = int.tryParse((v ?? '').trim());
                    if (n == null || n < 1 || n > 28) return 'Enter 1 to 28';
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
                await widget.service.createTenant(
                  name: nameCtrl.text.trim(),
                  phone: phoneCtrl.text.trim(),
                  propertyId: selectedPropId,
                  advanceSecurity: secCtrl.text.trim().isEmpty ? '0' : secCtrl.text.trim(),
                  billingDay: int.parse(dayCtrl.text.trim()),
                );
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
    phoneCtrl.dispose();
    secCtrl.dispose();
    dayCtrl.dispose();

    if (saved == true) {
      if (mounted) showAppSnackBar(context, 'Tenant added.');
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final data = _data;
    return Scaffold(
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading && data == null
            ? const Center(child: CircularProgressIndicator())
            : _error != null && data == null
                ? ListView(
                    children: [
                      const SizedBox(height: 120),
                      Center(child: Text(_error!, textAlign: TextAlign.center)),
                      const SizedBox(height: 12),
                      Center(
                        child: FilledButton(onPressed: _load, child: const Text('Retry')),
                      ),
                    ],
                  )
                : ListView(
                    padding: const EdgeInsets.all(12),
                    children: [
                      if (data != null) ...[
                        _buildMetricsGrid(data.metrics),
                        const SizedBox(height: 12),
                        _buildFilterBar(data.properties),
                        const SizedBox(height: 8),
                        if (data.tenants.isEmpty)
                          const Padding(
                            padding: EdgeInsets.symmetric(vertical: 32),
                            child: Center(child: Text('No matching active tenants.')),
                          )
                        else
                          for (final t in data.tenants) _buildTenantCard(t),
                      ],
                    ],
                  ),
      ),
      floatingActionButton: widget.user.isOwner && data != null
          ? Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                FloatingActionButton.small(
                  heroTag: 'bulk_bills_fab',
                  tooltip: 'Bulk Generate Bills',
                  onPressed: () async {
                    final changed = await Navigator.push<bool>(
                      context,
                      MaterialPageRoute(
                        builder: (_) => BulkBillsScreen(service: widget.service),
                      ),
                    );
                    if (changed == true) _load();
                  },
                  child: const Icon(Icons.receipt_long),
                ),
                const SizedBox(height: 10),
                FloatingActionButton.extended(
                  heroTag: 'add_tenant_fab',
                  onPressed: () => _openAddTenantDialog(data.properties),
                  icon: const Icon(Icons.person_add),
                  label: const Text('Add Tenant'),
                ),
              ],
            )
          : null,
    );
  }

  Widget _buildMetricsGrid(DashboardMetrics m) {
    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: SummaryStatCard(
                label: 'Collected (कुल)',
                value: '₹${m.totalCollected}',
                accent: Colors.green.shade800,
              ),
            ),
            Expanded(
              child: SummaryStatCard(
                label: 'Pending (बकाया)',
                value: '₹${m.totalPending}',
                accent: Colors.red.shade800,
              ),
            ),
          ],
        ),
        Row(
          children: [
            Expanded(
              child: SummaryStatCard(
                label: 'Expenses (खर्च)',
                value: '₹${m.totalExpense}',
                accent: Colors.deepOrange.shade800,
              ),
            ),
            Expanded(
              child: SummaryStatCard(
                label: 'Net Profit',
                value: '₹${m.netProfit}',
                accent: Colors.indigo.shade800,
              ),
            ),
          ],
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 4),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                '${m.currentMonthLabel}: +₹${m.monthCollected} / -₹${m.monthExpense}',
                style: const TextStyle(fontSize: 12, color: Colors.black54),
              ),
              Text(
                'Due bills: ${m.dueCount} | Active: ${m.totalTenants}',
                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildFilterBar(List<PropertyItem> properties) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Column(
          children: [
            TextField(
              controller: _searchCtrl,
              decoration: InputDecoration(
                hintText: 'Search name or phone...',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: IconButton(
                  icon: const Icon(Icons.arrow_forward),
                  onPressed: _load,
                ),
                border: const OutlineInputBorder(),
                isDense: true,
              ),
              onSubmitted: (_) => _load(),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue: _statusFilter,
                    decoration: const InputDecoration(
                      labelText: 'Status',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: const [
                      DropdownMenuItem(value: '', child: Text('All Status')),
                      DropdownMenuItem(value: 'PENDING', child: Text('Pending')),
                      DropdownMenuItem(value: 'PARTIAL', child: Text('Partial')),
                      DropdownMenuItem(value: 'PAID', child: Text('Paid')),
                      DropdownMenuItem(value: 'NO_BILL', child: Text('No Bill')),
                    ],
                    onChanged: (v) {
                      _statusFilter = v ?? '';
                      _load();
                    },
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue: _propertyFilter,
                    decoration: const InputDecoration(
                      labelText: 'Property',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: [
                      const DropdownMenuItem(value: '', child: Text('All Rooms')),
                      for (final p in properties)
                        DropdownMenuItem(value: '${p.id}', child: Text(p.propertyName)),
                    ],
                    onChanged: (v) {
                      _propertyFilter = v ?? '';
                      _load();
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Row(
              children: [
                FilterChip(
                  label: const Text('Bill Due Only'),
                  selected: _dueOnly,
                  onSelected: (val) {
                    _dueOnly = val;
                    _load();
                  },
                ),
                const Spacer(),
                if (_searchCtrl.text.isNotEmpty ||
                    _statusFilter.isNotEmpty ||
                    _propertyFilter.isNotEmpty ||
                    _dueOnly)
                  TextButton(
                    onPressed: () {
                      _searchCtrl.clear();
                      _statusFilter = '';
                      _propertyFilter = '';
                      _dueOnly = false;
                      _load();
                    },
                    child: const Text('Clear'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildTenantCard(TenantItem t) {
    return Card(
      child: ListTile(
        title: Row(
          children: [
            Expanded(
              child: Text(
                t.name,
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
            ),
            StatusBadge(status: t.latestStatus),
          ],
        ),
        subtitle: Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('${t.propertyName} • ${t.phone} • Billing day: ${t.billingDay}'),
              if (t.isBillDue)
                const Text(
                  'Bill due for current month!',
                  style: TextStyle(color: Colors.red, fontWeight: FontWeight.w600, fontSize: 12),
                ),
            ],
          ),
        ),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await Navigator.push<void>(
            context,
            MaterialPageRoute(
              builder: (_) => TenantBillsScreen(
                service: widget.service,
                user: widget.user,
                tenantId: t.id,
              ),
            ),
          );
          _load();
        },
      ),
    );
  }
}
