import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';
import '../widgets/receipt_sheet.dart';
import '../widgets/upi_qr_sheet.dart';
import 'tenant_documents_screen.dart';

class TenantBillsScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;
  final int tenantId;

  const TenantBillsScreen({
    super.key,
    required this.service,
    required this.user,
    required this.tenantId,
  });

  @override
  State<TenantBillsScreen> createState() => _TenantBillsScreenState();
}

class _TenantBillsScreenState extends State<TenantBillsScreen> {
  TenantItem? _tenant;
  List<RentRecordItem> _records = [];
  String _totalPaid = '0.00';
  String _totalPending = '0.00';
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final data = await widget.service.fetchTenantBills(widget.tenantId);
      if (!mounted) return;
      final summary = data['summary'] as Map<String, dynamic>;
      setState(() {
        _tenant = data['tenant'] as TenantItem;
        _records = data['records'] as List<RentRecordItem>;
        _totalPaid = (summary['total_paid'] ?? '0.00').toString();
        _totalPending = (summary['total_pending'] ?? '0.00').toString();
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _openGenerateBillDialog(TenantItem tenant) async {
    final monthCtrl = TextEditingController(text: formatCurrentMonth());
    final rentCtrl = TextEditingController(text: tenant.propertyRent);
    final unitsCtrl = TextEditingController(text: '0');
    final rateCtrl = TextEditingController(text: '8');

    final created = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: const Text('Generate Monthly Bill'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: monthCtrl,
                decoration: const InputDecoration(labelText: 'Month (YYYY-MM)'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: rentCtrl,
                decoration: const InputDecoration(labelText: 'Rent Amount (₹)'),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: unitsCtrl,
                decoration: const InputDecoration(labelText: 'Electricity Units'),
                keyboardType: TextInputType.number,
              ),
              const SizedBox(height: 8),
              TextField(
                controller: rateCtrl,
                decoration: const InputDecoration(labelText: 'Rate per Unit (₹)'),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogCtx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () async {
              try {
                await widget.service.generateBill(
                  tenant.id,
                  monthInput: monthCtrl.text.trim(),
                  rentAmount: rentCtrl.text.trim(),
                  units: int.tryParse(unitsCtrl.text.trim()) ?? 0,
                  rate: rateCtrl.text.trim(),
                );
                if (dialogCtx.mounted) Navigator.pop(dialogCtx, true);
              } catch (e) {
                if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
              }
            },
            child: const Text('Generate'),
          ),
        ],
      ),
    );

    monthCtrl.dispose();
    rentCtrl.dispose();
    unitsCtrl.dispose();
    rateCtrl.dispose();

    if (created == true) {
      if (mounted) showAppSnackBar(context, 'Bill generated.');
      await _load();
    }
  }

  Future<void> _openPaymentDialog({required RentRecordItem record, PaymentItem? existing}) async {
    final amountCtrl = TextEditingController(
      text: existing != null ? existing.amount : record.remaining,
    );
    final dateCtrl = TextEditingController(
      text: existing != null ? existing.paymentDate : formatTodayDate(),
    );
    final noteCtrl = TextEditingController(text: existing?.note ?? '');
    var method = existing?.paymentMethod ?? 'CASH';

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: Text(existing == null ? 'Record Payment (${record.monthYear})' : 'Edit Payment'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: amountCtrl,
                decoration: const InputDecoration(labelText: 'Amount (₹)'),
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
              ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                initialValue: method,
                decoration: const InputDecoration(labelText: 'Payment Method'),
                items: const [
                  DropdownMenuItem(value: 'CASH', child: Text('Cash')),
                  DropdownMenuItem(value: 'DIGITAL', child: Text('Digital (UPI/Bank)')),
                ],
                onChanged: (v) {
                  if (v != null) method = v;
                },
              ),
              const SizedBox(height: 8),
              TextField(
                controller: dateCtrl,
                decoration: const InputDecoration(labelText: 'Payment Date (YYYY-MM-DD)'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: noteCtrl,
                decoration: const InputDecoration(labelText: 'Note (Optional)'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogCtx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () async {
              try {
                if (existing == null) {
                  await widget.service.recordPayment(
                    record.id,
                    amount: amountCtrl.text.trim(),
                    paymentMethod: method,
                    paymentDate: dateCtrl.text.trim(),
                    note: noteCtrl.text.trim(),
                  );
                } else {
                  await widget.service.updatePayment(
                    existing.id,
                    amount: amountCtrl.text.trim(),
                    paymentMethod: method,
                    paymentDate: dateCtrl.text.trim(),
                    note: noteCtrl.text.trim(),
                  );
                }
                if (dialogCtx.mounted) Navigator.pop(dialogCtx, true);
              } catch (e) {
                if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
              }
            },
            child: const Text('Save'),
          ),
        ],
      ),
    );

