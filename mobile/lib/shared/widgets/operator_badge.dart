import 'package:flutter/material.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';

class OperatorBadge extends StatelessWidget {
  final String operatorCode;
  final String? routeNumber;

  const OperatorBadge({
    super.key,
    required this.operatorCode,
    this.routeNumber,
  });

  @override
  Widget build(BuildContext context) {
    final color = AppTheme.operatorColor(operatorCode);
    final isMetro = TransitModes.isMetro(operatorCode);
    final isMono = TransitModes.isMono(operatorCode);
    final isExpRail = TransitModes.isExpressTrain(operatorCode, routeNumber);
    final isLocalRail = TransitModes.isLocalTrain(operatorCode);
    final isRail = TransitModes.isRail(operatorCode);
    final isExpBus = TransitModes.isExpressBus(operatorCode, routeNumber);

    final IconData modeIcon = isMetro
        ? Icons.subway_rounded
        : isMono
            ? Icons.tram_rounded
            : isRail
                ? Icons.directions_railway_rounded
                : isExpBus
                    ? Icons.airport_shuttle_rounded
                    : Icons.directions_bus_rounded;

    final String modeTag = isMetro
        ? 'METRO'
        : isMono
            ? 'MONO'
            : isExpRail
                ? 'EXP RAIL'
                : isLocalRail
                    ? 'TRAIN'
                    : isExpBus
                        ? 'EXP BUS'
                        : 'BUS';

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
      decoration: BoxDecoration(
        color: color,
        // Trains/Metro use track-style sharp corners (8), Buses use pill-style corners (14)
        borderRadius: BorderRadius.circular(isRail ? 8 : 14),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(modeIcon, color: Colors.white, size: 15),
          const SizedBox(width: 5),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
            decoration: BoxDecoration(
              color: Colors.black.withValues(alpha: 0.22),
              borderRadius: BorderRadius.circular(5),
            ),
            child: Text(
              modeTag,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 9.5,
                fontWeight: FontWeight.w800,
                letterSpacing: 0.4,
              ),
            ),
          ),
          const SizedBox(width: 5),
          Text(
            operatorCode,
            style: const TextStyle(
              color: Colors.white,
              fontSize: 11,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.4,
            ),
          ),
          if (routeNumber != null) ...[
            const SizedBox(width: 6),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.24),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                routeNumber!,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 12,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
