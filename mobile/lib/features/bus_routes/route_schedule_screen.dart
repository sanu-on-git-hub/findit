import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:intl/intl.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/transit_radar_map.dart';

class RouteScheduleScreen extends ConsumerStatefulWidget {
  final String routeId;
  final String? stopId;
  final String? routeNumberHint;
  final String? destStopId;
  final String? destName;

  const RouteScheduleScreen({
    super.key,
    required this.routeId,
    this.stopId,
    this.routeNumberHint,
    this.destStopId,
    this.destName,
  });

  @override
  ConsumerState<RouteScheduleScreen> createState() =>
      _RouteScheduleScreenState();
}

class _RouteScheduleScreenState extends ConsumerState<RouteScheduleScreen> {
  String _periodFilter = 'All';
  String _pastUpcomingFilter = 'All 24h'; // All 24h | Upcoming | Past
  late Future<RouteSchedule> _future;
  Timer? _liveTicker;
  StreamSubscription<Position>? _onboardGpsSub;
  bool _sharingOnboardGps = false;
  List<Map<String, dynamic>> _liveVehicles = const [];
  int _selectedVehicleIdx = 0;
  String _trafficLabel = 'Schedule Sync';

  Map<String, dynamic>? get _liveVehicle {
    if (_liveVehicles.isEmpty) return null;
    final idx = _selectedVehicleIdx.clamp(0, _liveVehicles.length - 1);
    return _liveVehicles[idx];
  }

  @override
  void initState() {
    super.initState();
    _future = ref
        .read(apiClientProvider)
        .fetchRouteSchedule(widget.routeId, stopId: widget.stopId);
    _pollLivePosition();
    _liveTicker = Timer.periodic(
      const Duration(seconds: 5),
      (_) => _pollLivePosition(),
    );
  }

  @override
  void dispose() {
    _liveTicker?.cancel();
    _onboardGpsSub?.cancel();
    super.dispose();
  }

