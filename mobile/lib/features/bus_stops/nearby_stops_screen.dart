import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/transit_radar_map.dart';
import 'package:tracker/shared/widgets/travel_mode_sheet.dart';

class NearbyStopsScreen extends ConsumerStatefulWidget {
  const NearbyStopsScreen({super.key});

  @override
  ConsumerState<NearbyStopsScreen> createState() => _NearbyStopsScreenState();
}

class _NearbyStopsScreenState extends ConsumerState<NearbyStopsScreen> {
  int _radiusM = 2500;

  @override
  Widget build(BuildContext context) {
    final point = ref.watch(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    final travelMode = ref.watch(preferredTravelModeProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Nearby Bus, Train & Metro')),
      body: Column(
        children: [
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TransitModeSelectorBar(
                  selectedMode: travelMode,
                  onModeSelected: (mode) => ref
                      .read(preferredTravelModeProvider.notifier)
                      .state = mode,
                ),
                const SizedBox(height: 8),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      const Text(
                        'Radius:',
                        style: TextStyle(
                            fontWeight: FontWeight.w600,
                            color: AppColors.textSecondary),
                      ),
                      const SizedBox(width: 10),
                      for (final r in [400, 900, 1500, 2500, 5000]) ...[
                        ChoiceChip(
                          label: Text(r >= 1000 ? '${r / 1000} km' : '$r m'),
                          selected: _radiusM == r,
                          visualDensity: VisualDensity.compact,
                          onSelected: (_) => setState(() => _radiusM = r),
                        ),
                        const SizedBox(width: 8),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
          Expanded(
            child: FutureBuilder<List<NearbyStop>>(
              future: ref.read(apiClientProvider).fetchNearbyStops(
                    lat: point.lat,
                    lng: point.lng,
                    radiusM: _radiusM,
                    limit: 25,
                    mode: travelMode.apiValue,
                  ),
              builder: (context, snapshot) {
                if (snapshot.connectionState == ConnectionState.waiting) {
                  return const Center(child: CircularProgressIndicator());
                }
                if (snapshot.hasError) {
                  return EmptyStateView(
                    icon: Icons.wifi_off_rounded,
                    title: 'Could not load nearby stops',
                    subtitle: '${snapshot.error}',
                    actionLabel: 'Try again',
                    onAction: () => setState(() {}),
                  );
                }
                final stops = snapshot.data ?? [];
                if (stops.isEmpty) {
                  return EmptyStateView(
                    icon: Icons.location_searching_rounded,
                    title: 'No ${travelMode == TravelPreferenceMode.all ? 'stops' : travelMode.shortLabel} found within ${(_radiusM / 1000).toStringAsFixed(1)} km',
                    subtitle: 'Expand the radius above to 5 km or tap Refresh GPS.',
                    actionLabel: _radiusM < 5000 ? 'Expand to 5 km' : 'Retry',
                    onAction: () => setState(() => _radiusM = 5000),
                  );
                }
                return ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    TransitRadarMap.nearby(
                      centerLat: point.lat,
                      centerLng: point.lng,
                      centerLabel: point.label,
                      nearbyStops: stops,
                      radiusM: _radiusM,
                      onSelectStop: (stop) => context.push(
                        '/stops/${stop.stopId}/arrivals',
                        extra: stop.name,
                      ),
                    ),
                    const SizedBox(height: 12),
                    for (final stop in stops) ...[
                      Card(
                        child: ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                              horizontal: 16, vertical: 10),
                          leading: OperatorBadge(operatorCode: stop.operatorCode),
                          title: Text(
                            stop.name,
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                          subtitle: Padding(
                            padding: const EdgeInsets.only(top: 6),
                            child: Text(
                              '${stop.walkingDistanceM} m (${stop.walkingDurationMin} min walk) • '
                              'Routes: ${stop.routes.map((r) => r.routeNumber).join(', ')}',
                            ),
                          ),
                          trailing: const Icon(Icons.chevron_right_rounded),
                          onTap: () => context.push(
                            '/stops/${stop.stopId}/arrivals',
                            extra: stop.name,
                          ),
                        ),
                      ),
                      const SizedBox(height: 10),
                    ],
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}
