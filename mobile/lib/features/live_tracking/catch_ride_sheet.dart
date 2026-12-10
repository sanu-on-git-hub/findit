import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';

Future<void> showCatchRideSheet(BuildContext context) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (_) => const _CatchRideSheet(),
  );
}

class _CatchRideSheet extends ConsumerStatefulWidget {
  const _CatchRideSheet();

  @override
  ConsumerState<_CatchRideSheet> createState() => _CatchRideSheetState();
}

class _CatchRideSheetState extends ConsumerState<_CatchRideSheet> {
  final TextEditingController _routeCtrl = TextEditingController();
  LocationResult? _dest;
  bool _loading = false;
  String? _error;
  List<CatchVehicleMatch> _matches = const [];

  @override
  void dispose() {
    _routeCtrl.dispose();
    super.dispose();
  }

  Future<void> _detect() async {
    final q = _routeCtrl.text.trim();
    if (q.isEmpty) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    final origin = ref.read(currentLocationProvider).valueOrNull;
    try {
      final matches = await ref.read(apiClientProvider).catchDetectVehicle(
            query: q,
            lat: origin?.lat,
            lng: origin?.lng,
            destLat: _dest?.lat,
            destLng: _dest?.lng,
            destName: _dest?.name,
          );
      if (mounted) {
        setState(() {
          _matches = matches;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = '$e';
          _loading = false;
        });
      }
    }
  }

