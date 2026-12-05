import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart' as ll;
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';

class LiveMapVehicle {
  final double lat;
  final double lng;
  final String label;
  final int? etaMinutes;

  const LiveMapVehicle({
    required this.lat,
    required this.lng,
    required this.label,
    this.etaMinutes,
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
  final List<ll.LatLng> roadPath;
  final List<ll.LatLng> walkPath;
  final List<LiveMapVehicle> otherVehicles;
  final String trafficLevel;
  final bool showActiveVehicle;
  final String? customTitle;
  final String? highlightDestStopId;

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
        isRail = false,
        roadPath = const [],
        walkPath = const [],
        otherVehicles = const [],
        trafficLevel = 'clear',
        showActiveVehicle = false,
        customTitle = null,
        highlightDestStopId = null;

  const TransitRadarMap.corridor({
    super.key,
    required this.corridorStops,
    required this.activeStopIndex,
    required this.segmentFraction,
    this.userLat,
    this.userLng,
    this.isRail = false,
    this.roadPath = const [],
    this.walkPath = const [],
    this.otherVehicles = const [],
    this.trafficLevel = 'clear',
    this.showActiveVehicle = true,
    this.customTitle,
    this.highlightDestStopId,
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
  final MapController _mapCtrl = MapController();
  NearbyStop? _selectedStop;
  bool _followVehicle = false;
  double _currentZoom = 14.5;

  @override
  void dispose() {
    _mapCtrl.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant TransitRadarMap oldWidget) {
    super.didUpdateWidget(oldWidget);
    final isCorridor = widget.corridorStops.isNotEmpty;
    if (!isCorridor) {
      final moved = (oldWidget.centerLat - widget.centerLat).abs() > 0.001 ||
          (oldWidget.centerLng - widget.centerLng).abs() > 0.001;
      if (moved) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted) return;
          try {
            _mapCtrl.move(ll.LatLng(widget.centerLat, widget.centerLng), 14.5);
          } catch (_) {}
        });
      }
    } else if (widget.showActiveVehicle &&
        _followVehicle &&
        (oldWidget.activeStopIndex != widget.activeStopIndex ||
            (oldWidget.segmentFraction - widget.segmentFraction).abs() > 0.05)) {
      final veh = _currentVehicleLatLng();
      if (veh != null) {
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (!mounted) return;
          try {
            _mapCtrl.move(veh, _mapCtrl.camera.zoom);
          } catch (_) {}
        });
      }
    }
  }

  ll.LatLng? _currentVehicleLatLng() {
    final stops = widget.corridorStops;
    if (stops.isEmpty) return null;
    final currIdx = widget.activeStopIndex.clamp(0, stops.length - 1);
    final nextIdx = math.min(currIdx + 1, stops.length - 1);
    final lat = stops[currIdx].lat +
        (stops[nextIdx].lat - stops[currIdx].lat) * widget.segmentFraction;
    final lng = stops[currIdx].lng +
        (stops[nextIdx].lng - stops[currIdx].lng) * widget.segmentFraction;
    return ll.LatLng(lat, lng);
  }

  Color _trafficColor() {
    if (widget.trafficLevel == 'heavy') return AppColors.heavyRed;
    if (widget.trafficLevel == 'moderate') return AppColors.scheduledAmber;
    return AppColors.liveGreen;
  }

  void _openFullScreenMap(String title, Widget Function(double height) builder) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (ctx) => Scaffold(
          appBar: AppBar(title: Text(title)),
          body: LayoutBuilder(
            builder: (_, constraints) => builder(constraints.maxHeight),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.corridorStops.isNotEmpty) {
      return _buildCorridorMap();
    }
    return _buildNearbyStreetMap();
  }

  Widget _buildStopPin(String operatorCode, {bool selected = false}) {
    final color = AppTheme.operatorColor(operatorCode);
    final isRail = TransitModes.isRail(operatorCode);
    final icon = TransitModes.isMetro(operatorCode)
        ? Icons.subway_rounded
        : TransitModes.isMono(operatorCode)
            ? Icons.tram_rounded
            : isRail
                ? Icons.directions_railway_rounded
                : TransitModes.isExpressBus(operatorCode)
                    ? Icons.airport_shuttle_rounded
                    : Icons.directions_bus_rounded;

    return Container(
      width: 30,
      height: 30,
      decoration: BoxDecoration(
        color: color,
        shape: isRail ? BoxShape.rectangle : BoxShape.circle,
        borderRadius: isRail ? BorderRadius.circular(9) : null,
        border: Border.all(
          color: selected ? AppColors.textPrimary : Colors.white,
          width: selected ? 2.5 : 1.8,
        ),
        boxShadow: const [
          BoxShadow(
            color: Colors.black26,
            blurRadius: 4,
            offset: Offset(0, 1),
          ),
        ],
      ),
      child: Icon(icon, size: 15, color: Colors.white),
    );
  }

  Widget _buildUserGpsMarker() {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFF2563EB),
        shape: BoxShape.circle,
        border: Border.all(color: Colors.white, width: 2.5),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF2563EB).withValues(alpha: 0.4),
            blurRadius: 10,
            spreadRadius: 4,
          ),
        ],
      ),
      child: const Icon(
        Icons.my_location_rounded,
        size: 13,
        color: Colors.white,
      ),
    );
  }

  Widget _buildNearbyMapCanvas(double height, {bool isExpanded = false}) {
    final center = ll.LatLng(widget.centerLat, widget.centerLng);
    final maxDistM = math.max(
      widget.radiusM.toDouble(),
      widget.nearbyStops.fold<double>(
        500.0,
        (prev, s) => math.max(prev, s.walkingDistanceM.toDouble()),
      ),
    );
    final activePinStop = _selectedStop ??
        (widget.nearbyStops.isNotEmpty ? widget.nearbyStops.first : null);
    final initialZoom = maxDistM <= 1200
        ? 15.2
        : maxDistM <= 2600
            ? 14.2
            : 13.0;
    final showLabels = isExpanded || _currentZoom >= 15.1;

    return SizedBox(
      height: height,
      width: double.infinity,
      child: Stack(
        children: [
          FlutterMap(
            mapController: isExpanded ? null : _mapCtrl,
            options: MapOptions(
              initialCenter: center,
              initialZoom: initialZoom,
              interactionOptions: const InteractionOptions(
                flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
              ),
              onPositionChanged: (camera, _) {
                if (!isExpanded && (camera.zoom - _currentZoom).abs() >= 0.25) {
                  setState(() => _currentZoom = camera.zoom);
                }
              },
            ),
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.example.tracker',
              ),
              CircleLayer(
                circles: [
                  CircleMarker(
                    point: center,
                    radius: widget.radiusM.toDouble(),
                    useRadiusInMeter: true,
                    color: const Color(0xFF2563EB).withValues(alpha: 0.08),
                    borderColor:
                        const Color(0xFF2563EB).withValues(alpha: 0.35),
                    borderStrokeWidth: 1.5,
                  ),
                ],
              ),
              MarkerLayer(
                markers: [
                  for (final stop in widget.nearbyStops)
                    Marker(
                      point: ll.LatLng(stop.lat, stop.lng),
                      width: showLabels ? 115 : 32,
                      height: showLabels ? 52 : 32,
                      child: GestureDetector(
                        onTap: () {
                          setState(() => _selectedStop = stop);
                          if (isExpanded && widget.onSelectStop != null) {
                            widget.onSelectStop!(stop);
                          }
                        },
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Tooltip(
                              message:
                                  '${stop.operatorCode} • ${stop.name} (${stop.walkingDistanceM} m)',
                              child: _buildStopPin(
                                stop.operatorCode,
                                selected:
                                    activePinStop?.stopId == stop.stopId,
                              ),
                            ),
                            if (showLabels)
                              Container(
                                margin: const EdgeInsets.only(top: 2),
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 5, vertical: 1),
                                decoration: BoxDecoration(
                                  color: Colors.white.withValues(alpha: 0.92),
                                  borderRadius: BorderRadius.circular(4),
                                  boxShadow: const [
                                    BoxShadow(
                                      color: Colors.black12,
                                      blurRadius: 2,
                                    ),
                                  ],
                                ),
                                child: Text(
                                  stop.name,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 9.5,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.textPrimary,
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  Marker(
                    point: center,
                    width: 28,
                    height: 28,
                    child: Tooltip(
                      message: widget.centerLabel,
                      child: _buildUserGpsMarker(),
                    ),
                  ),
                ],
              ),
            ],
          ),
          if (!isExpanded)
            Positioned(
              right: 10,
              bottom: 10,
              child: Material(
                elevation: 3,
                shape: const CircleBorder(),
                color: Colors.white,
                child: IconButton(
                  tooltip: 'Center on my GPS location',
                  icon: const Icon(
                    Icons.my_location_rounded,
                    size: 19,
                    color: Color(0xFF2563EB),
                  ),
                  onPressed: () {
                    try {
                      _mapCtrl.move(center, initialZoom);
                    } catch (_) {}
                  },
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildNearbyStreetMap() {
    final maxDistM = math.max(
      widget.radiusM.toDouble(),
      widget.nearbyStops.fold<double>(
        500.0,
        (prev, s) => math.max(prev, s.walkingDistanceM.toDouble()),
      ),
    );
    final activePinStop = _selectedStop ??
        (widget.nearbyStops.isNotEmpty ? widget.nearbyStops.first : null);

    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(14, 10, 8, 8),
            color: AppColors.background,
            child: Row(
              children: [
                const Icon(Icons.map_rounded,
                    size: 18, color: AppColors.primary),
                const SizedBox(width: 8),
                const Expanded(
                  child: Text(
                    'Live Nearby Street Map (OSM)',
                    style: TextStyle(fontSize: 14, fontWeight: FontWeight.w800),
                  ),
                ),
                Text(
                  '${(maxDistM / 1000).toStringAsFixed(1)} km',
                  style: const TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w600,
                    color: AppColors.textSecondary,
                  ),
                ),
                IconButton(
                  tooltip: 'Full screen map',
                  visualDensity: VisualDensity.compact,
                  icon: const Icon(Icons.open_in_full_rounded, size: 17),
                  onPressed: () => _openFullScreenMap(
                    'Nearby Stops & Stations',
                    (h) => _buildNearbyMapCanvas(h, isExpanded: true),
                  ),
                ),
              ],
            ),
          ),
          _buildNearbyMapCanvas(235),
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

  Widget _buildCorridorMapCanvas(double height, {bool isExpanded = false}) {
    final stops = widget.corridorStops;
    final stopPoints = [for (final s in stops) ll.LatLng(s.lat, s.lng)];
    final fullPolyline =
        widget.roadPath.length >= 2 ? widget.roadPath : stopPoints;
    final currIdx = widget.activeStopIndex.clamp(0, stops.length - 1);
    final vehPoint = _currentVehicleLatLng() ?? stopPoints.first;
    final donePoints = <ll.LatLng>[
      for (int i = 0; i <= currIdx; i++) stopPoints[i],
      vehPoint,
    ];

    final allBoundsPoints = <ll.LatLng>[
      ...stopPoints,
      ...widget.walkPath,
      for (final ov in widget.otherVehicles) ll.LatLng(ov.lat, ov.lng),
      if (widget.userLat != null && widget.userLng != null)
        ll.LatLng(widget.userLat!, widget.userLng!),
    ];
    final hasSpan = allBoundsPoints.length >= 2 &&
        allBoundsPoints.any((p) =>
            (p.latitude - allBoundsPoints.first.latitude).abs() > 1e-4 ||
            (p.longitude - allBoundsPoints.first.longitude).abs() > 1e-4);

    final options = hasSpan
        ? MapOptions(
            initialCameraFit: CameraFit.bounds(
              bounds: LatLngBounds.fromPoints(allBoundsPoints),
              padding: const EdgeInsets.all(34),
            ),
            interactionOptions: const InteractionOptions(
              flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
            ),
          )
        : MapOptions(
            initialCenter: vehPoint,
            initialZoom: 15.0,
            interactionOptions: const InteractionOptions(
              flags: InteractiveFlag.all & ~InteractiveFlag.rotate,
            ),
          );

    return SizedBox(
      height: height,
      width: double.infinity,
      child: Stack(
        children: [
          FlutterMap(
            mapController: isExpanded ? null : _mapCtrl,
            options: options,
            children: [
              TileLayer(
                urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                userAgentPackageName: 'com.example.tracker',
              ),
              PolylineLayer(
                polylines: [
                  if (fullPolyline.length >= 2)
                    Polyline(
                      points: fullPolyline,
                      strokeWidth: 4.5,
                      color: const Color(0xFF94A3B8),
                    ),
                  if (widget.showActiveVehicle && donePoints.length >= 2)
                    Polyline(
                      points: donePoints,
                      strokeWidth: 5.0,
                      color: _trafficColor(),
                    ),
                  if (widget.walkPath.length >= 2)
                    Polyline(
                      points: widget.walkPath,
                      strokeWidth: 4.5,
                      color: const Color(0xFF2563EB),
                      pattern: const StrokePattern.dotted(spacingFactor: 1.8),
                    ),
                ],
              ),
              MarkerLayer(
                markers: [
                  for (int i = 0; i < stops.length; i++)
                    Marker(
                      point: stopPoints[i],
                      width: (stops[i].stopId == widget.highlightDestStopId ||
                              i == stops.length - 1)
                          ? 110
                          : (i == 0 ? 22 : 14),
                      height: (stops[i].stopId == widget.highlightDestStopId ||
                              i == stops.length - 1)
                          ? 44
                          : (i == 0 ? 22 : 14),
                      child: Tooltip(
                        message: stops[i].name,
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Container(
                              width: (stops[i].stopId ==
                                          widget.highlightDestStopId ||
                                      i == 0 ||
                                      i == stops.length - 1)
                                  ? 22
                                  : 14,
                              height: (stops[i].stopId ==
                                          widget.highlightDestStopId ||
                                      i == 0 ||
                                      i == stops.length - 1)
                                  ? 22
                                  : 14,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                color: (stops[i].stopId ==
                                            widget.highlightDestStopId ||
                                        i == stops.length - 1)
                                    ? AppColors.primary
                                    : (widget.showActiveVehicle && i <= currIdx
                                        ? _trafficColor()
                                        : (i == 0
                                            ? const Color(0xFF2563EB)
                                            : Colors.white)),
                                border: Border.all(
                                  color: (stops[i].stopId ==
                                              widget.highlightDestStopId ||
                                          i == stops.length - 1)
                                      ? AppColors.primaryDark
                                      : AppColors.textSecondary,
                                  width: 1.8,
                                ),
                              ),
                              child: (stops[i].stopId ==
                                          widget.highlightDestStopId ||
                                      i == stops.length - 1)
                                  ? const Icon(Icons.flag_rounded,
                                      size: 11, color: Colors.white)
                                  : null,
                            ),
                            if (stops[i].stopId == widget.highlightDestStopId ||
                                (widget.highlightDestStopId == null &&
                                    i == stops.length - 1))
                              Container(
                                margin: const EdgeInsets.only(top: 2),
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 5, vertical: 1),
                                decoration: BoxDecoration(
                                  color: AppColors.primaryDark,
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(
                                  stops[i].name,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontSize: 9,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  for (final ov in widget.otherVehicles)
                    Marker(
                      point: ll.LatLng(ov.lat, ov.lng),
                      width: 58,
                      height: 36,
                      child: Tooltip(
                        message: ov.label,
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 5, vertical: 2),
                              decoration: BoxDecoration(
                                color: AppColors.navy,
                                borderRadius: BorderRadius.circular(10),
                                border:
                                    Border.all(color: Colors.white, width: 1.5),
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(
                                    widget.isRail
                                        ? Icons.train_rounded
                                        : Icons.directions_bus_rounded,
                                    size: 11,
                                    color: Colors.white,
                                  ),
                                  if (ov.etaMinutes != null) ...[
                                    const SizedBox(width: 2),
                                    Text(
                                      '${ov.etaMinutes}m',
                                      style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 9.5,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  if (widget.userLat != null && widget.userLng != null)
                    Marker(
                      point: ll.LatLng(widget.userLat!, widget.userLng!),
                      width: 20,
                      height: 20,
                      child: _buildUserGpsMarker(),
                    ),
                  if (widget.showActiveVehicle)
                    Marker(
                      point: vehPoint,
                      width: 34,
                      height: 34,
                      child: Container(
                        decoration: BoxDecoration(
                          color: AppColors.primaryDark,
                          shape: BoxShape.circle,
                          border: Border.all(color: Colors.white, width: 2.2),
                          boxShadow: [
                            BoxShadow(
                              color: AppColors.primary.withValues(alpha: 0.45),
                              blurRadius: 10,
                              spreadRadius: 3,
                            ),
                          ],
                        ),
                        child: Icon(
                          widget.isRail
                              ? Icons.train_rounded
                              : Icons.directions_bus_filled_rounded,
                          size: 17,
                          color: Colors.white,
                        ),
                      ),
                    ),
                ],
              ),
            ],
          ),
          if (!isExpanded && widget.showActiveVehicle)
            Positioned(
              right: 10,
              bottom: 10,
              child: Material(
                elevation: 3,
                borderRadius: BorderRadius.circular(20),
                color: Colors.white,
                child: InkWell(
                  borderRadius: BorderRadius.circular(20),
                  onTap: () {
                    setState(() => _followVehicle = !_followVehicle);
                    try {
                      if (_followVehicle) {
                        _mapCtrl.move(vehPoint, 15.0);
                      } else if (hasSpan) {
                        _mapCtrl.fitCamera(
                          CameraFit.bounds(
                            bounds: LatLngBounds.fromPoints(allBoundsPoints),
                            padding: const EdgeInsets.all(34),
                          ),
                        );
                      }
                    } catch (_) {}
                  },
                  child: Padding(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          _followVehicle
                              ? Icons.gps_fixed_rounded
                              : Icons.fit_screen_rounded,
                          size: 15,
                          color: AppColors.primaryDark,
                        ),
                        const SizedBox(width: 4),
                        Text(
                          _followVehicle
                              ? 'Following'
                              : (widget.isRail ? 'Follow Train' : 'Follow Bus'),
                          style: const TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: AppColors.textPrimary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }

  Widget _buildCorridorMap() {
    final defaultTitle = widget.isRail
        ? 'Live Moving Train Map (OSM)'
        : 'Live Moving Bus Map (OSM)';
    final title = widget.customTitle ?? defaultTitle;

    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            padding: const EdgeInsets.fromLTRB(14, 8, 8, 6),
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
                    title,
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
                IconButton(
                  tooltip: 'Full screen map',
                  visualDensity: VisualDensity.compact,
                  icon: const Icon(Icons.open_in_full_rounded, size: 17),
                  onPressed: () => _openFullScreenMap(
                    title,
                    (h) => _buildCorridorMapCanvas(h, isExpanded: true),
                  ),
                ),
              ],
            ),
          ),
          _buildCorridorMapCanvas(210),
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
