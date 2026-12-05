import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/map_pin_picker.dart';

class DestinationSearchScreen extends ConsumerStatefulWidget {
  final bool isSelectingOrigin;
  final bool returnToCaller;

  const DestinationSearchScreen({
    super.key,
    this.isSelectingOrigin = false,
    this.returnToCaller = false,
  });

  @override
  ConsumerState<DestinationSearchScreen> createState() =>
      _DestinationSearchScreenState();
}

class _DestinationSearchScreenState
    extends ConsumerState<DestinationSearchScreen> {
  static const _railQuickHubs = [
    'New Delhi',
    'CSMT',
    'Dadar',
    'Pune',
    'Ahmedabad',
    'Jaipur',
    'Patna',
    'Bengaluru City',
    'Chennai Central',
    'Howrah',
  ];

  static const _busQuickHubs = [
    'Andheri Station',
    'Dadar East ST',
    'BKC',
    'SEEPZ',
    'Borivali ST',
    'Pune Shivajinagar ST',
    'Nashik CBS',
    'Surat ST',
    'Panaji ST',
    'Bengaluru Majestic',
  ];

  final _controller = TextEditingController();
  Timer? _debounce;
  List<LocationResult> _results = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _runSearch('');
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _controller.dispose();
    super.dispose();
  }

  void _onQueryChanged(String query) {
    setState(() {});
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 260), () {
      _runSearch(query);
    });
  }

  Future<void> _runSearch(String query) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    final origin = ref.read(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    final activeMode = ref.read(preferredTravelModeProvider);
    try {
      final items = await ref.read(apiClientProvider).searchLocations(
            query: query,
            lat: origin.lat,
            lng: origin.lng,
            mode: activeMode.apiValue,
          );
      if (mounted) {
        setState(() {
          _results = items;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  IconData _iconForResult(LocationResult item) {
    final sub = item.subtitle.toLowerCase();
    if (item.source == 'saved_place') return Icons.star_rounded;
    if (sub.contains('metro')) return Icons.subway_rounded;
    if (sub.contains('monorail')) return Icons.tram_rounded;
    if (sub.contains('railway') ||
        sub.contains('rajdhani') ||
        sub.contains('express') ||
        sub.contains('shatabdi') ||
        sub.contains('duronto') ||
        sub.contains('mail')) {
      return Icons.directions_railway_rounded;
    }
    if (item.source == 'transit_stop') return Icons.directions_bus_rounded;
    return Icons.place_rounded;
  }

  Future<void> _handleSelection(LocationResult item) async {
    if (widget.isSelectingOrigin) {
      ref.read(currentLocationProvider.notifier).selectPreset(
            LatLngPoint(
              lat: item.lat,
              lng: item.lng,
              label: item.name,
            ),
          );
      if (mounted) context.pop(true);
      return;
    }

    if (widget.returnToCaller) {
      if (mounted) context.pop(item);
      return;
    }

    if (mounted) {
      context.push(
        '/results',
        extra: {
          'destLat': item.lat,
          'destLng': item.lng,
          'destName': item.name,
        },
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final activeMode = ref.watch(preferredTravelModeProvider);
    final isBusMode = activeMode.category == 'bus';
    final isRailMode = activeMode.category == 'train';
    final quickHubs = isRailMode ? _railQuickHubs : _busQuickHubs;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              widget.isSelectingOrigin
                  ? 'Choose Starting Point (From)'
                  : 'Choose Destination (To)',
              style: const TextStyle(fontSize: 17),
            ),
            if (isBusMode || isRailMode)
              Text(
                isBusMode
                    ? 'Showing Bus Stops & Interstate Bus Stands only'
                    : 'Showing Railway Stations, Trains & Metro only',
                style: const TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: AppColors.primaryDark,
                ),
              ),
          ],
        ),
        actions: [
          TextButton.icon(
            onPressed: () async {
              final origin = ref.read(currentLocationProvider).valueOrNull ??
                  MumbaiPresetLocation.andheriEast;
              final picked = await showMapPinPicker(
                context,
                apiClient: ref.read(apiClientProvider),
                initialLat: origin.lat,
                initialLng: origin.lng,
                title: widget.isSelectingOrigin
                    ? 'Pick Starting Spot on Map'
                    : 'Pick Destination on Map',
              );
              if (picked != null && mounted) {
                await _handleSelection(picked);
              }
            },
            icon: const Icon(Icons.pin_drop_rounded, size: 18),
            label: const Text('Map'),
          ),
        ],
      ),
      body: Column(
        children: [
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
            child: Column(
              children: [
                TextField(
                  controller: _controller,
                  autofocus: true,
                  textInputAction: TextInputAction.search,
                  onChanged: _onQueryChanged,
                  onSubmitted: _runSearch,
                  decoration: InputDecoration(
                    hintText: isRailMode
                        ? 'Search railway station, train name/no. (e.g. Rajdhani, 12951, Delhi)...'
                        : isBusMode
                            ? 'Search bus stop, ST stand, or bus route (e.g. Shivneri, Dadar)...'
                            : (widget.isSelectingOrigin
                                ? 'Search starting stop, station, or city...'
                                : 'Search any station, bus stop, or city across India...'),
                    prefixIcon: Icon(
                      widget.isSelectingOrigin
                          ? Icons.my_location_rounded
                          : (isRailMode
                              ? Icons.directions_railway_rounded
                              : isBusMode
                                  ? Icons.directions_bus_rounded
                                  : Icons.search_rounded),
                    ),
                    suffixIcon: _controller.text.isNotEmpty
                        ? IconButton(
                            icon: const Icon(Icons.clear_rounded),
                            onPressed: () {
                              _controller.clear();
                              _runSearch('');
                            },
                          )
                        : null,
                  ),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  height: 36,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: quickHubs.length,
                    separatorBuilder: (_, __) => const SizedBox(width: 8),
                    itemBuilder: (context, idx) {
                      final hub = quickHubs[idx];
                      return ActionChip(
                        label: Text(hub, style: const TextStyle(fontSize: 12.5)),
                        onPressed: () {
                          _controller.text = hub;
                          _runSearch(hub);
                        },
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
          if (widget.isSelectingOrigin)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
              child: Card(
                color: AppColors.liveGreenBg,
                child: ListTile(
                  leading: const CircleAvatar(
                    backgroundColor: AppColors.liveGreen,
                    child: Icon(Icons.my_location_rounded,
                        color: Colors.white, size: 20),
                  ),
                  title: const Text(
                    'Use My Current GPS Location',
                    style: TextStyle(
                      fontWeight: FontWeight.w800,
                      color: AppColors.textPrimary,
                    ),
                  ),
                  subtitle: const Text(
                      'Uses device GPS (or browser location in Chrome)'),
                  onTap: () async {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(
                        content: Text('Detecting your GPS location...'),
                        duration: Duration(seconds: 2),
                      ),
                    );
                    await ref
                        .read(currentLocationProvider.notifier)
                        .detectCurrentLocation();
                    if (!context.mounted) return;
                    ScaffoldMessenger.of(context).hideCurrentSnackBar();
                    final result = ref.read(currentLocationProvider).valueOrNull;
                    if (result != null && result.isGps) {
                      if (result.statusMessage != null) {
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(content: Text(result.statusMessage!)),
                        );
                      }
                      context.pop(true);
                    } else if (result?.statusMessage != null) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(result!.statusMessage!)),
                      );
                    }
                  },
                ),
              ),
            ),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _error != null
                    ? Center(
                        child: Padding(
                          padding: const EdgeInsets.all(24),
                          child: Text('Search error: $_error'),
                        ),
                      )
                    : _results.isEmpty
                        ? const Center(
                            child: Padding(
                              padding: EdgeInsets.all(24),
                              child: Text(
                                'No matching places found. Try a broader area name like Dadar, Sanpada, Pune, or Thane.',
                                textAlign: TextAlign.center,
                              ),
                            ),
                          )
                        : ListView.separated(
                            padding: const EdgeInsets.all(14),
                            itemCount: _results.length,
                            separatorBuilder: (_, __) =>
                                const SizedBox(height: 6),
                            itemBuilder: (context, idx) {
                              final item = _results[idx];
                              return Card(
                                child: ListTile(
                                  leading: CircleAvatar(
                                    backgroundColor: AppColors.primarySoft,
                                    child: Icon(_iconForResult(item),
                                        color: AppColors.primaryDark),
                                  ),
                                  title: Text(
                                    item.name,
                                    style: const TextStyle(
                                        fontWeight: FontWeight.w600),
                                  ),
                                  subtitle: Text(item.subtitle),
                                  trailing: const Icon(
                                      Icons.arrow_forward_ios_rounded,
                                      size: 15),
                                  onTap: () => _handleSelection(item),
                                ),
                              );
                            },
                          ),
          ),
        ],
      ),
    );
  }
}
