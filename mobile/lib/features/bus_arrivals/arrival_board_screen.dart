import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/tracking_badge.dart';
import 'package:tracker/shared/widgets/traffic_badge.dart';

class ArrivalBoardScreen extends ConsumerStatefulWidget {
  final String stopId;
  final String stopName;

  const ArrivalBoardScreen({
    super.key,
    required this.stopId,
    required this.stopName,
  });

  @override
  ConsumerState<ArrivalBoardScreen> createState() => _ArrivalBoardScreenState();
}

class _ArrivalBoardScreenState extends ConsumerState<ArrivalBoardScreen> {
  StopArrivalsBoard? _board;
  bool _loading = true;
  Object? _error;
  DateTime _lastUpdated = DateTime.now();
  Timer? _pollTimer;
  String _timeTab = 'UPCOMING'; // UPCOMING | PAST | ALL
  String _selectedRouteFilter = 'ALL';
  final TextEditingController _filterCtrl = TextEditingController();
  String _filterQuery = '';

  @override
  void initState() {
    super.initState();
    _reload();
    _pollTimer = Timer.periodic(
      const Duration(seconds: 10),
      (_) => _reload(silent: true),
    );
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _filterCtrl.dispose();
    super.dispose();
  }

  Future<void> _reload({bool silent = false}) async {
    if (!silent) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final board =
          await ref.read(apiClientProvider).fetchStopArrivals(widget.stopId);
      if (mounted) {
        setState(() {
          _board = board;
          _loading = false;
          _error = null;
          _lastUpdated = DateTime.now();
        });
      }
    } catch (e) {
      if (mounted && !silent) {
        setState(() {
          _error = e;
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final timeStr = DateFormat('HH:mm:ss').format(_lastUpdated);
    final allUpcoming = _board?.arrivals ?? const [];
    final allPast = _board?.pastArrivals ?? const [];

    bool matchesFilters(StopArrival item) {
      if (_selectedRouteFilter != 'ALL' &&
          item.routeNumber != _selectedRouteFilter) {
        return false;
      }
      if (_filterQuery.isNotEmpty) {
        final q = _filterQuery.toLowerCase();
        return item.routeNumber.toLowerCase().contains(q) ||
            item.headsign.toLowerCase().contains(q) ||
            item.operatorCode.toLowerCase().contains(q);
      }
      return true;
    }

    final filteredUpcoming = allUpcoming.where(matchesFilters).toList();
    final filteredPast = allPast.where(matchesFilters).toList();

    final routeChips = <String>[];
    for (final item in [...allUpcoming, ...allPast]) {
      if (!routeChips.contains(item.routeNumber)) {
        routeChips.add(item.routeNumber);
      }
    }

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Live Station & Stop Board',
                style: TextStyle(fontSize: 17)),
            Text(
              widget.stopName,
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
          IconButton(
            onPressed: () => _reload(),
            icon: const Icon(Icons.refresh_rounded),
            tooltip: 'Refresh arrivals',
          ),
        ],
      ),
      body: Column(
        children: [
          Container(
            width: double.infinity,
            color: AppColors.primarySoft,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              children: [
                const Icon(Icons.sensors_rounded,
                    size: 15, color: AppColors.primary),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Timewise arrivals & departures • Synced $timeStr',
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: AppColors.primaryDark,
                    ),
                  ),
                ),
              ],
            ),
          ),
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 10),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    ChoiceChip(
                      label: Text('Upcoming (${filteredUpcoming.length})'),
                      selected: _timeTab == 'UPCOMING',
                      visualDensity: VisualDensity.compact,
                      onSelected: (_) => setState(() => _timeTab = 'UPCOMING'),
                    ),
                    const SizedBox(width: 8),
                    ChoiceChip(
                      label: Text('Past (${filteredPast.length})'),
                      selected: _timeTab == 'PAST',
                      visualDensity: VisualDensity.compact,
                      onSelected: (_) => setState(() => _timeTab = 'PAST'),
                    ),
                    const SizedBox(width: 8),
                    ChoiceChip(
                      label: const Text('All Times'),
                      selected: _timeTab == 'ALL',
                      visualDensity: VisualDensity.compact,
                      onSelected: (_) => setState(() => _timeTab = 'ALL'),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                SizedBox(
                  height: 38,
                  child: TextField(
                    controller: _filterCtrl,
                    style: const TextStyle(fontSize: 13),
                    decoration: InputDecoration(
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(
                          horizontal: 12, vertical: 8),
                      prefixIcon: const Icon(Icons.search_rounded, size: 18),
                      suffixIcon: _filterQuery.isNotEmpty
                          ? IconButton(
                              icon: const Icon(Icons.close_rounded, size: 16),
                              onPressed: () {
                                _filterCtrl.clear();
                                setState(() => _filterQuery = '');
                              },
                            )
                          : null,
                      hintText: 'Filter by destination, train or bus no...',
                      filled: true,
                      fillColor: AppColors.background,
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: AppColors.border),
                      ),
                    ),
                    onChanged: (val) =>
                        setState(() => _filterQuery = val.trim()),
                  ),
                ),
                if (routeChips.length > 1) ...[
                  const SizedBox(height: 8),
                  SizedBox(
                    height: 32,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(right: 6),
                          child: ChoiceChip(
                            label: const Text('All Routes',
                                style: TextStyle(fontSize: 11.5)),
                            selected: _selectedRouteFilter == 'ALL',
                            visualDensity: VisualDensity.compact,
                            onSelected: (_) =>
                                setState(() => _selectedRouteFilter = 'ALL'),
                          ),
                        ),
                        for (final r in routeChips)
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ChoiceChip(
                              label: Text(r,
                                  style: const TextStyle(fontSize: 11.5)),
                              selected: _selectedRouteFilter == r,
                              visualDensity: VisualDensity.compact,
                              onSelected: (_) =>
                                  setState(() => _selectedRouteFilter = r),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ],
            ),
          ),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _error != null
                    ? EmptyStateView(
                        icon: Icons.cloud_off_rounded,
                        title: 'Unable to load arrivals',
                        subtitle: '$_error',
                        actionLabel: 'Retry',
                        onAction: () => _reload(),
                      )
                    : Builder(
                        builder: (context) {
                          final visible = _timeTab == 'UPCOMING'
                              ? filteredUpcoming
                              : _timeTab == 'PAST'
                                  ? filteredPast
                                  : [...filteredPast.reversed, ...filteredUpcoming];
                          if (visible.isEmpty) {
                            return const EmptyStateView(
                              icon: Icons.departure_board_rounded,
                              title: 'No buses or trains in this window',
                              subtitle:
                                  'Switch between Upcoming, Past, and All Times above or check nearby stations.',
                            );
                          }
                          return RefreshIndicator(
                            onRefresh: () => _reload(),
                            child: ListView.separated(
                              padding: const EdgeInsets.all(16),
                              itemCount: visible.length,
                              separatorBuilder: (_, __) =>
                                  const SizedBox(height: 10),
                              itemBuilder: (context, idx) {
                                final item = visible[idx];
                                final isPast = item.isPast;
                                final word = TransitModes.vehicleWord(
                                    item.operatorCode, item.routeNumber);
                                return Card(
                                  color: isPast
                                      ? const Color(0xFFF8FAFC)
                                      : Colors.white,
                                  child: InkWell(
                                    borderRadius: BorderRadius.circular(18),
                                    onTap: () => context.push(
                                      '/routes/${item.routeId}/schedule',
                                      extra: {
                                        'stopId': widget.stopId,
                                        'routeNumber': item.routeNumber,
                                      },
                                    ),
                                    child: Padding(
                                      padding: const EdgeInsets.all(15),
                                      child: Row(
                                        children: [
                                          Expanded(
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              children: [
                                                Wrap(
                                                  spacing: 6,
                                                  runSpacing: 6,
                                                  children: [
                                                    OperatorBadge(
                                                      operatorCode:
                                                          item.operatorCode,
                                                      routeNumber:
                                                          item.routeNumber,
                                                    ),
                                                    TrackingBadge(
                                                      trackingSource:
                                                          item.trackingSource,
                                                    ),
                                                    if (!isPast)
                                                      TrafficBadge(
                                                        trafficLevel:
                                                            item.trafficLevel,
                                                        delayMin: item
                                                            .trafficDelayMin,
                                                        customLabel:
                                                            item.trafficLabel,
                                                      ),
                                                  ],
                                                ),
                                                const SizedBox(height: 10),
                                                Text(
                                                  item.headsign,
                                                  style: TextStyle(
                                                    fontSize: 15,
                                                    fontWeight: FontWeight.w700,
                                                    color: isPast
                                                        ? AppColors
                                                            .textSecondary
                                                        : AppColors.textPrimary,
                                                  ),
                                                ),
                                                const SizedBox(height: 3),
                                                Text(
                                                  item.vehicleNumber != null
                                                      ? '$word ${item.vehicleNumber} • Tap for full 24h past & upcoming timetable'
                                                      : 'Tap for 24h past & upcoming timetable',
                                                  style: const TextStyle(
                                                    fontSize: 12,
                                                    color:
                                                        AppColors.textSecondary,
                                                  ),
                                                ),
                                              ],
                                            ),
                                          ),
                                          const SizedBox(width: 12),
                                          Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.end,
                                            children: [
                                              if (item
                                                  .arrivalTimeIst.isNotEmpty)
                                                Text(
                                                  item.arrivalTimeIst,
                                                  style: TextStyle(
                                                    fontSize: 17,
                                                    fontWeight: FontWeight.w900,
                                                    color: isPast
                                                        ? AppColors
                                                            .textSecondary
                                                        : (item.isLive
                                                            ? AppColors
                                                                .liveGreen
                                                            : AppColors
                                                                .primaryDark),
                                                  ),
                                                ),
                                              Text(
                                                isPast
                                                    ? '${item.etaMinutes.abs()} min ago'
                                                    : 'In ${item.etaMinutes} min',
                                                style: TextStyle(
                                                  fontSize: 13.5,
                                                  fontWeight: FontWeight.w800,
                                                  color: isPast
                                                      ? AppColors.textSecondary
                                                      : (item.isLive
                                                          ? AppColors.liveGreen
                                                          : AppColors
                                                              .textPrimary),
                                                ),
                                              ),
                                              Text(
                                                isPast
                                                    ? 'Departed'
                                                    : (item.isLive
                                                        ? 'Live ETA'
                                                        : 'Timetable'),
                                                style: const TextStyle(
                                                  fontSize: 11,
                                                  color:
                                                      AppColors.textSecondary,
                                                ),
                                              ),
                                            ],
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                );
                              },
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
