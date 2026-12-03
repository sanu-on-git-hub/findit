import 'package:flutter/material.dart';
import 'package:tracker/core/theme/app_theme.dart';

class TrafficBadge extends StatelessWidget {
  final String trafficLevel; // clear | moderate | heavy
  final int delayMin;
  final String? customLabel;

  const TrafficBadge({
    super.key,
    required this.trafficLevel,
    this.delayMin = 0,
    this.customLabel,
  });

  @override
  Widget build(BuildContext context) {
    final isHeavy = trafficLevel == 'heavy';
    final isModerate = trafficLevel == 'moderate';

    final bg = isHeavy
        ? AppColors.heavyRedBg
        : isModerate
            ? AppColors.scheduledAmberBg
            : AppColors.liveGreenBg;
    final fg = isHeavy
        ? AppColors.heavyRed
        : isModerate
            ? AppColors.scheduledAmber
            : AppColors.liveGreen;

    final label = customLabel ??
        (isHeavy
            ? (delayMin > 0 ? 'HEAVY TRAFFIC (+$delayMin m)' : 'HEAVY TRAFFIC')
            : isModerate
                ? (delayMin > 0 ? 'MODERATE (+$delayMin m)' : 'MODERATE TRAFFIC')
                : 'SMOOTH TRAFFIC');

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(99),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            isHeavy
                ? Icons.traffic_rounded
                : isModerate
                    ? Icons.warning_amber_rounded
                    : Icons.speed_rounded,
            size: 12.5,
            color: fg,
          ),
          const SizedBox(width: 4),
          Text(
            label,
            style: TextStyle(
              color: fg,
              fontSize: 10.5,
              fontWeight: FontWeight.w800,
              letterSpacing: 0.2,
            ),
          ),
        ],
      ),
    );
  }
}
