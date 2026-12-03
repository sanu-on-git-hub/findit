class AppConfig {
  static const String appName = 'Findit';
  static const String tagline = 'Bus, Train, Metro & Monorail — Findit fast.';

  /// Override at build time with:
  /// flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000/api/v1',
  );

  /// Can be updated at runtime from the phone if PC hotspot IP changes.
  static String runtimeApiBaseUrl = apiBaseUrl;
}
