import 'package:dio/dio.dart';
import 'package:latlong2/latlong.dart' as ll;
import 'package:tracker/shared/models/transit_models.dart';

/// Fetches street-following bus paths and walking footpaths from OpenStreetMap OSRM.
/// Falls back cleanly to straight segments if the network is unavailable.
class OsrmRoutingService {
  static final Dio _dio = Dio(
    BaseOptions(
      baseUrl: 'https://router.project-osrm.org/route/v1',
      connectTimeout: const Duration(seconds: 3),
      receiveTimeout: const Duration(seconds: 4),
    ),
  );

  static final Map<String, List<ll.LatLng>> _cache = {};

  static Future<List<ll.LatLng>> fetchWalkingPath({
    required double fromLat,
    required double fromLng,
    required double toLat,
    required double toLng,
  }) async {
    final fallback = [ll.LatLng(fromLat, fromLng), ll.LatLng(toLat, toLng)];
    final key =
        'walk:${fromLat.toStringAsFixed(4)},${fromLng.toStringAsFixed(4)}->${toLat.toStringAsFixed(4)},${toLng.toStringAsFixed(4)}';
    final hit = _cache[key];
    if (hit != null) return hit;

    try {
      final path =
          '/foot/${fromLng.toStringAsFixed(5)},${fromLat.toStringAsFixed(5)};${toLng.toStringAsFixed(5)},${toLat.toStringAsFixed(5)}';
      final resp = await _dio.get<Map<String, dynamic>>(
        path,
        queryParameters: const {
          'overview': 'full',
          'geometries': 'geojson',
        },
      );
      final pts = _extractGeoJsonPoints(resp.data);
      if (pts.length >= 2) {
        _remember(key, pts);
        return pts;
      }
    } catch (_) {}
    return fallback;
  }

  static Future<List<ll.LatLng>> fetchBusRoadPath(
    List<StopBrief> stops,
  ) async {
    if (stops.length < 2) return const [];
    final sampled = _downsampleStops(stops, maxPoints: 20);
    final first = sampled.first;
    final last = sampled.last;
    final key =
        'bus:${stops.length}:${first.stopId}:${last.stopId}';
    final hit = _cache[key];
    if (hit != null) return hit;

    try {
      final coords = sampled
          .map((s) =>
              '${s.lng.toStringAsFixed(5)},${s.lat.toStringAsFixed(5)}')
          .join(';');
      final resp = await _dio.get<Map<String, dynamic>>(
        '/driving/$coords',
        queryParameters: const {
          'overview': 'simplified',
          'geometries': 'geojson',
        },
      );
      final pts = _extractGeoJsonPoints(resp.data);
      if (pts.length >= 2) {
        _remember(key, pts);
        return pts;
      }
    } catch (_) {}
    return [for (final s in stops) ll.LatLng(s.lat, s.lng)];
  }

  static List<StopBrief> _downsampleStops(
    List<StopBrief> stops, {
    int maxPoints = 20,
  }) {
    if (stops.length <= maxPoints) return stops;
    final out = <StopBrief>[stops.first];
    final step = (stops.length - 1) / (maxPoints - 1);
    for (int i = 1; i < maxPoints - 1; i++) {
      out.add(stops[(i * step).round()]);
    }
    out.add(stops.last);
    return out;
  }

  static List<ll.LatLng> _extractGeoJsonPoints(Map<String, dynamic>? data) {
    final routes = data?['routes'] as List<dynamic>?;
    if (routes == null || routes.isEmpty) return const [];
    final geom = (routes.first as Map<String, dynamic>)['geometry']
        as Map<String, dynamic>?;
    final rawCoords = geom?['coordinates'] as List<dynamic>?;
    if (rawCoords == null) return const [];
    final pts = <ll.LatLng>[];
    for (final c in rawCoords) {
      if (c is List && c.length >= 2) {
        final lng = (c[0] as num).toDouble();
        final lat = (c[1] as num).toDouble();
        pts.add(ll.LatLng(lat, lng));
      }
    }
    return pts;
  }

  static void _remember(String key, List<ll.LatLng> pts) {
    if (_cache.length >= 40) {
      _cache.remove(_cache.keys.first);
    }
    _cache[key] = pts;
  }
}
