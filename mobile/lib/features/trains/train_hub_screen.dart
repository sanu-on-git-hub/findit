import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/operator_badge.dart';

class TrainHubScreen extends ConsumerStatefulWidget {
  final int initialTab;
  final String? initialOperator;
  final bool isBusMode;

  const TrainHubScreen({
    super.key,
    this.initialTab = 0,
    this.initialOperator,
    this.isBusMode = false,
  });

  @override
  ConsumerState<TrainHubScreen> createState() => _TrainHubScreenState();
}

class _TrainHubScreenState extends ConsumerState<TrainHubScreen>
    with SingleTickerProviderStateMixin {
  late TabController _tabs;
  final _searchCtrl = TextEditingController();
  Timer? _debounce;

  String _selectedOp = 'ALL'; // ALL | IR/WR/... or BEST/DTC/BMTC/MSRTC/GSRTC/...
  RailDirectoryResult? _dirResult;
  bool _loading = true;
  String? _error;

  LatLngPoint? _fromStation;
  LocationResult? _toStation;

  static const _corridorPresets = [
    (
      title: 'Mumbai Central → New Delhi',
      subtitle: 'Rajdhani • August Kranti • Paschim • Golden Temple',
      oLat: 18.9707,
      oLng: 72.8195,
      oLabel: 'Mumbai Central Express',
      dLat: 28.6429,
      dLng: 77.2191,
      dName: 'New Delhi',
    ),
    (
      title: 'CSMT Mumbai → New Delhi',
      subtitle: '22221 Nizamuddin Rajdhani • Punjab Mail',
      oLat: 18.9398,
      oLng: 72.8355,
      oLabel: 'CSMT Express',
      dLat: 28.6429,
      dLng: 77.2191,
      dName: 'New Delhi',
    ),
    (
      title: 'Andheri → Dadar West (Local)',
      subtitle: 'WR Fast & Slow Suburban Locals',
      oLat: 19.1197,
      oLng: 72.8464,
      oLabel: 'Andheri Station (WR)',
      dLat: 19.0180,
      dLng: 72.8432,
      dName: 'Dadar West',
    ),
    (
      title: 'Mumbai CSMT → Pune Jn',
      subtitle: 'Deccan Queen • Intercity • Solapur Vande Bharat',
      oLat: 18.9398,
      oLng: 72.8355,
      oLabel: 'CSMT Express',
      dLat: 18.5289,
      dLng: 73.8745,
      dName: 'Pune',
    ),
    (
      title: 'Howrah (Kolkata) → New Delhi',
      subtitle: '12301 Howrah Rajdhani • Patna / Kanpur Trunk',
      oLat: 22.5839,
      oLng: 88.3426,
      oLabel: 'Howrah Jn (Kolkata)',
      dLat: 28.6429,
      dLng: 77.2191,
      dName: 'New Delhi',
    ),
    (
      title: 'Bengaluru City → New Delhi',
      subtitle: '22691 Bengaluru Rajdhani Express',
      oLat: 12.9781,
      oLng: 77.5697,
      oLabel: 'Bengaluru City',
      dLat: 28.6429,
      dLng: 77.2191,
      dName: 'New Delhi',
    ),
  ];

  static const _busCorridorPresets = [
    (
      title: 'Mumbai Dadar → Pune Station',
      subtitle: 'MSRTC Shivneri AC Volvo • Frequent Departures',
      oLat: 19.0168,
      oLng: 72.8473,
      oLabel: 'Dadar East ST',
      dLat: 18.5289,
      dLng: 73.8745,
      dName: 'Pune Station',
    ),
    (
      title: 'Ahmedabad → Surat → Mumbai',
      subtitle: 'GSRTC Volvo AC Express • Vadodara • Bharuch',
      oLat: 23.0124,
      oLng: 72.5912,
      oLabel: 'Ahmedabad Gita Mandir ST',
      dLat: 19.2290,
      dLng: 72.8567,
      dName: 'Mumbai Borivali ST',
    ),
    (
      title: 'Delhi → Jaipur → Ajmer',
      subtitle: 'RSRTC Goldline Volvo AC • Gurugram',
      oLat: 28.6105,
      oLng: 77.2295,
      oLabel: 'Delhi Bikaner House ST',
      dLat: 26.9221,
      dLng: 75.7989,
      dName: 'Jaipur Sindhi Camp',
    ),
    (
      title: 'Delhi → Chandigarh → Manali',
      subtitle: 'HRTC Himsuta Volvo AC • Kullu • Mandi',
      oLat: 28.6675,
      oLng: 77.2282,
      oLabel: 'Delhi Kashmiri Gate ISBT',
      dLat: 32.2396,
      dLng: 77.1887,
      dName: 'Manali ISBT',
    ),
    (
      title: 'Bengaluru → Mysuru',
      subtitle: 'KSRTC Airavat / Flybus • Every 15 min',
      oLat: 12.9767,
      oLng: 77.5713,
      oLabel: 'Bengaluru Majestic ST',
      dLat: 12.3106,
      dLng: 76.6524,
      dName: 'Mysuru Bus Stand',
    ),
    (
      title: 'Hyderabad → Vijayawada → Visakhapatnam',
      subtitle: 'APSRTC Amaravati Volvo AC • MGBS',
      oLat: 17.3782,
      oLng: 78.4810,
      oLabel: 'Hyderabad MGBS',
      dLat: 17.7289,
      dLng: 83.3069,
      dName: 'Visakhapatnam Dwaraka ST',
    ),
    (
      title: 'Chennai → Puducherry → Madurai',
      subtitle: 'SETC / TNSTC Ultra Deluxe • Trichy',
      oLat: 13.0694,
      oLng: 80.2054,
      oLabel: 'Chennai CMBT ST',
      dLat: 9.9465,
      dLng: 78.1558,
      dName: 'Madurai Mattuthavani ST',
    ),
    (
      title: 'Kolkata → Malda → Siliguri',
      subtitle: 'WBTC–NBSTC Rocket Volvo • Esplanade',
      oLat: 22.5646,
      oLng: 88.3522,
      oLabel: 'Esplanade Bus Stand',
      dLat: 26.7156,
      dLng: 88.4265,
      dName: 'Siliguri Bus Stand',
    ),
  ];

  @override
  void initState() {
    super.initState();
    _tabs = TabController(
      length: 3,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 2),
    );
    _selectedOp = widget.initialOperator ?? 'ALL';
    _loadDirectory('');
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _searchCtrl.dispose();
    _tabs.dispose();
    super.dispose();
  }

  Future<void> _loadDirectory(String query) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    final prefMode = ref.read(preferredTravelModeProvider);
    final apiClient = ref.read(apiClientProvider);
    try {
      final res = widget.isBusMode
          ? await apiClient.searchBusDirectory(
              query: query,
              mode: _selectedOp == 'ALL' && prefMode.category == 'bus'
                  ? prefMode.apiValue
                  : 'bus',
              operatorCode: _selectedOp == 'ALL' ? null : _selectedOp,
              limit: 160,
            )
          : await apiClient.searchRailDirectory(
              query: query,
              mode: _selectedOp == 'ALL' && prefMode.category == 'train'
                  ? prefMode.apiValue
                  : 'train',
              operatorCode: _selectedOp == 'ALL' ? null : _selectedOp,
              limit: 160,
            );
      if (mounted) {
        setState(() {
          _dirResult = res;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  void _onQueryChanged(String q) {
    setState(() {});
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 280), () {
      _loadDirectory(q);
    });
  }

  @override
  Widget build(BuildContext context) {
    final routes = _dirResult?.routes ?? const <RailRouteCatalogItem>[];
    final stations = _dirResult?.stations ?? const <RailStationItem>[];

    final isBus = widget.isBusMode;
    final opChips = isBus
        ? const [
            ('ALL', 'All Buses'),
            ('BEST', 'BEST Mumbai'),
            ('DTC', 'DTC Delhi'),
            ('BMTC', 'BMTC BLR'),
            ('MSRTC', 'MSRTC'),
            ('GSRTC', 'GSRTC'),
            ('RSRTC', 'RSRTC'),
            ('UPSRTC', 'UPSRTC'),
            ('KSRTC', 'KSRTC'),
            ('APSRTC', 'APSRTC'),
            ('TNSTC', 'TNSTC/SETC'),
            ('HRTC', 'HRTC'),
            ('WBTC', 'WBTC'),
            ('AMTS', 'AMTS BRTS'),
            ('PMPML', 'PMPML'),
            ('MTC', 'MTC Chennai'),
            ('TSRTC', 'TSRTC'),
            ('OSRTC', 'OSRTC'),
            ('BSRTC', 'BSRTC'),
            ('ASTC', 'ASTC'),
            ('JKSRTC', 'JKSRTC'),
            ('STATE BUS', 'State Express'),
          ]
        : const [
            ('ALL', 'All Rail'),
            ('IR', 'Express (IR)'),
            ('WR', 'WR Local'),
            ('CR', 'CR Local'),
            ('HR', 'Harbour'),
            ('TH', 'Trans-Harbour'),
            ('RAIL', 'Regional EMU'),
            ('METRO', 'Metro'),
            ('MONO', 'Monorail'),
          ];

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              isBus ? 'Findit All-India Bus Hub' : 'Findit Rail & Express Hub',
              style: const TextStyle(fontSize: 17),
            ),
            Text(
              isBus
                  ? 'City Buses, State Volvo Express & Bus Stands across India'
                  : 'All Trains, Local Lines, Metro & Stations across India',
              style: const TextStyle(
                fontSize: 11.5,
                color: AppColors.textSecondary,
                fontWeight: FontWeight.w500,
              ),
            ),
          ],
        ),
        bottom: TabBar(
          controller: _tabs,
          labelStyle:
              const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w800),
          tabs: [
            Tab(text: '${isBus ? "All Buses" : "All Trains"} (${routes.length})'),
            Tab(text: '${isBus ? "Bus Stands" : "Stations"} (${stations.length})'),
            Tab(text: isBus ? 'A → B Buses' : 'A → B Trains'),
          ],
        ),
      ),
      body: Column(
        children: [
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
            child: Column(
              children: [
                TextField(
                  controller: _searchCtrl,
                  onChanged: _onQueryChanged,
                  onSubmitted: _loadDirectory,
                  decoration: InputDecoration(
                    isDense: true,
                    prefixIcon: Icon(
                      isBus
                          ? Icons.directions_bus_rounded
                          : Icons.directions_railway_rounded,
                      size: 20,
                    ),
                    suffixIcon: _searchCtrl.text.isNotEmpty
                        ? IconButton(
                            icon: const Icon(Icons.clear_rounded, size: 18),
                            onPressed: () {
                              _searchCtrl.clear();
                              _loadDirectory('');
                            },
                          )
                        : null,
                    hintText: isBus
                        ? 'Search bus no., operator or city (e.g. KIA-7A, GSRTC, Dadar, Manali)...'
                        : 'Search train no., name or India station (e.g. 12951, Vande Bharat, Dadar, Patna)...',
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  height: 34,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    children: [
                      for (final chip in opChips)
                        Padding(
                          padding: const EdgeInsets.only(right: 6),
                          child: ChoiceChip(
                            label: Text(chip.$2,
                                style: const TextStyle(fontSize: 11.5)),
                            selected: _selectedOp == chip.$1,
                            visualDensity: VisualDensity.compact,
                            onSelected: (_) {
                              setState(() => _selectedOp = chip.$1);
                              _loadDirectory(_searchCtrl.text);
                            },
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          Expanded(
            child: TabBarView(
              controller: _tabs,
              children: [
                // Tab 1: All Trains / Buses Catalog
                _loading
                    ? const Center(child: CircularProgressIndicator())
                    : _error != null
                        ? EmptyStateView(
                            icon: Icons.cloud_off_rounded,
                            title: isBus
                                ? 'Could not load bus catalog'
                                : 'Could not load train catalog',
                            subtitle: _error!,
                            actionLabel: 'Retry',
                            onAction: () => _loadDirectory(_searchCtrl.text),
                          )
                        : routes.isEmpty
                            ? EmptyStateView(
                                icon: isBus
                                    ? Icons.directions_bus_rounded
                                    : Icons.train_rounded,
                                title: isBus
                                    ? 'No matching buses found'
                                    : 'No matching trains found',
                                subtitle: isBus
                                    ? 'Try another bus number, state RTC (GSRTC, MSRTC, RSRTC, DTC, BMTC), or city name.'
                                    : 'Try another train number, train name (Rajdhani, Vande Bharat, Shatabdi), or station name.',
                                actionLabel:
                                    isBus ? 'Show All Buses' : 'Show All Trains',
                                onAction: () {
                                  _searchCtrl.clear();
                                  setState(() => _selectedOp = 'ALL');
                                  _loadDirectory('');
                                },
                              )
                            : RefreshIndicator(
                                onRefresh: () =>
                                    _loadDirectory(_searchCtrl.text),
                                child: ListView.separated(
                                  padding: const EdgeInsets.all(14),
                                  itemCount: routes.length,
                                  separatorBuilder: (_, __) =>
                                      const SizedBox(height: 10),
                                  itemBuilder: (context, idx) {
                                    final item = routes[idx];
                                    return Card(
                                      child: InkWell(
                                        borderRadius:
                                            BorderRadius.circular(18),
                                        onTap: () => context.push(
                                          '/routes/${item.routeId}/schedule',
                                          extra: {
                                            'stopId': item.originStopId,
                                            'routeNumber': item.routeNumber,
                                          },
                                        ),
                                        child: Padding(
                                          padding: const EdgeInsets.all(14),
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Row(
                                                children: [
                                                  Expanded(
                                                    child: Wrap(
                                                      spacing: 6,
                                                      runSpacing: 6,
                                                      crossAxisAlignment:
                                                          WrapCrossAlignment
                                                              .center,
                                                      children: [
                                                        OperatorBadge(
                                                          operatorCode:
                                                              item.operatorCode,
                                                          routeNumber:
                                                              item.routeNumber,
                                                        ),
                                                        Container(
                                                          padding:
                                                              const EdgeInsets
                                                                  .symmetric(
                                                                  horizontal: 8,
                                                                  vertical: 3),
                                                          decoration:
                                                              BoxDecoration(
                                                            color: item
                                                                    .runsDaily
                                                                ? AppColors
                                                                    .liveGreenBg
                                                                : AppColors
                                                                    .scheduledAmberBg,
                                                            borderRadius:
                                                                BorderRadius
                                                                    .circular(
                                                                        99),
                                                          ),
                                                          child: Text(
                                                            item.runsDaily
                                                                ? 'Daily'
                                                                : item
                                                                    .operatingDays
                                                                    .join(
                                                                        ' · '),
                                                            style: TextStyle(
                                                              fontSize: 11,
                                                              fontWeight:
                                                                  FontWeight
                                                                      .w800,
                                                              color: item
                                                                      .runsDaily
                                                                  ? AppColors
                                                                      .liveGreen
                                                                  : AppColors
                                                                      .scheduledAmber,
                                                            ),
                                                          ),
                                                        ),
                                                      ],
                                                    ),
                                                  ),
                                                  Text(
                                                    '${TransitModes.formatDuration(item.durationMin)} • ${item.stopsCount} stops',
                                                    style: const TextStyle(
                                                      fontSize: 12.5,
                                                      fontWeight:
                                                          FontWeight.w800,
                                                      color: AppColors.navy,
                                                    ),
                                                  ),
                                                ],
                                              ),
                                              const SizedBox(height: 8),
                                              Text(
                                                item.routeName,
                                                style: const TextStyle(
                                                  fontSize: 14.5,
                                                  fontWeight: FontWeight.w800,
                                                  color: AppColors.navy,
                                                ),
                                              ),
                                              const SizedBox(height: 3),
                                              Text(
                                                '${item.originStopName} → ${item.destinationStopName} • ${item.stopsCount} stops • ${TransitModes.formatDuration(item.durationMin)}',
                                                style: const TextStyle(
                                                  fontSize: 12.5,
                                                  color:
                                                      AppColors.textSecondary,
                                                  fontWeight: FontWeight.w600,
                                                ),
                                              ),
                                              const SizedBox(height: 8),
                                              Row(
                                                children: [
                                                  if (item.nextDepartureIst
                                                      .isNotEmpty)
                                                    Container(
                                                      padding: const EdgeInsets
                                                          .symmetric(
                                                          horizontal: 8,
                                                          vertical: 4),
                                                      decoration: BoxDecoration(
                                                        color: AppColors
                                                            .primarySoft,
                                                        borderRadius:
                                                            BorderRadius
                                                                .circular(8),
                                                      ),
                                                      child: Text(
                                                        'Next: ${item.nextDepartureIst} (${TransitModes.formatDuration(item.etaMinutes)})',
                                                        style: const TextStyle(
                                                          fontSize: 11.5,
                                                          fontWeight:
                                                              FontWeight.w800,
                                                          color: AppColors
                                                              .primaryDark,
                                                        ),
                                                      ),
                                                    ),
                                                  if (isBus &&
                                                      item.estimatedFullFareInr >
                                                          0) ...[
                                                    const SizedBox(width: 6),
                                                    Container(
                                                      padding: const EdgeInsets
                                                          .symmetric(
                                                          horizontal: 8,
                                                          vertical: 4),
                                                      decoration: BoxDecoration(
                                                        color:
                                                            AppColors.liveGreenBg,
                                                        borderRadius:
                                                            BorderRadius.circular(
                                                                8),
                                                      ),
                                                      child: Text(
                                                        '₹${item.estimatedFullFareInr}',
                                                        style: const TextStyle(
                                                          fontSize: 11.5,
                                                          fontWeight:
                                                              FontWeight.w800,
                                                          color:
                                                              AppColors.liveGreen,
                                                        ),
                                                      ),
                                                    ),
                                                  ],
                                                  if (item.lastPastDepartureIst
                                                      .isNotEmpty) ...[
                                                    const SizedBox(width: 6),
                                                    Text(
                                                      'Past: ${item.lastPastDepartureIst}',
                                                      style: const TextStyle(
                                                        fontSize: 11.5,
                                                        color: AppColors
                                                            .textSecondary,
                                                        fontWeight:
                                                            FontWeight.w600,
                                                      ),
                                                    ),
                                                  ],
                                                  const Spacer(),
                                                  const Text(
                                                    '24h Timeline →',
                                                    style: TextStyle(
                                                      fontSize: 11.5,
                                                      fontWeight:
                                                          FontWeight.w800,
                                                      color: AppColors.primary,
                                                    ),
                                                  ),
                                                ],
                                              ),
                                            ],
                                          ),
                                        ),
                                      ),
                                    );
                                  },
                                ),
                              ),

                // Tab 2: Every Railway Station / Bus Stand in India
                _loading
                    ? const Center(child: CircularProgressIndicator())
                    : stations.isEmpty
                        ? EmptyStateView(
                            icon: Icons.location_city_rounded,
                            title: isBus
                                ? 'No matching bus stands loaded yet'
                                : 'No matching stations loaded yet',
                            subtitle: isBus
                                ? 'Type any Indian city or bus stand name above (e.g. Dadar, Jaipur, Manali, Vizag) to load live bus boards.'
                                : 'Type any Indian city or station name above (e.g. Surat, Jaipur, Patna, Dadar) to load live station boards.',
                            actionLabel: 'Reset Filter',
                            onAction: () {
                              _searchCtrl.clear();
                              _loadDirectory('');
                            },
                          )
                        : ListView.separated(
                            padding: const EdgeInsets.all(14),
                            itemCount: stations.length,
                            separatorBuilder: (_, __) =>
                                const SizedBox(height: 8),
                            itemBuilder: (context, idx) {
                              final st = stations[idx];
                              return Card(
                                child: ListTile(
                                  contentPadding: const EdgeInsets.symmetric(
                                      horizontal: 14, vertical: 6),
                                  leading: OperatorBadge(
                                      operatorCode: st.operatorCode),
                                  title: Text(
                                    st.name,
                                    style: const TextStyle(
                                        fontWeight: FontWeight.w700,
                                        fontSize: 14),
                                  ),
                                  subtitle: Text(
                                    st.sampleRoutes.isNotEmpty
                                        ? '${st.routeCount} routes: ${st.sampleRoutes.join(', ')}'
                                        : (isBus
                                            ? 'Tap for upcoming & past buses'
                                            : 'Tap for upcoming & past trains'),
                                    style: const TextStyle(fontSize: 12),
                                  ),
                                  trailing: const Icon(
                                      Icons.departure_board_rounded,
                                      color: AppColors.primaryDark),
                                  onTap: () => context.push(
                                    '/stops/${st.stopId}/arrivals',
                                    extra: st.name,
                                  ),
                                ),
                              );
                            },
                          ),

                // Tab 3: Station/Stop-to-Stop A -> B Express & Local Finder
                Builder(builder: (context) {
                  final activeOrigin = _fromStation ??
                      ref.watch(currentLocationProvider).valueOrNull ??
                      MumbaiPresetLocation.andheriEast;
                  final presets = isBus ? _busCorridorPresets : _corridorPresets;
                  final targetPrefMode = isBus
                      ? TravelPreferenceMode.bus
                      : TravelPreferenceMode.train;
                  return ListView(
                    padding: const EdgeInsets.all(14),
                    children: [
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          gradient: const LinearGradient(
                            colors: [AppColors.navy, AppColors.navySoft],
                            begin: Alignment.topLeft,
                            end: Alignment.bottomRight,
                          ),
                          borderRadius: BorderRadius.circular(18),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              isBus
                                  ? 'Find Buses Between Any 2 Indian Cities or Stops'
                                  : 'Find Trains Between Any 2 Indian Stations',
                              style: const TextStyle(
                                color: Colors.white,
                                fontSize: 17,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              isBus
                                  ? 'Pick From & To Bus Stands across India to see Upcoming in line, Past Buses & accurate ₹ fares.'
                                  : 'Pick From & To Railway Stations across India to see Upcoming & Past Trains, arrival times & Daily runs.',
                              style: TextStyle(
                                color: Colors.white.withValues(alpha: 0.9),
                                fontSize: 12,
                              ),
                            ),
                            const SizedBox(height: 12),
                            Material(
                              color: Colors.white,
                              borderRadius: BorderRadius.circular(14),
                              child: Column(
                                children: [
                                  ListTile(
                                    dense: true,
                                    leading: const Icon(
                                        Icons.my_location_rounded,
                                        color: AppColors.liveGreen),
                                    title: Text(
                                        isBus ? 'FROM BUS STAND / STOP' : 'FROM STATION',
                                        style: const TextStyle(
                                            fontSize: 10,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.textSecondary)),
                                    subtitle: Text(
                                      activeOrigin.label,
                                      style: const TextStyle(
                                        fontWeight: FontWeight.w700,
                                        fontSize: 13.5,
                                        color: AppColors.textPrimary,
                                      ),
                                    ),
                                    trailing: const Icon(
                                        Icons.edit_location_alt_rounded,
                                        size: 18),
                                    onTap: () async {
                                      ref
                                          .read(preferredTravelModeProvider
                                              .notifier)
                                          .state = targetPrefMode;
                                      final changed = await context.push<bool>(
                                        '/search',
                                        extra: {
                                          'isSelectingOrigin': true,
                                          'returnToCaller': true,
                                        },
                                      );
                                      if (changed == true && mounted) {
                                        final updated = ref
                                            .read(currentLocationProvider)
                                            .valueOrNull;
                                        setState(() => _fromStation = updated);
                                      }
                                    },
                                  ),
                                  const Divider(height: 1),
                                  ListTile(
                                    dense: true,
                                    leading: const Icon(Icons.flag_rounded,
                                        color: AppColors.primary),
                                    title: Text(
                                        isBus
                                            ? 'TO BUS STAND (DESTINATION)'
                                            : 'TO STATION (DESTINATION)',
                                        style: const TextStyle(
                                            fontSize: 10,
                                            fontWeight: FontWeight.w800,
                                            color: AppColors.textSecondary)),
                                    subtitle: Text(
                                      _toStation?.name ??
                                          (isBus
                                              ? 'Tap to pick destination bus stand...'
                                              : 'Tap to pick destination station...'),
                                      style: TextStyle(
                                        fontWeight: FontWeight.w700,
                                        fontSize: 13.5,
                                        color: _toStation != null
                                            ? AppColors.textPrimary
                                            : AppColors.textSecondary,
                                      ),
                                    ),
                                    trailing: IconButton(
                                      tooltip: 'Swap From & To',
                                      icon: const Icon(
                                          Icons.swap_vert_rounded,
                                          color: AppColors.primaryDark),
                                      onPressed: _toStation == null
                                          ? null
                                          : () {
                                              final prevTo = _toStation!;
                                              final prevFrom = activeOrigin;
                                              ref
                                                  .read(currentLocationProvider
                                                      .notifier)
                                                  .selectPreset(
                                                    LatLngPoint(
                                                      lat: prevTo.lat,
                                                      lng: prevTo.lng,
                                                      label: prevTo.name,
                                                    ),
                                                    promptTravelMode: false,
                                                  );
                                              setState(() {
                                                _fromStation = LatLngPoint(
                                                  lat: prevTo.lat,
                                                  lng: prevTo.lng,
                                                  label: prevTo.name,
                                                );
                                                _toStation = LocationResult(
                                                  placeId: 'swap',
                                                  name: prevFrom.label,
                                                  subtitle: isBus
                                                      ? 'Origin Bus Stop'
                                                      : 'Origin Station',
                                                  lat: prevFrom.lat,
                                                  lng: prevFrom.lng,
                                                  source: 'transit_stop',
                                                );
                                              });
                                            },
                                    ),
                                    onTap: () async {
                                      ref
                                          .read(preferredTravelModeProvider
                                              .notifier)
                                          .state = targetPrefMode;
                                      final chosen =
                                          await context.push<LocationResult>(
                                        '/search',
                                        extra: {
                                          'isSelectingOrigin': false,
                                          'returnToCaller': true,
                                        },
                                      );
                                      if (chosen != null && mounted) {
                                        setState(() => _toStation = chosen);
                                      }
                                    },
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(height: 12),
                            ElevatedButton.icon(
                              style: ElevatedButton.styleFrom(
                                backgroundColor: Colors.white,
                                foregroundColor: AppColors.navy,
                                minimumSize: const Size.fromHeight(44),
                              ),
                              onPressed: () async {
                                ref
                                    .read(preferredTravelModeProvider.notifier)
                                    .state = targetPrefMode;
                                if (_toStation != null) {
                                  ref
                                      .read(currentLocationProvider.notifier)
                                      .selectPreset(
                                        activeOrigin,
                                        promptTravelMode: false,
                                      );
                                  context.push('/results', extra: {
                                    'destLat': _toStation!.lat,
                                    'destLng': _toStation!.lng,
                                    'destName': _toStation!.name,
                                  });
                                  return;
                                }
                                final chosen =
                                    await context.push<LocationResult>(
                                  '/search',
                                  extra: {
                                    'isSelectingOrigin': false,
                                    'returnToCaller': true,
                                  },
                                );
                                if (chosen != null && context.mounted) {
                                  setState(() => _toStation = chosen);
                                  context.push('/results', extra: {
                                    'destLat': chosen.lat,
                                    'destLng': chosen.lng,
                                    'destName': chosen.name,
                                  });
                                }
                              },
                              icon: Icon(isBus
                                  ? Icons.directions_bus_rounded
                                  : Icons.directions_railway_rounded),
                              label: Text(_toStation != null
                                  ? 'Show All ${isBus ? "Buses" : "Trains"}: ${activeOrigin.label} → ${_toStation!.name}'
                                  : (isBus
                                      ? 'Select Destination Stop & Show Buses'
                                      : 'Select Destination Station & Show Trains')),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        isBus
                            ? 'Popular All-India Bus Corridors'
                            : 'Popular All-India Train Routes',
                        style: const TextStyle(
                            fontSize: 15, fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 8),
                      for (final preset in presets)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Card(
                            child: ListTile(
                              leading: CircleAvatar(
                                backgroundColor: AppColors.primarySoft,
                                child: Icon(
                                    isBus
                                        ? Icons.directions_bus_rounded
                                        : Icons.directions_railway_rounded,
                                    color: AppColors.primaryDark),
                              ),
                              title: Text(
                                preset.title,
                                style: const TextStyle(
                                    fontWeight: FontWeight.w700, fontSize: 14),
                              ),
                              subtitle: Text(preset.subtitle,
                                  style: const TextStyle(fontSize: 12)),
                              trailing: const Icon(
                                  Icons.arrow_forward_ios_rounded,
                                  size: 15),
                              onTap: () {
                                ref
                                    .read(currentLocationProvider.notifier)
                                    .selectPreset(
                                      LatLngPoint(
                                        lat: preset.oLat,
                                        lng: preset.oLng,
                                        label: preset.oLabel,
                                      ),
                                      promptTravelMode: false,
                                    );
                                ref
                                    .read(preferredTravelModeProvider.notifier)
                                    .state = isBus
                                        ? TravelPreferenceMode.expressBus
                                        : TravelPreferenceMode.expressTrain;
                                context.push('/results', extra: {
                                  'destLat': preset.dLat,
                                  'destLng': preset.dLng,
                                  'destName': preset.dName,
                                });
                              },
                            ),
                          ),
                        ),
                    ],
                  );
                }),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
