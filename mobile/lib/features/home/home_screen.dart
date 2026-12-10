import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/features/live_tracking/catch_ride_sheet.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/map_pin_picker.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';
import 'package:tracker/shared/widgets/transit_radar_map.dart';
import 'package:tracker/shared/widgets/travel_mode_sheet.dart';

class NearbyStopsQuery {
  final LatLngPoint point;
  final String mode;

  const NearbyStopsQuery({required this.point, required this.mode});

  int get _latBucket => (point.lat * 400).round();
  int get _lngBucket => (point.lng * 400).round();

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is NearbyStopsQuery &&
          runtimeType == other.runtimeType &&
          _latBucket == other._latBucket &&
          _lngBucket == other._lngBucket &&
          mode == other.mode;

  @override
  int get hashCode => Object.hash(_latBucket, _lngBucket, mode);
}

final homeNearbyStopsProvider =
    FutureProvider.family<List<NearbyStop>, NearbyStopsQuery>((ref, q) async {
  final api = ref.watch(apiClientProvider);
  return api.fetchNearbyStops(
    lat: q.point.lat,
    lng: q.point.lng,
    radiusM: q.mode == 'all' ? 2000 : 3500,
    limit: 12,
    mode: q.mode,
  );
});

final backendHealthProvider = FutureProvider<Map<String, dynamic>>((ref) async {
  final api = ref.watch(apiClientProvider);
  return api.fetchHealth();
});

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen>
    with WidgetsBindingObserver {
  bool _modePromptOpen = false;
  bool _hasAutoPromptedMode = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    Future.microtask(
      () => ref.read(currentLocationProvider.notifier).detectOnStartup(),
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && mounted) {
      ref.read(currentLocationProvider.notifier).refreshOnResume();
    }
  }

  Future<void> _showTravelModePrompt(
      BuildContext context, String locationLabel) async {
    if (_modePromptOpen || !mounted) return;
    if (ModalRoute.of(context)?.isCurrent != true) return;
    _modePromptOpen = true;
    try {
      await showTravelModePickerSheet(
        context,
        ref,
        locationLabel: locationLabel,
      );
    } finally {
      _modePromptOpen = false;
    }
  }

  void _showAreaSwitcher(BuildContext context) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => SafeArea(
        child: DraggableScrollableSheet(
          expand: false,
          initialChildSize: 0.65,
          minChildSize: 0.4,
          maxChildSize: 0.9,
          builder: (_, scrollController) => ListView(
            controller: scrollController,
            padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
            children: [
              const Text(
                'Choose starting area',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 6),
              const Text(
                'Use your live GPS or search any exact street, stop, or city across India.',
                style: TextStyle(color: AppColors.textSecondary, fontSize: 13.5),
              ),
              const SizedBox(height: 12),
              ListTile(
                leading: const CircleAvatar(
                  backgroundColor: AppColors.liveGreenBg,
                  child: Icon(Icons.my_location_rounded,
                      color: AppColors.liveGreen),
                ),
                title: const Text('Detect my GPS location'),
                subtitle: const Text('Fetch fresh coordinates from browser/device'),
                onTap: () {
                  Navigator.pop(ctx);
                  ref
                      .read(currentLocationProvider.notifier)
                      .detectCurrentLocation();
                },
              ),
              ListTile(
                leading: const CircleAvatar(
                  backgroundColor: AppColors.primarySoft,
                  child: Icon(Icons.search_rounded, color: AppColors.primary),
                ),
                title: const Text('Search any stop, area, or pin'),
                subtitle: const Text('Recommended if PC Wi-Fi location drifts'),
                onTap: () {
                  Navigator.pop(ctx);
                  context.push(
                    '/search',
                    extra: {
                      'isSelectingOrigin': true,
                      'returnToCaller': true,
                    },
                  );
                },
              ),
              ListTile(
                leading: const CircleAvatar(
                  backgroundColor: AppColors.primarySoft,
                  child: Icon(Icons.pin_drop_rounded,
                      color: AppColors.primaryDark),
                ),
                title: const Text('Drop a pin on Street Map'),
                subtitle:
                    const Text('Tap or move map to set exact gate or stop'),
                onTap: () async {
                  final current = ref.read(currentLocationProvider).valueOrNull ??
                      MumbaiPresetLocation.andheriEast;
                  Navigator.pop(ctx);
                  final picked = await showMapPinPicker(
                    context,
                    apiClient: ref.read(apiClientProvider),
                    initialLat: current.lat,
                    initialLng: current.lng,
                    title: 'Pick Starting Spot on Map',
                  );
                  if (picked != null && mounted) {
                    ref.read(currentLocationProvider.notifier).selectPreset(
                          LatLngPoint(
                            lat: picked.lat,
                            lng: picked.lng,
                            label: picked.name,
                          ),
                        );
                  }
                },
              ),
              const Divider(),
              for (final preset in MumbaiPresetLocation.presets)
                ListTile(
                  leading: const Icon(Icons.location_city_rounded,
                      color: AppColors.navy),
                  title: Text(preset.label),
                  onTap: () {
                    Navigator.pop(ctx);
                    ref
                        .read(currentLocationProvider.notifier)
                        .selectPreset(preset);
                  },
                ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final locationState = ref.watch(currentLocationProvider);
    final travelMode = ref.watch(preferredTravelModeProvider);
    final healthState = ref.watch(backendHealthProvider);
    final isLocating = locationState.isLoading;
    final activePoint =
        locationState.valueOrNull ?? MumbaiPresetLocation.andheriEast;
    final nearbyQuery = NearbyStopsQuery(
      point: activePoint,
      mode: travelMode.apiValue,
    );
    final nearbyAsync = isLocating
        ? const AsyncValue<List<NearbyStop>>.loading()
        : ref.watch(homeNearbyStopsProvider(nearbyQuery));

    ref.listen<int>(locationModePromptTickProvider, (prev, next) {
      if (next > (prev ?? 0) && !_hasAutoPromptedMode) {
        _hasAutoPromptedMode = true;
        final label = ref.read(currentLocationProvider).valueOrNull?.label ??
            activePoint.label;
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) {
            _showTravelModePrompt(context, label);
          }
        });
      }
    });

    return Scaffold(
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () async {
            await ref
                .read(currentLocationProvider.notifier)
                .detectCurrentLocation();
            ref.invalidate(homeNearbyStopsProvider(nearbyQuery));
          },
          child: ListView(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 28),
            children: [
              // Top bar with refined brand mark & location selector
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      gradient: const LinearGradient(
                        colors: [AppColors.navy, AppColors.navySoft],
                        begin: Alignment.topLeft,
                        end: Alignment.bottomRight,
                      ),
                      borderRadius: BorderRadius.circular(13),
                      boxShadow: const [
                        BoxShadow(
                          color: Color(0x1A0F172A),
                          blurRadius: 8,
                          offset: Offset(0, 3),
                        ),
                      ],
                    ),
                    child: const Icon(Icons.commute_rounded,
                        color: Colors.white, size: 21),
                  ),
                  const SizedBox(width: 11),
                  const Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Findit',
                        style: TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.w900,
                          letterSpacing: -0.3,
                          color: AppColors.textPrimary,
                        ),
                      ),
                      Text(
                        'All-India Live Bus & Rail',
                        style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w600,
                          color: AppColors.textSecondary,
                        ),
                      ),
                    ],
                  ),
                  const Spacer(),
                  ActionChip(
                    avatar: isLocating
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : Icon(
                            activePoint.isApproximate ||
                                    activePoint.statusMessage != null
                                ? Icons.location_searching_rounded
                                : Icons.near_me_rounded,
                            size: 15,
                            color: activePoint.isApproximate ||
                                    activePoint.statusMessage != null
                                ? AppColors.scheduledAmber
                                : AppColors.liveGreen,
                          ),
                    label: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 138),
                      child: Text(
                        isLocating ? 'Locating...' : activePoint.label,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                            fontSize: 12, fontWeight: FontWeight.w700),
                      ),
                    ),
                    onPressed: () => _showAreaSwitcher(context),
                  ),
                ],
              ),
              if (activePoint.statusMessage != null) ...[
                const SizedBox(height: 12),
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: AppColors.scheduledAmberBg,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: AppColors.scheduledAmber.withValues(alpha: 0.45),
                    ),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Icon(Icons.gps_not_fixed_rounded,
                              size: 18, color: AppColors.scheduledAmber),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              activePoint.statusMessage!,
                              style: const TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                                color: AppColors.textPrimary,
                                height: 1.35,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          TextButton.icon(
                            onPressed: isLocating
                                ? null
                                : () => ref
                                    .read(currentLocationProvider.notifier)
                                    .detectCurrentLocation(),
                            icon: const Icon(Icons.refresh_rounded, size: 16),
                            label: const Text('Retry GPS'),
                            style: TextButton.styleFrom(
                              visualDensity: VisualDensity.compact,
                            ),
                          ),
                          const SizedBox(width: 8),
                          FilledButton.tonalIcon(
                            onPressed: () => context.push(
                              '/search',
                              extra: {
                                'isSelectingOrigin': true,
                                'returnToCaller': true,
                              },
                            ),
                            icon: const Icon(Icons.edit_location_alt_rounded,
                                size: 16),
                            label: const Text('Pick Exact Area'),
                            style: FilledButton.styleFrom(
                              visualDensity: VisualDensity.compact,
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 18),
              healthState.when(
                data: (h) {
                  final stopsCount = h['stops_loaded'] ?? 0;
                  final routesCount = h['routes_loaded'] ?? 0;
                  final source = (h['data_source'] ?? '').toString();
                  final isGtfs = source.startsWith('gtfs:');
                  return Container(
                    margin: const EdgeInsets.only(bottom: 12),
                    padding:
                        const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                    decoration: BoxDecoration(
                      color: AppColors.surface,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: AppColors.border),
                    ),
                    child: Row(
                      children: [
                        Container(
                          width: 8,
                          height: 8,
                          decoration: const BoxDecoration(
                            color: AppColors.liveGreen,
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            isGtfs
                                ? 'Live GTFS Active • $stopsCount stops & $routesCount routes'
                                : 'Pan-India Live Network • $stopsCount stops & $routesCount routes',
                            style: const TextStyle(
                              fontSize: 11.5,
                              fontWeight: FontWeight.w600,
                              color: AppColors.textSecondary,
                            ),
                          ),
                        ),
                      ],
                    ),
                  );
                },
                loading: () => const SizedBox.shrink(),
                error: (_, __) => const SizedBox.shrink(),
              ),

              // Hero destination card
              Container(
                padding: const EdgeInsets.all(18),
                decoration: BoxDecoration(
                  gradient: const LinearGradient(
                    colors: [AppColors.navy, AppColors.navySoft],
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                  ),
                  borderRadius: BorderRadius.circular(20),
                  boxShadow: const [
                    BoxShadow(
                      color: Color(0x220F172A),
                      blurRadius: 16,
                      offset: Offset(0, 6),
                    ),
                  ],
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Where are you headed?',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 20,
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.3,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      'Live bus, local, express train & metro departures across India.',
                      style: TextStyle(
                        color: Colors.white.withValues(alpha: 0.78),
                        fontSize: 13,
                        height: 1.35,
                      ),
                    ),
                    const SizedBox(height: 14),
                    Material(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(18),
                      child: Column(
                        children: [
                          InkWell(
                            borderRadius: const BorderRadius.vertical(
                                top: Radius.circular(18)),
                            onTap: () => context.push(
                              '/search',
                              extra: {
                                'isSelectingOrigin': true,
                                'returnToCaller': true,
                              },
                            ),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 14, vertical: 12),
                              child: Row(
                                children: [
                                  const Icon(Icons.my_location_rounded,
                                      color: AppColors.liveGreen, size: 20),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        const Text(
                                          'FROM (SOURCE)',
                                          style: TextStyle(
                                            fontSize: 10,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.textSecondary,
                                            letterSpacing: 0.4,
                                          ),
                                        ),
                                        Text(
                                          isLocating
                                              ? 'Detecting your location...'
                                              : activePoint.label,
                                          overflow: TextOverflow.ellipsis,
                                          style: const TextStyle(
                                            color: AppColors.textPrimary,
                                            fontSize: 14.5,
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                        if (!isLocating &&
                                            activePoint.isGps &&
                                            activePoint.accuracyM != null)
                                          Text(
                                            activePoint.isApproximate
                                                ? 'Wi-Fi/IP approx (±${activePoint.accuracyM! >= 1000 ? "${(activePoint.accuracyM! / 1000).toStringAsFixed(1)} km" : "${activePoint.accuracyM!.round()} m"} • ${activePoint.lat.toStringAsFixed(3)}, ${activePoint.lng.toStringAsFixed(3)})'
                                                : 'Detected GPS (±${activePoint.accuracyM!.round()} m • ${activePoint.lat.toStringAsFixed(3)}, ${activePoint.lng.toStringAsFixed(3)})',
                                            style: TextStyle(
                                              fontSize: 11,
                                              fontWeight: FontWeight.w600,
                                              color: activePoint.isApproximate
                                                  ? AppColors.scheduledAmber
                                                  : AppColors.liveGreen,
                                            ),
                                          ),
                                      ],
                                    ),
                                  ),
                                  const Text(
                                    'Change',
                                    style: TextStyle(
                                      color: AppColors.primaryDark,
                                      fontSize: 12.5,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                          const Divider(height: 1, indent: 44),
                          InkWell(
                            borderRadius: const BorderRadius.vertical(
                                bottom: Radius.circular(18)),
                            onTap: () => context.push('/search'),
                            child: const Padding(
                              padding: EdgeInsets.symmetric(
                                  horizontal: 14, vertical: 14),
                              child: Row(
                                children: [
                                  Icon(Icons.search_rounded,
                                      color: AppColors.primary, size: 22),
                                  SizedBox(width: 10),
                                  Expanded(
                                    child: Text(
                                      'To: Where do you want to go?',
                                      style: TextStyle(
                                        color: AppColors.textSecondary,
                                        fontSize: 15,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ),
                                  Icon(Icons.arrow_forward_rounded,
                                      color: AppColors.primary, size: 20),
                                ],
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
              Card(
                color: AppColors.primarySoft,
                child: ListTile(
                  leading: const CircleAvatar(
                    backgroundColor: AppColors.primary,
                    child: Icon(Icons.sensors_rounded,
                        color: Colors.white, size: 20),
                  ),
                  title: const Text(
                    'Already Inside a Bus or Train?',
                    style:
                        TextStyle(fontWeight: FontWeight.w800, fontSize: 14),
                  ),
                  subtitle: const Text(
                    'Enter bus/train no. to auto-detect trip & mid-route switches',
                    style: TextStyle(fontSize: 12),
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded,
                      color: AppColors.primaryDark),
                  onTap: () => showCatchRideSheet(context),
                ),
              ),
              const SizedBox(height: 12),
              if (travelMode.category == 'train') ...[
                Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: AppColors.border),
                    boxShadow: const [
                      BoxShadow(
                        color: Color(0x0A0F172A),
                        blurRadius: 10,
                        offset: Offset(0, 2),
                      ),
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.directions_railway_rounded,
                              size: 19, color: AppColors.navy),
                          const SizedBox(width: 7),
                          const Expanded(
                            child: Text(
                              'Findit Train Console (All India)',
                              style: TextStyle(
                                fontSize: 14.5,
                                fontWeight: FontWeight.w800,
                                color: AppColors.textPrimary,
                              ),
                            ),
                          ),
                          TextButton(
                            onPressed: () =>
                                context.push('/trains', extra: {'tab': 0}),
                            style: TextButton.styleFrom(
                              padding:
                                  const EdgeInsets.symmetric(horizontal: 8),
                              minimumSize: Size.zero,
                              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            ),
                            child: const Text('Open Full →',
                                style: TextStyle(fontSize: 12)),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          ActionChip(
                            avatar: const Icon(Icons.search_rounded, size: 16),
                            label: const Text('All Trains (No./Name)'),
                            onPressed: () =>
                                context.push('/trains', extra: {'tab': 0}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.departure_board_rounded,
                                size: 16),
                            label: const Text('All India Stations'),
                            onPressed: () =>
                                context.push('/trains', extra: {'tab': 1}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.alt_route_rounded,
                                size: 16),
                            label: const Text('A → B Express & Local'),
                            onPressed: () =>
                                context.push('/trains', extra: {'tab': 2}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.subway_rounded, size: 16),
                            label: const Text('Local / Metro / Mono'),
                            onPressed: () => context.push('/trains', extra: {
                              'tab': 0,
                              'operator': travelMode ==
                                      TravelPreferenceMode.metro
                                  ? 'METRO'
                                  : (travelMode == TravelPreferenceMode.mono
                                      ? 'MONO'
                                      : 'WR'),
                            }),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
              ],
              if (travelMode.category == 'bus') ...[
                Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(18),
                    border: Border.all(color: AppColors.border),
                    boxShadow: const [
                      BoxShadow(
                        color: Color(0x0A0F172A),
                        blurRadius: 10,
                        offset: Offset(0, 2),
                      ),
                    ],
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.directions_bus_rounded,
                              size: 19, color: AppColors.bestCrimson),
                          const SizedBox(width: 7),
                          const Expanded(
                            child: Text(
                              'Findit Bus Console (All India)',
                              style: TextStyle(
                                fontSize: 14.5,
                                fontWeight: FontWeight.w800,
                                color: AppColors.textPrimary,
                              ),
                            ),
                          ),
                          TextButton(
                            onPressed: () =>
                                context.push('/buses', extra: {'tab': 0}),
                            style: TextButton.styleFrom(
                              padding:
                                  const EdgeInsets.symmetric(horizontal: 8),
                              minimumSize: Size.zero,
                              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            ),
                            child: const Text('Open Full →',
                                style: TextStyle(fontSize: 12)),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          ActionChip(
                            avatar: const Icon(Icons.directions_bus_rounded,
                                size: 16),
                            label: const Text('All India Buses'),
                            onPressed: () =>
                                context.push('/buses', extra: {'tab': 0}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.store_mall_directory_rounded,
                                size: 16),
                            label: const Text('All India Bus Stands'),
                            onPressed: () =>
                                context.push('/buses', extra: {'tab': 1}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.alt_route_rounded,
                                size: 16),
                            label: const Text('A → B Express & City'),
                            onPressed: () =>
                                context.push('/buses', extra: {'tab': 2}),
                          ),
                          ActionChip(
                            avatar: const Icon(Icons.departure_board_rounded,
                                size: 16),
                            label: const Text('Stop Board (Missed Bus 1?)'),
                            onPressed: () => context.push('/nearby-stops'),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
              ],

              // Nearby bus stops section
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Text(
                    travelMode == TravelPreferenceMode.all
                        ? 'Nearest Bus, Train & Metro'
                        : 'Nearest ${travelMode.title} Stops',
                    style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: AppColors.textPrimary,
                    ),
                  ),
                  Row(
                    children: [
                      TextButton.icon(
                        onPressed: () => context.push('/hubs'),
                        icon: const Icon(Icons.hub_rounded, size: 16),
                        label: const Text('Junction (Hub)'),
                      ),
                      TextButton(
                        onPressed: () => context.push('/nearby-stops'),
                        child: const Text('See all'),
                      ),
                    ],
                  ),
                ],
              ),
              const SizedBox(height: 8),
              nearbyAsync.when(
                data: (stops) {
                  if (stops.isEmpty) {
                    return EmptyStateView(
                      icon: Icons.departure_board_rounded,
                      title: travelMode == TravelPreferenceMode.all
                          ? 'No transit stops within 2.0 km'
                          : 'No ${travelMode.shortLabel} stops within 3.5 km',
                      subtitle:
                          'Pull down to refresh GPS, expand search to 5 km, or search any city / bus stand.',
                      actionLabel: 'Browse wider radius (5 km)',
                      onAction: () => context.push('/nearby-stops'),
                    );
                  }
                  return Column(
                    children: [
                      TransitRadarMap.nearby(
                        centerLat: activePoint.lat,
                        centerLng: activePoint.lng,
                        centerLabel: activePoint.label,
                        nearbyStops: stops,
                        radiusM: travelMode == TravelPreferenceMode.all
                            ? 2000
                            : 3500,
                        onSelectStop: (stop) => context.push(
                          '/stops/${stop.stopId}/arrivals',
                          extra: stop.name,
                        ),
                      ),
                      const SizedBox(height: 12),
                      for (final stop in stops)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: Card(
                            child: InkWell(
                              borderRadius: BorderRadius.circular(18),
                              onTap: () => context.push(
                                '/stops/${stop.stopId}/arrivals',
                                extra: stop.name,
                              ),
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        OperatorBadge(
                                            operatorCode: stop.operatorCode),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Text(
                                            stop.name,
                                            style: const TextStyle(
                                              fontSize: 15,
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                        ),
                                        Text(
                                          '${stop.walkingDurationMin} min walk',
                                          style: const TextStyle(
                                            color: AppColors.navy,
                                            fontWeight: FontWeight.w700,
                                            fontSize: 12.5,
                                          ),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 8),
                                    Row(
                                      children: [
                                        Expanded(
                                          child: Text(
                                            '${stop.walkingDistanceM} m away • ${TransitModes.vehicleWord(stop.operatorCode)} stop',
                                            style: const TextStyle(
                                              fontSize: 12.5,
                                              color: AppColors.textSecondary,
                                            ),
                                          ),
                                        ),
                                        const Text(
                                          'Past & Upcoming Times →',
                                          style: TextStyle(
                                            fontSize: 11.5,
                                            fontWeight: FontWeight.w700,
                                            color: AppColors.primaryDark,
                                          ),
                                        ),
                                      ],
                                    ),
                                    if (stop.routes.isNotEmpty) ...[
                                      const SizedBox(height: 10),
                                      Wrap(
                                        spacing: 6,
                                        runSpacing: 6,
                                        children: [
                                          for (final route in stop.routes)
                                            InkWell(
                                              borderRadius:
                                                  BorderRadius.circular(8),
                                              onTap: () => context.push(
                                                '/routes/${route.routeId}/schedule',
                                                extra: {
                                                  'stopId': stop.stopId,
                                                  'routeNumber':
                                                      route.routeNumber,
                                                },
                                              ),
                                              child: Container(
                                                padding:
                                                    const EdgeInsets.symmetric(
                                                        horizontal: 9,
                                                        vertical: 4),
                                                decoration: BoxDecoration(
                                                  color: AppColors.background,
                                                  borderRadius:
                                                      BorderRadius.circular(8),
                                                  border: Border.all(
                                                      color: AppColors.border),
                                                ),
                                                child: Text(
                                                  route.routeNumber,
                                                  style: const TextStyle(
                                                    fontSize: 12,
                                                    fontWeight: FontWeight.w700,
                                                    color: AppColors.navy,
                                                  ),
                                                ),
                                              ),
                                            ),
                                        ],
                                      ),
                                    ],
                                  ],
                                ),
                              ),
                            ),
                          ),
                        ),
                    ],
                  );
                },
                loading: () => const Padding(
                  padding: EdgeInsets.symmetric(vertical: 28),
                  child: Center(child: CircularProgressIndicator()),
                ),
                error: (err, _) {
                  final api = ref.read(apiClientProvider);
                  return Column(
                    children: [
                      EmptyStateView(
                        icon: Icons.cloud_off_rounded,
                        title: 'Connecting to Findit server...',
                        subtitle:
                            'Trying: ${api.currentBaseUrl}\nFree cloud servers can take ~25s to wake up on first open.\nError: $err',
                        actionLabel: 'Retry now',
                        onAction: () {
                          ref.invalidate(backendHealthProvider);
                          ref.invalidate(homeNearbyStopsProvider(nearbyQuery));
                        },
                      ),
                      OutlinedButton.icon(
                        onPressed: () async {
                          final ctrl = TextEditingController(
                            text: api.currentBaseUrl,
                          );
                          final updated = await showDialog<String>(
                            context: context,
                            builder: (ctx) => AlertDialog(
                              title: const Text('Change Backend Server URL'),
                              content: TextField(
                                controller: ctrl,
                                decoration: const InputDecoration(
                                  labelText: 'Backend URL',
                                  hintText: 'http://172.23.43.243:8000/api/v1',
                                ),
                              ),
                              actions: [
                                TextButton(
                                  onPressed: () => Navigator.pop(ctx),
                                  child: const Text('Cancel'),
                                ),
                                ElevatedButton(
                                  onPressed: () =>
                                      Navigator.pop(ctx, ctrl.text),
                                  child: const Text('Save & Retry'),
                                ),
                              ],
                            ),
                          );
                          ctrl.dispose();
                          if (updated != null && updated.trim().isNotEmpty) {
                            api.updateBaseUrl(updated);
                            ref.invalidate(backendHealthProvider);
                            ref.invalidate(
                                homeNearbyStopsProvider(nearbyQuery));
                          }
                        },
                        icon: const Icon(Icons.settings_ethernet_rounded),
                        label: const Text('Change Server URL'),
                      ),
                    ],
                  );
                },
              ),
            ],
          ),
        ),
      ),
      bottomNavigationBar: TransitBottomDockBar(
        selectedMode: travelMode,
        onModeSelected: (mode) =>
            ref.read(preferredTravelModeProvider.notifier).state = mode,
      ),
    );
  }
}
