import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/journey_card.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';

class MasterHubScreen extends ConsumerStatefulWidget {
  final double? destLat;
  final double? destLng;
  final String? destName;

  const MasterHubScreen({
    super.key,
    this.destLat,
    this.destLng,
    this.destName,
  });

  @override
  ConsumerState<MasterHubScreen> createState() => _MasterHubScreenState();
}

class _MasterHubScreenState extends ConsumerState<MasterHubScreen> {
  late Future<MasterHubRecovery> _future;

  @override
  void initState() {
    super.initState();
    _load();
  }

  void _load() {
    final point = ref.read(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    _future = ref.read(apiClientProvider).fetchMasterHubRecovery(
          lat: point.lat,
          lng: point.lng,
          destLat: widget.destLat,
          destLng: widget.destLng,
          destName: widget.destName,
        );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Junction (Hub) & Recovery')),
      body: FutureBuilder<MasterHubRecovery>(
        future: _future,
        builder: (context, snapshot) {
          if (snapshot.connectionState == ConnectionState.waiting) {
            return const Center(child: CircularProgressIndicator());
          }
          if (snapshot.hasError) {
            return EmptyStateView(
              icon: Icons.hub_rounded,
              title: 'Could not load Junction (Hub)',
              subtitle: '${snapshot.error}',
              actionLabel: 'Retry',
              onAction: () => setState(_load),
            );
          }

          final recovery = snapshot.data!;
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: const Color(0xFFFEF3C7),
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: const Color(0xFFFCD34D)),
                ),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(Icons.alt_route_rounded,
                        color: AppColors.scheduledAmber),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        recovery.advice,
                        style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w600,
                          height: 1.4,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 18),
              const Text(
                'Nearest Junction (Hub) Interchanges',
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 8),
              for (final hub in recovery.hubs)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Card(
                    child: InkWell(
                      borderRadius: BorderRadius.circular(18),
                      onTap: () => context.push(
                        '/stops/${hub.stopId}/arrivals',
                        extra: hub.name,
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                OperatorBadge(operatorCode: hub.operatorCode),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Text(
                                    hub.name,
                                    style: const TextStyle(
                                      fontSize: 15,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                                Container(
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 9, vertical: 4),
                                  decoration: BoxDecoration(
                                    color: AppColors.navy,
                                    borderRadius: BorderRadius.circular(99),
                                  ),
                                  child: Text(
                                    '${hub.routeCount} routes',
                                    style: const TextStyle(
                                      color: Colors.white,
                                      fontSize: 11.5,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 8),
                            Text(
                              '${hub.walkingDistanceM} m (${hub.walkingDurationMin} min walk) • Tap to see all departing buses',
                              style: const TextStyle(
                                fontSize: 12.5,
                                color: AppColors.textSecondary,
                              ),
                            ),
                            if (hub.sampleRoutes.isNotEmpty) ...[
                              const SizedBox(height: 8),
                              Wrap(
                                spacing: 6,
                                runSpacing: 6,
                                children: [
                                  for (final r in hub.sampleRoutes)
                                    Chip(
                                      label: Text(r,
                                          style: const TextStyle(
                                              fontSize: 11.5,
                                              fontWeight: FontWeight.w700)),
                                      visualDensity: VisualDensity.compact,
                                    ),
                                ],
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              if (recovery.onwardOptions.isNotEmpty) ...[
                const SizedBox(height: 16),
                Text(
                  'Onward buses from ${recovery.hubs.first.name}',
                  style: const TextStyle(
                      fontSize: 16, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 8),
                for (final opt in recovery.onwardOptions)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: JourneyCard(
                      option: opt,
                      onSelect: () => context.push(
                        '/navigate',
                        extra: {
                          'option': opt,
                          'destName': widget.destName ?? 'Destination',
                        },
                      ),
                    ),
                  ),
              ],
            ],
          );
        },
      ),
    );
  }
}