  Future<void> _toggleOnboardGpsShare() async {
    if (_sharingOnboardGps) {
      await _onboardGpsSub?.cancel();
      _onboardGpsSub = null;
      if (mounted) setState(() => _sharingOnboardGps = false);
      return;
    }
    try {
      var perm = await Geolocator.checkPermission();
      if (perm == LocationPermission.denied) {
        perm = await Geolocator.requestPermission();
      }
      if (perm == LocationPermission.denied ||
          perm == LocationPermission.deniedForever) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
                content: Text('Location permission needed to share live GPS')),
          );
        }
        return;
      }
      if (mounted) setState(() => _sharingOnboardGps = true);
      Future<void> pushPos(Position pos) async {
        final spd = pos.speed.isFinite && pos.speed > 0.5
            ? (pos.speed * 3.6).clamp(1.0, 145.0)
            : 26.0;
        try {
          await ref.read(apiClientProvider).sendVehicleTelemetry(
                routeId: widget.routeId,
                lat: pos.latitude,
                lng: pos.longitude,
                speedKmh: spd,
                vehicleNumber: 'ONBOARD-LIVE',
              );
          await _pollLivePosition();
        } catch (_) {}
      }

      final current = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.bestForNavigation,
          timeLimit: Duration(seconds: 8),
        ),
      );
      await pushPos(current);
      _onboardGpsSub = Geolocator.getPositionStream(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.bestForNavigation,
          distanceFilter: 5,
        ),
      ).listen(pushPos, onError: (_) {});
    } catch (_) {
      if (mounted) setState(() => _sharingOnboardGps = false);
    }
  }

  Future<void> _pollLivePosition() async {
    try {
      final data = await ref
          .read(apiClientProvider)
          .fetchRouteLiveVehicles(widget.routeId);
      final vehicles = data['vehicles'] as List<dynamic>? ?? [];
      if (!mounted) return;
      setState(() {
        _trafficLabel = (data['traffic_label'] as String?) ?? 'Schedule Sync';
        _liveVehicles = vehicles
            .whereType<Map<String, dynamic>>()
            .toList(growable: false);
        if (_selectedVehicleIdx >= _liveVehicles.length) {
          _selectedVehicleIdx = 0;
        }
      });
    } catch (_) {}
  }

  static int _parseMinutes(String hhmm) {
    final parts = hhmm.split(':');
    if (parts.length != 2) return 0;
    return (int.tryParse(parts[0]) ?? 0) * 60 + (int.tryParse(parts[1]) ?? 0);
  }

  static String _formatClock(int totalMin) {
    final m = ((totalMin % 1440) + 1440) % 1440;
    return '${(m ~/ 60).toString().padLeft(2, '0')}:${(m % 60).toString().padLeft(2, '0')}';
  }

  static String _formatEta(int mins) {
    if (mins < 60) return '${mins}m';
    final h = mins ~/ 60;
    final rem = mins % 60;
    return rem == 0 ? '${h}h' : '${h}h ${rem}m';
  }

  ({
    int currentIdx,
    int nextIdx,
    double segFraction,
    int tripOriginMin,
    bool isLiveGps,
    bool isStaged,
    String trackingMode,
    String? vehicleNumber,
    double? speedKmh,
    int? progressPercent,
    double? vehicleLat,
    double? vehicleLng,
    String? reachedAtOverride,
  }) _computeActivePosition(RouteSchedule sched) {
    final now = DateTime.now();
    final nowMin = now.hour * 60 + now.minute;
    final stops = sched.stops;

    if (stops.isNotEmpty && _liveVehicle != null) {
      final currName = (_liveVehicle!['current_stop_name'] as String?) ?? '';
      final nextName = (_liveVehicle!['next_stop_name'] as String?) ?? '';
      final etaMin = (_liveVehicle!['eta_minutes'] as int?) ?? 2;
      final vNum = _liveVehicle!['vehicle_number'] as String?;
      final speed = (_liveVehicle!['speed_kmh'] as num?)?.toDouble();
      final prog = _liveVehicle!['progress_percent'] as int?;
      final vLat = (_liveVehicle!['lat'] as num?)?.toDouble();
      final vLng = (_liveVehicle!['lng'] as num?)?.toDouble();
      final mode = (_liveVehicle!['tracking_mode'] as String?) ?? 'live_schedule_sync';
      final reachedOverride = _liveVehicle!['reached_at_ist'] as String?;
      final matchNext = stops.indexWhere((s) => s.name == nextName);
      final matchCurr = stops.indexWhere((s) => s.name == currName);
      if (matchNext >= 0 || matchCurr >= 0) {
        final isStaged = prog == 0 ||
            ((speed ?? 0) == 0 &&
                (reachedOverride?.startsWith('Dep') ?? false) &&
                matchCurr <= 0);
        final nextIdx = isStaged
            ? (stops.length > 1 ? 1 : 0)
            : (matchNext >= 0 ? matchNext : (matchCurr + 1).clamp(0, stops.length - 1));
        final currIdx = isStaged
            ? 0
            : (matchCurr >= 0 ? matchCurr : (etaMin <= 1 ? nextIdx : (nextIdx > 0 ? nextIdx - 1 : 0)));
        final originMin = isStaged
            ? nowMin + etaMin
            : nowMin + etaMin - stops[nextIdx].offsetMinutes;

        double segFrac = 0.0;
        if (!isStaged && nextIdx > currIdx && vLat != null && vLng != null) {
          final a = stops[currIdx];
          final b = stops[nextIdx];
          final vx = b.lng - a.lng;
          final vy = b.lat - a.lat;
          final denom = vx * vx + vy * vy;
          if (denom > 1e-12) {
            segFrac = (((vLng - a.lng) * vx + (vLat - a.lat) * vy) / denom)
                .clamp(0.0, 0.96);
          }
        }
        return (
          currentIdx: currIdx,
          nextIdx: nextIdx,
          segFraction: segFrac,
          tripOriginMin: originMin,
          isLiveGps: !isStaged && (mode == 'live_gps' || (speed != null && speed > 0)),
          isStaged: isStaged,
          trackingMode: mode,
          vehicleNumber: vNum,
          speedKmh: speed,
          progressPercent: prog,
          vehicleLat: vLat,
          vehicleLng: vLng,
          reachedAtOverride: reachedOverride,
        );
      }
    }

    // Fallback: locate the trip currently running along the route right now from schedule
    final totalDur = stops.isNotEmpty ? stops.last.offsetMinutes : 30;
    int selectedOffset = 0;
    if (sched.selectedStopName != null) {
      final selIdx = stops.indexWhere((s) => s.name == sched.selectedStopName);
      if (selIdx >= 0) selectedOffset = stops[selIdx].offsetMinutes;
    }

    int chosenOriginMin = nowMin - (totalDur ~/ 2);
    int bestElapsed = -1;
    for (final dep in sched.departures24h) {
      final originDep = _parseMinutes(dep.time24h) - selectedOffset;
      final elapsed = nowMin - originDep;
      if (elapsed >= 0 && elapsed <= totalDur && elapsed > bestElapsed) {
        bestElapsed = elapsed;
        chosenOriginMin = originDep;
      }
    }

    bool isStaged = false;
    if (bestElapsed < 0 && sched.departures24h.isNotEmpty) {
      int bestFutureOrigin = nowMin + 1440;
      for (final dep in sched.departures24h) {
        var originDep = _parseMinutes(dep.time24h) - selectedOffset;
        if (originDep < nowMin) originDep += 1440;
        if (originDep < bestFutureOrigin) {
          bestFutureOrigin = originDep;
        }
      }
      chosenOriginMin = bestFutureOrigin;
      isStaged = true;
    }

    int currentIdx = 0;
    int nextIdx = stops.length > 1 ? 1 : 0;
    if (!isStaged) {
      for (int i = 0; i < stops.length; i++) {
        if (chosenOriginMin + stops[i].offsetMinutes <= nowMin) {
          currentIdx = i;
          nextIdx = i + 1 < stops.length ? i + 1 : i;
        }
      }
    }

    return (
      currentIdx: currentIdx,
      nextIdx: nextIdx,
      segFraction: 0.0,
      tripOriginMin: chosenOriginMin,
      isLiveGps: false,
      isStaged: isStaged,
      trackingMode: 'scheduled',
      vehicleNumber: null,
      speedKmh: null,
      progressPercent: null,
      vehicleLat: null,
      vehicleLng: null,
      reachedAtOverride: null,
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: Text(
          widget.routeNumberHint != null
              ? '${widget.routeNumberHint} • Live & 24h Schedule'
              : 'Live Tracking & 24h Schedule',
        ),
      ),
      body: FutureBuilder<RouteSchedule>(
        future: _future,
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            return EmptyStateView(
              icon: Icons.schedule_rounded,
              title: 'Could not load route schedule',
              subtitle: '${snapshot.error}',
              actionLabel: 'Retry',
              onAction: () => setState(() {
                _future = ref
                    .read(apiClientProvider)
                    .fetchRouteSchedule(widget.routeId, stopId: widget.stopId);
              }),
            );
          }

          final sched = snapshot.data!;
          final nextIdx =
              sched.departures24h.indexWhere((d) => d.isNextUpcoming);
          final indexed = <({RouteDeparture24h dep, bool isPast})>[];
          for (int i = 0; i < sched.departures24h.length; i++) {
            final dep = sched.departures24h[i];
            final isPast = nextIdx != -1 && i < nextIdx;
            if (_periodFilter != 'All' && dep.period != _periodFilter) continue;
            if (_pastUpcomingFilter == 'Upcoming' && isPast) continue;
            if (_pastUpcomingFilter == 'Past' && !isPast) continue;
            indexed.add((dep: dep, isPast: isPast));
          }

          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              // Route summary header
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          OperatorBadge(
                            operatorCode: sched.operatorCode,
                            routeNumber: sched.routeNumber,
                          ),
                          const SizedBox(width: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(
                                horizontal: 10, vertical: 4),
                            decoration: BoxDecoration(
                              color: sched.runsDaily
                                  ? AppColors.liveGreenBg
                                  : AppColors.scheduledAmberBg,
                              borderRadius: BorderRadius.circular(99),
                            ),
                            child: Text(
                              sched.runsDaily
                                  ? 'Runs Daily'
                                  : sched.operatingDays.join(' · '),
                              style: TextStyle(
                                color: sched.runsDaily
                                    ? AppColors.liveGreen
                                    : AppColors.scheduledAmber,
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Text(
                        sched.routeName,
                        style: const TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        sched.directionName,
                        style: const TextStyle(
                          color: AppColors.textSecondary,
                          fontSize: 13.5,
                        ),
                      ),
                      if (sched.selectedStopName != null) ...[
                        const SizedBox(height: 8),
                        Text(
                          'Timings shown for: ${sched.selectedStopName}',
                          style: const TextStyle(
                            color: AppColors.navy,
                            fontWeight: FontWeight.w700,
                            fontSize: 13,
                          ),
                        ),
                      ],
                      const Divider(height: 22),
                      Row(
                        children: [
                          _InfoMetric(
                              label: 'First', value: sched.firstBusTime),
                          _InfoMetric(
                              label: 'Last', value: sched.lastBusTime),
                          _InfoMetric(
                              label: 'Frequency',
                              value: '~${sched.frequencyMin} min'),
                          if (TransitModes.isRail(sched.operatorCode) ||
                              sched.estimatedFullFareInr <= 0)
                            _InfoMetric(
                              label: 'Service',
                              value: sched.runsDaily
                                  ? 'Daily'
                                  : '${sched.operatingDays.length}d/wk',
                            )
                          else
                            _InfoMetric(
                                label: 'Est. Fare',
                                value: '₹${sched.estimatedFullFareInr}'),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Text(
                        TransitModes.isRail(sched.operatorCode) ||
                                sched.estimatedFullFareInr <= 0
                            ? 'Schedule: ${sched.runsDaily ? "Runs Daily (All 7 days: Mon–Sun)" : "Runs on: ${sched.operatingDays.join(', ')}"} • ${sched.stops.length} stations'
                            : '${sched.fareNote} (end-to-end max). Days: ${sched.operatingDays.join(', ')}',
                        style: const TextStyle(
                          fontSize: 12,
                          color: AppColors.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 18),

              // 24-Hour Departures
              const Text(
                '24-Hour Timetable',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 8),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final tab in ['All 24h', 'Upcoming', 'Past']) ...[
                      ChoiceChip(
                        label: Text(tab),
                        selected: _pastUpcomingFilter == tab,
                        visualDensity: VisualDensity.compact,
                        onSelected: (_) =>
                            setState(() => _pastUpcomingFilter = tab),
                      ),
                      const SizedBox(width: 8),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 8),
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    for (final p in [
                      'All',
                      'Morning',
                      'Afternoon',
                      'Evening',
                      'Night'
                    ]) ...[
                      ChoiceChip(
                        label: Text(p),
                        selected: _periodFilter == p,
                        onSelected: (_) => setState(() => _periodFilter = p),
                      ),
                      const SizedBox(width: 8),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 10),
              if (indexed.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: Text(
                    'No departures scheduled during this time window.',
                    style: TextStyle(color: AppColors.textSecondary),
                  ),
                )
              else
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final item in indexed)
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 11, vertical: 7),
                        decoration: BoxDecoration(
                          color: item.dep.isNextUpcoming
                              ? AppColors.navy
                              : item.isPast
                                  ? const Color(0xFFF1F5F9)
                                  : Colors.white,
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(
                            color: item.dep.isNextUpcoming
                                ? AppColors.navy
                                : AppColors.border,
                          ),
                        ),
                        child: Text(
                          item.dep.isNextUpcoming
                              ? '${item.dep.time24h} • Next'
                              : item.isPast
                                  ? '${item.dep.time24h} • Past'
                                  : item.dep.time24h,
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: item.dep.isNextUpcoming
                                ? Colors.white
                                : item.isPast
                                    ? AppColors.textSecondary
                                    : AppColors.textPrimary,
                          ),
                        ),
                      ),
                  ],
                ),
              const SizedBox(height: 22),

              // Real-Time Stop-by-Stop Vehicle Tracker (m-Indicator style time-to-time position)
              Builder(builder: (context) {
                if (sched.stops.isEmpty) return const SizedBox.shrink();
                final pos = _computeActivePosition(sched);
                final now = DateTime.now();
                final nowMin = now.hour * 60 + now.minute;
                final currStop = sched.stops[pos.currentIdx];
                final nextStop = sched.stops[pos.nextIdx];
                final currClock =
                    _formatClock(pos.tripOriginMin + currStop.offsetMinutes);
                final nextClock =
                    _formatClock(pos.tripOriginMin + nextStop.offsetMinutes);
                final minsToDep = (pos.tripOriginMin - nowMin).clamp(0, 1440);
                final minsToNext = ((pos.tripOriginMin +
                            nextStop.offsetMinutes) -
                        nowMin)
                    .clamp(0, 1440);
                final word = TransitModes.vehicleWord(
                    sched.operatorCode, sched.routeNumber);
                final mapStops = sched.stops
                    .where((s) => s.lat != 0.0 || s.lng != 0.0)
                    .map(
                      (s) => StopBrief(
                        stopId: s.stopId,
                        operatorCode: sched.operatorCode,
                        name: s.name,
                        lat: s.lat,
                        lng: s.lng,
                      ),
                    )
                    .toList(growable: false);

                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Text(
                          'Live Time-to-Time Tracker',
                          style: TextStyle(
                              fontSize: 16, fontWeight: FontWeight.w800),
                        ),
                        const Spacer(),
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 8, vertical: 3),
                          decoration: BoxDecoration(
                            color: pos.isLiveGps
                                ? AppColors.liveGreenBg
                                : AppColors.primarySoft,
                            borderRadius: BorderRadius.circular(99),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                pos.isLiveGps
                                    ? Icons.sensors_rounded
                                    : Icons.schedule_rounded,
                                size: 13,
                                color: pos.isLiveGps
                                    ? AppColors.liveGreen
                                    : AppColors.primaryDark,
                              ),
                              const SizedBox(width: 4),
                              Text(
                                pos.isLiveGps
                                    ? '${pos.trackingMode == "live_gps" ? "LIVE GPS" : "LIVE SYNC"} • ${pos.speedKmh?.round() ?? 25} km/h${pos.progressPercent != null ? " (${pos.progressPercent}%)" : ""}'
                                    : (pos.isStaged
                                        ? 'UPCOMING (${DateFormat('HH:mm').format(now)})'
                                        : 'LIVE SCHEDULE (${DateFormat('HH:mm').format(now)})'),
                                style: TextStyle(
                                  fontSize: 10.5,
                                  fontWeight: FontWeight.w800,
                                  color: pos.isLiveGps
                                      ? AppColors.liveGreen
                                      : AppColors.primaryDark,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    if (_liveVehicles.length > 1) ...[
                      const SizedBox(height: 8),
                      SizedBox(
                        height: 34,
                        child: ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: _liveVehicles.length,
                          separatorBuilder: (_, __) => const SizedBox(width: 6),
                          itemBuilder: (_, vIdx) {
                            final v = _liveVehicles[vIdx];
                            final vNum =
                                (v['vehicle_number'] as String?) ?? '#${vIdx + 1}';
                            final vProg = v['progress_percent'] as int?;
                            final vMode = (v['tracking_mode'] as String?) ?? '';
                            final selected = vIdx == _selectedVehicleIdx;
                            return ChoiceChip(
                              avatar: Icon(
                                vMode == 'live_gps'
                                    ? Icons.gps_fixed_rounded
                                    : Icons.directions_transit_rounded,
                                size: 14,
                                color: selected
                                    ? AppColors.liveGreen
                                    : AppColors.textSecondary,
                              ),
                              label: Text(
                                '$vNum${vProg != null ? " • $vProg%" : ""}',
                                style: const TextStyle(
                                    fontSize: 11.5,
                                    fontWeight: FontWeight.w700),
                              ),
                              selected: selected,
                              visualDensity: VisualDensity.compact,
                              onSelected: (_) =>
                                  setState(() => _selectedVehicleIdx = vIdx),
                            );
                          },
                        ),
                      ),
                    ],
                    const SizedBox(height: 8),
                    Container(
                      padding: const EdgeInsets.all(13),
                      decoration: BoxDecoration(
                        color: pos.isStaged
                            ? AppColors.primarySoft.withValues(alpha: 0.45)
                            : AppColors.liveGreenBg,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(
                          color: (pos.isStaged
                                  ? AppColors.primary
                                  : AppColors.liveGreen)
                              .withValues(alpha: 0.4),
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            TransitModes.isRail(sched.operatorCode)
                                ? Icons.directions_railway_rounded
                                : Icons.directions_bus_rounded,
                            color: pos.isStaged
                                ? AppColors.primaryDark
                                : AppColors.liveGreen,
                            size: 22,
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  pos.isStaged
                                      ? '${pos.vehicleNumber ?? "$word ${sched.routeNumber}"} departs ${currStop.name} at $currClock (${minsToDep <= 1 ? "Departing now" : "in ${_formatEta(minsToDep)}"})'
                                      : '${pos.vehicleNumber ?? "$word ${sched.routeNumber}"} reached ${currStop.name} at $currClock',
                                  style: const TextStyle(
                                    fontSize: 13,
                                    fontWeight: FontWeight.w800,
                                    color: AppColors.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  pos.isStaged
                                      ? (pos.nextIdx != pos.currentIdx
                                          ? 'First stop: ${nextStop.name} at $nextClock • $_trafficLabel'
                                          : 'Scheduled service • $_trafficLabel')
                                      : (pos.nextIdx != pos.currentIdx
                                          ? 'Next stop: ${nextStop.name} at $nextClock (${minsToNext <= 1 ? "Arriving" : "in ${_formatEta(minsToNext)}"}) • $_trafficLabel'
                                          : 'Arrived at final terminus ${currStop.name} • $_trafficLabel'),
                                  style: const TextStyle(
                                    fontSize: 12,
                                    color: AppColors.textSecondary,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 8),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: OutlinedButton.icon(
                        onPressed: _toggleOnboardGpsShare,
                        style: OutlinedButton.styleFrom(
                          foregroundColor: _sharingOnboardGps
                              ? AppColors.liveGreen
                              : AppColors.navy,
                          side: BorderSide(
                            color: _sharingOnboardGps
                                ? AppColors.liveGreen
                                : AppColors.border,
                          ),
                          visualDensity: VisualDensity.compact,
                        ),
                        icon: Icon(
                          _sharingOnboardGps
                              ? Icons.sensors_rounded
                              : Icons.my_location_rounded,
                          size: 16,
                        ),
                        label: Text(
                          _sharingOnboardGps
                              ? 'Sharing Live Onboard GPS (Tap to Stop)'
                              : 'I\'m Onboard • Share Live GPS',
                          style: const TextStyle(
                              fontSize: 12, fontWeight: FontWeight.w700),
                        ),
                      ),
                    ),
                    if (mapStops.length >= 2) ...[
                      const SizedBox(height: 10),
                      TransitRadarMap.corridor(
                        corridorStops: mapStops,
                        activeStopIndex:
                            pos.currentIdx.clamp(0, mapStops.length - 1),
                        segmentFraction: pos.segFraction,
                        userLat: pos.vehicleLat,
                        userLng: pos.vehicleLng,
                        highlightDestStopId: widget.destStopId,
                      ),
                    ],
                    const SizedBox(height: 10),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          children: [
                            for (int i = 0; i < sched.stops.length; i++)
                              Builder(builder: (context) {
                                final st = sched.stops[i];
                                final stopMin =
                                    pos.tripOriginMin + st.offsetMinutes;
                                final stopClock = _formatClock(stopMin);
                                final isPassed =
                                    !pos.isStaged && i < pos.currentIdx;
                                final isCurrent =
                                    !pos.isStaged && i == pos.currentIdx;
                                final isStagedOrigin =
                                    pos.isStaged && i == 0;
                                final isBoardStop = widget.stopId != null &&
                                    st.stopId == widget.stopId;
                                final isDestStop =
                                    (widget.destStopId != null &&
                                            st.stopId == widget.destStopId) ||
                                        (widget.destStopId == null &&
                                            widget.destName != null &&
                                            widget.destName!
                                                .trim()
                                                .isNotEmpty &&
                                            st.name.toLowerCase().contains(
                                                widget.destName!
                                                    .trim()
                                                    .toLowerCase()));
                                final deltaMin = stopMin - nowMin;

                                return Padding(
                                  padding:
                                      const EdgeInsets.symmetric(vertical: 6),
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                        horizontal: 8, vertical: 6),
                                    decoration: BoxDecoration(
                                      color: isDestStop
                                          ? AppColors.primarySoft
                                          : isCurrent
                                              ? AppColors.liveGreenBg
                                              : isBoardStop
                                                  ? AppColors.liveGreenBg
                                                      .withValues(alpha: 0.65)
                                                  : (isStagedOrigin
                                                      ? AppColors.primarySoft
                                                          .withValues(
                                                              alpha: 0.45)
                                                      : Colors.transparent),
                                      border: isDestStop
                                          ? Border.all(
                                              color: AppColors.primaryDark,
                                              width: 1.5)
                                          : isBoardStop
                                              ? Border.all(
                                                  color: AppColors.liveGreen,
                                                  width: 1.3)
                                              : null,
                                      borderRadius: BorderRadius.circular(10),
                                    ),
                                    child: Row(
                                      children: [
                                        SizedBox(
                                          width: 52,
                                          child: Text(
                                            stopClock,
                                            style: TextStyle(
                                              fontSize: 13,
                                              fontWeight: FontWeight.w800,
                                              color: isCurrent
                                                  ? AppColors.liveGreen
                                                  : isStagedOrigin
                                                      ? AppColors.primaryDark
                                                      : isPassed
                                                          ? AppColors
                                                              .textSecondary
                                                          : AppColors
                                                              .primaryDark,
                                            ),
                                          ),
                                        ),
                                        CircleAvatar(
                                          radius:
                                              (isCurrent || isStagedOrigin)
                                                  ? 14
                                                  : 12,
                                          backgroundColor: isPassed || isCurrent
                                              ? AppColors.liveGreen
                                              : isStagedOrigin
                                                  ? AppColors.primaryDark
                                                  : i ==
                                                          sched.stops.length - 1
                                                      ? AppColors.navy
                                                      : AppColors.background,
                                          child: isPassed
                                              ? const Icon(Icons.check_rounded,
                                                  size: 13, color: Colors.white)
                                              : (isCurrent || isStagedOrigin)
                                                  ? Icon(
                                                      TransitModes.isRail(sched
                                                              .operatorCode)
                                                          ? Icons
                                                              .directions_railway_rounded
                                                          : Icons
                                                              .directions_bus_rounded,
                                                      size: 14,
                                                      color: Colors.white)
                                                  : Text(
                                                      '${st.sequence}',
                                                      style: TextStyle(
                                                        fontSize: 11,
                                                        fontWeight:
                                                            FontWeight.w700,
                                                        color: i ==
                                                                sched.stops
                                                                        .length -
                                                                    1
                                                            ? Colors.white
                                                            : AppColors
                                                                .textPrimary,
                                                      ),
                                                    ),
                                        ),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                st.name,
                                                style: TextStyle(
                                                  fontWeight: (isCurrent ||
                                                          isStagedOrigin ||
                                                          isDestStop ||
                                                          isBoardStop)
                                                      ? FontWeight.w800
                                                      : FontWeight.w600,
                                                  fontSize: 13.5,
                                                  color: isPassed
                                                      ? AppColors.textSecondary
                                                      : AppColors.textPrimary,
                                                ),
                                              ),
                                              if (isDestStop)
                                                const Text(
                                                  'YOUR DESTINATION • GET OFF HERE',
                                                  style: TextStyle(
                                                    fontSize: 10.5,
                                                    fontWeight: FontWeight.w800,
                                                    color:
                                                        AppColors.primaryDark,
                                                  ),
                                                )
                                              else if (isBoardStop)
                                                const Text(
                                                  'YOUR BOARDING STOP',
                                                  style: TextStyle(
                                                    fontSize: 10.5,
                                                    fontWeight: FontWeight.w800,
                                                    color: AppColors.liveGreen,
                                                  ),
                                                ),
                                            ],
                                          ),
                                        ),
                                        Text(
                                          isPassed
                                              ? 'Reached $stopClock ✓'
                                              : isCurrent
                                                  ? 'REACHED NOW'
                                                  : isStagedOrigin
                                                      ? 'DEP $stopClock'
                                                      : (deltaMin > 0
                                                          ? 'in ${_formatEta(deltaMin)}'
                                                          : '+${_formatEta(st.offsetMinutes)}'),
                                          style: TextStyle(
                                            color: isCurrent || isPassed
                                                ? AppColors.liveGreen
                                                : isStagedOrigin
                                                    ? AppColors.primaryDark
                                                    : AppColors.textSecondary,
                                            fontSize: 11.5,
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                );
                              }),
                          ],
                        ),
                      ),
                    ),
                  ],
                );
              }),
            ],
          );
        },
      ),
    );
  }
}

class _InfoMetric extends StatelessWidget {
  final String label;
  final String value;

  const _InfoMetric({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: const TextStyle(
              fontSize: 11.5,
              color: AppColors.textSecondary,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            value,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w800,
              color: AppColors.textPrimary,
            ),
          ),
        ],
      ),
    );
  }
}
