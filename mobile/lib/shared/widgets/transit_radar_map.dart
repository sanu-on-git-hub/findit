import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';

class _RadarPin {
  final String id;
  final String label;
  final String operatorCode;
  final String subtitle;
  final Offset normalizedOffset; // -1..1 relative to center
  final double distanceM;
  final NearbyStop? nearbyStop;

  const _RadarPin({
    required this.id,
    required this.label,
    required this.operatorCode,
    required this.subtitle,
    required this.normalizedOffset,
    required this.distanceM,
    this.nearbyStop,
  });
}

class TransitRadarMap extends StatefulWidget {
  final double centerLat;
  final double centerLng;
  final String centerLabel;
  final List<NearbyStop> nearbyStops;
  final List<StopBrief> corridorStops;
  final int activeStopIndex;
  final double segmentFraction;
  final double? userLat;
  final double? userLng;
  final int radiusM;
  final bool isRail;
  final void Function(NearbyStop stop)? onSelectStop;

  const TransitRadarMap.nearby({
    super.key,
    required this.centerLat,
    required this.centerLng,
    required this.centerLabel,
    required this.nearbyStops,
    this.radiusM = 2000,
    this.onSelectStop,
  })  : corridorStops = const [],
        activeStopIndex = 0,
        segmentFraction = 0.0,
        userLat = centerLat,
        userLng = centerLng,
        isRail = false;

  const TransitRadarMap.corridor({
    super.key,
    required this.corridorStops,
    required this.activeStopIndex,
    required this.segmentFraction,
    this.userLat,
    this.userLng,
    this.isRail = false,
  })  : centerLat = 0,
        centerLng = 0,
        centerLabel = 'Route Map',
        nearbyStops = const [],
        radiusM = 2000,
        onSelectStop = null;

  @override
  State<TransitRadarMap> createState() => _TransitRadarMapState();
}

class _TransitRadarMapState extends State<TransitRadarMap> {
  NearbyStop? _selectedStop;

  static Offset _metersDelta(
      double refLat, double refLng, double lat, double lng) {
    final cosLat = math.cos(refLat * math.pi / 180.0);
    final dx = (lng - refLng) * 111320.0 * cosLat;
    final dy = -(lat - refLat) * 111320.0; // north is negative Y on canvas
    return Offset(dx, dy);
  }

  @override
  Widget build(BuildContext context) {
    final isCorridor = widget.corridorStops.isNotEmpty;
    if (isCorridor) {
      return _buildCorridorMap();
    }
    return _buildNearbyRadarMap();
  }