    amountCtrl.dispose();
    dateCtrl.dispose();
    noteCtrl.dispose();

    if (saved == true) {
      if (mounted) showAppSnackBar(context, 'Payment saved.');
      await _load();
    }
  }

  Future<void> _deletePayment(PaymentItem p) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Payment'),
        content: Text('Delete ₹${p.amount} payment from ${p.paymentDate}?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await widget.service.deletePayment(p.id);
      if (mounted) showAppSnackBar(context, 'Payment deleted.');
      await _load();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _sendWhatsApp(int recordId) async {
    try {
      final data = await widget.service.fetchWhatsAppReminder(recordId);
      final url = data['whatsapp_url'] as String;
      final launched = await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
      if (!launched && mounted) {
        showAppSnackBar(context, 'Could not open WhatsApp.', isError: true);
      }
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _openEditTenantDialog(TenantItem tenant) async {
    List<PropertyItem> props = [];
    try {
      props = await widget.service.fetchProperties();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
      return;
    }
    if (!mounted || props.isEmpty) return;

    final nameCtrl = TextEditingController(text: tenant.name);
    final phoneCtrl = TextEditingController(text: tenant.phone);
    final secCtrl = TextEditingController(text: tenant.advanceSecurity);
    final dayCtrl = TextEditingController(text: '${tenant.billingDay}');
    var selectedProp = tenant.propertyAssigned;

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: const Text('Edit Tenant'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(controller: nameCtrl, decoration: const InputDecoration(labelText: 'Name')),
              const SizedBox(height: 8),
              TextField(controller: phoneCtrl, decoration: const InputDecoration(labelText: 'Phone')),
              const SizedBox(height: 8),
              DropdownButtonFormField<int>(
                initialValue: selectedProp,
                decoration: const InputDecoration(labelText: 'Property'),
                items: props
                    .map((p) => DropdownMenuItem(value: p.id, child: Text(p.propertyName)))
                    .toList(),
                onChanged: (v) {
                  if (v != null) selectedProp = v;
                },
              ),
              const SizedBox(height: 8),
              TextField(
                controller: secCtrl,
                decoration: const InputDecoration(labelText: 'Advance Security (₹)'),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: dayCtrl,
                decoration: const InputDecoration(labelText: 'Billing Day (1-28)'),
                keyboardType: TextInputType.number,
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogCtx, false), child: const Text('Cancel')),
          FilledButton(
            onPressed: () async {
              try {
                await widget.service.updateTenant(
                  tenant.id,
                  name: nameCtrl.text.trim(),
                  phone: phoneCtrl.text.trim(),
                  propertyId: selectedProp,
                  advanceSecurity: secCtrl.text.trim(),
                  billingDay: int.tryParse(dayCtrl.text.trim()) ?? tenant.billingDay,
                );
                if (dialogCtx.mounted) Navigator.pop(dialogCtx, true);
              } catch (e) {
                if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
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
      if (mounted) showAppSnackBar(context, 'Tenant updated.');
      await _load();
    }
  }

  Future<void> _openMoveOutDialog(TenantItem tenant) async {
    final dateCtrl = TextEditingController(text: formatTodayDate());
    final refundCtrl = TextEditingController(text: tenant.advanceSecurity);
    final noteCtrl = TextEditingController();

    final movedOut = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: Text('Move Out — ${tenant.name}'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(controller: dateCtrl, decoration: const InputDecoration(labelText: 'Move Out Date')),
            const SizedBox(height: 8),
            TextField(
              controller: refundCtrl,
              decoration: const InputDecoration(labelText: 'Security Refunded (₹)'),
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
            ),
            const SizedBox(height: 8),
            TextField(controller: noteCtrl, decoration: const InputDecoration(labelText: 'Note')),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogCtx, false), child: const Text('Cancel')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            onPressed: () async {
              try {
                await widget.service.moveOutTenant(
                  tenant.id,
                  moveOutDate: dateCtrl.text.trim(),
                  securityRefunded: refundCtrl.text.trim(),
                  moveOutNote: noteCtrl.text.trim(),
                );
                if (dialogCtx.mounted) Navigator.pop(dialogCtx, true);
              } catch (e) {
                if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
              }
            },
            child: const Text('Confirm Move Out'),
          ),
        ],
      ),
    );

    dateCtrl.dispose();
    refundCtrl.dispose();
    noteCtrl.dispose();

    if (movedOut == true && mounted) {
      showAppSnackBar(context, '${tenant.name} moved out.');
      Navigator.pop(context);
    }
  }

  Future<void> _openTenantLoginDialog(TenantItem tenant) async {
    Map<String, dynamic> info;
    try {
      info = await widget.service.fetchTenantAccount(tenant.id);
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
      return;
    }
    if (!mounted) return;

    final hasLogin = (info['has_login'] ?? false) as bool;
    final usernameCtrl = TextEditingController(
      text: (info['username'] as String?) ?? (info['suggested_username'] as String? ?? ''),
    );
    final passwordCtrl = TextEditingController();

    await showDialog<void>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: Text('Tenant Login — ${tenant.name}'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (hasLogin)
              Text(
                'Linked username: ${info['username']} '
                '(${(info['is_active'] ?? false) ? 'Active' : 'Disabled'})',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            const SizedBox(height: 8),
            if (!hasLogin)
              TextField(
                controller: usernameCtrl,
                decoration: const InputDecoration(labelText: 'Username'),
              ),
            const SizedBox(height: 8),
            TextField(
              controller: passwordCtrl,
              obscureText: true,
              decoration: InputDecoration(
                labelText: hasLogin ? 'New Password (Reset)' : 'Password',
              ),
            ),
            if (hasLogin) ...[
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: () async {
                  try {
                    final res = await widget.service.manageTenantAccount(
                      tenant.id,
                      action: 'toggle_active',
                    );
                    if (dialogCtx.mounted) {
                      Navigator.pop(dialogCtx);
                    }
                    if (mounted) {
                      showAppSnackBar(context, (res['detail'] ?? 'Updated').toString());
                    }
                  } catch (e) {
                    if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
                  }
                },
                child: Text((info['is_active'] ?? false) ? 'Disable Login' : 'Enable Login'),
              ),
              TextButton(
                onPressed: () async {
                  try {
                    final res = await widget.service.manageTenantAccount(
                      tenant.id,
                      action: 'unlink',
                    );
                    if (dialogCtx.mounted) {
                      Navigator.pop(dialogCtx);
                    }
                    if (mounted) {
                      showAppSnackBar(context, (res['detail'] ?? 'Unlinked').toString());
                    }
                  } catch (e) {
                    if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
                  }
                },
                child: const Text('Unlink Login', style: TextStyle(color: Colors.red)),
              ),
            ],
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogCtx), child: const Text('Close')),
          FilledButton(
            onPressed: () async {
              try {
                final res = await widget.service.manageTenantAccount(
                  tenant.id,
                  action: 'save',
                  username: usernameCtrl.text.trim(),
                  password: passwordCtrl.text,
                );
                if (dialogCtx.mounted) {
                  Navigator.pop(dialogCtx);
                }
                if (mounted) {
                  showAppSnackBar(context, (res['detail'] ?? 'Saved').toString());
                }
              } catch (e) {
                if (dialogCtx.mounted) showAppSnackBar(dialogCtx, e.toString(), isError: true);
              }
            },
            child: Text(hasLogin ? 'Reset Password' : 'Create Login'),
          ),
        ],
      ),
    );

    usernameCtrl.dispose();
    passwordCtrl.dispose();
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final tenant = _tenant;
    return Scaffold(
      appBar: AppBar(
        title: Text(tenant?.name ?? 'Tenant Bills'),
        actions: [
          if (tenant != null)
            IconButton(
              tooltip: 'Documents',
              icon: const Icon(Icons.folder_shared_outlined),
              onPressed: () => Navigator.push<void>(
                context,
                MaterialPageRoute(
                  builder: (_) => TenantDocumentsScreen(
                    service: widget.service,
                    user: widget.user,
                    tenantId: tenant.id,
                    tenantName: tenant.name,
                  ),
                ),
              ),
            ),
          if (tenant != null && widget.user.isOwner)
            PopupMenuButton<String>(
              onSelected: (val) {
                if (val == 'edit') _openEditTenantDialog(tenant);
                if (val == 'login') _openTenantLoginDialog(tenant);
                if (val == 'move_out') _openMoveOutDialog(tenant);
              },
              itemBuilder: (_) => [
                const PopupMenuItem(value: 'edit', child: Text('Edit Tenant')),
                const PopupMenuItem(value: 'login', child: Text('Manage Tenant Login')),
                if (tenant.isActive)
                  const PopupMenuItem(value: 'move_out', child: Text('Move Out Tenant')),
              ],
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading && tenant == null
            ? const Center(child: CircularProgressIndicator())
            : ListView(
                padding: const EdgeInsets.all(12),
                children: [
                  if (tenant != null) ...[
                    Card(
                      child: ListTile(
                        title: Text(
                          '${tenant.propertyName} • ${tenant.phone}',
                          style: const TextStyle(fontWeight: FontWeight.bold),
                        ),
                        subtitle: Text(
                          'Security: ₹${tenant.advanceSecurity} • Billing day: ${tenant.billingDay}'
                          '${tenant.hasLogin ? ' • Portal: ${tenant.loginUsername}' : ''}',
                        ),
                      ),
                    ),
                    Row(
                      children: [
                        Expanded(
                          child: SummaryStatCard(
                            label: 'Total Paid',
                            value: '₹$_totalPaid',
                            accent: Colors.green.shade800,
                          ),
                        ),
                        Expanded(
                          child: SummaryStatCard(
                            label: 'Total Pending',
                            value: '₹$_totalPending',
                            accent: Colors.red.shade800,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ],
                  if (_records.isEmpty)
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 32),
                      child: Center(child: Text('No bills generated yet.')),
                    )
                  else
                    for (final r in _records) _buildBillCard(r),
                ],
              ),
      ),
      floatingActionButton: widget.user.isOwner && tenant != null
          ? FloatingActionButton.extended(
              heroTag: 'generate_bill_fab',
              onPressed: () => _openGenerateBillDialog(tenant),
              icon: const Icon(Icons.add_card),
              label: const Text('New Bill'),
            )
          : null,
    );
  }

  Widget _buildBillCard(RentRecordItem r) {
    final hasRemaining = (double.tryParse(r.remaining) ?? 0) > 0;
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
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
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                ),
                StatusBadge(status: r.status),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Rent: ₹${r.rentAmount} + Elec (${r.electricityUnits}u): ₹${r.electricityCharge} = Total ₹${r.totalDue}',
            ),
            Text(
              'Paid: ₹${r.amountPaid} • Remaining: ₹${r.remaining}',
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
            if (r.payments.isNotEmpty) ...[
              const Divider(),
              for (final p in r.payments)
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        '• ₹${p.amount} (${p.paymentMethod}) on ${p.paymentDate}'
                        '${p.note.isNotEmpty ? ' — ${p.note}' : ''}',
                        style: const TextStyle(fontSize: 12),
                      ),
                    ),
                    if (widget.user.isOwner) ...[
                      IconButton(
                        icon: const Icon(Icons.edit, size: 18),
                        onPressed: () => _openPaymentDialog(record: r, existing: p),
                      ),
                      IconButton(
                        icon: const Icon(Icons.delete, size: 18, color: Colors.red),
                        onPressed: () => _deletePayment(p),
                      ),
                    ],
                  ],
                ),
            ],
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                if (widget.user.isOwner && hasRemaining)
                  FilledButton.icon(
                    onPressed: () => _openPaymentDialog(record: r),
                    icon: const Icon(Icons.payments_outlined, size: 18),
                    label: const Text('Record Payment'),
                  ),
                OutlinedButton.icon(
                  onPressed: () => showBillReceiptDialog(context, widget.service, r.id),
                  icon: const Icon(Icons.receipt_outlined, size: 18),
                  label: const Text('Receipt'),
                ),
                if (hasRemaining)
                  OutlinedButton.icon(
                    onPressed: () => showUpiQrDialog(context, widget.service, r.id),
                    icon: const Icon(Icons.qr_code_2, size: 18),
                    label: const Text('UPI QR'),
                  ),
                if (widget.user.isOwner)
                  OutlinedButton.icon(
                    onPressed: () => _sendWhatsApp(r.id),
                    icon: const Icon(Icons.chat_outlined, size: 18),
                    label: const Text('WhatsApp'),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
