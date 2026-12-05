import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/shared/models/transit_models.dart';

class MumbaiPresetLocation {
  static const andheriEast = LatLngPoint(
    lat: 19.1197,
    lng: 72.8482,
    label: 'Mumbai • Andheri (E)',
  );
  static const bkc = LatLngPoint(
    lat: 19.0653,
    lng: 72.8669,
    label: 'Mumbai • BKC',
  );
  static const dadar = LatLngPoint(
    lat: 19.0185,
    lng: 72.8479,
    label: 'Mumbai • Dadar TT',
  );
  static const csmt = LatLngPoint(
    lat: 18.9398,
    lng: 72.8355,
    label: 'Mumbai • CSMT / Fort',
  );
  static const thaneWest = LatLngPoint(
    lat: 19.1860,
    lng: 72.9759,
    label: 'Thane Station (W)',
  );
  static const vashi = LatLngPoint(
    lat: 19.0757,
    lng: 72.9989,
    label: 'Navi Mumbai • Vashi',
  );
  static const pune = LatLngPoint(
    lat: 18.5204,
    lng: 73.8567,
    label: 'Pune • Shivajinagar',
  );
  static const delhi = LatLngPoint(
    lat: 28.6315,
    lng: 77.2167,
    label: 'Delhi • Connaught Place',
  );
  static const bengaluru = LatLngPoint(
    lat: 12.9766,
    lng: 77.5713,
    label: 'Bengaluru • Majestic',
  );
  static const hyderabad = LatLngPoint(
    lat: 17.4399,
    lng: 78.4983,
    label: 'Hyderabad • Secunderabad',
  );

  static const presets = [
    andheriEast,
    bkc,
    dadar,
    csmt,
    thaneWest,
    vashi,
    pune,
    delhi,
    bengaluru,
    hyderabad,
  ];
}

bool _isWithinIndia(double lat, double lng) {
  return lat >= 6.5 && lat <= 37.5 && lng >= 68.0 && lng <= 97.5;
}

String _formatAccuracy(double accuracyM) {
  if (accuracyM >= 1000) {
    return '±${(accuracyM / 1000).toStringAsFixed(1)} km';
  }
  return '±${accuracyM.round()} m';
}

enum TravelPreferenceMode {
  all('all', 'All Modes', 'Bus + Local + Express + Metro', 'All', 'all'),
  bus('bus', 'All Buses', 'City Bus + Express / Interstate Bus', 'All Buses', 'bus'),
  cityBus('city_bus', 'City Bus', 'BEST, TMT, NMMT, KDMT, VVMT local', 'City Bus', 'bus'),
  expressBus('express_bus', 'Express / Interstate Bus', 'MSRTC Shivneri, Pune, Surat, Nashik, Goa', 'Express Bus', 'bus'),
  train('train', 'All Trains', 'Local + Express + Metro + Monorail', 'All Trains', 'train'),
  local('local', 'Local Train', 'WR, CR, Harbour, Trans-Harbour', 'Local Train', 'train'),
  expressTrain('express_train', 'Express / Interstate Train', 'Pune, Gujarat, Nashik, Goa, Delhi', 'Express Rail', 'train'),
  metro('metro', 'Metro', 'Lines 1, 2A, 3 & 7', 'Metro', 'train'),
  mono('mono', 'Monorail', 'Chembur ↔ Jacob Circle Line 1', 'Monorail', 'train');

  final String apiValue;
  final String title;
  final String subtitle;
  final String shortLabel;
  final String category; // all | bus | train

  const TravelPreferenceMode(
    this.apiValue,
    this.title,
    this.subtitle,
    this.shortLabel,
    this.category,
  );

  static List<TravelPreferenceMode> subModesForCategory(String category) {
    return TravelPreferenceMode.values
        .where((m) => m.category == category)
        .toList();
  }
}

final preferredTravelModeProvider =
    StateProvider<TravelPreferenceMode>((ref) => TravelPreferenceMode.all);

final locationModePromptTickProvider = StateProvider<int>((ref) => 0);

class LocationController extends StateNotifier<AsyncValue<LatLngPoint>> {
  final Ref _ref;
  final TrackerApiClient _api;
  bool _startupAttempted = false;
  bool _manualSelected = false;
  StreamSubscription<Position>? _refineSub;
  StreamSubscription<ServiceStatus>? _serviceStatusSub;
  StreamSubscription<Position>? _passiveMoveSub;
  Timer? _refineTimer;
  DateTime? _lastFixAt;