  Widget _buildNearbyRadarMap() {
    final maxDistM = math.max(
      widget.radiusM.toDouble(),
      widget.nearbyStops.fold<double>(
        600.0,
        (prev, s) => math.max(prev, s.walkingDistanceM.toDouble() * 1.1),
      ),
    );

    final pins = <_RadarPin>[];
    for (final stop in widget.nearbyStops) {
      final delta = _metersDelta(
          widget.centerLat, widget.centerLng, stop.lat, stop.lng);
      final nx = (delta.dx / maxDistM).clamp(-0.9, 0.9);
      final ny = (delta.dy / maxDistM).clamp(-0.9, 0.9);
      pins.add(
        _RadarPin(
          id: stop.stopId,
          label: stop.name,
          operatorCode: stop.operatorCode,
          subtitle:
              '${stop.operatorCode} • ${stop.walkingDistanceM} m (${stop.walkingDurationMin} min walk)',
          normalizedOffset: Offset(nx, ny),
          distanceM: stop.walkingDistanceM.toDouble(),
          nearbyStop: stop,
        ),
      );
    }

    final activePinStop = _selectedStop ??
        (widget.nearbyStops.isNotEmpty ? widget.nearbyStops.first : null);

    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 10),
            color: AppColors.background,
            child: Row(
              children: [
                const Icon(Icons.radar_rounded,
                    size: 18, color: AppColors.primary),
                const SizedBox(width: 8),
                const Expanded(
                  child: Text(
                    'Live Nearby Radar Map',
                    style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800),
                  ),
                ),
                Text(
                  'Radius ${(maxDistM / 1000).toStringAsFixed(1)} km',
                  style: const TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w600,
                    color: AppColors.textSecondary,
                  ),
                ),
              ],
            ),
          ),
          SizedBox(
            height: 210,
            width: double.infinity,
            child: LayoutBuilder(
              builder: (context, constraints) {
                final w = constraints.maxWidth;
                final h = constraints.maxHeight;
                final cx = w / 2;
                final cy = h / 2;
                final r = math.min(w, h) * 0.43;

                return Stack(
                  children: [
                    CustomPaint(
                      size: Size(w, h),
                      painter: _RadarGridPainter(),
                    ),
                    // Center "YOU" GPS marker
                    Positioned(
                      left: cx - 14,
                      top: cy - 14,
                      child: Tooltip(
                        message: widget.centerLabel,
                        child: Container(
                          width: 28,
                          height: 28,
                          decoration: BoxDecoration(
                            color: const Color(0xFF2563EB),
                            shape: BoxShape.circle,
                            border: Border.all(color: Colors.white, width: 2.5),
                            boxShadow: [
                              BoxShadow(
                                color: const Color(0xFF2563EB)
                                    .withValues(alpha: 0.35),
                                blurRadius: 10,
                                spreadRadius: 4,
                              ),
                            ],
                          ),
                          child: const Icon(
                            Icons.my_location_rounded,
                            size: 14,
                            color: Colors.white,
                          ),
                        ),
                      ),
                    ),
                    for (final pin in pins)
                      Positioned(
                        left: cx + pin.normalizedOffset.dx * r - 15,
                        top: cy + pin.normalizedOffset.dy * r - 15,
                        child: GestureDetector(
                          onTap: () {
                            setState(() => _selectedStop = pin.nearbyStop);
                          },
                          child: Tooltip(
                            message: pin.subtitle,
                            child: Container(
                              width: 32,
                              height: 32,
                              decoration: BoxDecoration(
                                color: AppTheme.operatorColor(pin.operatorCode),
                                // Rounded-square track pin for Train/Metro/Mono vs round pin for Bus
                                shape: TransitModes.isRail(pin.operatorCode)
                                    ? BoxShape.rectangle
                                    : BoxShape.circle,
                                borderRadius:
                                    TransitModes.isRail(pin.operatorCode)
                                        ? BorderRadius.circular(9)
                                        : null,
                                border: Border.all(
                                  color: activePinStop?.stopId == pin.id
                                      ? AppColors.textPrimary
                                      : Colors.white,
                                  width: activePinStop?.stopId == pin.id
                                      ? 2.5
                                      : 1.8,
                                ),
                                boxShadow: const [
                                  BoxShadow(
                                    color: Colors.black26,
                                    blurRadius: 4,
                                    offset: Offset(0, 1),
                                  ),
                                ],
                              ),
                              child: Icon(
                                TransitModes.isMetro(pin.operatorCode)
                                    ? Icons.subway_rounded
                                    : TransitModes.isMono(pin.operatorCode)
                                        ? Icons.tram_rounded
                                        : TransitModes.isRail(pin.operatorCode)
                                            ? Icons.directions_railway_rounded
                                            : TransitModes.isExpressBus(
                                                    pin.operatorCode)
                                                ? Icons.airport_shuttle_rounded
                                                : Icons.directions_bus_rounded,
                                size: 16,
                                color: Colors.white,
                              ),
                            ),
                          ),
                        ),
                      ),
                  ],
                );
              },
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 6),
            child: Wrap(
              spacing: 10,
              runSpacing: 4,
              children: const [
                _LegendDot(color: Color(0xFF2563EB), label: 'You (GPS)'),
                _LegendDot(color: AppColors.bestCrimson, label: 'Bus (Round)'),
                _LegendDot(
                    color: Color(0xFF1D4ED8), label: 'Train (Square)'),
                _LegendDot(color: Color(0xFF0F766E), label: 'Express Rail'),
                _LegendDot(color: Color(0xFF0284C7), label: 'Metro'),
                _LegendDot(color: Color(0xFF9333EA), label: 'Monorail'),
              ],
            ),
          ),
          if (activePinStop != null)
            Container(
              color: AppColors.primarySoft,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      '${activePinStop.operatorCode} • ${activePinStop.name} (${activePinStop.walkingDistanceM} m)',
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (widget.onSelectStop != null)
                    TextButton(
                      onPressed: () => widget.onSelectStop!(activePinStop),
                      style: TextButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                      ),
                      child: const Text('Arrivals →'),
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildCorridorMap() {
    final stops = widget.corridorStops;
    double minLat = stops.first.lat;
    double maxLat = stops.first.lat;
    double minLng = stops.first.lng;
    double maxLng = stops.first.lng;
    for (final s in stops) {
      minLat = math.min(minLat, s.lat);
      maxLat = math.max(maxLat, s.lat);
      minLng = math.min(minLng, s.lng);
      maxLng = math.max(maxLng, s.lng);
    }
    if (widget.userLat != null && widget.userLng != null) {
      minLat = math.min(minLat, widget.userLat!);
      maxLat = math.max(maxLat, widget.userLat!);
      minLng = math.min(minLng, widget.userLng!);
      maxLng = math.max(maxLng, widget.userLng!);
    }
    final latSpan = math.max(0.006, maxLat - minLat);
    final lngSpan = math.max(0.006, maxLng - minLng);

    Offset toCanvas(double lat, double lng, double w, double h) {
      const pad = 22.0;
      final nx = (lng - minLng) / lngSpan;
      final ny = 1.0 - ((lat - minLat) / latSpan);
      return Offset(
        pad + nx * (w - pad * 2),
        pad + ny * (h - pad * 2),
      );
    }

    final currIdx = widget.activeStopIndex.clamp(0, stops.length - 1);
    final nextIdx = math.min(currIdx + 1, stops.length - 1);
    final vehLat = stops[currIdx].lat +
        (stops[nextIdx].lat - stops[currIdx].lat) * widget.segmentFraction;
    final vehLng = stops[currIdx].lng +
        (stops[nextIdx].lng - stops[currIdx].lng) * widget.segmentFraction;

    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 8),
            color: AppColors.background,
            child: Row(
              children: [
                Icon(
                  widget.isRail
                      ? Icons.directions_railway_rounded
                      : Icons.directions_bus_rounded,
                  size: 17,
                  color: AppColors.primary,
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: Text(
                    widget.isRail
                        ? 'Live Moving Train Corridor Map'
                        : 'Live Moving Bus Corridor Map',
                    style: const TextStyle(
                        fontSize: 13.5, fontWeight: FontWeight.w800),
                  ),
                ),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 7, vertical: 2),
                  decoration: BoxDecoration(
                    color: AppColors.liveGreenBg,
                    borderRadius: BorderRadius.circular(99),
                  ),
                  child: const Text(
                    'LIVE MOVING',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w800,
                      color: AppColors.liveGreen,
                    ),
                  ),
                ),
              ],
            ),
          ),
          SizedBox(
            height: 165,
            width: double.infinity,
            child: LayoutBuilder(
              builder: (context, constraints) {
                final w = constraints.maxWidth;
                final h = constraints.maxHeight;
                final pts = [
                  for (final s in stops) toCanvas(s.lat, s.lng, w, h),
                ];
                final vehPt = toCanvas(vehLat, vehLng, w, h);
                final userPt =
                    (widget.userLat != null && widget.userLng != null)
                        ? toCanvas(widget.userLat!, widget.userLng!, w, h)
                        : null;

                return CustomPaint(
                  size: Size(w, h),
                  painter: _CorridorMapPainter(
                    stopPoints: pts,
                    activeStopIndex: currIdx,
                    vehiclePoint: vehPt,
                    userGpsPoint: userPt,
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

class _LegendDot extends StatelessWidget {
  final Color color;
  final String label;

  const _LegendDot({required this.color, required this.label});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 4),
        Text(
          label,
          style: const TextStyle(fontSize: 11, color: AppColors.textSecondary),
        ),
      ],
    );
  }
}

class _RadarGridPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final bgPaint = Paint()..color = const Color(0xFFF8FAFC);
    canvas.drawRect(Offset.zero & size, bgPaint);

    final center = Offset(size.width / 2, size.height / 2);
    final maxR = math.min(size.width, size.height) * 0.43;

    final ringPaint = Paint()
      ..color = const Color(0xFFE2E8F0)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.2;

    for (final factor in [0.35, 0.68, 1.0]) {
      canvas.drawCircle(center, maxR * factor, ringPaint);
    }

    canvas.drawLine(
      Offset(center.dx - maxR, center.dy),
      Offset(center.dx + maxR, center.dy),
      ringPaint,
    );
    canvas.drawLine(
      Offset(center.dx, center.dy - maxR),
      Offset(center.dx, center.dy + maxR),
      ringPaint,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _CorridorMapPainter extends CustomPainter {
  final List<Offset> stopPoints;
  final int activeStopIndex;
  final Offset vehiclePoint;
  final Offset? userGpsPoint;

  _CorridorMapPainter({
    required this.stopPoints,
    required this.activeStopIndex,
    required this.vehiclePoint,
    this.userGpsPoint,
  });

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(
      Offset.zero & size,
      Paint()..color = const Color(0xFFF8FAFC),
    );

    if (stopPoints.length >= 2) {
      final fullPath = Path()..moveTo(stopPoints.first.dx, stopPoints.first.dy);
      for (int i = 1; i < stopPoints.length; i++) {
        fullPath.lineTo(stopPoints[i].dx, stopPoints[i].dy);
      }
      canvas.drawPath(
        fullPath,
        Paint()
          ..color = const Color(0xFFCBD5E1)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 4
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );

      final donePath = Path()..moveTo(stopPoints.first.dx, stopPoints.first.dy);
      for (int i = 1; i <= activeStopIndex && i < stopPoints.length; i++) {
        donePath.lineTo(stopPoints[i].dx, stopPoints[i].dy);
      }
      donePath.lineTo(vehiclePoint.dx, vehiclePoint.dy);
      canvas.drawPath(
        donePath,
        Paint()
          ..color = AppColors.liveGreen
          ..style = PaintingStyle.stroke
          ..strokeWidth = 4.5
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );
    }

    for (int i = 0; i < stopPoints.length; i++) {
      final isPassed = i <= activeStopIndex;
      final isEnd = i == stopPoints.length - 1;
      canvas.drawCircle(
        stopPoints[i],
        isEnd ? 6.5 : 4.2,
        Paint()
          ..color = isEnd
              ? AppColors.primary
              : (isPassed ? AppColors.liveGreen : Colors.white),
      );
      canvas.drawCircle(
        stopPoints[i],
        isEnd ? 6.5 : 4.2,
        Paint()
          ..color = isEnd ? AppColors.primaryDark : AppColors.textSecondary
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.6,
      );
    }

    if (userGpsPoint != null) {
      canvas.drawCircle(
        userGpsPoint!,
        9,
        Paint()..color = const Color(0xFF2563EB).withValues(alpha: 0.2),
      );
      canvas.drawCircle(
        userGpsPoint!,
        4.8,
        Paint()..color = const Color(0xFF2563EB),
      );
    }

    canvas.drawCircle(
      vehiclePoint,
      10,
      Paint()..color = AppColors.primary.withValues(alpha: 0.25),
    );
    canvas.drawCircle(
      vehiclePoint,
      6.5,
      Paint()..color = AppColors.primaryDark,
    );
    canvas.drawCircle(
      vehiclePoint,
      3.0,
      Paint()..color = Colors.white,
    );
  }

  @override
  bool shouldRepaint(covariant _CorridorMapPainter oldDelegate) => true;
}
