import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:tracker/core/config/app_config.dart';
import 'package:tracker/shared/models/transit_models.dart';

class TrackerApiClient {
  final Dio _dio;

  TrackerApiClient({Dio? dio})
      : _dio = dio ??
            Dio(
              BaseOptions(
                baseUrl: AppConfig.runtimeApiBaseUrl,
                connectTimeout: const Duration(seconds: 15),
                receiveTimeout: const Duration(seconds: 35),
                headers: const {'Content-Type': 'application/json'},
              ),
            );

  String get currentBaseUrl => _dio.options.baseUrl;

  void updateBaseUrl(String newUrl) {
    var normalized = newUrl.trim();
    if (normalized.endsWith('/')) {
      normalized = normalized.substring(0, normalized.length - 1);
    }
    if (!normalized.endsWith('/api/v1')) {
      normalized = '$normalized/api/v1';
    }
    AppConfig.runtimeApiBaseUrl = normalized;
    _dio.options.baseUrl = normalized;
  }

  Future<Map<String, dynamic>> fetchHealth() async {
    final rootBase =
        _dio.options.baseUrl.replaceFirst(RegExp(r'/api/v1/?$'), '');
    final res = await _dio.get<Map<String, dynamic>>('$rootBase/health');
    return res.data ?? <String, dynamic>{};
  }

