import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart' as ll;
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';

/// Opens a full-screen OpenStreetMap pin picker so commuters can tap or pan to
/// any exact street, gali, building gate, or stop without typing.
Future<LocationResult?> showMapPinPicker(
  BuildContext context, {
  required TrackerApiClient apiClient,
  required double initialLat,
  required double initialLng,
  String title = 'Drop Pin on Map',
}) {
  return Navigator.of(context).push<LocationResult>(
    MaterialPageRoute(
      fullscreenDialog: true,
      builder: (_) => _MapPinPickerPage(
        apiClient: apiClient,
        initialLat: initialLat,
        initialLng: initialLng,
        title: title,
      ),
    ),
  );
}

class _MapPinPickerPage extends StatefulWidget {
  final TrackerApiClient apiClient;
  final double initialLat;
  final double initialLng;
  final String title;

  const _MapPinPickerPage({
    required this.apiClient,
    required this.initialLat,
    required this.initialLng,
    required this.title,
  });

  @override
  State<_MapPinPickerPage> createState() => _MapPinPickerPageState();
}

class _MapPinPickerPageState extends State<_MapPinPickerPage> {
  final MapController _ctrl = MapController();
  late ll.LatLng _center;
  Timer? _debounce;
  LocationResult? _resolved;
  bool _resolving = true;

  @override
  void initState() {
    super.initState();
    _center = ll.LatLng(widget.initialLat, widget.initialLng);
    _lookup(_center);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _ctrl.dispose();
    super.dispose();
  }

  void _onCenterChanged(ll.LatLng pos) {
    _center = pos;
    _debounce?.cancel();
    if (mounted) {
      setState(() => _resolving = true);
    }
    _debounce = Timer(const Duration(milliseconds: 380), () => _lookup(pos));
  }

  Future<void> _lookup(ll.LatLng pos) async {
    final res = await widget.apiClient.reverseGeocode(
      lat: pos.latitude,
      lng: pos.longitude,
    );
    if (!mounted) return;
    if ((pos.latitude - _center.latitude).abs() > 0.0005 ||
        (pos.longitude - _center.longitude).abs() > 0.0005) {
      return;
    }
    setState(() {
      _resolved = res;
      _resolving = false;
    });
  }

  void _confirm() {
    final label = _resolved?.name.isNotEmpty == true
        ? _resolved!.name
        : 'Pinned (${_center.latitude.toStringAsFixed(4)}, ${_center.longitude.toStringAsFixed(4)})';
    final sub = _resolved?.subtitle ?? 'Selected directly on map';
    Navigator.of(context).pop(
      LocationResult(
        placeId: 'map:${_center.latitude.toStringAsFixed(5)},${_center.longitude.toStringAsFixed(5)}',
        name: label,
        subtitle: sub,
        lat: _center.latitude,
        lng: _center.longitude,
        source: _resolved?.source ?? 'landmark',
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      body: Stack(
        children: [
          FlutterMap(
            mapController: _ctrl,
            options: MapOptions(
              initialCenter: _center,
              initialZoom: 15.5,
              interactionOptions: const InteractionOptions(
                flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
              ),
              onTap: (_, point) {
                try {
                  _ctrl.move(point, _ctrl.camera.zoom);
                } catch (_) {}
                _onCenterChanged(point);
              },
              onPositionChanged: (camera, hasGesture) {
                if (hasGesture) {
                  _onCenterChanged(camera.center);
                }
              },
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.example.tracker',
              ),
            ],
          ),
          // Fixed center crosshair pin
          const IgnorePointer(
            child: Center(
              child: Padding(
                padding: EdgeInsets.only(bottom: 34),
                child: Icon(
                  Icons.location_on_rounded,
                  size: 44,
                  color: AppColors.primaryDark,
                ),
              ),
            ),
          ),
          // Bottom confirmation card
          Positioned(
            left: 14,
            right: 14,
            bottom: 16,
            child: SafeArea(
              child: Card(
                elevation: 6,
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Move map or tap any spot',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: AppColors.textSecondary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        _resolving
                            ? 'Resolving nearby stop & road...'
                            : (_resolved?.name ??
                                'GPS (${_center.latitude.toStringAsFixed(4)}, ${_center.longitude.toStringAsFixed(4)})'),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      if (!_resolving && (_resolved?.subtitle ?? '').isNotEmpty)
                        Text(
                          _resolved!.subtitle,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 12.5,
                            color: AppColors.textSecondary,
                          ),
                        ),
                      const SizedBox(height: 12),
                      ElevatedButton.icon(
                        onPressed: _confirm,
                        icon: const Icon(Icons.check_circle_rounded),
                        label: const Text('Use This Exact Location'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
