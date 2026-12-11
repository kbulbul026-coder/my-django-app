import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import 'common_widgets.dart';

bool _looksLikePdf(Uint8List bytes) {
  return bytes.length >= 4 &&
      bytes[0] == 0x25 &&
      bytes[1] == 0x50 &&
      bytes[2] == 0x44 &&
      bytes[3] == 0x46;
}

Future<void> openDocumentPreview(
  BuildContext context,
  RentalService service,
  DocumentItem doc,
) async {
  Uint8List? bytes;
  String? error;

  try {
    bytes = await service.downloadDocumentBytes(doc.downloadUrl);
  } catch (e) {
    error = e.toString();
  }

  if (!context.mounted) return;
  if (error != null || bytes == null) {
    showAppSnackBar(context, error ?? 'Failed to open document.', isError: true);
    return;
  }

  final fileBytes = bytes;
  final isPdf = _looksLikePdf(fileBytes);
  final sizeKb = (fileBytes.length / 1024).toStringAsFixed(1);

  await showDialog<void>(
    context: context,
    builder: (dialogCtx) => AlertDialog(
      title: Text(doc.title.isNotEmpty ? doc.title : doc.documentTypeDisplay),
      content: isPdf
          ? Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.picture_as_pdf, size: 64, color: Colors.red),
                const SizedBox(height: 12),
                Text('PDF Document ($sizeKb KB)'),
                const SizedBox(height: 4),
                Text(
                  'Verified & downloaded securely with JWT auth.',
                  style: TextStyle(fontSize: 12, color: Colors.grey.shade700),
                  textAlign: TextAlign.center,
                ),
              ],
            )
          : SizedBox(
              width: 320,
              height: 360,
              child: InteractiveViewer(
                child: Image.memory(
                  fileBytes,
                  fit: BoxFit.contain,
                  errorBuilder: (_, __, ___) => Center(
                    child: Text('File downloaded ($sizeKb KB), preview unsupported.'),
                  ),
                ),
              ),
            ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.pop(dialogCtx),
          child: const Text('Close'),
        ),
      ],
    ),
  );
}
