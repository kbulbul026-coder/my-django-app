import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import 'common_widgets.dart';

Future<void> showUpiQrDialog(
  BuildContext context,
  RentalService service,
  int recordId,
) async {
  UpiPaymentData? qrData;
  String? error;

  try {
    qrData = await service.fetchUpiQr(recordId);
  } catch (e) {
    error = e.toString();
  }

  if (!context.mounted) return;

  if (error != null || qrData == null) {
    showAppSnackBar(context, error ?? 'Unable to load UPI QR.', isError: true);
    return;
  }

  final data = qrData;
  final bytes = base64Decode(data.qrCodeBase64);

  await showDialog<void>(
    context: context,
    builder: (dialogCtx) => AlertDialog(
      title: Text('UPI Payment — ${data.monthYear}'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(data.tenantName, style: const TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Text(
              '₹${data.amount}',
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.bold,
                color: Colors.green.shade800,
              ),
            ),
            const SizedBox(height: 12),
            Image.memory(bytes, width: 220, height: 220, fit: BoxFit.contain),
            const SizedBox(height: 8),
            Text(data.note, textAlign: TextAlign.center, style: const TextStyle(fontSize: 12)),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogCtx),
          child: const Text('Close'),
        ),
        FilledButton.icon(
          icon: const Icon(Icons.payment),
          label: const Text('Pay via UPI App'),
          onPressed: () async {
            final uri = Uri.parse(data.upiLink);
            final launched = await launchUrl(uri, mode: LaunchMode.externalApplication);
            if (!launched && dialogCtx.mounted) {
              showAppSnackBar(dialogCtx, 'No UPI app found on this device.', isError: true);
            }
          },
        ),
      ],
    ),
  );
}
