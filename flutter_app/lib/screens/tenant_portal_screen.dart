import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';
import '../widgets/document_viewer.dart';
import '../widgets/receipt_sheet.dart';
import '../widgets/upi_qr_sheet.dart';

class TenantPortalScreen extends StatefulWidget {
  final RentalService service;
  final VoidCallback onLogout;

  const TenantPortalScreen({
    super.key,
    required this.service,
    required this.onLogout,
  });

  @override
  State<TenantPortalScreen> createState() => _TenantPortalScreenState();
}

class _TenantPortalScreenState extends State<TenantPortalScreen> {
  TenantPortalData? _portal;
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
      final res = await widget.service.fetchTenantPortal();
      if (!mounted) return;
      setState(() {
        _portal = res;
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

  @override
  Widget build(BuildContext context) {
    final portal = _portal;
    return Scaffold(
      appBar: AppBar(
        title: const Text('My Rent (मेरा किराया)'),
        actions: [
          IconButton(
            tooltip: 'Logout',
            icon: const Icon(Icons.logout),
            onPressed: widget.onLogout,
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading && portal == null
            ? const Center(child: CircularProgressIndicator())
            : _error != null && portal == null
                ? ListView(
                    children: [
                      const SizedBox(height: 120),
                      Center(child: Text(_error!)),
                      Center(child: FilledButton(onPressed: _load, child: const Text('Retry'))),
                    ],
                  )
                : ListView(
                    padding: const EdgeInsets.all(12),
                    children: [
                      if (portal != null) ...[
                        Card(
                          child: ListTile(
                            leading: const CircleAvatar(child: Icon(Icons.person)),
                            title: Text(
                              portal.tenant.name,
                              style: const TextStyle(fontWeight: FontWeight.bold),
                            ),
                            subtitle: Text(
                              '${portal.tenant.propertyName} • ${portal.tenant.phone}',
                            ),
                          ),
                        ),
                        Row(
                          children: [
                            Expanded(
                              child: SummaryStatCard(
                                label: 'Total Paid',
                                value: '₹${portal.totalPaid}',
                                accent: Colors.green.shade800,
                              ),
                            ),
                            Expanded(
                              child: SummaryStatCard(
                                label: 'Pending Due',
                                value: '₹${portal.totalPending}',
                                accent: Colors.red.shade800,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 12),
                        Text(
                          'Bills (${portal.totalBills})',
                          style: Theme.of(context).textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.bold,
                              ),
                        ),
                        const SizedBox(height: 6),
                        if (portal.records.isEmpty)
                          const Card(
                            child: Padding(
                              padding: EdgeInsets.all(16),
                              child: Text('No bills available yet.'),
                            ),
                          )
                        else
                          for (final r in portal.records)
                            Card(
                              child: Padding(
                                padding: const EdgeInsets.all(12),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Expanded(
                                          child: Text(
                                            r.monthYear,
                                            style: const TextStyle(
                                              fontWeight: FontWeight.bold,
                                              fontSize: 16,
                                            ),
                                          ),
                                        ),
                                        StatusBadge(status: r.status),
                                      ],
                                    ),
                                    const SizedBox(height: 4),
                                    Text('Total: ₹${r.totalDue} • Paid: ₹${r.amountPaid} • Due: ₹${r.remaining}'),
                                    const SizedBox(height: 8),
                                    Wrap(
                                      spacing: 8,
                                      children: [
                                        OutlinedButton.icon(
                                          onPressed: () => showBillReceiptDialog(context, widget.service, r.id),
                                          icon: const Icon(Icons.receipt_outlined, size: 18),
                                          label: const Text('Receipt'),
                                        ),
                                        if ((double.tryParse(r.remaining) ?? 0) > 0)
                                          FilledButton.icon(
                                            onPressed: () => showUpiQrDialog(context, widget.service, r.id),
                                            icon: const Icon(Icons.qr_code_2, size: 18),
                                            label: const Text('Pay UPI QR'),
                                          ),
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                            ),
                        const SizedBox(height: 14),
                        Text(
                          'My Documents (${portal.documents.length})',
                          style: Theme.of(context).textTheme.titleMedium?.copyWith(
                                fontWeight: FontWeight.bold,
                              ),
                        ),
                        const SizedBox(height: 6),
                        if (portal.documents.isEmpty)
                          const Card(
                            child: Padding(
                              padding: EdgeInsets.all(16),
                              child: Text('No documents uploaded.'),
                            ),
                          )
                        else
                          for (final d in portal.documents)
                            Card(
                              child: ListTile(
                                leading: const Icon(Icons.description_outlined),
                                title: Text(d.title.isNotEmpty ? d.title : d.documentTypeDisplay),
                                subtitle: Text(d.documentTypeDisplay),
                                trailing: const Icon(Icons.visibility_outlined),
                                onTap: () => openDocumentPreview(context, widget.service, d),
                              ),
                            ),
                      ],
                    ],
                  ),
      ),
    );
  }
}
