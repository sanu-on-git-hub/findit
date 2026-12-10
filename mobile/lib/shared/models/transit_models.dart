class TransitModes {
  static const localTrainCodes = {'WR', 'CR', 'HR', 'TH', 'RAIL'};
  static const expressTrainCodes = {'IR'};
  static const metroCodes = {'METRO'};
  static const monoCodes = {'MONO'};
  static const expressBusCodes = {'MSRTC', 'STATE BUS'};

  static bool isLocalTrain(String? operatorCode) =>
      operatorCode != null &&
      localTrainCodes.contains(operatorCode.toUpperCase());

  static bool isExpressTrain(String? operatorCode, [String? routeNumber]) =>
      (operatorCode != null &&
          expressTrainCodes.contains(operatorCode.toUpperCase())) ||
      (isLocalTrain(operatorCode) &&
          (routeNumber?.toUpperCase().contains('EXP') ?? false));

  static bool isExpressBus(String? operatorCode, [String? routeNumber]) {
    if (isRail(operatorCode)) return false;
    final opUp = operatorCode?.toUpperCase() ?? '';
    final rUp = routeNumber?.toUpperCase() ?? '';
    return expressBusCodes.contains(opUp) ||
        rUp.contains('EXP') ||
        rUp.contains('SHIVNERI');
  }

  static bool isMetro(String? operatorCode) =>
      operatorCode != null && metroCodes.contains(operatorCode.toUpperCase());

  static bool isMono(String? operatorCode) =>
      operatorCode != null && monoCodes.contains(operatorCode.toUpperCase());

  static bool isRail(String? operatorCode) =>
      isLocalTrain(operatorCode) ||
      (operatorCode != null &&
          expressTrainCodes.contains(operatorCode.toUpperCase())) ||
      isMetro(operatorCode) ||
      isMono(operatorCode);

  static String modeKey(String? operatorCode, [String? routeNumber]) {
    if (isMetro(operatorCode)) return 'metro';
    if (isMono(operatorCode)) return 'mono';
    if (isExpressTrain(operatorCode, routeNumber)) return 'express_train';
    if (isLocalTrain(operatorCode)) return 'local';
    if (isExpressBus(operatorCode, routeNumber)) return 'express_bus';
    return 'bus';
  }

  static String formatDuration(int minutes) {
    if (minutes < 0) {
      final ago = minutes.abs();
      if (ago < 60) return '$ago min ago';
      final h = ago ~/ 60;
      final m = ago % 60;
      return m == 0 ? '${h}h ago' : '${h}h ${m}m ago';
    }
    if (minutes < 60) return '$minutes min';
    final h = minutes ~/ 60;
    final m = minutes % 60;
    return m == 0 ? '${h}h' : '${h}h ${m}m';
  }

  static String vehicleWord(String? operatorCode, [String? routeNumber]) {
    if (isMetro(operatorCode)) return 'Metro';
    if (isMono(operatorCode)) return 'Monorail';
    if (isExpressTrain(operatorCode, routeNumber)) return 'Express Train';
    if (isLocalTrain(operatorCode)) return 'Train';
    if (isExpressBus(operatorCode, routeNumber)) return 'Express Bus';
    return 'Bus';
  }
}

class LatLngPoint {
  final double lat;
  final double lng;
  final String label;
  final double? accuracyM;
  final bool isApproximate;
  final bool isGps;
  final String? statusMessage;

  const LatLngPoint({
    required this.lat,
    required this.lng,
    required this.label,
    this.accuracyM,
    this.isApproximate = false,
    this.isGps = false,
    this.statusMessage,
  });

  LatLngPoint copyWith({
    double? lat,
    double? lng,
    String? label,
    double? accuracyM,
    bool? isApproximate,
    bool? isGps,
    String? statusMessage,
    bool clearStatusMessage = false,
  }) {
    return LatLngPoint(
      lat: lat ?? this.lat,
      lng: lng ?? this.lng,
      label: label ?? this.label,
      accuracyM: accuracyM ?? this.accuracyM,
      isApproximate: isApproximate ?? this.isApproximate,
      isGps: isGps ?? this.isGps,
      statusMessage:
          clearStatusMessage ? null : (statusMessage ?? this.statusMessage),
    );
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is LatLngPoint &&
          runtimeType == other.runtimeType &&
          lat == other.lat &&
          lng == other.lng &&
          label == other.label &&
          accuracyM == other.accuracyM &&
          isApproximate == other.isApproximate &&
          isGps == other.isGps &&
          statusMessage == other.statusMessage;

  @override
  int get hashCode => Object.hash(
        lat,
        lng,
        label,
        accuracyM,
        isApproximate,
        isGps,
        statusMessage,
      );
}

class RouteSummary {
  final String routeId;
  final String operatorCode;
  final String routeNumber;
  final String directionName;