  void _openNavigation(
    CatchVehicleMatch m, {
    JourneyOption? customOption,
    bool initialBoarded = true,
  }) {
    Navigator.of(context).pop();
    if (customOption != null) {
      context.push(
        '/navigate',
        extra: {
          'option': customOption,
          'destName': _dest?.name ?? m.nextStopName,
          'destLat': _dest?.lat ?? m.currentLat,
          'destLng': _dest?.lng ?? m.currentLng,
          'initialBoarded': initialBoarded,
          'initialStopIndex': 0,
        },
      );
      return;
    }
    context.push(
      '/routes/${m.routeId}/schedule',
      extra: {
        'stopId': m.caughtStopId,
        'routeNumber': m.routeNumber,
        if (_dest != null) 'destName': _dest!.name,
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(18, 4, 18, 16 + bottomInset),
        child: DraggableScrollableSheet(
          expand: false,
          initialChildSize: 0.78,
          minChildSize: 0.45,
          maxChildSize: 0.94,
          builder: (_, scrollCtrl) => ListView(
            controller: scrollCtrl,
            children: [
              const Text(
                'Already Inside Bus / Train? Auto-Detect',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 4),
              const Text(
                'Enter just your bus number or train line (e.g. 310, 74, A-180, CR-SLOW) to detect which stop you caught, where it is running right now, or where to change mid-route.',
                style: TextStyle(
                  fontSize: 12.5,
                  color: AppColors.textSecondary,
                  height: 1.35,
                ),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _routeCtrl,
                      textInputAction: TextInputAction.search,
                      onSubmitted: (_) => _detect(),
                      decoration: const InputDecoration(
                        prefixIcon: Icon(Icons.directions_bus_rounded),
                        hintText: 'Bus/Train no. or name (e.g. 310, 74, 46AC)',
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  ElevatedButton(
                    style: ElevatedButton.styleFrom(
                      minimumSize: const Size(84, 48),
                    ),
                    onPressed: _loading ? null : _detect,
                    child: _loading
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(
                                strokeWidth: 2, color: Colors.white),
                          )
                        : const Text('Find'),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              InkWell(
                borderRadius: BorderRadius.circular(12),
                onTap: () async {
                  final picked = await context.push<LocationResult>(
                    '/search',
                    extra: {'returnToCaller': true},
                  );
                  if (picked != null && mounted) {
                    setState(() => _dest = picked);
                    if (_routeCtrl.text.trim().isNotEmpty) {
                      _detect();
                    }
                  }
                },
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  decoration: BoxDecoration(
                    color: _dest != null
                        ? AppColors.liveGreenBg
                        : AppColors.primarySoft,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(
                      color: _dest != null
                          ? AppColors.liveGreen
                          : AppColors.primaryBorder,
                    ),
                  ),
                  child: Row(
                    children: [
                      Icon(
                        _dest != null ? Icons.flag_rounded : Icons.place_rounded,
                        size: 17,
                        color: _dest != null
                            ? AppColors.liveGreen
                            : AppColors.primaryDark,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _dest != null
                              ? 'Destination: ${_dest!.name} (detecting direct or mid-route switch)'
                              : 'Optional: Select where you want to go (finds mid-route transfer stops)',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: _dest != null
                                ? AppColors.liveGreen
                                : AppColors.primaryDark,
                          ),
                        ),
                      ),
                      if (_dest != null)
                        IconButton(
                          padding: EdgeInsets.zero,
                          constraints: const BoxConstraints(),
                          icon: const Icon(Icons.close_rounded, size: 17),
                          onPressed: () {
                            setState(() => _dest = null);
                            if (_routeCtrl.text.trim().isNotEmpty) _detect();
                          },
                        ),
                    ],
                  ),
                ),
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(
                  _error!,
                  style: const TextStyle(color: AppColors.heavyRed),
                ),
              ],
              const SizedBox(height: 14),
              if (!_loading &&
                  _matches.isEmpty &&
                  _routeCtrl.text.trim().isNotEmpty)
                const Text(
                  'No matching running bus/train found for that number.',
                  style: TextStyle(color: AppColors.textSecondary),
                ),
              for (final m in _matches) ...[
                Card(
                  margin: const EdgeInsets.only(bottom: 12),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(16),
                    side: BorderSide(
                      color: m.servesDestination
                          ? AppColors.liveGreen
                          : AppColors.border,
                      width: m.servesDestination ? 1.6 : 1,
                    ),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            OperatorBadge(
                              operatorCode: m.operatorCode,
                              routeNumber: m.routeNumber,
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                m.directionName,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontWeight: FontWeight.w800,
                                  fontSize: 14,
                                ),
                              ),
                            ),
                            Text(
                              '${m.progressPercent}%',
                              style: const TextStyle(
                                fontWeight: FontWeight.w800,
                                fontSize: 12,
                                color: AppColors.primaryDark,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Text(
                          m.routeName,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 12,
                            color: AppColors.textSecondary,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Container(
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: AppColors.background,
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'Caught near: ${m.caughtStopName}${m.caughtDistanceM != null ? ' (${m.caughtDistanceM} m away)' : ''}',
                                style: const TextStyle(
                                  fontSize: 12.2,
                                  fontWeight: FontWeight.w800,
                                  color: AppColors.liveGreen,
                                ),
                              ),
                              const SizedBox(height: 3),
                              Text(
                                'Running now: ${m.currentStopName} → ${m.nextStopName} (~${m.etaToNextMin} min • ${m.speedKmh.round()} km/h)',
                                style: const TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                  color: AppColors.textPrimary,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 10),
                        if (m.directOption != null) ...[
                          ElevatedButton.icon(
                            onPressed: () => _openNavigation(
                              m,
                              customOption: m.directOption,
                              initialBoarded: true,
                            ),
                            icon: const Icon(Icons.gps_fixed_rounded, size: 18),
                            label: Text(
                              m.directOption!.summaryLine,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ] else ...[
                          OutlinedButton.icon(
                            onPressed: () => _openNavigation(m),
                            icon: const Icon(Icons.timeline_rounded, size: 17),
                            label: const Text(
                              'Track Live Vehicle & All Stops',
                            ),
                          ),
                        ],
                        if (m.midRouteTransfers.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Text(
                            'Does not go direct to ${_dest?.name ?? 'destination'} — switch mid-route at:',
                            style: const TextStyle(
                              fontSize: 11.5,
                              fontWeight: FontWeight.w700,
                              color: AppColors.scheduledAmber,
                            ),
                          ),
                          for (final t in m.midRouteTransfers.take(4))
                            Padding(
                              padding: const EdgeInsets.only(top: 6),
                              child: OutlinedButton.icon(
                                onPressed: () => _openNavigation(
                                  m,
                                  customOption: t,
                                  initialBoarded: true,
                                ),
                                icon: const Icon(
                                    Icons.transfer_within_a_station_rounded,
                                    size: 16),
                                label: Align(
                                  alignment: Alignment.centerLeft,
                                  child: Text(
                                    t.summaryLine,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(fontSize: 11.5),
                                  ),
                                ),
                              ),
                            ),
                        ],
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
