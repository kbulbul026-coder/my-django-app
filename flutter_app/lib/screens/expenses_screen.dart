import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';

class ExpensesScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;

  const ExpensesScreen({
    super.key,
    required this.service,
    required this.user,
  });

  @override
  State<ExpensesScreen> createState() => _ExpensesScreenState();
}

class _ExpensesScreenState extends State<ExpensesScreen> {
  final _monthCtrl = TextEditingController();
  String _categoryFilter = '';
  String _totalExpense = '0.00';
  List<ExpenseItem> _expenses = [];
  List<PropertyItem> _properties = [];
  bool _loading = true;

  static const _categories = <MapEntry<String, String>>[
    MapEntry('MAINTENANCE', 'Maintenance'),
    MapEntry('WATER', 'Water Bill'),
    MapEntry('ELECTRICITY', 'Electricity (Common)'),
    MapEntry('CLEANING', 'Cleaning'),
    MapEntry('REPAIR', 'Repairs'),
    MapEntry('TAX', 'Tax / Society'),
    MapEntry('OTHER', 'Other'),
  ];

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _monthCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final results = await Future.wait([
        widget.service.fetchExpenses(
          month: _monthCtrl.text.trim(),
          category: _categoryFilter,
        ),
        widget.service.fetchProperties(),
      ]);
      final expData = results[0] as Map<String, dynamic>;
      final props = results[1] as List<PropertyItem>;
      if (!mounted) return;
      setState(() {
        _totalExpense = expData['total_expense'] as String;
        _expenses = expData['expenses'] as List<ExpenseItem>;
        _properties = props;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _openExpenseForm({ExpenseItem? existing}) async {
    final dateCtrl = TextEditingController(text: existing?.date ?? formatTodayDate());
    final amountCtrl = TextEditingController(text: existing?.amount ?? '');
    final descCtrl = TextEditingController(text: existing?.description ?? '');
    var category = existing?.category ?? 'MAINTENANCE';
    var method = existing?.paymentMethod ?? 'CASH';
    int? propertyId = existing?.property;
    final formKey = GlobalKey<FormState>();

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: Text(existing == null ? 'Add Expense' : 'Edit Expense'),
        content: SingleChildScrollView(
          child: Form(
            key: formKey,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextFormField(
                  controller: dateCtrl,
                  decoration: const InputDecoration(labelText: 'Date (YYYY-MM-DD)'),
                  validator: (v) => (v == null || v.trim().isEmpty) ? 'Required' : null,
                ),
                const SizedBox(height: 8),
                TextFormField(
                  controller: amountCtrl,
                  decoration: const InputDecoration(labelText: 'Amount (₹)'),
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  validator: (v) {
                    final n = double.tryParse((v ?? '').trim());
                    if (n == null || n <= 0) return 'Enter amount > 0';
                    return null;
                  },
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<String>(
                  initialValue: category,
                  decoration: const InputDecoration(labelText: 'Category'),
                  items: _categories
                      .map((c) => DropdownMenuItem(value: c.key, child: Text(c.value)))
                      .toList(),
                  onChanged: (v) {
                    if (v != null) category = v;
                  },
                ),
                const SizedBox(height: 8),
                DropdownButtonFormField<int?>(
                  initialValue: propertyId,
                  decoration: const InputDecoration(labelText: 'Property'),
                  items: [
                    const DropdownMenuItem<int?>(value: null, child: Text('Common')),
                    for (final p in _properties)
                      DropdownMenuItem<int?>(value: p.id, child: Text(p.propertyName)),
                  ],
                  onChanged: (v) => propertyId = v,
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
                TextFormField(
                  controller: descCtrl,
                  decoration: const InputDecoration(labelText: 'Description'),
                  maxLines: 2,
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
                  await widget.service.createExpense(
                    date: dateCtrl.text.trim(),
                    amount: amountCtrl.text.trim(),
                    category: category,
                    propertyId: propertyId,
                    description: descCtrl.text.trim(),
                    paymentMethod: method,
                  );
                } else {
                  await widget.service.updateExpense(
                    existing.id,
                    date: dateCtrl.text.trim(),
                    amount: amountCtrl.text.trim(),
                    category: category,
                    propertyId: propertyId,
                    description: descCtrl.text.trim(),
                    paymentMethod: method,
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

    dateCtrl.dispose();
    amountCtrl.dispose();
    descCtrl.dispose();

    if (saved == true) {
      if (mounted) showAppSnackBar(context, 'Expense saved.');
      await _load();
    }
  }

  Future<void> _confirmDelete(ExpenseItem item) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Expense'),
        content: Text('Delete ₹${item.amount} (${item.categoryDisplay})?'),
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
      await widget.service.deleteExpense(item.id);
      if (mounted) showAppSnackBar(context, 'Expense deleted.');
      await _load();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            SummaryStatCard(
              label: 'Filtered Total Expense (कुल खर्च)',
              value: '₹$_totalExpense',
              accent: Colors.deepOrange.shade800,
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _monthCtrl,
                    decoration: InputDecoration(
                      labelText: 'Month (YYYY-MM)',
                      border: const OutlineInputBorder(),
                      isDense: true,
                      suffixIcon: IconButton(
                        icon: const Icon(Icons.search),
                        onPressed: _load,
                      ),
                    ),
                    onSubmitted: (_) => _load(),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    initialValue: _categoryFilter,
                    decoration: const InputDecoration(
                      labelText: 'Category',
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: [
                      const DropdownMenuItem(value: '', child: Text('All Categories')),
                      for (final c in _categories)
                        DropdownMenuItem(value: c.key, child: Text(c.value)),
                    ],
                    onChanged: (v) {
                      _categoryFilter = v ?? '';
                      _load();
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            if (_loading && _expenses.isEmpty)
              const Padding(
                padding: EdgeInsets.all(32),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_expenses.isEmpty)
              const Padding(
                padding: EdgeInsets.all(32),
                child: Center(child: Text('No expenses found.')),
              )
            else
              for (final e in _expenses)
                Card(
                  child: ListTile(
                    title: Text(
                      '₹${e.amount} — ${e.categoryDisplay}',
                      style: const TextStyle(fontWeight: FontWeight.bold),
                    ),
                    subtitle: Text(
                      '${e.date} • ${e.propertyName} • ${e.paymentMethod}'
                      '${e.description.isNotEmpty ? '\n${e.description}' : ''}',
                    ),
                    isThreeLine: e.description.isNotEmpty,
                    trailing: widget.user.isOwner
                        ? PopupMenuButton<String>(
                            onSelected: (val) {
                              if (val == 'edit') _openExpenseForm(existing: e);
                              if (val == 'delete') _confirmDelete(e);
                            },
                            itemBuilder: (_) => const [
                              PopupMenuItem(value: 'edit', child: Text('Edit')),
                              PopupMenuItem(value: 'delete', child: Text('Delete')),
                            ],
                          )
                        : null,
                  ),
                ),
          ],
        ),
      ),
      floatingActionButton: widget.user.isOwner
          ? FloatingActionButton.extended(
              heroTag: 'add_expense_fab',
              onPressed: () => _openExpenseForm(),
              icon: const Icon(Icons.add),
              label: const Text('Add Expense'),
            )
          : null,
    );
  }
}
