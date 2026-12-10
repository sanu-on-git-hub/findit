import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:latlong2/latlong.dart' as ll;
import 'package:tracker/core/audio/arrival_alarm_service.dart';
import 'package:tracker/core/location/osrm_routing_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/tracking_badge.dart';
import 'package:tracker/shared/widgets/traffic_badge.dart';
import 'package:tracker/shared/widgets/transit_radar_map.dart';

class JourneyNavigationScreen extends ConsumerStatefulWidget {
  final JourneyOption option;
  final String destName;
  final double? destLat;
  final double? destLng;
  final String initialLanguage;
  final bool initialBoarded;
  final int initialStopIndex;

  const JourneyNavigationScreen({
    super.key,
    required this.option,
    required this.destName,
    this.destLat,
    this.destLng,
    this.initialLanguage = 'en',
    this.initialBoarded = false,
    this.initialStopIndex = 0,
  });

  @override
  ConsumerState<JourneyNavigationScreen> createState() =>
      _JourneyNavigationScreenState();
}

class _JourneyNavigationScreenState
    extends ConsumerState<JourneyNavigationScreen> {
  final ArrivalAlarmService _alarmService = ArrivalAlarmService();
  StreamSubscription<Position>? _gpsSub;
  Timer? _simTimer;
  Timer? _livePollTimer;
  Timer? _liveInterpTimer;

  int _activeLegIndex = 0;
  bool _boarded = false;
  int _onBusStopIndex = 0;
  double _segmentFraction = 0.0;
  bool _isMovingBetweenStops = false;
  final Map<int, DateTime> _reachedStopTimestamps = {};
  final Map<int, DateTime> _departedStopTimestamps = {};

  // Walk tracking state
  double? _initialWalkMeters;
  double? _liveWalkMeters;

  // Live bus GPS & traffic state
  Position? _lastGpsPosition;
  DateTime? _lastGpsTime;
  DateTime? _lastOnRouteGpsTime;
  DateTime? _lastTelemetrySentAt;
  int? _lastTelemetryStopIdx;
  bool _phoneGpsVerified = false;
  double _actualTraveledMeters = 0.0;
  double _liveSpeedKmh = 0;
  double _smoothedSpeedKmh = 0;
  double? _gpsOffRouteMeters;
  String _trackingSourceLabel = 'Schedule + Live Sync';
  bool _simulatingRide = false;
  bool _heavyTrafficSim = false;
  String _liveTrafficLevel = 'clear';
  String _liveTrafficLabel = 'Smooth Flow';
  int? _approachingBusEtaMin;
  List<ll.LatLng> _busRoadPath = const [];
  List<ll.LatLng> _walkToStopPath = const [];
  List<LiveMapVehicle> _liveRouteVehicles = const [];
  List<StopArrival> _stopDestArrivals = const [];
  String? _loadedArrivalsStopId;
  String? _loadedRoadRouteId;
  Position? _lastWalkPathOrigin;
  bool _journeyArrived = false;

  // Multilingual alarm state
  bool _alarmEnabled = true;
  bool _alarmOneStopBefore = false;
  String _alarmLanguage = 'en';
  String _voicePreset = 'natural';
  bool _alarmFired = false;

  String _activeVehicleWord(JourneyLeg? leg) {
    if (leg == null) return 'Ride';
    return TransitModes.vehicleWord(leg.operatorCode, leg.routeNumber);
  }

  @override
  void initState() {
    super.initState();
    _alarmLanguage = widget.initialLanguage;
    if (widget.initialBoarded) {
      final busLegIdx = widget.option.legs.indexWhere((l) => l.isBus);
      if (busLegIdx != -1) {
        _activeLegIndex = busLegIdx;
        _boarded = true;
        final stops = _stopsForBusLeg(widget.option.legs[busLegIdx]);
        if (stops.isNotEmpty) {
          _onBusStopIndex =
              widget.initialStopIndex.clamp(0, stops.length - 1);
          _trackingSourceLabel = 'Auto-Detected Onboard Ride';
        }
      }
    }
    final firstBus = _nextBusLeg;
    if (firstBus != null) {
      _liveTrafficLevel = firstBus.trafficLevel;
      _liveTrafficLabel = firstBus.trafficLabel;
      _approachingBusEtaMin = firstBus.etaMinutes;
    }
    _initWalkBaseline();
    _startGpsListener();
    _startLiveRoutePolling();
  }

  @override
  void dispose() {
    _gpsSub?.cancel();
    _simTimer?.cancel();
    _livePollTimer?.cancel();
    _liveInterpTimer?.cancel();
    _alarmService.dispose();
    super.dispose();
  }

  JourneyLeg? get _nextBusLeg {
    for (int i = _activeLegIndex; i < widget.option.legs.length; i++) {
      if (widget.option.legs[i].isBus) return widget.option.legs[i];
    }
    return null;
  }

  List<StopBrief> _stopsForBusLeg(JourneyLeg leg) {
    if (!leg.isBus) return const [];
    if (leg.routeStops.isNotEmpty) return leg.routeStops;
    return [
      if (leg.boardStop != null) leg.boardStop!,
      if (leg.alightStop != null) leg.alightStop!,
    ];
  }

  void _initWalkBaseline() {
    final current = widget.option.legs[_activeLegIndex];
    if (!current.isBus) {
      final base = (current.distanceM ?? 200).toDouble();
      _initialWalkMeters = base;
      _liveWalkMeters = base;
    } else {
      _initialWalkMeters = 120;
      _liveWalkMeters = 120;
    }
    _refreshRouteGeometries();
  }

  Future<void> _refreshRouteGeometries() async {
    final busLeg = _nextBusLeg;
    if (busLeg != null &&
        !busLeg.isRail &&
        busLeg.routeId != null &&
        _loadedRoadRouteId != busLeg.routeId) {
      final stops = _stopsForBusLeg(busLeg);
      if (stops.length >= 2) {
        _loadedRoadRouteId = busLeg.routeId;
        final pts = await OsrmRoutingService.fetchBusRoadPath(stops);
        if (mounted && _nextBusLeg?.routeId == busLeg.routeId) {
          setState(() => _busRoadPath = pts);
        }
      }
    }
    final boardStopId = busLeg?.boardStop?.stopId;
    if (!_boarded &&
        boardStopId != null &&
        boardStopId.isNotEmpty &&
        _loadedArrivalsStopId != boardStopId) {
      _loadedArrivalsStopId = boardStopId;
      try {
        final board = await ref.read(apiClientProvider).fetchStopArrivals(
              boardStopId,
              destLat: widget.destLat ?? busLeg?.alightStop?.lat,
              destLng: widget.destLng ?? busLeg?.alightStop?.lng,
              destStopId: busLeg?.alightStop?.stopId,
              destName: widget.destName,
            );
        final matched = board.arrivals
            .where((a) => a.servesDestination && !a.isPast)
            .take(5)
            .toList();
        if (mounted) {
          setState(() => _stopDestArrivals = matched);
        }
      } catch (_) {}
    }
    if (!_boarded && _lastGpsPosition != null) {
      final targetStop =
          busLeg?.boardStop ?? widget.option.legs[_activeLegIndex].boardStop;
      final toLat = targetStop?.lat ?? widget.destLat;
      final toLng = targetStop?.lng ?? widget.destLng;
      if (toLat != null && toLng != null) {
        final movedFar = _lastWalkPathOrigin == null ||
            Geolocator.distanceBetween(
                  _lastWalkPathOrigin!.latitude,
                  _lastWalkPathOrigin!.longitude,
                  _lastGpsPosition!.latitude,
                  _lastGpsPosition!.longitude,
                ) >=
                60;
        if (movedFar) {
          _lastWalkPathOrigin = _lastGpsPosition;
          final wPts = await OsrmRoutingService.fetchWalkingPath(
            fromLat: _lastGpsPosition!.latitude,
            fromLng: _lastGpsPosition!.longitude,
            toLat: toLat,
            toLng: toLng,
          );
          if (mounted) {
            setState(() => _walkToStopPath = wPts);
          }
        }
      }
    }
  }

  void _startLiveRoutePolling() {
    _livePollTimer?.cancel();
    _pollLiveRoute();
    _livePollTimer = Timer.periodic(
      Duration(seconds: _boarded ? 4 : 6),
      (_) => _pollLiveRoute(),
    );
    _startSmoothMovingTicker();
  }

  void _startSmoothMovingTicker() {
    _liveInterpTimer?.cancel();
    _liveInterpTimer = Timer.periodic(const Duration(seconds: 2), (_) {
      if (!mounted || !_boarded || _simulatingRide) return;
      final busLeg = _nextBusLeg;
      if (busLeg == null) return;
      final stops = _stopsForBusLeg(busLeg);
      if (stops.length < 2 || _onBusStopIndex >= stops.length - 1) return;

      // Only interpolate smoothly when real GPS hasn't updated in the last 3 seconds.
      final gpsFresh = _lastOnRouteGpsTime != null &&
          DateTime.now().difference(_lastOnRouteGpsTime!).inSeconds < 3;
      if (gpsFresh) return;

      final a = stops[_onBusStopIndex];
      final b = stops[_onBusStopIndex + 1];
      final segMeters = math.max(120.0, _distanceMetersBetweenStops(a, b));
      final mPerSec = (_effectiveBusSpeedKmh * 1000.0) / 3600.0;
      final deltaFrac = (mPerSec * 2.0) / segMeters;
      final nextFrac = _segmentFraction + deltaFrac;

      if (nextFrac >= 1.0) {
        final reachedIdx = _onBusStopIndex + 1;
        _advanceToStopIndex(busLeg, reachedIdx, movingBetween: false);
      } else {
        setState(() {
          _isMovingBetweenStops = true;
          _segmentFraction = nextFrac;
        });
      }
    });
  }

  Map<String, dynamic> _pickBestVehicle(
    List<dynamic> vehicles,
    JourneyLeg busLeg,
  ) {
    final stops = _stopsForBusLeg(busLeg);
    Map<String, dynamic> best = vehicles.first as Map<String, dynamic>;
    double bestScore = double.infinity;

    for (final raw in vehicles) {
      if (raw is! Map<String, dynamic>) continue;
      final vLat = (raw['lat'] as num?)?.toDouble();
      final vLng = (raw['lng'] as num?)?.toDouble();
      if (_lastGpsPosition != null && vLat != null && vLng != null) {
        final d = Geolocator.distanceBetween(
          _lastGpsPosition!.latitude,
          _lastGpsPosition!.longitude,
          vLat,
          vLng,
        );
        if (d < bestScore) {
          bestScore = d;
          best = raw;
        }
      } else if (stops.isNotEmpty) {
        final currId = raw['current_stop_id'] as String?;
        final idx = stops.indexWhere((s) => s.stopId == currId);
        final diff = idx >= 0 ? (idx - _onBusStopIndex).abs().toDouble() : 999.0;
        if (diff < bestScore) {
          bestScore = diff;
          best = raw;
        }
      }
    }
    return best;
  }

  Future<void> _pollLiveRoute() async {
    final busLeg = _nextBusLeg;
    if (busLeg?.routeId == null) return;
    try {
      final data = await ref
          .read(apiClientProvider)
          .fetchRouteLiveVehicles(busLeg!.routeId!);
      final vehicles = data['vehicles'] as List<dynamic>? ?? [];
      if (!mounted) return;

      final hasFreshLocalGps = _lastOnRouteGpsTime != null &&
          DateTime.now().difference(_lastOnRouteGpsTime!).inSeconds < 20;

      setState(() {
        _liveTrafficLevel =
            (data['traffic_level'] as String?) ?? _liveTrafficLevel;
        _liveTrafficLabel =
            (data['traffic_label'] as String?) ?? _liveTrafficLabel;
        if (vehicles.isNotEmpty) {
          final v = _pickBestVehicle(vehicles, busLeg);
          _liveRouteVehicles = [
            for (final raw in vehicles)
              if (raw is Map<String, dynamic> &&
                  raw['lat'] is num &&
                  raw['lng'] is num)
                LiveMapVehicle(
                  lat: (raw['lat'] as num).toDouble(),
                  lng: (raw['lng'] as num).toDouble(),
                  label:
                      '${busLeg.routeNumber ?? ''} • ${raw['current_stop_name'] ?? 'Active'}',
                  etaMinutes: raw['eta_minutes'] as int?,
                ),
          ];
          _approachingBusEtaMin = v['eta_minutes'] as int?;
          final s = (v['speed_kmh'] as num?)?.toDouble();
          final mode = (v['tracking_mode'] as String?) ?? 'live_schedule_sync';
          final prog = v['progress_percent'] as int?;
          final currName = v['current_stop_name'] as String?;
          final reachedIst = v['reached_at_ist'] as String?;
          if (!_simulatingRide && !hasFreshLocalGps && s != null && s > 0) {
            _liveSpeedKmh = s;
            _smoothedSpeedKmh = _smoothedSpeedKmh > 0
                ? (_smoothedSpeedKmh * 0.6 + s * 0.4)
                : s;
          }
          if (!_simulatingRide && !hasFreshLocalGps) {
            _trackingSourceLabel = mode == 'live_gps'
                ? 'Live Crowd GPS'
                : (currName != null && reachedIst != null && reachedIst.isNotEmpty
                    ? 'Live Sync • At $currName ($reachedIst)${prog != null ? " • $prog%" : ""}'
                    : 'Live Schedule Sync');
          }
          if (_boarded && !_simulatingRide && !hasFreshLocalGps) {
            final vLat = (v['lat'] as num?)?.toDouble();
            final vLng = (v['lng'] as num?)?.toDouble();
            if (vLat != null && vLng != null) {
              _snapCoordinatesToCorridor(
                vLat,
                vLng,
                busLeg,
                isLocalGps: mode == 'live_gps',
                speedKmh: s,
              );
            }
          }
        }
      });
    } catch (_) {}
  }

  void _startGpsListener() {
    _gpsSub?.cancel();
    // Seed immediately from cached/fresh fix so distance, speed & accuracy render right away.
    unawaited(() async {
      try {
        final last = await Geolocator.getLastKnownPosition();
        if (last != null && mounted) _onGpsPosition(last);
      } catch (_) {}
      try {
        final fresh = await Geolocator.getCurrentPosition(
          locationSettings: const LocationSettings(
            accuracy: LocationAccuracy.bestForNavigation,
            timeLimit: Duration(seconds: 5),
          ),
        );
        if (mounted) _onGpsPosition(fresh);
      } catch (_) {}
    }());
    try {
      _gpsSub = Geolocator.getPositionStream(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.bestForNavigation,
          distanceFilter: 3,
        ),
      ).listen(_onGpsPosition, onError: (_) {});
    } catch (_) {}
  }

  void _updateTrafficFromSpeed(double speedKmh, {bool? isRail}) {
    final railMode = isRail ?? (_nextBusLeg?.isRail ?? false);
    if (railMode) {
      if (speedKmh < 12.0) {
        _liveTrafficLevel = 'moderate';
        _liveTrafficLabel = 'Signal Hold / Slowing (${speedKmh.round()} km/h)';
      } else if (speedKmh < 32.0) {
        _liveTrafficLevel = 'clear';
        _liveTrafficLabel = 'Approaching / Cruising (${speedKmh.round()} km/h)';
      } else {
        _liveTrafficLevel = 'clear';
        _liveTrafficLabel = 'On-Time High Speed (${speedKmh.round()} km/h)';
      }
      return;
    }
    if (speedKmh < 11.0) {
      _liveTrafficLevel = 'heavy';
      _liveTrafficLabel = 'Heavy Traffic (${speedKmh.round()} km/h)';
    } else if (speedKmh < 19.0) {
      _liveTrafficLevel = 'moderate';
      _liveTrafficLabel = 'Moderate Traffic (${speedKmh.round()} km/h)';
    } else {
      _liveTrafficLevel = 'clear';
      _liveTrafficLabel = 'Smooth Flow (${speedKmh.round()} km/h)';
    }
  }

  Future<void> _pushTelemetryPing(
      JourneyLeg busLeg, double lat, double lng, double speedKmh,
      {bool force = false}) async {
    if (busLeg.routeId == null) return;
    final now = DateTime.now();
    if (!force &&
        _lastTelemetryStopIdx == _onBusStopIndex &&
        _lastTelemetrySentAt != null &&
        now.difference(_lastTelemetrySentAt!).inSeconds < 5) {
      return;
    }
    _lastTelemetrySentAt = now;
    _lastTelemetryStopIdx = _onBusStopIndex;
    try {
      await ref.read(apiClientProvider).sendVehicleTelemetry(
            routeId: busLeg.routeId!,
            lat: lat,
            lng: lng,
            speedKmh: speedKmh,
          );
    } catch (_) {}
  }

  void _onGpsPosition(Position pos) {
    if (!mounted) return;

    final now = DateTime.now();
    final currentLeg = widget.option.legs[_activeLegIndex];
    double instSpeedKmh =
        pos.speed.isFinite && pos.speed > 0.4 ? pos.speed * 3.6 : 0.0;
    double movedM = 0.0;
    final maxCap = currentLeg.isRail ? 145.0 : 95.0;

    if (_lastGpsPosition != null && _lastGpsTime != null) {
      final dtSec = now.difference(_lastGpsTime!).inMilliseconds / 1000.0;
      if (dtSec >= 1.2) {
        movedM = Geolocator.distanceBetween(
          _lastGpsPosition!.latitude,
          _lastGpsPosition!.longitude,
          pos.latitude,
          pos.longitude,
        );
        final impliedKmh = (movedM / dtSec) * 3.6;
        // Reject impossible GPS teleport spikes from weak cell/Wi-Fi jumps
        if (pos.accuracy > 55 && impliedKmh > maxCap * 1.45 && movedM > 250) {
          return;
        }
        if (instSpeedKmh <= 0.4 && movedM >= 5.0) {
          instSpeedKmh = math.min(maxCap, impliedKmh);
        }
      }
    }

    setState(() {
      _lastGpsPosition = pos;
      _lastGpsTime = now;
      if (pos.accuracy <= 100 && movedM >= 6.0 && movedM <= 400.0) {
        _actualTraveledMeters += movedM;
      }
      if (!_simulatingRide) {
        if (instSpeedKmh > 0.5) {
          _liveSpeedKmh = instSpeedKmh;
          _smoothedSpeedKmh = _smoothedSpeedKmh > 0
              ? (_smoothedSpeedKmh * 0.65 + instSpeedKmh * 0.35)
              : instSpeedKmh;
          _updateTrafficFromSpeed(_smoothedSpeedKmh, isRail: currentLeg.isRail);
        } else if (movedM < 3.0 && _boarded && pos.accuracy <= 60) {
          _liveSpeedKmh = 0.0;
          _smoothedSpeedKmh = _smoothedSpeedKmh * 0.4;
        }
      }
    });

    if (!_boarded) {
      final targetStop = currentLeg.isBus
          ? currentLeg.boardStop
          : _nextBusLeg?.boardStop;
      final destLat = targetStop?.lat ?? widget.destLat;
      final destLng = targetStop?.lng ?? widget.destLng;
      if (destLat != null && destLng != null) {
        final distM = Geolocator.distanceBetween(
          pos.latitude,
          pos.longitude,
          destLat,
          destLng,
        );
        if (distM < 12000) {
          setState(() {
            _liveWalkMeters = distM;
            _initialWalkMeters = math.max(_initialWalkMeters ?? distM, distM);
          });
          unawaited(_refreshRouteGeometries());
        }
        // Auto-detect final arrival on trailing walk leg
        final isFinalWalkLeg =
            _nextBusLeg == null && _activeLegIndex == widget.option.legs.length - 1;
        if (isFinalWalkLeg && distM <= 45.0 && pos.accuracy <= 85 && !_journeyArrived) {
          setState(() => _journeyArrived = true);
          if (_alarmEnabled && !_alarmFired) {
            unawaited(_triggerAlarm(
              stopName: widget.destName,
              isEarlyWarning: false,
              vehicleWord: 'Walk',
            ));
          }
        }
      }

      // Auto-board detection: if phone GPS moves cleanly along the upcoming bus/rail corridor at ride speed
      final upcomingBus = _nextBusLeg;
      if (upcomingBus != null &&
          !_simulatingRide &&
          pos.accuracy <= 140 &&
          _isAutoBoardCandidate(pos.latitude, pos.longitude, upcomingBus,
              speedKmh: _smoothedSpeedKmh > 0 ? _smoothedSpeedKmh : instSpeedKmh)) {
        _boardBusNow(autoDetected: true);
      }
      return;
    }

    if (currentLeg.isBus && !_simulatingRide) {
      if (pos.accuracy > 350 && _lastOnRouteGpsTime != null) {
        return;
      }
      final matched = _snapCoordinatesToCorridor(
        pos.latitude,
        pos.longitude,
        currentLeg,
        isLocalGps: true,
        speedKmh: _smoothedSpeedKmh > 0 ? _smoothedSpeedKmh : instSpeedKmh,
        accuracyM: pos.accuracy,
      );
      if (matched) {
        _pushTelemetryPing(
          currentLeg,
          pos.latitude,
          pos.longitude,
          _effectiveBusSpeedKmh,
        );
      }

      // Auto-advance to transfer / final walk leg once rider alights and walks away from alightStop
      final stops = _stopsForBusLeg(currentLeg);
      if (stops.isNotEmpty && _onBusStopIndex >= stops.length - 1) {
        final hasNextLeg = _activeLegIndex < widget.option.legs.length - 1;
        if (hasNextLeg && pos.accuracy <= 95 && instSpeedKmh <= 12.5) {
          final movedFromAlightM = Geolocator.distanceBetween(
            pos.latitude,
            pos.longitude,
            stops.last.lat,
            stops.last.lng,
          );
          if (movedFromAlightM >= 65.0) {
            final alightedName = stops.last.name;
            _switchToLeg(_activeLegIndex + 1, widget.option.legs);
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(
                  content: Text(
                    'Alighted at $alightedName • Now tracking next step toward ${widget.destName}.',
                  ),
                  duration: const Duration(seconds: 3),
                ),
              );
            }
          }
        } else if (!hasNextLeg &&
            pos.accuracy <= 90 &&
            widget.destLat != null &&
            widget.destLng != null &&
            !_journeyArrived) {
          final distFinal = Geolocator.distanceBetween(
            pos.latitude,
            pos.longitude,
            widget.destLat!,
            widget.destLng!,
          );
          if (distFinal <= 60.0) {
            setState(() => _journeyArrived = true);
          }
        }
      }
    }
  }

  bool _isAutoBoardCandidate(
    double lat,
    double lng,
    JourneyLeg busLeg, {
    required double speedKmh,
  }) {
    final stops = _stopsForBusLeg(busLeg);
    if (stops.length < 2) return false;
    final boardDist =
        Geolocator.distanceBetween(lat, lng, stops.first.lat, stops.first.lng);
    // Moving steadily along corridor (>= 11 km/h) or already shifted clearly past Stop 0 -> Stop 1
    if (speedKmh < 10.5 && boardDist <= 95.0) return false;
    double minDist = double.infinity;
    int bestSeg = 0;
    double bestT = 0.0;
    for (int i = 0; i < stops.length - 1; i++) {
      final a = stops[i];
      final b = stops[i + 1];
      final midLat = (a.lat + b.lat) / 2.0;
      final d = math.min(
        Geolocator.distanceBetween(lat, lng, a.lat, a.lng),
        math.min(
          Geolocator.distanceBetween(lat, lng, b.lat, b.lng),
          Geolocator.distanceBetween(lat, lng, midLat, (a.lng + b.lng) / 2.0),
        ),
      );
      if (d < minDist) {
        minDist = d;
        bestSeg = i;
        final segLen = math.max(50.0, _distanceMetersBetweenStops(a, b));
        final dFromA = Geolocator.distanceBetween(lat, lng, a.lat, a.lng);
        bestT = (dFromA / segLen).clamp(0.0, 1.0);
      }
    }
    final threshold = busLeg.isRail ? 320.0 : 210.0;
    return minDist <= threshold && (bestSeg >= 1 || (bestT >= 0.25 && speedKmh >= 9.0));
  }

  /// Projects a live coordinate onto the bus leg's ordered stop corridor.
  /// Returns true if the coordinate is close enough to belong to this route.
  bool _snapCoordinatesToCorridor(
    double lat,
    double lng,
    JourneyLeg busLeg, {
    required bool isLocalGps,
    double? speedKmh,
    double? accuracyM,
    bool allowBackwardSnap = false,
  }) {
    final stops = _stopsForBusLeg(busLeg);
    if (stops.isEmpty) return false;

    final bool firstVerifiedPhoneSnap = isLocalGps && !_phoneGpsVerified;
    final startIdx = (allowBackwardSnap ||
            firstVerifiedPhoneSnap ||
            _lastOnRouteGpsTime == null)
        ? 0
        : _onBusStopIndex;

    int nearestStopIdx = startIdx;
    double nearestStopDist = double.infinity;
    for (int i = startIdx; i < stops.length; i++) {
      final d = Geolocator.distanceBetween(lat, lng, stops[i].lat, stops[i].lng);
      if (d < nearestStopDist) {
        nearestStopDist = d;
        nearestStopIdx = i;
      }
    }

    int bestSegIdx = startIdx;
    double bestT = 0.0;
    double bestPerpDist = double.infinity;
    const double mPerDegLat = 111320.0;

    for (int i = startIdx; i < stops.length - 1; i++) {
      final a = stops[i];
      final b = stops[i + 1];
      final cosLat = math.cos(a.lat * math.pi / 180.0);
      final mPerDegLng = mPerDegLat * cosLat;
      final vx = (b.lng - a.lng) * mPerDegLng;
      final vy = (b.lat - a.lat) * mPerDegLat;
      final px = (lng - a.lng) * mPerDegLng;
      final py = (lat - a.lat) * mPerDegLat;
      final lenSq = vx * vx + vy * vy;
      final t = lenSq > 1.0 ? ((px * vx + py * vy) / lenSq).clamp(0.0, 1.0) : 0.0;
      final projLat = a.lat + t * (b.lat - a.lat);
      final projLng = a.lng + t * (b.lng - a.lng);
      final perp = Geolocator.distanceBetween(lat, lng, projLat, projLng);
      if (perp < bestPerpDist) {
        bestPerpDist = perp;
        bestSegIdx = i;
        bestT = t;
      }
    }

    final offRouteDist = math.min(bestPerpDist, nearestStopDist);
    final double baseCorridorM = busLeg.isRail ? 1200.0 : 650.0;
    final double maxCorridorM = busLeg.isRail ? 1800.0 : 1000.0;
    final double corridorThresholdM = (accuracyM != null && accuracyM > 150)
        ? math.min(maxCorridorM, baseCorridorM * 0.65 + accuracyM * 0.5)
        : baseCorridorM;

    if (offRouteDist > corridorThresholdM) {
      if (isLocalGps && mounted) {
        setState(() {
          _gpsOffRouteMeters = offRouteDist;
        });
      }
      return false;
    }

    int newStopIdx = _onBusStopIndex;
    double newFrac = 0.0;
    bool newMoving = false;

    final double stopArrivalRadiusM = busLeg.isRail ? 260.0 : 160.0;
    if (nearestStopDist <= stopArrivalRadiusM &&
        (bestSegIdx == nearestStopIdx ? bestT <= 0.15 : true)) {
      newStopIdx = nearestStopIdx;
      newFrac = 0.0;
      newMoving = false;
    } else if (stops.length >= 2) {
      if (bestT >= 0.92 && bestSegIdx + 1 < stops.length) {
        newStopIdx = bestSegIdx + 1;
        newFrac = 0.0;
        newMoving = false;
      } else if (bestT <= 0.08) {
        newStopIdx = bestSegIdx;
        newFrac = 0.0;
        newMoving = false;
      } else {
        newStopIdx = bestSegIdx;
        newFrac = bestT.clamp(0.05, 0.95);
        newMoving = newStopIdx < stops.length - 1;
      }
    }

    setState(() {
      if (isLocalGps) {
        _gpsOffRouteMeters = null;
        _lastOnRouteGpsTime = DateTime.now();
        _phoneGpsVerified = true;
        final accLabel =
            accuracyM != null && accuracyM > 0 ? ' (±${accuracyM.round()} m)' : '';
        _trackingSourceLabel = 'Phone GPS Live$accLabel';
      } else {
        _trackingSourceLabel =
            'Crowd ${_activeVehicleWord(busLeg)} Telemetry';
      }

      final canReanchor = firstVerifiedPhoneSnap && (accuracyM == null || accuracyM <= 150);
      if (newStopIdx > _onBusStopIndex ||
          (newStopIdx == _onBusStopIndex && newFrac >= _segmentFraction) ||
          allowBackwardSnap ||
          canReanchor) {
        final now = DateTime.now();
        if (newStopIdx > _onBusStopIndex) {
          for (int k = _onBusStopIndex; k < newStopIdx; k++) {
            _departedStopTimestamps.putIfAbsent(k, () => now);
          }
        } else if (newMoving && newFrac >= 0.12) {
          _departedStopTimestamps.putIfAbsent(newStopIdx, () => now);
        }
        _onBusStopIndex = newStopIdx;
        for (int i = 0; i <= newStopIdx; i++) {
          _reachedStopTimestamps.putIfAbsent(i, () => now);
        }
        _segmentFraction = newFrac;
        _isMovingBetweenStops = newMoving;
      }

      if (speedKmh != null && speedKmh > 0.5 && !_simulatingRide) {
        _liveSpeedKmh = speedKmh;
        _smoothedSpeedKmh = _smoothedSpeedKmh > 0
            ? (_smoothedSpeedKmh * 0.65 + speedKmh * 0.35)
            : speedKmh;
        _updateTrafficFromSpeed(_smoothedSpeedKmh, isRail: busLeg.isRail);
      }
    });

    final alightName = busLeg.alightStop?.name ?? widget.destName;
    final vehicleWord = _activeVehicleWord(busLeg);
    if (_alarmEnabled && !_alarmFired) {
      if (_alarmOneStopBefore && _onBusStopIndex >= stops.length - 2) {
        _triggerAlarm(
          stopName: alightName,
          isEarlyWarning: true,
          vehicleWord: vehicleWord,
        );
      } else if (_onBusStopIndex >= stops.length - 1) {
        _triggerAlarm(
          stopName: alightName,
          isEarlyWarning: false,
          vehicleWord: vehicleWord,
        );
      }
    }
    return true;
  }

  void _advanceToStopIndex(
    JourneyLeg busLeg,
    int newIndex, {
    bool movingBetween = false,
  }) {
    final stops = _stopsForBusLeg(busLeg);
    if (newIndex < 0 || newIndex >= stops.length) return;

    setState(() {
      final now = DateTime.now();
      if (newIndex > _onBusStopIndex) {
        for (int k = _onBusStopIndex; k < newIndex; k++) {
          _departedStopTimestamps.putIfAbsent(k, () => now);
        }
      }
      _onBusStopIndex = newIndex;
      for (int i = 0; i <= newIndex; i++) {
        _reachedStopTimestamps.putIfAbsent(i, () => now);
      }
      _segmentFraction = movingBetween && newIndex < stops.length - 1 ? 0.15 : 0.0;
      _isMovingBetweenStops = movingBetween && newIndex < stops.length - 1;
      if (!_simulatingRide) {
        _trackingSourceLabel = 'Manual Sync';
      }
    });

    final stop = stops[newIndex];
    final speed = _effectiveBusSpeedKmh;
    _pushTelemetryPing(busLeg, stop.lat, stop.lng, speed);

    final alightName = busLeg.alightStop?.name ?? widget.destName;
    final vehicleWord = _activeVehicleWord(busLeg);
    if (_alarmEnabled && !_alarmFired) {
      if (_alarmOneStopBefore && _onBusStopIndex == stops.length - 2) {
        _triggerAlarm(
          stopName: alightName,
          isEarlyWarning: true,
          vehicleWord: vehicleWord,
        );
      } else if (_onBusStopIndex == stops.length - 1) {
        _triggerAlarm(
          stopName: alightName,
          isEarlyWarning: false,
          vehicleWord: vehicleWord,
        );
      }
    }
  }

  double _normalSimSpeed(JourneyLeg busLeg) {
    if (TransitModes.isExpressTrain(busLeg.operatorCode, busLeg.routeNumber)) {
      return 74.0;
    }
    if (busLeg.isMetro) return 38.0;
    if (busLeg.isRail) return 44.0;
    if (TransitModes.isExpressBus(busLeg.operatorCode, busLeg.routeNumber)) {
      return 50.0;
    }
    return 24.0;
  }

  void _toggleHeavyTrafficSim(JourneyLeg busLeg) {
    setState(() {
      _heavyTrafficSim = !_heavyTrafficSim;
      final delayedSpeed = busLeg.isRail ? 16.0 : 7.5;
      final simSpeed = _heavyTrafficSim ? delayedSpeed : _normalSimSpeed(busLeg);
      _liveSpeedKmh = simSpeed;
      _smoothedSpeedKmh = simSpeed;
      _updateTrafficFromSpeed(simSpeed, isRail: busLeg.isRail);
    });
    final stops = _stopsForBusLeg(busLeg);
    if (stops.isNotEmpty) {
      final st = stops[_onBusStopIndex];
      _pushTelemetryPing(busLeg, st.lat, st.lng, _liveSpeedKmh);
    }
  }

  void _toggleRideSimulation(JourneyLeg busLeg) {
    if (_simulatingRide) {
      _simTimer?.cancel();
      setState(() {
        _simulatingRide = false;
        _isMovingBetweenStops = false;
        _trackingSourceLabel = 'Schedule + Live Sync';
      });
      return;
    }

    final stops = _stopsForBusLeg(busLeg);
    if (_onBusStopIndex >= stops.length - 1) return;

    final delayedSpeed = busLeg.isRail ? 16.0 : 7.5;
    final simSpeed = _heavyTrafficSim ? delayedSpeed : _normalSimSpeed(busLeg);
    setState(() {
      _simulatingRide = true;
      _isMovingBetweenStops = true;
      if (_segmentFraction < 0.05) _segmentFraction = 0.08;
      _liveSpeedKmh = simSpeed;
      _smoothedSpeedKmh = simSpeed;
      _trackingSourceLabel = 'Live Demo Ride (${_activeVehicleWord(busLeg)})';
      _updateTrafficFromSpeed(simSpeed, isRail: busLeg.isRail);
    });

    _simTimer = Timer.periodic(const Duration(milliseconds: 750), (timer) {
      if (!mounted || !_boarded) {
        timer.cancel();
        return;
      }
      if (_onBusStopIndex >= stops.length - 1) {
        timer.cancel();
        setState(() {
          _simulatingRide = false;
          _isMovingBetweenStops = false;
          _segmentFraction = 0.0;
        });
        return;
      }

      final stepInc = _heavyTrafficSim ? 0.14 : 0.25;
      final nextFrac = _segmentFraction + stepInc;
      if (nextFrac >= 1.0) {
        _advanceToStopIndex(busLeg, _onBusStopIndex + 1, movingBetween: false);
        Future.delayed(const Duration(milliseconds: 550), () {
          if (!mounted || !_simulatingRide) return;
          if (_onBusStopIndex < stops.length - 1) {
            setState(() {
              _isMovingBetweenStops = true;
              _segmentFraction = 0.06;
            });
          }
        });
      } else {
        setState(() {
          _isMovingBetweenStops = true;
          _segmentFraction = nextFrac;
        });
        final a = stops[_onBusStopIndex];
        final b = stops[_onBusStopIndex + 1];
        final interpLat = a.lat + (b.lat - a.lat) * nextFrac;
        final interpLng = a.lng + (b.lng - a.lng) * nextFrac;
        if ((nextFrac * 100).round() % 50 < 25) {
          _pushTelemetryPing(busLeg, interpLat, interpLng, _effectiveBusSpeedKmh);
        }
      }
    });
  }

  Future<void> _triggerAlarm({
    required String stopName,
    required bool isEarlyWarning,
    String? vehicleWord,
  }) async {
    _alarmFired = true;
    final resolvedVehicle =
        vehicleWord ?? _activeVehicleWord(widget.option.legs[_activeLegIndex]);
    final spoken = await _alarmService.triggerAlarm(
      languageCode: _alarmLanguage,
      stopName: stopName,
      isEarlyWarning: isEarlyWarning,
      vehicleWord: resolvedVehicle,
      voicePreset: _voicePreset,
    );
    if (!mounted) return;
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.notifications_active_rounded,
            color: AppColors.primary, size: 42),
        title: Text(
          isEarlyWarning ? 'Next Stop Alert!' : 'Destination Reached!',
          style: const TextStyle(fontWeight: FontWeight.w800),
        ),
        content: Text(
          spoken,
          style: const TextStyle(fontSize: 15, height: 1.45),
        ),
        actions: [
          ElevatedButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('Got it'),
          ),
        ],
      ),
    );
  }

  void _boardBusNow({bool autoDetected = false}) {
    int busLegIdx = _activeLegIndex;
    if (!widget.option.legs[busLegIdx].isBus) {
      final found = widget.option.legs
          .indexWhere((leg) => leg.isBus, _activeLegIndex);
      if (found != -1) {
        busLegIdx = found;
      }
    }
    setState(() {
      _activeLegIndex = busLegIdx;
      _boarded = true;
      _onBusStopIndex = 0;
      _segmentFraction = 0.0;
      _isMovingBetweenStops = false;
      _alarmFired = false;
      _phoneGpsVerified = false;
      _lastOnRouteGpsTime = null;
      _gpsOffRouteMeters = null;
      _walkToStopPath = const [];
      _stopDestArrivals = const [];
      _reachedStopTimestamps.clear();
      _departedStopTimestamps.clear();
      _trackingSourceLabel =
          autoDetected ? 'Auto-Boarded via Phone GPS' : 'Schedule + Live Sync';
    });
    _startLiveRoutePolling();
    unawaited(_refreshRouteGeometries());

    final busLeg = widget.option.legs[busLegIdx];
    if (autoDetected && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Auto-boarded ${busLeg.operatorCode ?? ''} ${busLeg.routeNumber ?? ''} — live stop tracking active.',
          ),
          duration: const Duration(seconds: 3),
        ),
      );
    }
    final stops = _stopsForBusLeg(busLeg);
    if (_lastGpsPosition != null) {
      final matched = _snapCoordinatesToCorridor(
        _lastGpsPosition!.latitude,
        _lastGpsPosition!.longitude,
        busLeg,
        isLocalGps: true,
        speedKmh: _smoothedSpeedKmh > 0 ? _smoothedSpeedKmh : null,
        accuracyM: _lastGpsPosition!.accuracy,
        allowBackwardSnap: true,
      );
      if (matched) {
        _pushTelemetryPing(
          busLeg,
          _lastGpsPosition!.latitude,
          _lastGpsPosition!.longitude,
          _effectiveBusSpeedKmh,
          force: true,
        );
        return;
      }
    }
    if (stops.isNotEmpty) {
      _pushTelemetryPing(
        busLeg,
        stops.first.lat,
        stops.first.lng,
        _effectiveBusSpeedKmh,
        force: true,
      );
    }
  }

  double _distanceMetersBetweenStops(StopBrief a, StopBrief b) {
    return Geolocator.distanceBetween(a.lat, a.lng, b.lat, b.lng);
  }

  double _remainingRouteMeters(List<StopBrief> stops, int targetIdx) {
    if (stops.isEmpty || targetIdx <= _onBusStopIndex) return 0.0;
    double total = 0.0;
    for (int k = _onBusStopIndex; k < targetIdx && k < stops.length - 1; k++) {
      final segM = _distanceMetersBetweenStops(stops[k], stops[k + 1]);
      if (k == _onBusStopIndex) {
        total += segM * (1.0 - _segmentFraction).clamp(0.0, 1.0);
      } else {
        total += segM;
      }
    }
    return total;
  }

  double get _effectiveBusSpeedKmh {
    if (_heavyTrafficSim) return 7.5;
    if (_smoothedSpeedKmh > 4) return _smoothedSpeedKmh;
    if (_liveSpeedKmh > 4) return _liveSpeedKmh;
    final leg = _nextBusLeg;
    if (leg != null) {
      if (TransitModes.isExpressTrain(leg.operatorCode, leg.routeNumber)) {
        return 65.0;
      }
      if (TransitModes.isExpressBus(leg.operatorCode, leg.routeNumber)) {
        return 48.0;
      }
      if (leg.isMetro) return 34.0;
      if (leg.isMono) return 28.0;
      if (leg.isRail) return 38.0;
    }
    if (_liveTrafficLevel == 'heavy') return 9.0;
    if (_liveTrafficLevel == 'moderate') return 14.0;
    return 21.0;
  }

  String _compassDirectionTo(
      double fromLat, double fromLng, double toLat, double toLng) {
    final dLng = (toLng - fromLng) * math.pi / 180.0;
    final lat1 = fromLat * math.pi / 180.0;
    final lat2 = toLat * math.pi / 180.0;
    final y = math.sin(dLng) * math.cos(lat2);
    final x = math.cos(lat1) * math.sin(lat2) -
        math.sin(lat1) * math.cos(lat2) * math.cos(dLng);
    final bearing = (math.atan2(y, x) * 180.0 / math.pi + 360.0) % 360.0;
    const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
    return dirs[((bearing + 22.5) / 45.0).floor() % 8];
  }

  int _etaMinutesForStop(
    List<StopBrief> stops,
    int targetIdx, {
    required double speedKmh,
  }) {
    if (targetIdx <= _onBusStopIndex) return 0;
    final straightM = _remainingRouteMeters(stops, targetIdx);
    if (straightM <= 60) return 0;
    final isRail = _nextBusLeg?.isRail ?? false;
    // Account for real Mumbai street curvature (1.24x bus vs 1.06x track) when GPS speed is blended
    final curvedM = straightM * (isRail ? 1.06 : 1.24);
    final metersPerMin = (math.max(speedKmh, 5.5) * 1000.0) / 60.0;
    final travelMin = curvedM / metersPerMin;
    final intermediateStops = math.max(0, targetIdx - _onBusStopIndex - 1);
    final dwellMin = intermediateStops * (isRail ? 0.30 : 0.42);
    return math.max(1, (travelMin + dwellMin).ceil());
  }

  @override
  Widget build(BuildContext context) {
    final legs = widget.option.legs;
    final currentLeg = legs[_activeLegIndex];
    final isLastStep = _activeLegIndex == legs.length - 1;
    final busLeg = currentLeg.isBus ? currentLeg : _nextBusLeg;
    final busStops = busLeg != null ? _stopsForBusLeg(busLeg) : <StopBrief>[];

    final walkM = (_liveWalkMeters ?? 150).round();
    final walkEtaMin = walkM <= 40 ? 0 : math.max(1, (walkM / 75.0).ceil());
    final walkProgress = (_initialWalkMeters ?? 1) > 0
        ? (1.0 - (walkM / (_initialWalkMeters ?? 1))).clamp(0.0, 1.0)
        : 1.0;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              _boarded
                  ? 'Live On-${_activeVehicleWord(busLeg)} Indicator'
                  : 'Live Journey Companion',
              style: const TextStyle(fontSize: 17),
            ),
            Text(
              widget.option.isRailOnly || widget.option.totalEstimatedFareInr <= 0
                  ? 'To ${widget.destName} • ${TransitModes.formatDuration(widget.option.totalDurationMin)}'
                  : 'To ${widget.destName} • Est. ₹${widget.option.totalEstimatedFareInr}',
              style: const TextStyle(
                fontSize: 12.5,
                color: AppColors.textSecondary,
                fontWeight: FontWeight.w500,
              ),
              overflow: TextOverflow.ellipsis,
            ),
          ],
        ),
        actions: [
          TextButton.icon(
            onPressed: () => context.push(
              '/hubs',
              extra: {
                'destLat': widget.destLat,
                'destLng': widget.destLng,
                'destName': widget.destName,
              },
            ),
            icon: const Icon(Icons.hub_rounded, size: 17),
            label: const Text('Missed?'),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_journeyArrived) ...[
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.all(14),
              decoration: BoxDecoration(
                color: AppColors.liveGreenBg,
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: AppColors.liveGreen, width: 1.5),
              ),
              child: Row(
                children: [
                  const Icon(Icons.celebration_rounded,
                      color: AppColors.liveGreen, size: 24),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      'You have arrived at ${widget.destName}!',
                      style: const TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w900,
                        color: AppColors.liveGreen,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          if (!_boarded) ...[
            // PHASE 1: Live Walk to Boarding Stop + Approaching Bus Traffic
            Container(
              padding: const EdgeInsets.all(18),
              decoration: BoxDecoration(
                gradient: const LinearGradient(
                  colors: [AppColors.primary, AppColors.primaryDark],
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                ),
                borderRadius: BorderRadius.circular(22),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 10, vertical: 4),
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.2),
                          borderRadius: BorderRadius.circular(99),
                        ),
                        child: Text(
                          walkM <= 50
                              ? (busLeg?.isRail == true
                                  ? 'AT BOARDING STATION'
                                  : 'AT BOARDING STOP')
                              : (busLeg?.isRail == true
                                  ? 'WALKING TO STATION'
                                  : 'WALKING TO BUS STOP'),
                          style: const TextStyle(
                            color: Colors.white,
                            fontSize: 11,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      if (_lastGpsPosition != null)
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 9, vertical: 4),
                          decoration: BoxDecoration(
                            color: _lastGpsPosition!.accuracy <= 60
                                ? AppColors.liveGreen.withValues(alpha: 0.85)
                                : Colors.black.withValues(alpha: 0.25),
                            borderRadius: BorderRadius.circular(99),
                          ),
                          child: Text(
                            'GPS ±${_lastGpsPosition!.accuracy.round()}m',
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 10.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      if (busLeg != null)
                        TrackingBadge(
                            trackingSource:
                                busLeg.trackingSource ?? 'scheduled'),
                      TrafficBadge(
                        trafficLevel: _liveTrafficLevel,
                        customLabel: _liveTrafficLabel,
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  Text(
                    busLeg != null
                        ? 'Walk to ${busLeg.boardStop?.name}'
                        : 'Walk to ${currentLeg.toName}',
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 19,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    walkM <= 50
                        ? 'You are at the ${busLeg?.isRail == true ? 'station' : 'bus stop'}! ${busLeg?.operatorCode ?? ''} ${busLeg?.routeNumber ?? ''} arriving in ~${_approachingBusEtaMin ?? busLeg?.etaMinutes ?? 5} min.'
                        : '${(_lastGpsPosition != null && (busLeg?.boardStop != null)) ? 'Head ${_compassDirectionTo(_lastGpsPosition!.latitude, _lastGpsPosition!.longitude, busLeg!.boardStop!.lat, busLeg.boardStop!.lng)} • ' : ''}Reach ${busLeg?.isRail == true ? 'station' : 'bus stop'} in ~$walkEtaMin min ($walkM m left). ${_activeVehicleWord(busLeg)} arriving in ~${_approachingBusEtaMin ?? busLeg?.etaMinutes ?? 5} min.',
                    style: TextStyle(
                      color: Colors.white.withValues(alpha: 0.92),
                      fontSize: 13.5,
                      height: 1.4,
                    ),
                  ),
                  const SizedBox(height: 12),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(99),
                    child: LinearProgressIndicator(
                      value: walkProgress,
                      minHeight: 8,
                      backgroundColor: Colors.white.withValues(alpha: 0.22),
                      valueColor: const AlwaysStoppedAnimation<Color>(
                          AppColors.liveGreen),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      if (walkM > 40)
                        OutlinedButton.icon(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: Colors.white,
                            side: BorderSide(
                                color: Colors.white.withValues(alpha: 0.5)),
                          ),
                          onPressed: () {
                            setState(() {
                              _liveWalkMeters =
                                  math.max(0, walkM - 80).toDouble();
                            });
                          },
                          icon: const Icon(Icons.directions_walk_rounded,
                              size: 16),
                          label: const Text('Simulate Walk'),
                        ),
                      const Spacer(),
                      if (busLeg != null)
                        OperatorBadge(
                          operatorCode: busLeg.operatorCode ?? 'BUS',
                          routeNumber: busLeg.routeNumber,
                        ),
                    ],
                  ),
                  if (busLeg != null) ...[
                    const SizedBox(height: 14),
                    ElevatedButton.icon(
                      style: ElevatedButton.styleFrom(
                        backgroundColor: Colors.white,
                        foregroundColor: AppColors.primaryDark,
                      ),
                      onPressed: _boardBusNow,
                      icon: Icon(busLeg.isRail
                          ? (busLeg.isMetro
                              ? Icons.subway_rounded
                              : busLeg.isMono
                                  ? Icons.tram_rounded
                                  : Icons.train_rounded)
                          : Icons.directions_bus_filled_rounded),
                      label: Text(
                        'Inside ${busLeg.vehicleWord} ${busLeg.routeNumber} — Open Live Indicator',
                      ),
                    ),
                  ],
                ],
              ),
            ),
            if (busStops.length >= 2) ...[
              const SizedBox(height: 12),
              TransitRadarMap.corridor(
                corridorStops: busStops,
                activeStopIndex: 0,
                segmentFraction: 0.0,
                userLat: _lastGpsPosition?.latitude,
                userLng: _lastGpsPosition?.longitude,
                isRail: busLeg?.isRail ?? false,
                roadPath: _busRoadPath,
                walkPath: _walkToStopPath,
                otherVehicles: _liveRouteVehicles,
                trafficLevel: _liveTrafficLevel,
                showActiveVehicle: false,
                highlightDestStopId: busLeg?.alightStop?.stopId,
                customTitle: busLeg?.isRail == true
                    ? 'Walk to Station & Approaching Trains'
                    : 'Walk to Stop & Approaching Buses',
              ),
            ] else if (busLeg == null &&
                widget.destLat != null &&
                widget.destLng != null) ...[
              const SizedBox(height: 12),
              TransitRadarMap.corridor(
                corridorStops: [
                  StopBrief(
                    stopId: 'walk-start',
                    operatorCode: 'GPS',
                    name: 'Your Location',
                    lat: _lastGpsPosition?.latitude ?? widget.destLat!,
                    lng: _lastGpsPosition?.longitude ?? widget.destLng!,
                  ),
                  StopBrief(
                    stopId: 'final-dest',
                    operatorCode: 'DEST',
                    name: widget.destName,
                    lat: widget.destLat!,
                    lng: widget.destLng!,
                  ),
                ],
                activeStopIndex: 0,
                segmentFraction: 0.0,
                userLat: _lastGpsPosition?.latitude,
                userLng: _lastGpsPosition?.longitude,
                walkPath: _walkToStopPath,
                showActiveVehicle: false,
                highlightDestStopId: 'final-dest',
                customTitle: 'Final Walk to ${widget.destName}',
              ),
            ],
            if (busLeg?.boardStop != null) ...[
              const SizedBox(height: 12),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.departure_board_rounded,
                              size: 18, color: AppColors.primaryDark),
                          const SizedBox(width: 7),
                          Expanded(
                            child: Text(
                              'Upcoming From ${busLeg!.boardStop!.name} → ${widget.destName}',
                              style: const TextStyle(
                                fontSize: 13.5,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                          TextButton(
                            onPressed: () => context.push(
                              '/stops/${busLeg.boardStop!.stopId}/arrivals',
                              extra: {
                                'stopName': busLeg.boardStop!.name,
                                'destLat': widget.destLat ??
                                    busLeg.alightStop?.lat,
                                'destLng': widget.destLng ??
                                    busLeg.alightStop?.lng,
                                'destName': widget.destName,
                              },
                            ),
                            style: TextButton.styleFrom(
                                visualDensity: VisualDensity.compact),
                            child: const Text('All Buses →'),
                          ),
                        ],
                      ),
                      if (_stopDestArrivals.isEmpty)
                        Text(
                          'Recommended: ${busLeg.operatorCode ?? ''} ${busLeg.routeNumber ?? ''} arriving in ~${_approachingBusEtaMin ?? busLeg.etaMinutes ?? 5} min • Tap All Buses → to check every route here.',
                          style: const TextStyle(
                            fontSize: 12,
                            color: AppColors.textSecondary,
                          ),
                        )
                      else
                        for (final a in _stopDestArrivals)
                          Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 10, vertical: 8),
                              decoration: BoxDecoration(
                                color: AppColors.liveGreenBg,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Row(
                                children: [
                                  OperatorBadge(
                                    operatorCode: a.operatorCode,
                                    routeNumber: a.routeNumber,
                                  ),
                                  const SizedBox(width: 8),
                                  Expanded(
                                    child: Text(
                                      'Get off: ${a.destinationStopName ?? widget.destName} • ${a.stopsToDestination ?? 1} stops (~${a.rideDurationMin ?? 5}m${a.destinationArrivalIst.isNotEmpty ? ', arr ${a.destinationArrivalIst}' : ''})',
                                      maxLines: 2,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.w700,
                                        color: AppColors.textPrimary,
                                      ),
                                    ),
                                  ),
                                  const SizedBox(width: 6),
                                  Text(
                                    'In ${a.etaMinutes}m\n${a.arrivalTimeIst}',
                                    textAlign: TextAlign.right,
                                    style: const TextStyle(
                                      fontSize: 11.5,
                                      fontWeight: FontWeight.w900,
                                      color: AppColors.liveGreen,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                    ],
                  ),
                ),
              ),
            ],
          ] else if (busLeg != null) ...[
            // PHASE 2: Live Corridor Map + m-Indicator Style Live Track + Traffic Speed
            _buildInsideBusHeader(busLeg, busStops),
            const SizedBox(height: 12),
            if (busStops.length >= 2) ...[
              TransitRadarMap.corridor(
                corridorStops: busStops,
                activeStopIndex: _onBusStopIndex,
                segmentFraction: _segmentFraction,
                userLat: _lastGpsPosition?.latitude,
                userLng: _lastGpsPosition?.longitude,
                isRail: busLeg.isRail,
                roadPath: _busRoadPath,
                otherVehicles: _liveRouteVehicles,
                trafficLevel: _liveTrafficLevel,
                highlightDestStopId: busLeg.alightStop?.stopId,
              ),
              const SizedBox(height: 12),
            ],
            _buildMIndicatorBusTrack(busLeg, busStops),
            const SizedBox(height: 14),
            _buildAlarmCard(busLeg),
          ],

          const SizedBox(height: 20),
          const Text(
            'Full Journey Steps',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 10),
          for (int i = 0; i < legs.length; i++)
            Card(
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(16),
                side: BorderSide(
                  color: i == _activeLegIndex
                      ? AppColors.primary
                      : AppColors.border,
                  width: i == _activeLegIndex ? 1.8 : 1,
                ),
              ),
              child: ListTile(
                onTap: () => _switchToLeg(i, legs),
                leading: CircleAvatar(
                  backgroundColor: i <= _activeLegIndex
                      ? AppColors.primary
                      : AppColors.primarySoft,
                  child: Icon(
                    legs[i].isBus
                        ? (legs[i].isMetro
                            ? Icons.subway_rounded
                            : legs[i].isRail
                                ? Icons.train_rounded
                                : Icons.directions_bus_rounded)
                        : Icons.directions_walk_rounded,
                    color: i <= _activeLegIndex
                        ? Colors.white
                        : AppColors.primaryDark,
                    size: 20,
                  ),
                ),
                title: Text(
                  legs[i].isBus
                      ? '${legs[i].operatorCode} ${legs[i].routeNumber}: ${legs[i].boardStop?.name} → ${legs[i].alightStop?.name}'
                      : 'Walk ${legs[i].distanceM} m to ${legs[i].toName}',
                  style: const TextStyle(
                      fontWeight: FontWeight.w700, fontSize: 14),
                ),
                subtitle: Text(
                  legs[i].isBus
                      ? (!legs[i].isRail && legs[i].estimatedFareInr > 0
                          ? '${legs[i].stopsCount} stops • ~${legs[i].rideDurationMin} min • Est. ₹${legs[i].estimatedFareInr}'
                          : '${legs[i].stopsCount} stops • ~${legs[i].rideDurationMin} min${legs[i].headsign != null ? ' • ${legs[i].headsign}' : ''}')
                      : '~${legs[i].durationMin} min walk',
                ),
                trailing: i < _activeLegIndex
                    ? const Icon(Icons.check_circle_rounded,
                        color: AppColors.liveGreen)
                    : null,
              ),
            ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(18, 8, 18, 14),
          child: ElevatedButton.icon(
            onPressed: () {
              if (!isLastStep) {
                _switchToLeg(_activeLegIndex + 1, legs);
              } else {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(
                    content: Text('You have arrived near ${widget.destName}!'),
                  ),
                );
                Navigator.of(context).pop();
              }
            },
            icon: Icon(
                isLastStep ? Icons.flag_rounded : Icons.arrow_forward_rounded),
            label: Text(
                isLastStep ? 'Complete Journey' : 'Mark Step Done & Next'),
          ),
        ),
      ),
    );
  }

  void _switchToLeg(int index, List<JourneyLeg> legs) {
    _simTimer?.cancel();
    setState(() {
      _activeLegIndex = index;
      _boarded = legs[index].isBus;
      _onBusStopIndex = 0;
      _segmentFraction = 0.0;
      _isMovingBetweenStops = false;
      _alarmFired = false;
      _simulatingRide = false;
      _phoneGpsVerified = false;
      _lastOnRouteGpsTime = null;
      _lastTelemetrySentAt = null;
      _lastTelemetryStopIdx = null;
      _gpsOffRouteMeters = null;
      _loadedArrivalsStopId = null;
      _loadedRoadRouteId = null;
      _lastWalkPathOrigin = null;
      _busRoadPath = const [];
      _walkToStopPath = const [];
      _liveRouteVehicles = const [];
      _stopDestArrivals = const [];
      _reachedStopTimestamps.clear();
      _departedStopTimestamps.clear();
    });
    _initWalkBaseline();
    _startLiveRoutePolling();
  }

  String _formatDistanceLabel(double meters) {
    if (meters < 950) return '${meters.round()} m';
    return '${(meters / 1000.0).toStringAsFixed(1)} km';
  }

  Widget _telemetryTile(String label, String value, String sub) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            label,
            style: TextStyle(
              color: Colors.white.withValues(alpha: 0.78),
              fontSize: 10,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 1),
          Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 13,
              fontWeight: FontWeight.w800,
            ),
          ),
          Text(
            sub,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: Colors.white.withValues(alpha: 0.85),
              fontSize: 10.5,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildInsideBusHeader(JourneyLeg busLeg, List<StopBrief> stops) {
    final currentStop =
        stops.isNotEmpty ? stops[_onBusStopIndex] : busLeg.boardStop;
    final hasNext = _onBusStopIndex < stops.length - 1;
    final nextStop = hasNext ? stops[_onBusStopIndex + 1] : currentStop;
    final destStop = stops.isNotEmpty ? stops.last : busLeg.alightStop;

    final distToDestM =
        stops.isNotEmpty ? _remainingRouteMeters(stops, stops.length - 1) : 0.0;
    final int etaToDestMin = stops.isNotEmpty
        ? _etaMinutesForStop(
            stops,
            stops.length - 1,
            speedKmh: _effectiveBusSpeedKmh,
          )
        : (busLeg.rideDurationMin ?? 0);
    final stopsLeft = math.max(0, stops.length - 1 - _onBusStopIndex);
    final arrivalClock = DateFormat('hh:mm a')
        .format(DateTime.now().add(Duration(minutes: etaToDestMin)));
    final nextSegLeftM = hasNext
        ? _remainingRouteMeters(stops, _onBusStopIndex + 1).round()
        : 0;
    final nextEtaMin = hasNext
        ? _etaMinutesForStop(
            stops,
            _onBusStopIndex + 1,
            speedKmh: _effectiveBusSpeedKmh,
          )
        : 0;
    final nextClock = DateFormat('HH:mm')
        .format(DateTime.now().add(Duration(minutes: nextEtaMin)));
    double totalRouteM = 0.0;
    for (int k = 0; k < stops.length - 1; k++) {
      totalRouteM += _distanceMetersBetweenStops(stops[k], stops[k + 1]);
    }
    final double coveredRouteM = math.max(
      0.0,
      math.min(totalRouteM, totalRouteM - distToDestM),
    );
    final double coveredKm =
        math.max(_actualTraveledMeters, coveredRouteM) / 1000.0;
    final bool hasFollowingLeg =
        _activeLegIndex < widget.option.legs.length - 1;
    final JourneyLeg? followingLeg =
        hasFollowingLeg ? widget.option.legs[_activeLegIndex + 1] : null;
    final progressPct = stops.length > 1
        ? (((_onBusStopIndex + (_isMovingBetweenStops ? _segmentFraction : 0.0)) /
                    (stops.length - 1)) *
                100)
            .clamp(0, 100)
            .round()
        : 100;
    final vehicleLabel = _activeVehicleWord(busLeg);
    final stopNoun = busLeg.isRail ? 'station' : 'stop';

    final statusPillText = stopsLeft == 0
        ? 'ARRIVED AT DESTINATION'
        : _isMovingBetweenStops
            ? 'MOVING · ${_effectiveBusSpeedKmh.round()} km/h'
            : 'AT ${currentStop?.name.toUpperCase() ?? stopNoun.toUpperCase()}';

    final currentStatusLine = stopsLeft == 0
        ? 'Now at: ${destStop?.name ?? widget.destName}'
        : _isMovingBetweenStops
            ? 'Between ${currentStop?.name ?? ''} & ${nextStop?.name ?? ''} ($nextSegLeftM m • ~$nextEtaMin min to next)'
            : 'Current $stopNoun: ${currentStop?.name ?? ''} • Next: ${nextStop?.name ?? ''} (~$nextEtaMin min)';

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          colors: [AppColors.primary, AppColors.primaryDark],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(22),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: 6,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: stopsLeft == 0 || _isMovingBetweenStops
                      ? AppColors.liveGreen
                      : Colors.white.withValues(alpha: 0.2),
                  borderRadius: BorderRadius.circular(99),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.sensors_rounded,
                        color: Colors.white, size: 13),
                    const SizedBox(width: 5),
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 180),
                      child: Text(
                        statusPillText,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 11,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              if (_lastGpsPosition != null)
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                  decoration: BoxDecoration(
                    color: _lastGpsPosition!.accuracy <= 60
                        ? AppColors.liveGreen.withValues(alpha: 0.85)
                        : Colors.black.withValues(alpha: 0.25),
                    borderRadius: BorderRadius.circular(99),
                  ),
                  child: Text(
                    'GPS ±${_lastGpsPosition!.accuracy.round()}m',
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 10.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              TrafficBadge(
                trafficLevel: _liveTrafficLevel,
                customLabel: _liveTrafficLabel,
              ),
              OperatorBadge(
                operatorCode: busLeg.operatorCode ?? 'BUS',
                routeNumber: busLeg.routeNumber,
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            stopsLeft == 0
                ? 'Destination reached: ${destStop?.name ?? widget.destName}'
                : '$etaToDestMin min to ${destStop?.name ?? widget.destName} • Arrives $arrivalClock',
            style: const TextStyle(
              color: Colors.white,
              fontSize: 18,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            stopsLeft == 0
                ? 'Please get off the ${vehicleLabel.toLowerCase()} now.'
                : '$currentStatusLine\n$_trackingSourceLabel',
            style: TextStyle(
              color: Colors.white.withValues(alpha: 0.92),
              fontSize: 12.5,
              height: 1.38,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: _telemetryTile(
                  'LIVE SPEED',
                  '${_effectiveBusSpeedKmh.round()} km/h',
                  _phoneGpsVerified ? 'GPS Locked' : 'Schedule Sync',
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _telemetryTile(
                  stopsLeft == 0 ? 'STATUS' : 'NEXT ${stopNoun.toUpperCase()}',
                  stopsLeft == 0
                      ? 'Arrived'
                      : (nextStop?.name ?? '-'),
                  stopsLeft == 0
                      ? 'Get off now'
                      : '${_formatDistanceLabel(nextSegLeftM.toDouble())} • ${nextEtaMin}m ($nextClock)',
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: _telemetryTile(
                  'PROGRESS',
                  '${_onBusStopIndex + 1}/${stops.length} ${stopNoun}s',
                  '$stopsLeft left • $progressPct% done',
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: _telemetryTile(
                  'DISTANCE',
                  '${(distToDestM / 1000).toStringAsFixed(1)} km left',
                  '${coveredKm.toStringAsFixed(1)} km covered',
                ),
              ),
            ],
          ),
          if (stopsLeft <= 1 && followingLeg != null) ...[
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.18),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Row(
                children: [
                  const Icon(Icons.transfer_within_a_station_rounded,
                      color: Colors.white, size: 17),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      followingLeg.isBus
                          ? 'Next leg: ${followingLeg.operatorCode} ${followingLeg.routeNumber} → ${followingLeg.alightStop?.name ?? widget.destName}'
                          : 'Next leg: Walk ${followingLeg.distanceM ?? 100} m to ${followingLeg.toName ?? widget.destName}',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 11.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  TextButton(
                    style: TextButton.styleFrom(
                      backgroundColor: Colors.white,
                      foregroundColor: AppColors.primaryDark,
                      padding: const EdgeInsets.symmetric(
                          horizontal: 10, vertical: 4),
                      minimumSize: const Size(0, 28),
                    ),
                    onPressed: () =>
                        _switchToLeg(_activeLegIndex + 1, widget.option.legs),
                    child: const Text('Start Next',
                        style: TextStyle(
                            fontSize: 11, fontWeight: FontWeight.w800)),
                  ),
                ],
              ),
            ),
          ],
          if (_gpsOffRouteMeters != null && !_simulatingRide) ...[
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: Colors.black.withValues(alpha: 0.24),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Row(
                children: [
                  const Icon(Icons.info_outline_rounded,
                      color: Colors.white, size: 15),
                  const SizedBox(width: 7),
                  Expanded(
                    child: Text(
                      'Device GPS is ${(_gpsOffRouteMeters! / 1000).toStringAsFixed(1)} km from this route. Auto-tracking starts when inside the ${vehicleLabel.toLowerCase()}, or use Simulate Live Ride / +1 Stop.',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 11.5,
                        height: 1.3,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              ElevatedButton.icon(
                style: ElevatedButton.styleFrom(
                  backgroundColor: Colors.white,
                  foregroundColor: AppColors.primaryDark,
                  minimumSize: const Size(0, 38),
                  padding: const EdgeInsets.symmetric(horizontal: 13),
                ),
                onPressed: stopsLeft == 0
                    ? null
                    : () => _toggleRideSimulation(busLeg),
                icon: Icon(
                  _simulatingRide
                      ? Icons.pause_rounded
                      : Icons.play_arrow_rounded,
                  size: 18,
                ),
                label: Text(
                  _simulatingRide ? 'Pause Live Demo' : 'Simulate Live Ride',
                  style: const TextStyle(fontSize: 12.5),
                ),
              ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  foregroundColor: Colors.white,
                  backgroundColor: _heavyTrafficSim
                      ? AppColors.heavyRed
                      : Colors.transparent,
                  side:
                      BorderSide(color: Colors.white.withValues(alpha: 0.55)),
                  minimumSize: const Size(0, 38),
                ),
                onPressed: () => _toggleHeavyTrafficSim(busLeg),
                icon: const Icon(Icons.traffic_rounded, size: 15),
                label: Text(
                  busLeg.isRail
                      ? (_heavyTrafficSim ? 'Delay Sim ON' : 'Test Delay')
                      : (_heavyTrafficSim ? 'Heavy Traffic ON' : 'Test Heavy Traffic'),
                  style: const TextStyle(fontSize: 12),
                ),
              ),
              OutlinedButton(
                style: OutlinedButton.styleFrom(
                  foregroundColor: Colors.white,
                  side:
                      BorderSide(color: Colors.white.withValues(alpha: 0.55)),
                  minimumSize: const Size(0, 38),
                ),
                onPressed: stopsLeft == 0
                    ? null
                    : () => _advanceToStopIndex(
                          busLeg,
                          _onBusStopIndex + 1,
                          movingBetween: false,
                        ),
                child: const Text('+1 Stop', style: TextStyle(fontSize: 12.5)),
              ),
            ],
          ),
        ],
      ),
    );
  }

  /// m-Indicator inspired continuous vertical live bus corridor track
  Widget _buildMIndicatorBusTrack(JourneyLeg busLeg, List<StopBrief> stops) {
    final now = DateTime.now();
    final timeFmt = DateFormat('HH:mm');
    final speed = _effectiveBusSpeedKmh;

    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 14, 14, 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.linear_scale_rounded,
                    color: AppColors.primary, size: 18),
                const SizedBox(width: 6),
                const Text(
                  'Live Route Indicator',
                  style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w800),
                ),
                const Spacer(),
                const Text(
                  'Tap any stop to sync',
                  style:
                      TextStyle(fontSize: 11.5, color: AppColors.textSecondary),
                ),
              ],
            ),
            const SizedBox(height: 12),
            for (int idx = 0; idx < stops.length; idx++) ...[
              Builder(builder: (context) {
                final stop = stops[idx];
                final isPassed = idx < _onBusStopIndex;
                final isCurrent = idx == _onBusStopIndex;
                final isDestination = idx == stops.length - 1;
                final isLast = idx == stops.length - 1;

                final distM = _remainingRouteMeters(stops, idx);
                final etaMin = isPassed || isCurrent
                    ? 0
                    : _etaMinutesForStop(stops, idx, speedKmh: speed);
                DateTime reachedAt() {
                  if (_reachedStopTimestamps.containsKey(idx)) {
                    return _reachedStopTimestamps[idx]!;
                  }
                  // Estimate past stop time by stepping backward along stops using current speed
                  double backMeters = 0;
                  for (int k = idx; k < _onBusStopIndex && k < stops.length - 1; k++) {
                    backMeters += _distanceMetersBetweenStops(stops[k], stops[k + 1]);
                  }
                  final backMin = math.max(1, (backMeters / ((math.max(speed, 10) * 1000) / 60)).round());
                  return now.subtract(Duration(minutes: backMin));
                }

                final clockText = isPassed
                    ? '${timeFmt.format(reachedAt())} ✓'
                    : timeFmt.format(now.add(Duration(minutes: etaMin)));

                return Column(
                  children: [
                    InkWell(
                      borderRadius: BorderRadius.circular(12),
                      onTap: () => _advanceToStopIndex(
                        busLeg,
                        idx,
                        movingBetween: false,
                      ),
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 6, vertical: 4),
                        decoration: BoxDecoration(
                          color: isDestination
                              ? AppColors.primarySoft
                              : isCurrent && !_isMovingBetweenStops
                                  ? AppColors.liveGreenBg
                                  : Colors.transparent,
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: IntrinsicHeight(
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              // Left Column: Live Clock Time adjusted for traffic
                              SizedBox(
                                width: 54,
                                child: Column(
                                  mainAxisAlignment: MainAxisAlignment.center,
                                  crossAxisAlignment: CrossAxisAlignment.end,
                                  children: [
                                    Text(
                                      clockText,
                                      style: TextStyle(
                                        fontSize: 12,
                                        fontWeight: FontWeight.w800,
                                        color: isPassed
                                            ? AppColors.textSecondary
                                            : isDestination
                                                ? AppColors.primaryDark
                                                : isCurrent
                                                    ? AppColors.liveGreen
                                                    : AppColors.textPrimary,
                                      ),
                                    ),
                                    if (!isPassed && !isCurrent)
                                      Text(
                                        _heavyTrafficSim
                                            ? '+$etaMin m (jam)'
                                            : 'in $etaMin m',
                                        style: TextStyle(
                                          fontSize: 10.5,
                                          fontWeight: _heavyTrafficSim
                                              ? FontWeight.w700
                                              : FontWeight.w500,
                                          color: _heavyTrafficSim
                                              ? AppColors.heavyRed
                                              : AppColors.textSecondary,
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 8),

                              // Center Vertical Track Line + Station Node
                              SizedBox(
                                width: 30,
                                child: Column(
                                  children: [
                                    Expanded(
                                      child: idx == 0
                                          ? const SizedBox.shrink()
                                          : Container(
                                              width: 4,
                                              color: idx <= _onBusStopIndex
                                                  ? AppColors.liveGreen
                                                  : AppColors.border,
                                            ),
                                    ),
                                    Container(
                                      width:
                                          isCurrent && !_isMovingBetweenStops
                                              ? 26
                                              : isDestination
                                                  ? 24
                                                  : 16,
                                      height:
                                          isCurrent && !_isMovingBetweenStops
                                              ? 26
                                              : isDestination
                                                  ? 24
                                                  : 16,
                                      decoration: BoxDecoration(
                                        shape: BoxShape.circle,
                                        color: isPassed
                                            ? AppColors.liveGreen
                                            : isCurrent &&
                                                    !_isMovingBetweenStops
                                                ? AppColors.liveGreen
                                                : isDestination
                                                    ? AppColors.primary
                                                    : Colors.white,
                                        border: Border.all(
                                          color: isPassed || isCurrent
                                              ? AppColors.liveGreen
                                              : isDestination
                                                  ? AppColors.primaryDark
                                                  : AppColors.primary,
                                          width: 2.5,
                                        ),
                                      ),
                                      child: isCurrent &&
                                              !_isMovingBetweenStops
                                          ? Icon(
                                              busLeg.isRail
                                                  ? (busLeg.isMetro
                                                      ? Icons.subway_rounded
                                                      : Icons.train_rounded)
                                                  : Icons.directions_bus_rounded,
                                              size: 15,
                                              color: Colors.white,
                                            )
                                          : isDestination
                                              ? const Icon(Icons.flag_rounded,
                                                  size: 13, color: Colors.white)
                                              : isPassed
                                                  ? const Icon(
                                                      Icons.check_rounded,
                                                      size: 11,
                                                      color: Colors.white)
                                                  : null,
                                    ),
                                    Expanded(
                                      child: isLast
                                          ? const SizedBox.shrink()
                                          : Container(
                                              width: 4,
                                              color: idx < _onBusStopIndex
                                                  ? AppColors.liveGreen
                                                  : AppColors.border,
                                            ),
                                    ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 10),

                              // Right Column: Stop Name & Badges
                              Expanded(
                                child: Padding(
                                  padding:
                                      const EdgeInsets.symmetric(vertical: 8),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    mainAxisAlignment: MainAxisAlignment.center,
                                    children: [
                                      Text(
                                        stop.name,
                                        style: TextStyle(
                                          fontSize: 13.5,
                                          fontWeight: isCurrent || isDestination
                                              ? FontWeight.w800
                                              : FontWeight.w600,
                                          color: isPassed
                                              ? AppColors.textSecondary
                                              : AppColors.textPrimary,
                                        ),
                                      ),
                                      if (isDestination)
                                        Text(
                                          isCurrent
                                              ? 'YOUR DESTINATION • GET OFF HERE NOW'
                                              : 'GET OFF HERE • ${_formatDistanceLabel(distM)} • $etaMin min ($clockText)',
                                          style: const TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.primaryDark,
                                          ),
                                        )
                                      else if (isCurrent &&
                                          !_isMovingBetweenStops)
                                        Text(
                                          '${_activeVehicleWord(busLeg).toUpperCase()} IS AT THIS ${busLeg.isRail ? 'STATION' : 'STOP'} NOW • Reached ${timeFmt.format(reachedAt())}',
                                          style: const TextStyle(
                                            fontSize: 11,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.liveGreen,
                                          ),
                                        )
                                      else if (isCurrent &&
                                          _isMovingBetweenStops &&
                                          idx < stops.length - 1)
                                        Padding(
                                          padding:
                                              const EdgeInsets.only(top: 3),
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                '${_activeVehicleWord(busLeg)} departed ${timeFmt.format(_departedStopTimestamps[idx] ?? reachedAt())} • Moving ${(_segmentFraction * 100).round()}% to ${stops[idx + 1].name} (${_effectiveBusSpeedKmh.round()} km/h)',
                                                style: const TextStyle(
                                                  fontSize: 11,
                                                  fontWeight: FontWeight.w700,
                                                  color: AppColors.primaryDark,
                                                ),
                                              ),
                                              const SizedBox(height: 3),
                                              ClipRRect(
                                                borderRadius:
                                                    BorderRadius.circular(4),
                                                child: LinearProgressIndicator(
                                                  value: _segmentFraction
                                                      .clamp(0.05, 0.98),
                                                  minHeight: 4,
                                                  color: AppColors.primary,
                                                  backgroundColor:
                                                      AppColors.primarySoft,
                                                ),
                                              ),
                                            ],
                                          ),
                                        )
                                      else if (isPassed)
                                        Text(
                                          idx == 0
                                              ? 'Boarded here · Left ${timeFmt.format(_departedStopTimestamps[idx] ?? reachedAt())}'
                                              : _departedStopTimestamps.containsKey(idx)
                                                  ? 'Reached ${timeFmt.format(reachedAt())} · Left ${timeFmt.format(_departedStopTimestamps[idx]!)}'
                                                  : 'Passed at ${timeFmt.format(reachedAt())}',
                                          style: const TextStyle(
                                            fontSize: 11,
                                            color: AppColors.textSecondary,
                                          ),
                                        )
                                      else
                                        Text(
                                          '${_formatDistanceLabel(distM)} ahead • in ${idx - _onBusStopIndex} ${busLeg.isRail ? 'station' : 'stop'}${idx - _onBusStopIndex == 1 ? '' : 's'}',
                                          style: const TextStyle(
                                            fontSize: 11,
                                            color: AppColors.textSecondary,
                                          ),
                                        ),
                                    ],
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                    // Animated "Bus Moving Between Stops" pill (shows traffic speed)
                    if (!isLast && isCurrent && _isMovingBetweenStops)
                      Padding(
                        padding: const EdgeInsets.only(left: 62, top: 2, bottom: 2),
                        child: Row(
                          children: [
                            Container(
                              width: 30,
                              alignment: Alignment.center,
                              child: Container(
                                width: 26,
                                height: 26,
                                decoration: BoxDecoration(
                                  color: _liveTrafficLevel == 'heavy'
                                      ? AppColors.heavyRed
                                      : AppColors.primary,
                                  shape: BoxShape.circle,
                                  boxShadow: [
                                    BoxShadow(
                                      color: (_liveTrafficLevel == 'heavy'
                                              ? AppColors.heavyRed
                                              : AppColors.primary)
                                          .withValues(alpha: 0.4),
                                      blurRadius: 8,
                                      spreadRadius: 2,
                                    ),
                                  ],
                                ),
                                child: Icon(
                                  busLeg.isRail
                                      ? (busLeg.isMetro
                                          ? Icons.subway_rounded
                                          : Icons.train_rounded)
                                      : Icons.directions_bus_filled_rounded,
                                  size: 15,
                                  color: Colors.white,
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Flexible(
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 10, vertical: 4),
                                decoration: BoxDecoration(
                                  color: _liveTrafficLevel == 'heavy'
                                      ? AppColors.heavyRedBg
                                      : AppColors.primarySoft,
                                  borderRadius: BorderRadius.circular(99),
                                  border: Border.all(
                                    color: _liveTrafficLevel == 'heavy'
                                        ? AppColors.heavyRed
                                            .withValues(alpha: 0.4)
                                        : AppColors.primaryBorder,
                                  ),
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Text(
                                      _liveTrafficLevel == 'heavy'
                                          ? 'Crawling (${speed.round()} km/h) • ${(_remainingRouteMeters(stops, idx + 1)).round()} m to ${stops[idx + 1].name}'
                                          : 'Moving (${speed.round()} km/h) • ${(_remainingRouteMeters(stops, idx + 1)).round()} m to ${stops[idx + 1].name}',
                                      style: TextStyle(
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.w700,
                                        color: _liveTrafficLevel == 'heavy'
                                            ? AppColors.heavyRed
                                            : AppColors.primaryDark,
                                      ),
                                    ),
                                    const SizedBox(height: 4),
                                    ClipRRect(
                                      borderRadius: BorderRadius.circular(99),
                                      child: LinearProgressIndicator(
                                        value: _segmentFraction.clamp(0.05, 0.98),
                                        minHeight: 4,
                                        backgroundColor: Colors.white,
                                        valueColor: AlwaysStoppedAnimation<Color>(
                                          _liveTrafficLevel == 'heavy'
                                              ? AppColors.heavyRed
                                              : AppColors.primary,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                );
              }),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildAlarmCard(JourneyLeg busLeg) {
    final vehicleLabel = _activeVehicleWord(busLeg);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(15),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.notifications_active_rounded,
                    color: AppColors.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Destination Arrival Alarm ($vehicleLabel)',
                        style: const TextStyle(
                            fontSize: 15.5, fontWeight: FontWeight.w800),
                      ),
                      Text(
                        _alarmService.activeVoiceName ??
                            'Natural Indian-accent voice alert',
                        style: const TextStyle(
                            fontSize: 11.5, color: AppColors.textSecondary),
                      ),
                    ],
                  ),
                ),
                Switch(
                  value: _alarmEnabled,
                  onChanged: (v) => setState(() {
                    _alarmEnabled = v;
                    _alarmFired = false;
                  }),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                ChoiceChip(
                  label: const Text('At destination'),
                  selected: !_alarmOneStopBefore,
                  onSelected: (_) => setState(() {
                    _alarmOneStopBefore = false;
                    _alarmFired = false;
                  }),
                ),
                ChoiceChip(
                  label: Text('1 ${busLeg.isRail ? 'station' : 'stop'} before'),
                  selected: _alarmOneStopBefore,
                  onSelected: (_) => setState(() {
                    _alarmOneStopBefore = true;
                    _alarmFired = false;
                  }),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                const Text('Style:',
                    style:
                        TextStyle(fontWeight: FontWeight.w600, fontSize: 12.5)),
                for (final preset in const [
                  ('natural', 'Natural'),
                  ('clear', 'Clear & Slow'),
                  ('device', 'Device'),
                  ('fast', 'Fast'),
                ])
                  ChoiceChip(
                    label: Text(preset.$2, style: const TextStyle(fontSize: 11.5)),
                    selected: _voicePreset == preset.$1,
                    visualDensity: VisualDensity.compact,
                    onSelected: (_) => setState(() => _voicePreset = preset.$1),
                  ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              children: [
                const Text('Voice:',
                    style:
                        TextStyle(fontWeight: FontWeight.w600, fontSize: 13)),
                const SizedBox(width: 8),
                SegmentedButton<String>(
                  segments: const [
                    ButtonSegment(value: 'en', label: Text('EN')),
                    ButtonSegment(value: 'hi', label: Text('हिं')),
                    ButtonSegment(value: 'mr', label: Text('मर')),
                  ],
                  selected: {_alarmLanguage},
                  onSelectionChanged: (val) =>
                      setState(() => _alarmLanguage = val.first),
                ),
                const Spacer(),
                TextButton.icon(
                  onPressed: () {
                    _alarmFired = false;
                    _triggerAlarm(
                      stopName: busLeg.alightStop?.name ?? widget.destName,
                      isEarlyWarning: _alarmOneStopBefore,
                      vehicleWord: vehicleLabel,
                    );
                  },
                  icon: const Icon(Icons.volume_up_rounded, size: 18),
                  label: const Text('Test'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
