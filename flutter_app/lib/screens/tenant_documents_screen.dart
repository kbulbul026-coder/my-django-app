import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../models/rental_models.dart';
import '../services/rental_service.dart';
import '../widgets/common_widgets.dart';
import '../widgets/document_viewer.dart';

class TenantDocumentsScreen extends StatefulWidget {
  final RentalService service;
  final UserProfile user;
  final int tenantId;
  final String tenantName;

  const TenantDocumentsScreen({
    super.key,
    required this.service,
    required this.user,
    required this.tenantId,
    required this.tenantName,
  });

  @override
  State<TenantDocumentsScreen> createState() => _TenantDocumentsScreenState();
}

class _TenantDocumentsScreenState extends State<TenantDocumentsScreen> {
  List<DocumentItem> _docs = [];
  bool _loading = true;
  bool _uploading = false;

  static const _docTypes = <MapEntry<String, String>>[
    MapEntry('AADHAAR', 'Aadhaar Card'),
    MapEntry('AGREEMENT', 'Rent Agreement'),
    MapEntry('PHOTO', 'Photo'),
    MapEntry('POLICE', 'Police Verification'),
    MapEntry('OTHER', 'Other'),
  ];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final docs = await widget.service.fetchTenantDocuments(widget.tenantId);
      if (!mounted) return;
      setState(() {
        _docs = docs;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _loading = false);
      showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  Future<void> _pickAndUpload({required bool useCamera}) async {
    String? filename;
    Uint8List? bytes;

    try {
      if (useCamera) {
        final picked = await ImagePicker().pickImage(
          source: ImageSource.camera,
          imageQuality: 85,
        );
        if (picked == null) return;
        filename = picked.name;
        bytes = await picked.readAsBytes();
      } else {
        final result = await FilePicker.platform.pickFiles(
          type: FileType.custom,
          allowedExtensions: ['pdf', 'jpg', 'jpeg', 'png', 'webp'],
          withData: true,
        );
        if (result == null || result.files.isEmpty) return;
        final f = result.files.first;
        filename = f.name;
        bytes = f.bytes;
      }
    } catch (e) {
      if (mounted) showAppSnackBar(context, 'File pick failed: $e', isError: true);
      return;
    }

    if (!mounted) return;
    if (bytes == null || filename.isEmpty) {
      showAppSnackBar(context, 'Could not read selected file.', isError: true);
      return;
    }

    var selectedType = 'AADHAAR';
    final titleCtrl = TextEditingController();

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: const Text('Upload Document'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('File: $filename', style: const TextStyle(fontSize: 12)),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              initialValue: selectedType,
              decoration: const InputDecoration(labelText: 'Document Type'),
              items: _docTypes
                  .map((e) => DropdownMenuItem(value: e.key, child: Text(e.value)))
                  .toList(),
              onChanged: (v) {
                if (v != null) selectedType = v;
              },
            ),
            const SizedBox(height: 8),
            TextField(
              controller: titleCtrl,
              decoration: const InputDecoration(labelText: 'Title (Optional)'),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogCtx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogCtx, true),
            child: const Text('Upload'),
          ),
        ],
      ),
    );

    final title = titleCtrl.text.trim();
    titleCtrl.dispose();
    if (confirmed != true) return;

    setState(() => _uploading = true);
    try {
      await widget.service.uploadTenantDocument(
        widget.tenantId,
        documentType: selectedType,
        title: title,
        filename: filename,
        bytes: bytes,
      );
      if (mounted) showAppSnackBar(context, 'Document uploaded.');
      await _load();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _confirmDelete(DocumentItem doc) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Document'),
        content: Text('Delete ${doc.title.isNotEmpty ? doc.title : doc.documentTypeDisplay}?'),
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
      await widget.service.deleteDocument(doc.id);
      if (mounted) showAppSnackBar(context, 'Document deleted.');
      await _load();
    } catch (e) {
      if (mounted) showAppSnackBar(context, e.toString(), isError: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text('${widget.tenantName} — Documents')),
      body: RefreshIndicator(
        onRefresh: _load,
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _docs.isEmpty
                ? ListView(
                    children: const [
                      SizedBox(height: 120),
                      Center(child: Text('No documents uploaded.')),
                    ],
                  )
                : ListView.builder(
                    padding: const EdgeInsets.all(12),
                    itemCount: _docs.length,
                    itemBuilder: (_, idx) {
                      final d = _docs[idx];
                      return Card(
                        child: ListTile(
                          leading: const Icon(Icons.description_outlined),
                          title: Text(d.title.isNotEmpty ? d.title : d.documentTypeDisplay),
                          subtitle: Text(d.documentTypeDisplay),
                          onTap: () => openDocumentPreview(context, widget.service, d),
                          trailing: widget.user.isOwner
                              ? IconButton(
                                  icon: const Icon(Icons.delete_outline, color: Colors.red),
                                  onPressed: () => _confirmDelete(d),
                                )
                              : const Icon(Icons.visibility_outlined),
                        ),
                      );
                    },
                  ),
      ),
      floatingActionButton: widget.user.isOwner
          ? Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                FloatingActionButton.small(
                  heroTag: 'camera_doc_fab',
                  tooltip: 'Capture Photo',
                  onPressed: _uploading ? null : () => _pickAndUpload(useCamera: true),
                  child: const Icon(Icons.camera_alt),
                ),
                const SizedBox(height: 10),
                FloatingActionButton.extended(
                  heroTag: 'pick_doc_fab',
                  onPressed: _uploading ? null : () => _pickAndUpload(useCamera: false),
                  icon: _uploading
                      ? const SizedBox(
                          height: 18,
                          width: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.upload_file),
                  label: const Text('Upload File'),
                ),
              ],
            )
          : null,
    );
  }
}
