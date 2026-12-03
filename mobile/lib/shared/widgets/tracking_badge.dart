import 'package:flutter/material.dart';
import 'package:tracker/core/theme/app_theme.dart';

class TrackingBadge extends StatelessWidget {
  final String trackingSource; // live_gps | mixed | scheduled

  const TrackingBadge({super.key, required this.trackingSource});

  @override
  Widget build(BuildContext context) {
    final isLive = trackingSource == 'live_gps';
    final isMixed = trackingSource == 'mixed';

    final bgColor = isLive ? AppColors.liveGreenBg : AppColors.scheduledAmberBg;
    final fgColor = isLive ? AppColors.liveGreen : AppColors.scheduledAmber;
    final label = isLive
        ? 'LIVE GPS'
        : isMixed
            ? 'LIVE + SCHEDULED'
            : 'SCHEDULED';

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: bgColor,
        borderRadius: BorderRadius.circular(99),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            isLive ? Icons.sensors_rounded : Icons.schedule_rounded,
            size: 13,
            color: fgColor,
          ),
          const SizedBox(width: 4),
          Text(
            label,
            style: TextStyle(
              color: fgColor,
              fontSize: 11,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.3,
            ),
          ),
        ],
      ),
    );
  }
}