  const RouteSummary({
    required this.routeId,
    required this.operatorCode,
    required this.routeNumber,
    required this.directionName,
  });

  factory RouteSummary.fromJson(Map<String, dynamic> json) => RouteSummary(
        routeId: json['route_id'] as String,
        operatorCode: json['operator_code'] as String,
        routeNumber: json['route_number'] as String,
        directionName: json['direction_name'] as String? ?? '',
      );
}

class NearbyStop {
  final String stopId;
  final String operatorCode;
  final String name;
  final double lat;
  final double lng;
  final int walkingDistanceM;
  final int walkingDurationMin;
  final List<RouteSummary> routes;

  const NearbyStop({
    required this.stopId,
    required this.operatorCode,
    required this.name,
    required this.lat,
    required this.lng,
    required this.walkingDistanceM,
    required this.walkingDurationMin,
    required this.routes,
  });

  factory NearbyStop.fromJson(Map<String, dynamic> json) => NearbyStop(
        stopId: json['stop_id'] as String,
        operatorCode: json['operator_code'] as String,
        name: json['name'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
        walkingDistanceM: json['walking_distance_m'] as int,
        walkingDurationMin: json['walking_duration_min'] as int,
        routes: (json['routes'] as List<dynamic>? ?? [])
            .map((e) => RouteSummary.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class StopArrival {
  final String routeId;
  final String routeNumber;
  final String operatorCode;
  final String headsign;
  final int etaMinutes;
  final String trackingSource;
  final String confidence;
  final String? vehicleNumber;
  final bool isStale;
  final String trafficLevel;
  final int trafficDelayMin;
  final String trafficLabel;
  final double? liveSpeedKmh;
  final String arrivalTimeIst;
  final String status; // past | arriving | upcoming
  final bool servesDestination;
  final String? destinationStopId;
  final String? destinationStopName;
  final int? destinationWalkM;
  final int? rideDurationMin;
  final int? stopsToDestination;
  final String destinationArrivalIst;

  const StopArrival({
    required this.routeId,
    required this.routeNumber,
    required this.operatorCode,
    required this.headsign,
    required this.etaMinutes,
    required this.trackingSource,
    required this.confidence,
    this.vehicleNumber,
    this.isStale = false,
    this.trafficLevel = 'clear',
    this.trafficDelayMin = 0,
    this.trafficLabel = 'Smooth Flow',
    this.liveSpeedKmh,
    this.arrivalTimeIst = '',
    this.status = 'upcoming',
    this.servesDestination = false,
    this.destinationStopId,
    this.destinationStopName,
    this.destinationWalkM,
    this.rideDurationMin,
    this.stopsToDestination,
    this.destinationArrivalIst = '',
  });

  bool get isLive => trackingSource == 'live_gps';
  bool get isPast => status == 'past' || etaMinutes < 0;

  factory StopArrival.fromJson(Map<String, dynamic> json) => StopArrival(
        routeId: json['route_id'] as String,
        routeNumber: json['route_number'] as String,
        operatorCode: json['operator_code'] as String,
        headsign: json['headsign'] as String,
        etaMinutes: json['eta_minutes'] as int,
        trackingSource: json['tracking_source'] as String,
        confidence: json['confidence'] as String,
        vehicleNumber: json['vehicle_number'] as String?,
        isStale: json['is_stale'] as bool? ?? false,
        trafficLevel: json['traffic_level'] as String? ?? 'clear',
        trafficDelayMin: json['traffic_delay_min'] as int? ?? 0,
        trafficLabel: json['traffic_label'] as String? ?? 'Smooth Flow',
        liveSpeedKmh: (json['live_speed_kmh'] as num?)?.toDouble(),
        arrivalTimeIst: json['arrival_time_ist'] as String? ?? '',
        status: json['status'] as String? ?? 'upcoming',
        servesDestination: json['serves_destination'] as bool? ?? false,
        destinationStopId: json['destination_stop_id'] as String?,
        destinationStopName: json['destination_stop_name'] as String?,
        destinationWalkM: json['destination_walk_m'] as int?,
        rideDurationMin: json['ride_duration_min'] as int?,
        stopsToDestination: json['stops_to_destination'] as int?,
        destinationArrivalIst:
            json['destination_arrival_ist'] as String? ?? '',
      );
}

class StopArrivalsBoard {
  final String stopId;
  final String stopName;
  final String operatorCode;
  final List<StopArrival> arrivals;
  final List<StopArrival> pastArrivals;

  const StopArrivalsBoard({
    required this.stopId,
    required this.stopName,
    required this.operatorCode,
    required this.arrivals,
    this.pastArrivals = const [],
  });

  factory StopArrivalsBoard.fromJson(Map<String, dynamic> json) =>
      StopArrivalsBoard(
        stopId: json['stop_id'] as String,
        stopName: json['stop_name'] as String,
        operatorCode: json['operator_code'] as String,
        arrivals: (json['arrivals'] as List<dynamic>? ?? [])
            .map((e) => StopArrival.fromJson(e as Map<String, dynamic>))
            .toList(),
        pastArrivals: (json['past_arrivals'] as List<dynamic>? ?? [])
            .map((e) => StopArrival.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class LocationResult {
  final String placeId;
  final String name;
  final String subtitle;
  final double lat;
  final double lng;
  final String source;

  const LocationResult({
    required this.placeId,
    required this.name,
    required this.subtitle,
    required this.lat,
    required this.lng,
    required this.source,
  });

  factory LocationResult.fromJson(Map<String, dynamic> json) => LocationResult(
        placeId: json['place_id'] as String,
        name: json['name'] as String,
        subtitle: json['subtitle'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
        source: json['source'] as String,
      );
}

class StopBrief {
  final String stopId;
  final String operatorCode;
  final String name;
  final double lat;
  final double lng;

  const StopBrief({
    required this.stopId,
    required this.operatorCode,
    required this.name,
    required this.lat,
    required this.lng,
  });

  factory StopBrief.fromJson(Map<String, dynamic> json) => StopBrief(
        stopId: json['stop_id'] as String,
        operatorCode: json['operator_code'] as String,
        name: json['name'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
      );

  Map<String, dynamic> toJson() => {
        'stop_id': stopId,
        'operator_code': operatorCode,
        'name': name,
        'lat': lat,
        'lng': lng,
      };
}

class JourneyLeg {
  final String type; // walk | bus
  final int? durationMin;
  final int? distanceM;
  final String? fromName;
  final String? toName;
  final String? toStopId;

  final String? operatorCode;
  final String? routeId;
  final String? routeNumber;
  final String? headsign;
  final String? trackingSource;
  final int? etaMinutes;
  final int? rideDurationMin;
  final int? stopsCount;
  final int estimatedFareInr;
  final String? vehicleNumber;
  final String trafficLevel;
  final int trafficDelayMin;
  final String trafficLabel;
  final double? liveSpeedKmh;
  final StopBrief? boardStop;
  final StopBrief? alightStop;
  final List<String> intermediateStops;
  final List<StopBrief> routeStops;

  const JourneyLeg({
    required this.type,
    this.durationMin,
    this.distanceM,
    this.fromName,
    this.toName,
    this.toStopId,
    this.operatorCode,
    this.routeId,
    this.routeNumber,
    this.headsign,
    this.trackingSource,
    this.etaMinutes,
    this.rideDurationMin,
    this.stopsCount,
    this.estimatedFareInr = 10,
    this.vehicleNumber,
    this.trafficLevel = 'clear',
    this.trafficDelayMin = 0,
    this.trafficLabel = 'Smooth Flow',
    this.liveSpeedKmh,
    this.boardStop,
    this.alightStop,
    this.intermediateStops = const [],
    this.routeStops = const [],
  });

  bool get isBus => type == 'bus';
  bool get isRail => TransitModes.isRail(operatorCode);
  bool get isMetro => TransitModes.isMetro(operatorCode);
  bool get isMono => TransitModes.isMono(operatorCode);
  String get vehicleWord => TransitModes.vehicleWord(operatorCode);
  bool get isLive => trackingSource == 'live_gps';

  factory JourneyLeg.fromJson(Map<String, dynamic> json) {
    final type = json['type'] as String;
    if (type == 'walk') {
      return JourneyLeg(
        type: 'walk',
        durationMin: json['duration_min'] as int,
        distanceM: json['distance_m'] as int,
        fromName: json['from_name'] as String,
        toName: json['to_name'] as String,
        toStopId: json['to_stop_id'] as String?,
      );
    }
    return JourneyLeg(
      type: 'bus',
      operatorCode: json['operator_code'] as String,
      routeId: json['route_id'] as String,
      routeNumber: json['route_number'] as String,
      headsign: json['headsign'] as String,
      trackingSource: json['tracking_source'] as String,
      etaMinutes: json['eta_minutes'] as int,
      rideDurationMin: json['ride_duration_min'] as int,
      stopsCount: json['stops_count'] as int,
      estimatedFareInr: json['estimated_fare_inr'] as int? ?? 10,
      vehicleNumber: json['vehicle_number'] as String?,
      trafficLevel: json['traffic_level'] as String? ?? 'clear',
      trafficDelayMin: json['traffic_delay_min'] as int? ?? 0,
      trafficLabel: json['traffic_label'] as String? ?? 'Smooth Flow',
      liveSpeedKmh: (json['live_speed_kmh'] as num?)?.toDouble(),
      boardStop: StopBrief.fromJson(json['board_stop'] as Map<String, dynamic>),
      alightStop:
          StopBrief.fromJson(json['alight_stop'] as Map<String, dynamic>),
      intermediateStops: (json['intermediate_stops'] as List<dynamic>? ?? [])
          .map((e) => e as String)
          .toList(),
      routeStops: (json['route_stops'] as List<dynamic>? ?? [])
          .map((e) => StopBrief.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }

  Map<String, dynamic> toJson() {
    if (!isBus) {
      return {
        'type': 'walk',
        'duration_min': durationMin,
        'distance_m': distanceM,
        'from_name': fromName,
        'to_name': toName,
        'to_stop_id': toStopId,
      };
    }
    return {
      'type': 'bus',
      'operator_code': operatorCode,
      'route_id': routeId,
      'route_number': routeNumber,
      'headsign': headsign,
      'tracking_source': trackingSource,
      'eta_minutes': etaMinutes,
      'ride_duration_min': rideDurationMin,
      'stops_count': stopsCount,
      'estimated_fare_inr': estimatedFareInr,
      'vehicle_number': vehicleNumber,
      'traffic_level': trafficLevel,
      'traffic_delay_min': trafficDelayMin,
      'traffic_label': trafficLabel,
      'live_speed_kmh': liveSpeedKmh,
      'board_stop': boardStop?.toJson(),
      'alight_stop': alightStop?.toJson(),
      'intermediate_stops': intermediateStops,
      'route_stops': routeStops.map((s) => s.toJson()).toList(),
    };
  }
}

class JourneyOption {
  final String optionId;
  final String badge;
  final int totalDurationMin;
  final int totalWalkM;
  final int transfers;
  final int nextBusEtaMin;
  final int totalEstimatedFareInr;
  final String fareNote;
  final String trackingSummary;
  final String trafficLevel;
  final int trafficDelayMin;
  final String trafficLabel;
  final String? routeTitle;
  final bool runsDaily;
  final List<String> operatingDays;
  final String departureTimeIst;
  final String arrivalTimeIst;
  final List<String> nextDeparturesIst;
  final bool isPast;
  final int? minutesAgo;
  final String summaryLine;
  final List<JourneyLeg> legs;

  const JourneyOption({
    required this.optionId,
    required this.badge,
    required this.totalDurationMin,
    required this.totalWalkM,
    required this.transfers,
    required this.nextBusEtaMin,
    this.totalEstimatedFareInr = 10,
    this.fareNote = 'Estimated bus fare',
    required this.trackingSummary,
    this.trafficLevel = 'clear',
    this.trafficDelayMin = 0,
    this.trafficLabel = 'Smooth Flow',
    this.routeTitle,
    this.runsDaily = true,
    this.operatingDays = const ['Daily'],
    this.departureTimeIst = '',
    this.arrivalTimeIst = '',
    this.nextDeparturesIst = const [],
    this.isPast = false,
    this.minutesAgo,
    required this.summaryLine,
    required this.legs,
  });

  bool get isRailOnly {
    final transitLegs = legs.where((l) => l.isBus).toList();
    return transitLegs.isNotEmpty && transitLegs.every((l) => l.isRail);
  }

  factory JourneyOption.fromJson(Map<String, dynamic> json) => JourneyOption(
        optionId: json['option_id'] as String,
        badge: json['badge'] as String,
        totalDurationMin: json['total_duration_min'] as int,
        totalWalkM: json['total_walk_m'] as int,
        transfers: json['transfers'] as int,
        nextBusEtaMin: json['next_bus_eta_min'] as int,
        totalEstimatedFareInr:
            json['total_estimated_fare_inr'] as int? ?? 10,
        fareNote: json['fare_note'] as String? ?? 'Estimated bus fare',
        trackingSummary: json['tracking_summary'] as String,
        trafficLevel: json['traffic_level'] as String? ?? 'clear',
        trafficDelayMin: json['traffic_delay_min'] as int? ?? 0,
        trafficLabel: json['traffic_label'] as String? ?? 'Smooth Flow',
        routeTitle: json['route_title'] as String?,
        runsDaily: json['runs_daily'] as bool? ?? true,
        operatingDays: (json['operating_days'] as List<dynamic>? ?? ['Daily'])
            .map((e) => e as String)
            .toList(),
        departureTimeIst: json['departure_time_ist'] as String? ?? '',
        arrivalTimeIst: json['arrival_time_ist'] as String? ?? '',
        nextDeparturesIst:
            (json['next_departures_ist'] as List<dynamic>? ?? [])
                .map((e) => e as String)
                .toList(),
        isPast: json['is_past'] as bool? ?? false,
        minutesAgo: json['minutes_ago'] as int?,
        summaryLine: json['summary_line'] as String,
        legs: (json['legs'] as List<dynamic>)
            .map((e) => JourneyLeg.fromJson(e as Map<String, dynamic>))
            .toList(),
      );

  Map<String, dynamic> toJson() => {
        'option_id': optionId,
        'badge': badge,
        'total_duration_min': totalDurationMin,
        'total_walk_m': totalWalkM,
        'transfers': transfers,
        'next_bus_eta_min': nextBusEtaMin,
        'total_estimated_fare_inr': totalEstimatedFareInr,
        'fare_note': fareNote,
        'tracking_summary': trackingSummary,
        'traffic_level': trafficLevel,
        'traffic_delay_min': trafficDelayMin,
        'traffic_label': trafficLabel,
        'summary_line': summaryLine,
        'legs': legs.map((l) => l.toJson()).toList(),
      };
}

class MasterHub {
  final String stopId;
  final String operatorCode;
  final String name;
  final double lat;
  final double lng;
  final int walkingDistanceM;
  final int walkingDurationMin;
  final int routeCount;
  final List<String> sampleRoutes;

  const MasterHub({
    required this.stopId,
    required this.operatorCode,
    required this.name,
    required this.lat,
    required this.lng,
    required this.walkingDistanceM,
    required this.walkingDurationMin,
    required this.routeCount,
    this.sampleRoutes = const [],
  });

  factory MasterHub.fromJson(Map<String, dynamic> json) => MasterHub(
        stopId: json['stop_id'] as String,
        operatorCode: json['operator_code'] as String,
        name: json['name'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
        walkingDistanceM: json['walking_distance_m'] as int,
        walkingDurationMin: json['walking_duration_min'] as int,
        routeCount: json['route_count'] as int,
        sampleRoutes: (json['sample_routes'] as List<dynamic>? ?? [])
            .map((e) => e as String)
            .toList(),
      );
}

class JourneyPlanResult {
  final List<JourneyOption> options;
  final List<JourneyOption> oneWayOptions;
  final List<JourneyOption> upcomingOptions;
  final List<JourneyOption> masterOptions;
  final List<JourneyOption> pastOptions;
  final MasterHub? nearestMasterHub;
  final String? coverageNote;

  const JourneyPlanResult({
    required this.options,
    this.oneWayOptions = const [],
    this.upcomingOptions = const [],
    this.masterOptions = const [],
    this.pastOptions = const [],
    this.nearestMasterHub,
    this.coverageNote,
  });
}

class MasterHubRecovery {
  final List<MasterHub> hubs;
  final List<JourneyOption> onwardOptions;
  final String advice;

  const MasterHubRecovery({
    required this.hubs,
    required this.onwardOptions,
    required this.advice,
  });

  factory MasterHubRecovery.fromJson(Map<String, dynamic> json) =>
      MasterHubRecovery(
        hubs: (json['hubs'] as List<dynamic>? ?? [])
            .map((e) => MasterHub.fromJson(e as Map<String, dynamic>))
            .toList(),
        onwardOptions: (json['onward_options'] as List<dynamic>? ?? [])
            .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
            .toList(),
        advice: json['advice'] as String? ?? '',
      );
}

class RouteTimelineStop {
  final String stopId;
  final String name;
  final int sequence;
  final int offsetMinutes;
  final double lat;
  final double lng;

  const RouteTimelineStop({
    required this.stopId,
    required this.name,
    required this.sequence,
    required this.offsetMinutes,
    this.lat = 0.0,
    this.lng = 0.0,
  });

  factory RouteTimelineStop.fromJson(Map<String, dynamic> json) =>
      RouteTimelineStop(
        stopId: json['stop_id'] as String,
        name: json['name'] as String,
        sequence: json['sequence'] as int,
        offsetMinutes: json['offset_minutes'] as int,
        lat: (json['lat'] as num?)?.toDouble() ?? 0.0,
        lng: (json['lng'] as num?)?.toDouble() ?? 0.0,
      );
}

class RouteDeparture24h {
  final String time24h;
  final String period;
  final bool isNextUpcoming;

  const RouteDeparture24h({
    required this.time24h,
    required this.period,
    required this.isNextUpcoming,
  });

  factory RouteDeparture24h.fromJson(Map<String, dynamic> json) =>
      RouteDeparture24h(
        time24h: json['time_24h'] as String,
        period: json['period'] as String,
        isNextUpcoming: json['is_next_upcoming'] as bool? ?? false,
      );
}

class RouteSchedule {
  final String routeId;
  final String operatorCode;
  final String routeNumber;
  final String routeName;
  final String directionName;
  final bool runsDaily;
  final List<String> operatingDays;
  final int frequencyMin;
  final String firstBusTime;
  final String lastBusTime;
  final int estimatedFullFareInr;
  final String fareNote;
  final String? selectedStopName;
  final List<RouteTimelineStop> stops;
  final List<RouteDeparture24h> departures24h;

  const RouteSchedule({
    required this.routeId,
    required this.operatorCode,
    required this.routeNumber,
    required this.routeName,
    required this.directionName,
    required this.runsDaily,
    required this.operatingDays,
    required this.frequencyMin,
    required this.firstBusTime,
    required this.lastBusTime,
    required this.estimatedFullFareInr,
    required this.fareNote,
    this.selectedStopName,
    required this.stops,
    required this.departures24h,
  });

  factory RouteSchedule.fromJson(Map<String, dynamic> json) => RouteSchedule(
        routeId: json['route_id'] as String,
        operatorCode: json['operator_code'] as String,
        routeNumber: json['route_number'] as String,
        routeName: json['route_name'] as String,
        directionName: json['direction_name'] as String,
        runsDaily: json['runs_daily'] as bool? ?? true,
        operatingDays: (json['operating_days'] as List<dynamic>? ?? [])
            .map((e) => e as String)
            .toList(),
        frequencyMin: json['frequency_min'] as int,
        firstBusTime: json['first_bus_time'] as String,
        lastBusTime: json['last_bus_time'] as String,
        estimatedFullFareInr: json['estimated_full_fare_inr'] as int? ?? 10,
        fareNote: json['fare_note'] as String? ?? '',
        selectedStopName: json['selected_stop_name'] as String?,
        stops: (json['stops'] as List<dynamic>? ?? [])
            .map((e) => RouteTimelineStop.fromJson(e as Map<String, dynamic>))
            .toList(),
        departures24h: (json['departures_24h'] as List<dynamic>? ?? [])
            .map((e) => RouteDeparture24h.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class AssistantExplanation {
  final String summary;
  final List<String> steps;
  final String groundedOnTrackingSource;

  const AssistantExplanation({
    required this.summary,
    required this.steps,
    required this.groundedOnTrackingSource,
  });

  factory AssistantExplanation.fromJson(Map<String, dynamic> json) =>
      AssistantExplanation(
        summary: json['summary'] as String,
        steps: (json['steps'] as List<dynamic>)
            .map((e) => e as String)
            .toList(),
        groundedOnTrackingSource:
            json['grounded_on_tracking_source'] as String,
      );
}

class SavedPlace {
  final String id;
  final String label;
  final String placeName;
  final double lat;
  final double lng;

  const SavedPlace({
    required this.id,
    required this.label,
    required this.placeName,
    required this.lat,
    required this.lng,
  });

  factory SavedPlace.fromJson(Map<String, dynamic> json) => SavedPlace(
        id: json['id'] as String,
        label: json['label'] as String,
        placeName: json['place_name'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
      );
}

class RailRouteCatalogItem {
  final String routeId;
  final String operatorCode;
  final String routeNumber;
  final String routeName;
  final String directionName;
  final String originStopId;
  final String originStopName;
  final String destinationStopName;
  final int stopsCount;
  final bool runsDaily;
  final List<String> operatingDays;
  final int frequencyMin;
  final String nextDepartureIst;
  final String lastPastDepartureIst;
  final int etaMinutes;
  final int durationMin;
  final int estimatedFullFareInr;
  final String fareNote;
  final List<String> sampleStops;

  const RailRouteCatalogItem({
    required this.routeId,
    required this.operatorCode,
    required this.routeNumber,
    required this.routeName,
    required this.directionName,
    required this.originStopId,
    required this.originStopName,
    required this.destinationStopName,
    required this.stopsCount,
    this.runsDaily = true,
    this.operatingDays = const ['Daily'],
    this.frequencyMin = 30,
    this.nextDepartureIst = '',
    this.lastPastDepartureIst = '',
    this.etaMinutes = 15,
    this.durationMin = 60,
    this.estimatedFullFareInr = 10,
    this.fareNote = '',
    this.sampleStops = const [],
  });

  factory RailRouteCatalogItem.fromJson(Map<String, dynamic> json) =>
      RailRouteCatalogItem(
        routeId: json['route_id'] as String,
        operatorCode: json['operator_code'] as String,
        routeNumber: json['route_number'] as String,
        routeName: json['route_name'] as String,
        directionName: json['direction_name'] as String,
        originStopId: json['origin_stop_id'] as String,
        originStopName: json['origin_stop_name'] as String,
        destinationStopName: json['destination_stop_name'] as String,
        stopsCount: json['stops_count'] as int? ?? 2,
        runsDaily: json['runs_daily'] as bool? ?? true,
        operatingDays: (json['operating_days'] as List<dynamic>? ?? ['Daily'])
            .map((e) => e as String)
            .toList(),
        frequencyMin: json['frequency_min'] as int? ?? 30,
        nextDepartureIst: json['next_departure_ist'] as String? ?? '',
        lastPastDepartureIst:
            json['last_past_departure_ist'] as String? ?? '',
        etaMinutes: json['eta_minutes'] as int? ?? 15,
        durationMin: json['duration_min'] as int? ?? 60,
        estimatedFullFareInr: json['estimated_full_fare_inr'] as int? ?? 10,
        fareNote: json['fare_note'] as String? ?? '',
        sampleStops: (json['sample_stops'] as List<dynamic>? ?? [])
            .map((e) => e as String)
            .toList(),
      );
}

class RailStationItem {
  final String stopId;
  final String operatorCode;
  final String name;
  final double lat;
  final double lng;
  final int routeCount;
  final List<String> sampleRoutes;

  const RailStationItem({
    required this.stopId,
    required this.operatorCode,
    required this.name,
    required this.lat,
    required this.lng,
    this.routeCount = 0,
    this.sampleRoutes = const [],
  });

  factory RailStationItem.fromJson(Map<String, dynamic> json) =>
      RailStationItem(
        stopId: json['stop_id'] as String,
        operatorCode: json['operator_code'] as String,
        name: json['name'] as String,
        lat: (json['lat'] as num).toDouble(),
        lng: (json['lng'] as num).toDouble(),
        routeCount: json['route_count'] as int? ?? 0,
        sampleRoutes: (json['sample_routes'] as List<dynamic>? ?? [])
            .map((e) => e as String)
            .toList(),
      );
}

class RailDirectoryResult {
  final String query;
  final String mode;
  final List<RailRouteCatalogItem> routes;
  final List<RailStationItem> stations;

  const RailDirectoryResult({
    required this.query,
    required this.mode,
    required this.routes,
    required this.stations,
  });

  factory RailDirectoryResult.fromJson(Map<String, dynamic> json) =>
      RailDirectoryResult(
        query: json['query'] as String? ?? '',
        mode: json['mode'] as String? ?? 'train',
        routes: (json['routes'] as List<dynamic>? ?? [])
            .map((e) =>
                RailRouteCatalogItem.fromJson(e as Map<String, dynamic>))
            .toList(),
        stations: (json['stations'] as List<dynamic>? ?? [])
            .map((e) => RailStationItem.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}

class CatchVehicleMatch {
  final String routeId;
  final String operatorCode;
  final String routeNumber;
  final String routeName;
  final String directionName;
  final String caughtStopId;
  final String caughtStopName;
  final int caughtStopIndex;
  final int? caughtDistanceM;
  final String currentStopName;
  final String nextStopName;
  final int etaToNextMin;
  final double speedKmh;
  final int progressPercent;
  final String trackingMode;
  final double currentLat;
  final double currentLng;
  final String reachedAtIst;
  final bool servesDestination;
  final JourneyOption? directOption;
  final List<JourneyOption> midRouteTransfers;

  const CatchVehicleMatch({
    required this.routeId,
    required this.operatorCode,
    required this.routeNumber,
    required this.routeName,
    required this.directionName,
    required this.caughtStopId,
    required this.caughtStopName,
    required this.caughtStopIndex,
    this.caughtDistanceM,
    required this.currentStopName,
    required this.nextStopName,
    required this.etaToNextMin,
    required this.speedKmh,
    required this.progressPercent,
    required this.trackingMode,
    required this.currentLat,
    required this.currentLng,
    this.reachedAtIst = '',
    this.servesDestination = false,
    this.directOption,
    this.midRouteTransfers = const [],
  });

  factory CatchVehicleMatch.fromJson(Map<String, dynamic> json) =>
      CatchVehicleMatch(
        routeId: json['route_id'] as String,
        operatorCode: json['operator_code'] as String,
        routeNumber: json['route_number'] as String,
        routeName: json['route_name'] as String,
        directionName: json['direction_name'] as String? ?? '',
        caughtStopId: json['caught_stop_id'] as String,
        caughtStopName: json['caught_stop_name'] as String,
        caughtStopIndex: json['caught_stop_index'] as int? ?? 0,
        caughtDistanceM: json['caught_distance_m'] as int?,
        currentStopName: json['current_stop_name'] as String? ?? '',
        nextStopName: json['next_stop_name'] as String? ?? '',
        etaToNextMin: json['eta_to_next_min'] as int? ?? 2,
        speedKmh: (json['speed_kmh'] as num?)?.toDouble() ?? 20.0,
        progressPercent: json['progress_percent'] as int? ?? 0,
        trackingMode: json['tracking_mode'] as String? ?? 'scheduled',
        currentLat: (json['current_lat'] as num).toDouble(),
        currentLng: (json['current_lng'] as num).toDouble(),
        reachedAtIst: json['reached_at_ist'] as String? ?? '',
        servesDestination: json['serves_destination'] as bool? ?? false,
        directOption: json['direct_option'] != null
            ? JourneyOption.fromJson(
                json['direct_option'] as Map<String, dynamic>)
            : null,
        midRouteTransfers: (json['mid_route_transfers'] as List<dynamic>? ?? [])
            .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
            .toList(),
      );
}
