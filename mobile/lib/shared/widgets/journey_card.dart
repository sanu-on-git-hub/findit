import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/tracking_badge.dart';
import 'package:tracker/shared/widgets/traffic_badge.dart';

class JourneyCard extends StatelessWidget {
  final JourneyOption option;
  final VoidCallback onSelect;

  const JourneyCard({
    super.key,
    required this.option,
    required this.onSelect,
  });

  String _badgeLabel(String badge, {bool isRailOnly = false}) {
    switch (badge) {
      case 'recommended':
        return 'Best Match';
      case 'fastest':
        return 'Fastest';
      case 'fewest_transfers':
        return isRailOnly ? 'Direct Train' : 'Direct Bus';
      default:
        return 'Alternative';
    }
  }

  @override
  Widget build(BuildContext context) {
    final busLegs = option.legs.where((l) => l.isBus).toList();
    final isRecommended = option.badge == 'recommended';
    final firstBus = busLegs.isNotEmpty ? busLegs.first : null;
    final totalRideStops =
        busLegs.fold<int>(0, (sum, leg) => sum + (leg.stopsCount ?? 0));

    return Card(
      elevation: isRecommended ? 2 : 0.5,
      shadowColor: const Color(0x140F172A),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(18),
        side: BorderSide(
          color: isRecommended ? AppColors.primary : AppColors.border,
          width: isRecommended ? 1.6 : 1.0,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(18),
        onTap: onSelect,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Top badge + Live/Scheduled + Total time & Fare
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: [
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 10, vertical: 4),
                          decoration: BoxDecoration(
                            color: isRecommended
                                ? AppColors.navy
                                : AppColors.background,
                            borderRadius: BorderRadius.circular(99),
                          ),
                          child: Text(
                            _badgeLabel(option.badge,
                                isRailOnly: option.isRailOnly),
                            style: TextStyle(
                              color: isRecommended
                                  ? Colors.white
                                  : AppColors.textPrimary,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        Container(
                          padding: const EdgeInsets.symmetric(
                              horizontal: 9, vertical: 4),
                          decoration: BoxDecoration(
                            color: option.transfers == 0
                                ? AppColors.liveGreenBg
                                : AppColors.scheduledAmberBg,
                            borderRadius: BorderRadius.circular(99),
                          ),
                          child: Text(
                            option.transfers == 0
                                ? 'Direct · No change'
                                : '1 Change',
                            style: TextStyle(
                              color: option.transfers == 0
                                  ? AppColors.liveGreen
                                  : AppColors.scheduledAmber,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        TrackingBadge(trackingSource: option.trackingSummary),
                        TrafficBadge(
                          trafficLevel: option.trafficLevel,
                          delayMin: option.trafficDelayMin,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.end,
                    children: [
                      Text(
                        !option.isPast && option.nextBusEtaMin > 45
                            ? 'Ride ${TransitModes.formatDuration(option.totalDurationMin)}'
                            : TransitModes.formatDuration(
                                option.totalDurationMin),
                        style: const TextStyle(
                          fontSize: 19,
                          fontWeight: FontWeight.w900,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      if (!option.isPast && option.nextBusEtaMin > 45)
                        Text(
                          'Departs in ${TransitModes.formatDuration(option.nextBusEtaMin)}',
                          style: const TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: AppColors.primaryDark,
                          ),
                        ),
                      if (!option.isRailOnly &&
                          option.totalEstimatedFareInr > 0)
                        Text(
                          'Est. ₹${option.totalEstimatedFareInr}',
                          style: const TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w800,
                            color: AppColors.liveGreen,
                          ),
                        )
                      else
                        Text(
                          option.runsDaily
                              ? 'Daily Train'
                              : option.operatingDays.join(' · '),
                          style: TextStyle(
                            fontSize: 11.5,
                            fontWeight: FontWeight.w800,
                            color: option.runsDaily
                                ? AppColors.liveGreen
                                : AppColors.scheduledAmber,
                          ),
                        ),
                    ],
                  ),
                ],
              ),
              if (option.routeTitle != null &&
                  option.routeTitle!.isNotEmpty) ...[
                const SizedBox(height: 8),
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      option.routeTitle!,
                      style: const TextStyle(
                        fontSize: 14.5,
                        fontWeight: FontWeight.w800,
                        color: AppColors.navy,
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 7, vertical: 2),
                      decoration: BoxDecoration(
                        color: option.runsDaily
                            ? AppColors.liveGreenBg
                            : AppColors.scheduledAmberBg,
                        borderRadius: BorderRadius.circular(99),
                      ),
                      child: Text(
                        option.runsDaily
                            ? 'Daily'
                            : option.operatingDays.join(' · '),
                        style: TextStyle(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w800,
                          color: option.runsDaily
                              ? AppColors.liveGreen
                              : AppColors.scheduledAmber,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
              const SizedBox(height: 10),

              // Bus Hero Row: Route pill(s) + Next arrival countdown
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                decoration: BoxDecoration(
                  color: AppColors.background,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          for (int i = 0; i < busLegs.length; i++) ...[
                            InkWell(
                              onTap: () {
                                final leg = busLegs[i];
                                if (leg.routeId != null) {
                                  context.push(
                                    '/routes/${leg.routeId}/schedule',
                                    extra: {
                                      'stopId': leg.boardStop?.stopId,
                                      'routeNumber': leg.routeNumber,
                                    },
                                  );
                                }
                              },
                              child: OperatorBadge(
                                operatorCode:
                                    busLegs[i].operatorCode ?? 'BUS',
                                routeNumber: busLegs[i].routeNumber,
                              ),
                            ),
                            if (i < busLegs.length - 1)
                              const Icon(Icons.arrow_forward_rounded,
                                  size: 16, color: AppColors.textSecondary),
                          ],
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    Container(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 10, vertical: 5),
                      decoration: BoxDecoration(
                        color: option.isPast
                            ? AppColors.textSecondary
                            : (firstBus?.isLive ?? false)
                                ? AppColors.liveGreen
                                : AppColors.navy,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Text(
                        option.isPast
                            ? 'Dep ${option.departureTimeIst} (${TransitModes.formatDuration(option.nextBusEtaMin)})'
                            : (option.departureTimeIst.isNotEmpty
                                ? 'Dep ${option.departureTimeIst}'
                                : 'In ${TransitModes.formatDuration(option.nextBusEtaMin)}'),
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 12,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
              if (option.departureTimeIst.isNotEmpty &&
                  option.arrivalTimeIst.isNotEmpty) ...[
                const SizedBox(height: 8),
                Row(
                  children: [
                    const Icon(Icons.schedule_rounded,
                        size: 14, color: AppColors.primaryDark),
                    const SizedBox(width: 5),
                    Expanded(
                      child: Text(
                        option.isRailOnly || option.totalEstimatedFareInr <= 0
                            ? 'Arrives stop ${option.departureTimeIst} → Reaches ${option.arrivalTimeIst} • Tap train no. for Daily info'
                            : 'Dep ${option.departureTimeIst} → Arr ${option.arrivalTimeIst} • ${option.fareNote}',
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: AppColors.primaryDark,
                        ),
                      ),
                    ),
                  ],
                ),
              ],
              if (option.nextDeparturesIst.isNotEmpty) ...[
                const SizedBox(height: 8),
                Wrap(
                  spacing: 6,
                  runSpacing: 5,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      option.isRailOnly
                          ? 'Next trains in line:'
                          : 'Missed? Next buses:',
                      style: const TextStyle(
                        fontSize: 11.5,
                        fontWeight: FontWeight.w800,
                        color: AppColors.scheduledAmber,
                      ),
                    ),
                    for (final slot in option.nextDeparturesIst)
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 7, vertical: 3),
                        decoration: BoxDecoration(
                          color: AppColors.scheduledAmberBg,
                          borderRadius: BorderRadius.circular(8),
                          border: Border.all(
                            color: AppColors.scheduledAmber
                                .withValues(alpha: 0.35),
                          ),
                        ),
                        child: Text(
                          slot,
                          style: const TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w800,
                            color: AppColors.textPrimary,
                          ),
                        ),
                      ),
                  ],
                ),
              ],
              const SizedBox(height: 12),

              // Clear Board -> Alight summary
              for (int i = 0; i < busLegs.length; i++)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        i == 0
                            ? Icons.hail_rounded
                            : Icons.transfer_within_a_station_rounded,
                        size: 18,
                        color: i == 0
                            ? AppColors.navy
                            : AppColors.scheduledAmber,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: RichText(
                          text: TextSpan(
                            style: const TextStyle(
                              fontSize: 13.5,
                              color: AppColors.textPrimary,
                              height: 1.35,
                            ),
                            children: [
                              if (busLegs.length > 1)
                                TextSpan(
                                  text: i == 0
                                      ? '${busLegs[i].vehicleWord} 1 (${busLegs[i].routeNumber}): Catch at '
                                      : 'Change → ${busLegs[i].vehicleWord} 2 (${busLegs[i].routeNumber}): Catch at ',
                                  style: const TextStyle(
                                      color: AppColors.textSecondary,
                                      fontWeight: FontWeight.w600),
                                )
                              else
                                TextSpan(
                                  text: 'Catch ${busLegs[i].vehicleWord.toLowerCase()} at ',
                                  style:
                                      const TextStyle(color: AppColors.textSecondary),
                                ),
                              TextSpan(
                                text: busLegs[i].boardStop?.name ?? '',
                                style: const TextStyle(
                                    fontWeight: FontWeight.w700),
                              ),
                              const TextSpan(
                                text: ' → Get off at ',
                                style: TextStyle(color: AppColors.textSecondary),
                              ),
                              TextSpan(
                                text: busLegs[i].alightStop?.name ?? '',
                                style: const TextStyle(
                                    fontWeight: FontWeight.w700),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),

              const SizedBox(height: 8),
              // Quick visual stats strip + CTA
              Row(
                children: [
                  _MiniStat(
                    icon: Icons.directions_walk_rounded,
                    label: '${option.totalWalkM} m walk',
                  ),
                  const SizedBox(width: 12),
                  _MiniStat(
                    icon: Icons.commit_rounded,
                    label: '$totalRideStops stops',
                  ),
                  const Spacer(),
                  if (firstBus?.routeId != null)
                    TextButton.icon(
                      style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      onPressed: () => context.push(
                        '/routes/${firstBus!.routeId}/schedule',
                        extra: {
                          'stopId': firstBus.boardStop?.stopId,
                          'routeNumber': firstBus.routeNumber,
                        },
                      ),
                      icon: const Icon(Icons.timeline_rounded, size: 15),
                      label: const Text('24h Timeline & Stops',
                          style: TextStyle(fontSize: 12)),
                    ),
                ],
              ),
              const SizedBox(height: 10),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton.icon(
                  style: ElevatedButton.styleFrom(
                    backgroundColor:
                        isRecommended ? AppColors.navy : AppColors.background,
                    foregroundColor:
                        isRecommended ? Colors.white : AppColors.navy,
                    elevation: 0,
                    minimumSize: const Size.fromHeight(44),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                      side: isRecommended
                          ? BorderSide.none
                          : const BorderSide(color: AppColors.border),
                    ),
                  ),
                  onPressed: onSelect,
                  icon: const Icon(Icons.navigation_rounded, size: 18),
                  label: Text(
                    option.isPast && firstBus?.routeId != null
                        ? 'View Full 24h Route Timeline'
                        : (isRecommended
                            ? 'Start Live Journey'
                            : 'Select ${(firstBus?.vehicleWord ?? "Route")}'),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _MiniStat extends StatelessWidget {
  final IconData icon;
  final String label;

  const _MiniStat({required this.icon, required this.label});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 15, color: AppColors.textSecondary),
        const SizedBox(width: 4),
        Text(
          label,
          style: const TextStyle(
            fontSize: 12.5,
            color: AppColors.textSecondary,
            fontWeight: FontWeight.w600,
          ),
        ),
      ],
    );
  }
}
