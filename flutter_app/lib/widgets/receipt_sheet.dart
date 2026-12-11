import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import 'common_widgets.dart';

Future<void> showBillReceiptDialog(
  BuildContext context,
  RentalService service,
  int recordId,
) async {
  Map<String, dynamic>? payload;
  String? error;

  try {
    payload = await service.fetchBillReceipt(recordId);
  } catch (e) {
    error = e.toString();
  }

  if (!context.mounted) return;
  if (error != null || payload == null) {
    showAppSnackBar(context, error ?? 'Unable to load receipt.', isError: true);
    return;
  }

  final record = payload['record'] as RentRecordItem;
  final ownerName = payload['owner_name'] as String;
  final generatedOn = payload['generated_on'] as String;

  await showDialog<void>(
    context: context,
    builder: (dialogCtx) => AlertDialog(
      title: Text('Rent Receipt #${record.id}'),
      content: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            _row('Owner', ownerName),
            _row('Tenant', record.tenantName),
            _row('Property', record.propertyName),
            _row('Billing Month', record.monthYear),
            _row('Generated On', generatedOn),
            const Divider(),
            _row('Rent', '₹${record.rentAmount}'),
            _row('Electricity (${record.electricityUnits} units)', '₹${record.electricityCharge}'),
            _row('Total Due', '₹${record.totalDue}', bold: true),
            _row('Amount Paid', '₹${record.amountPaid}', bold: true),
            _row('Remaining', '₹${record.remaining}', bold: true),
            const SizedBox(height: 8),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                const Text('Status'),
                StatusBadge(status: record.status),
              ],
            ),
            if (record.payments.isNotEmpty) ...[
              const Divider(),
              const Text('Payments:', style: TextStyle(fontWeight: FontWeight.bold)),
              const SizedBox(height: 4),
              for (final p in record.payments)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Text(
                    '• ₹${p.amount} (${p.paymentMethod}) on ${p.paymentDate}'
                    '${p.note.isNotEmpty ? ' — ${p.note}' : ''}',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
            ],
          ],
        ),
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.pop(dialogCtx),
          child: const Text('Done'),
        ),
      ],
    ),
  );
}

Widget _row(String label, String value, {bool bold = false}) {
  return Padding(
    padding: const EdgeInsets.symmetric(vertical: 2),
    child: Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Flexible(child: Text(label, style: const TextStyle(color: Colors.black54))),
        const SizedBox(width: 8),
        Flexible(
          child: Text(
            value,
            textAlign: TextAlign.right,
            style: TextStyle(fontWeight: bold ? FontWeight.bold : FontWeight.w500),
          ),
        ),
      ],
    ),
  );
}
