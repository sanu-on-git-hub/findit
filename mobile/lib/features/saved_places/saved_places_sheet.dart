import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';

class SavedPlacesSheet extends ConsumerStatefulWidget {
  const SavedPlacesSheet({super.key});

  @override
  ConsumerState<SavedPlacesSheet> createState() => _SavedPlacesSheetState();
}

class _SavedPlacesSheetState extends ConsumerState<SavedPlacesSheet> {
  final _labelCtrl = TextEditingController(text: 'Office');
  final _nameCtrl = TextEditingController();
  bool _saving = false;

  @override
  void dispose() {
    _labelCtrl.dispose();
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_labelCtrl.text.trim().isEmpty || _nameCtrl.text.trim().isEmpty) {
      return;
    }
    setState(() => _saving = true);
    final pt = ref.read(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    try {
      await ref.read(apiClientProvider).createSavedPlace(
            label: _labelCtrl.text.trim(),
            placeName: _nameCtrl.text.trim(),
            lat: pt.lat,
            lng: pt.lng,
          );
      if (mounted) Navigator.pop(context);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 4, 20, 24 + bottomInset),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Save a daily destination',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 14),
          TextField(
            controller: _labelCtrl,
            decoration: const InputDecoration(
              labelText: 'Shortcut label (Home, Office, College)',
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _nameCtrl,
            decoration: const InputDecoration(
              labelText: 'Place name (e.g., BKC Diamond Gate)',
            ),
          ),
          const SizedBox(height: 16),
          ElevatedButton(
            onPressed: _saving ? null : _save,
            child: Text(_saving ? 'Saving...' : 'Save Shortcut'),
          ),
        ],
      ),
    );
  }
}