  LocationController(this._ref, this._api)
      : super(const AsyncValue.data(MumbaiPresetLocation.andheriEast)) {
    if (!kIsWeb) {
      try {
        _serviceStatusSub = Geolocator.getServiceStatusStream().listen((status) {
          if (status == ServiceStatus.enabled && !_manualSelected) {
            _startupAttempted = false;
            detectCurrentLocation();
          }
        }, onError: (_) {});
      } catch (_) {}
    }
  }

  @override
  void dispose() {
    _stopRefinement();
    _stopPassiveMoveWatch();
    _serviceStatusSub?.cancel();
    super.dispose();
  }

  void _stopRefinement() {
    _refineSub?.cancel();
    _refineSub = null;
    _refineTimer?.cancel();
    _refineTimer = null;
  }

  void _stopPassiveMoveWatch() {
    _passiveMoveSub?.cancel();
    _passiveMoveSub = null;
  }

  void _startPassiveMoveWatch() {
    if (kIsWeb) return;
    _stopPassiveMoveWatch();
    try {
      _passiveMoveSub = Geolocator.getPositionStream(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.medium,
          distanceFilter: 150,
        ),
      ).listen(
        (pos) async {
          if (!mounted || _manualSelected) {
            _stopPassiveMoveWatch();
            return;
          }
          if (!_isWithinIndia(pos.latitude, pos.longitude)) return;
          final current = state.valueOrNull;
          if (current != null) {
            final movedM = Geolocator.distanceBetween(
              current.lat,
              current.lng,
              pos.latitude,
              pos.longitude,
            );
            if (movedM < 120) return;
          }
          _lastFixAt = DateTime.now();
          await _applyPosition(pos, resolveLabel: true);
        },
        onError: (_) => _stopPassiveMoveWatch(),
      );
    } catch (_) {}
  }

  Future<void> detectOnStartup() async {
    if (_startupAttempted || _manualSelected) return;
    _startupAttempted = true;
    await detectCurrentLocation();
  }

  Future<void> refreshIfStale({Duration maxAge = const Duration(seconds: 75)}) async {
    if (_manualSelected) return;
    final age = _lastFixAt == null ? const Duration(hours: 1) : DateTime.now().difference(_lastFixAt!);
    if (age >= maxAge) {
      await detectCurrentLocation();
    }
  }

  /// Automatically retries GPS when the user turns Location ON and resumes the app.
  Future<void> refreshOnResume() async {
    if (_manualSelected || state.isLoading) return;
    final current = state.valueOrNull;
    if (current == null || !current.isGps) {
      await detectCurrentLocation();
    }
  }

  Future<Position?> _acquireBestPosition() async {
    if (kIsWeb) {
      for (final (acc, secs) in const [
        (LocationAccuracy.high, 7),
        (LocationAccuracy.medium, 6),
        (LocationAccuracy.low, 5),
      ]) {
        try {
          return await Geolocator.getCurrentPosition(
            locationSettings: LocationSettings(
              accuracy: acc,
              timeLimit: Duration(seconds: secs),
            ),
          );
        } catch (e) {
          if (e is PermissionDeniedException) rethrow;
        }
      }
      try {
        return await Geolocator.getPositionStream(
          locationSettings: const LocationSettings(
            accuracy: LocationAccuracy.low,
          ),
        ).first.timeout(const Duration(seconds: 5));
      } catch (_) {}
      return null;
    }

    for (final (acc, secs) in const [
      (LocationAccuracy.high, 7),
      (LocationAccuracy.low, 5),
    ]) {
      try {
        return await Geolocator.getCurrentPosition(
          locationSettings: LocationSettings(
            accuracy: acc,
            timeLimit: Duration(seconds: secs),
          ),
        );
      } catch (e) {
        if (e is PermissionDeniedException ||
            e is LocationServiceDisabledException) {
          rethrow;
        }
      }
    }
    if (defaultTargetPlatform == TargetPlatform.android) {
      try {
        return await Geolocator.getCurrentPosition(
          locationSettings: AndroidSettings(
            accuracy: LocationAccuracy.medium,
            forceLocationManager: true,
            timeLimit: const Duration(seconds: 5),
          ),
        );
      } catch (_) {}
    }
    try {
      return await Geolocator.getPositionStream(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.low,
        ),
      ).first.timeout(const Duration(seconds: 5));
    } catch (_) {}
    try {
      return await Geolocator.getLastKnownPosition();
    } catch (_) {
      return null;
    }
  }

  Future<String?> _resolveReadableLabel(double lat, double lng) async {
    final resolved = await _api.reverseGeocode(lat: lat, lng: lng);
    if (resolved != null && resolved.name.trim().isNotEmpty) {
      return resolved.name.trim();
    }
    try {
      final stops = await _api.fetchNearbyStops(
        lat: lat,
        lng: lng,
        radiusM: 2000,
        limit: 1,
      );
      if (stops.isNotEmpty) {
        return 'Near ${stops.first.name}';
      }
    } catch (_) {}
    return null;
  }

  Future<void> _applyPosition(
    Position pos, {
    required bool resolveLabel,
    bool emitPromptTick = false,
  }) async {
    if (!mounted || _manualSelected || !_isWithinIndia(pos.latitude, pos.longitude)) {
      return;
    }
    final isApprox = pos.accuracy > 1800;
    final accText = _formatAccuracy(pos.accuracy);
    final coordText =
        '${pos.latitude.toStringAsFixed(4)}, ${pos.longitude.toStringAsFixed(4)}';
    final warning = isApprox
        ? 'Low-accuracy ${kIsWeb ? "browser Wi-Fi/IP" : "network"} fix ($accText at $coordText). Refining GPS or tap Pick Exact Area.'
        : null;

    final existing = state.valueOrNull;
    final movedM = existing != null
        ? Geolocator.distanceBetween(
            existing.lat,
            existing.lng,
            pos.latitude,
            pos.longitude,
          )
        : 9999.0;
    final keepLabel = existing != null &&
        movedM < 55 &&
        !existing.label.startsWith('GPS (') &&
        existing.isGps;

    state = AsyncValue.data(
      LatLngPoint(
        lat: pos.latitude,
        lng: pos.longitude,
        label: keepLabel
            ? existing.label
            : 'GPS (${pos.latitude.toStringAsFixed(3)}, ${pos.longitude.toStringAsFixed(3)})',
        accuracyM: pos.accuracy,
        isApproximate: isApprox,
        isGps: true,
        statusMessage: warning,
      ),
    );

    if (resolveLabel && !keepLabel) {
      final readableName = await _resolveReadableLabel(
        pos.latitude,
        pos.longitude,
      );
      if (!mounted || _manualSelected) return;
      if (readableName != null) {
        final current = state.valueOrNull;
        if (current != null &&
            current.lat == pos.latitude &&
            current.lng == pos.longitude) {
          state = AsyncValue.data(
            current.copyWith(label: readableName),
          );
        }
      }
    }
    if (emitPromptTick) {
      _ref.read(locationModePromptTickProvider.notifier).state++;
    }
  }

  void _startPrecisionRefinement(Position initialPos) {
    _stopRefinement();
    if (initialPos.accuracy <= 35) return;

    double bestAccuracy = initialPos.accuracy;
    DateTime lastLabelAt = DateTime.now();

    try {
      _refineSub = Geolocator.getPositionStream(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.bestForNavigation,
          distanceFilter: 4,
        ),
      ).listen(
        (pos) async {
          if (!mounted || _manualSelected) {
            _stopRefinement();
            return;
          }
          if (!_isWithinIndia(pos.latitude, pos.longitude)) return;

          final significantlySharper = pos.accuracy + 5 < bestAccuracy;
          final meaningfulMove = state.valueOrNull != null &&
              Geolocator.distanceBetween(
                    state.valueOrNull!.lat,
                    state.valueOrNull!.lng,
                    pos.latitude,
                    pos.longitude,
                  ) >=
                  15;
          if (!significantlySharper &&
              !(meaningfulMove && pos.accuracy <= bestAccuracy * 1.25)) {
            return;
          }

          bestAccuracy = pos.accuracy < bestAccuracy ? pos.accuracy : bestAccuracy;
          final shouldResolve =
              DateTime.now().difference(lastLabelAt).inSeconds >= 3;
          if (shouldResolve) lastLabelAt = DateTime.now();

          await _applyPosition(pos, resolveLabel: shouldResolve);
          if (pos.accuracy <= 35) {
            _stopRefinement();
          }
        },
        onError: (_) => _stopRefinement(),
      );
      _refineTimer = Timer(const Duration(seconds: 16), _stopRefinement);
    } catch (_) {}
  }

  Future<void> detectCurrentLocation() async {
    _manualSelected = false;
    _stopRefinement();
    _stopPassiveMoveWatch();
    final previous =
        state.valueOrNull ?? MumbaiPresetLocation.andheriEast;
    state = const AsyncValue.loading();
    try {
      if (!kIsWeb) {
        final enabled = await Geolocator.isLocationServiceEnabled();
        if (!enabled) {
          if (!mounted) return;
          state = AsyncValue.data(
            previous.copyWith(
              isGps: false,
              statusMessage:
                  'Phone GPS / Location is turned OFF. Turn on Location or tap Pick Exact Area.',
            ),
          );
          return;
        }
      }

      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied ||
          permission == LocationPermission.deniedForever) {
        if (!mounted) return;
        state = AsyncValue.data(
          previous.copyWith(
            isGps: false,
            statusMessage: permission == LocationPermission.deniedForever
                ? 'Location permission is blocked in browser/phone settings. Allow location in site settings or tap Pick Exact Area.'
                : 'Location permission denied. Allow access or tap Pick Exact Area.',
          ),
        );
        return;
      }

      if (!kIsWeb) {
        try {
          final cached = await Geolocator.getLastKnownPosition();
          if (cached != null &&
              _isWithinIndia(cached.latitude, cached.longitude) &&
              DateTime.now().difference(cached.timestamp).inSeconds <= 180 &&
              cached.accuracy <= 200) {
            await _applyPosition(cached, resolveLabel: false);
          }
        } catch (_) {}
      }

      final pos = await _acquireBestPosition();
      if (pos == null) {
        if (!mounted) return;
        state = AsyncValue.data(
          previous.copyWith(
            isGps: false,
            statusMessage:
                'Could not acquire GPS fix in time. Tap Pick Exact Area to set your starting stop.',
          ),
        );
        return;
      }

      if (!_isWithinIndia(pos.latitude, pos.longitude)) {
        if (!mounted) return;
        state = AsyncValue.data(
          previous.copyWith(
            isGps: false,
            statusMessage:
                'Detected (${pos.latitude.toStringAsFixed(2)}, ${pos.longitude.toStringAsFixed(2)}) outside India (check VPN). Keeping ${previous.label}.',
          ),
        );
        return;
      }

      _lastFixAt = DateTime.now();
      await _applyPosition(pos, resolveLabel: true, emitPromptTick: true);
      _startPrecisionRefinement(pos);
      _startPassiveMoveWatch();
    } on PermissionDeniedException {
      if (!mounted) return;
      state = AsyncValue.data(
        previous.copyWith(
          isGps: false,
          statusMessage:
              'Location permission blocked by browser/device. Enable permission for this site or tap Pick Exact Area.',
        ),
      );
    } on LocationServiceDisabledException {
      if (!mounted) return;
      state = AsyncValue.data(
        previous.copyWith(
          isGps: false,
          statusMessage:
              'Windows/Device Location service is OFF. Enable Location in OS Privacy settings or tap Pick Exact Area.',
        ),
      );
    } on TimeoutException {
      if (!mounted) return;
      state = AsyncValue.data(
        previous.copyWith(
          isGps: false,
          statusMessage:
              'Location request timed out${kIsWeb ? " in browser (turn on Windows Location Services)" : ""}. Tap Pick Exact Area.',
        ),
      );
    } catch (e) {
      if (!mounted) return;
      state = AsyncValue.data(
        previous.copyWith(
          isGps: false,
          statusMessage:
              'Location unavailable (${e.runtimeType}). Tap Pick Exact Area to set your starting stop.',
        ),
      );
    }
  }

  void selectPreset(LatLngPoint point, {bool promptTravelMode = true}) {
    _manualSelected = true;
    _stopRefinement();
    _stopPassiveMoveWatch();
    state = AsyncValue.data(
      point.copyWith(
        isGps: false,
        isApproximate: false,
        clearStatusMessage: true,
      ),
    );
    if (promptTravelMode) {
      _ref.read(locationModePromptTickProvider.notifier).state++;
    }
  }
}

final currentLocationProvider =
    StateNotifierProvider<LocationController, AsyncValue<LatLngPoint>>(
  (ref) => LocationController(ref, ref.watch(apiClientProvider)),
);