  Future<List<NearbyStop>> fetchNearbyStops({
    required double lat,
    required double lng,
    int radiusM = 900,
    int limit = 15,
    String mode = 'all',
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/stops/nearby',
      queryParameters: {
        'lat': lat,
        'lng': lng,
        'radius_m': radiusM,
        'limit': limit,
        'mode': mode,
      },
    );
    final stops = res.data?['stops'] as List<dynamic>? ?? [];
    return stops
        .map((e) => NearbyStop.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<StopArrivalsBoard> fetchStopArrivals(
    String stopId, {
    double? destLat,
    double? destLng,
    String? destStopId,
    String? destName,
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/stops/$stopId/arrivals',
      queryParameters: {
        if (destLat != null) 'dest_lat': destLat,
        if (destLng != null) 'dest_lng': destLng,
        if (destStopId != null && destStopId.isNotEmpty)
          'dest_stop_id': destStopId,
        if (destName != null && destName.isNotEmpty) 'dest_name': destName,
      },
    );
    return StopArrivalsBoard.fromJson(res.data!);
  }

  Future<List<LocationResult>> searchLocations({
    required String query,
    double? lat,
    double? lng,
    String? mode,
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/locations/search',
      queryParameters: {
        'q': query,
        if (lat != null) 'lat': lat,
        if (lng != null) 'lng': lng,
        if (mode != null && mode.isNotEmpty) 'mode': mode,
      },
    );
    final items = res.data?['results'] as List<dynamic>? ?? [];
    return items
        .map((e) => LocationResult.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<LocationResult?> reverseGeocode({
    required double lat,
    required double lng,
  }) async {
    try {
      final res = await _dio.get<Map<String, dynamic>>(
        '/locations/reverse',
        queryParameters: {'lat': lat, 'lng': lng},
      );
      if (res.data == null) return null;
      return LocationResult.fromJson(res.data!);
    } catch (_) {
      return null;
    }
  }

  Future<JourneyPlanResult> planJourneys({
    required double originLat,
    required double originLng,
    required double destLat,
    required double destLng,
    required String destName,
    List<String>? operatorCodes,
    String travelMode = 'all',
  }) async {
    final res = await _dio.post<Map<String, dynamic>>(
      '/journeys/plan',
      data: {
        'origin': {'lat': originLat, 'lng': originLng},
        'destination': {
          'lat': destLat,
          'lng': destLng,
          'name': destName,
        },
        'max_walk_m': 1400,
        'limit': 60,
        'travel_mode': travelMode,
        if (operatorCodes != null && operatorCodes.isNotEmpty)
          'operator_codes': operatorCodes,
      },
    );
    final data = res.data ?? <String, dynamic>{};
    final options = (data['options'] as List<dynamic>? ?? [])
        .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
        .toList();
    final oneWay = (data['one_way_options'] as List<dynamic>? ?? [])
        .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
        .toList();
    final upcoming = (data['upcoming_options'] as List<dynamic>? ?? [])
        .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
        .toList();
    final master = (data['master_options'] as List<dynamic>? ?? [])
        .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
        .toList();
    final past = (data['past_options'] as List<dynamic>? ?? [])
        .map((e) => JourneyOption.fromJson(e as Map<String, dynamic>))
        .toList();
    final hubJson = data['nearest_master_hub'] as Map<String, dynamic>?;
    return JourneyPlanResult(
      options: options,
      oneWayOptions: oneWay,
      upcomingOptions: upcoming.isNotEmpty ? upcoming : oneWay,
      masterOptions: master,
      pastOptions: past,
      nearestMasterHub: hubJson != null ? MasterHub.fromJson(hubJson) : null,
      coverageNote: data['coverage_note'] as String?,
    );
  }

  Future<RouteSchedule> fetchRouteSchedule(String routeId,
      {String? stopId}) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/routes/$routeId/schedule',
      queryParameters: {if (stopId != null) 'stop_id': stopId},
    );
    return RouteSchedule.fromJson(res.data!);
  }

  Future<RailDirectoryResult> searchRailDirectory({
    String query = '',
    String mode = 'train',
    String? operatorCode,
    int limit = 150,
  }) async {
    return _searchDirectory(
      '/rail/search',
      query: query,
      mode: mode,
      operatorCode: operatorCode,
      limit: limit,
    );
  }

  Future<RailDirectoryResult> searchBusDirectory({
    String query = '',
    String mode = 'bus',
    String? operatorCode,
    int limit = 160,
  }) async {
    return _searchDirectory(
      '/buses/search',
      query: query,
      mode: mode,
      operatorCode: operatorCode,
      limit: limit,
    );
  }

  Future<RailDirectoryResult> _searchDirectory(
    String path, {
    required String query,
    required String mode,
    String? operatorCode,
    required int limit,
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      path,
      queryParameters: {
        'q': query,
        'mode': mode,
        'limit': limit,
        if (operatorCode != null && operatorCode.isNotEmpty)
          'operator_code': operatorCode,
      },
    );
    return RailDirectoryResult.fromJson(res.data ?? const {});
  }

  Future<MasterHubRecovery> fetchMasterHubRecovery({
    required double lat,
    required double lng,
    double? destLat,
    double? destLng,
    String? destName,
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/hubs/master',
      queryParameters: {
        'lat': lat,
        'lng': lng,
        if (destLat != null) 'dest_lat': destLat,
        if (destLng != null) 'dest_lng': destLng,
        if (destName != null) 'dest_name': destName,
      },
    );
    return MasterHubRecovery.fromJson(res.data!);
  }

  Future<void> sendVehicleTelemetry({
    required String routeId,
    required double lat,
    required double lng,
    required double speedKmh,
    String vehicleNumber = 'ONBOARD-LIVE',
  }) async {
    await _dio.post<Map<String, dynamic>>(
      '/vehicles/telemetry',
      data: {
        'route_id': routeId,
        'lat': lat,
        'lng': lng,
        'speed_kmh': speedKmh,
        'vehicle_number': vehicleNumber,
      },
    );
  }

  Future<Map<String, dynamic>> fetchRouteLiveVehicles(String routeId) async {
    final res = await _dio.get<Map<String, dynamic>>('/routes/$routeId/live');
    return res.data ?? <String, dynamic>{};
  }

  Future<List<CatchVehicleMatch>> catchDetectVehicle({
    required String query,
    double? lat,
    double? lng,
    double? destLat,
    double? destLng,
    String? destName,
  }) async {
    final res = await _dio.get<Map<String, dynamic>>(
      '/vehicles/catch-detect',
      queryParameters: {
        'q': query,
        if (lat != null) 'lat': lat,
        if (lng != null) 'lng': lng,
        if (destLat != null) 'dest_lat': destLat,
        if (destLng != null) 'dest_lng': destLng,
        if (destName != null && destName.isNotEmpty) 'dest_name': destName,
      },
    );
    final items = res.data?['matches'] as List<dynamic>? ?? [];
    return items
        .map((e) => CatchVehicleMatch.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<AssistantExplanation> explainJourney({
    required JourneyOption option,
    String query = 'Which bus should I catch?',
    String language = 'en',
  }) async {
    final res = await _dio.post<Map<String, dynamic>>(
      '/assistant/explain',
      data: {
        'query': query,
        'journey_option': option.toJson(),
        'language': language,
      },
    );
    return AssistantExplanation.fromJson(res.data!);
  }

  Future<List<SavedPlace>> fetchSavedPlaces() async {
    final res = await _dio.get<List<dynamic>>('/users/me/saved-places');
    return (res.data ?? [])
        .map((e) => SavedPlace.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<SavedPlace> createSavedPlace({
    required String label,
    required String placeName,
    required double lat,
    required double lng,
  }) async {
    final res = await _dio.post<Map<String, dynamic>>(
      '/users/me/saved-places',
      data: {
        'label': label,
        'place_name': placeName,
        'lat': lat,
        'lng': lng,
      },
    );
    return SavedPlace.fromJson(res.data!);
  }

  Future<void> deleteSavedPlace(String placeId) async {
    await _dio.delete('/users/me/saved-places/$placeId');
  }
}

final apiClientProvider = Provider<TrackerApiClient>((ref) {
  return TrackerApiClient();
});
