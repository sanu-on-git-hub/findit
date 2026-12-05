import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/audio/arrival_alarm_service.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/network/api_client.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/shared/models/transit_models.dart';
import 'package:tracker/shared/widgets/empty_state_view.dart';
import 'package:tracker/shared/widgets/journey_card.dart';
import 'package:tracker/shared/widgets/travel_mode_sheet.dart';

class DestinationResultsScreen extends ConsumerStatefulWidget {
  final double destLat;
  final double destLng;
  final String destName;

  const DestinationResultsScreen({
    super.key,
    required this.destLat,
    required this.destLng,
    required this.destName,
  });

  @override
  ConsumerState<DestinationResultsScreen> createState() =>
      _DestinationResultsScreenState();
}

class _DestinationResultsScreenState
    extends ConsumerState<DestinationResultsScreen> {
  final ArrivalAlarmService _tts = ArrivalAlarmService();
  String _travelMode = 'ONE_WAY'; // ONE_WAY (upcoming) | PAST | MASTER (interchange)
  String _selectedMode = 'all'; // all | bus | local | metro | mono
  String _selectedOperator = 'ALL';
  String _sortMode = 'RECOMMENDED'; // RECOMMENDED | CHEAPEST
  String _language = 'en';

  late double _destLat;
  late double _destLng;
  late String _destName;

  List<JourneyOption> _oneWayOptions = [];
  List<JourneyOption> _masterOptions = [];
  List<JourneyOption> _pastOptions = [];
  MasterHub? _nearestMasterHub;
  String? _coverageNote;
  AssistantExplanation? _explanation;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _selectedMode = ref.read(preferredTravelModeProvider).apiValue;
    _destLat = widget.destLat;
    _destLng = widget.destLng;
    _destName = widget.destName;
    _loadJourneys();
  }

  @override
  void dispose() {
    _tts.dispose();
    super.dispose();
  }

  Future<void> _loadJourneys() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    final origin = ref.read(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    final api = ref.read(apiClientProvider);
    try {
      final result = await api.planJourneys(
        originLat: origin.lat,
        originLng: origin.lng,
        destLat: _destLat,
        destLng: _destLng,
        destName: _destName,
        travelMode: _selectedMode,
        operatorCodes: _selectedOperator == 'ALL'
            ? null
            : [_selectedOperator],
      );

      final oneWay = result.upcomingOptions.isNotEmpty
          ? result.upcomingOptions
          : (result.oneWayOptions.isNotEmpty
              ? result.oneWayOptions
              : result.options.where((o) => o.transfers == 0).toList());
      final master = result.masterOptions.isNotEmpty
          ? result.masterOptions
          : result.options.where((o) => o.transfers > 0).toList();

      // Default to Master automatically only if One Way has 0 direct buses
      final initialMode = oneWay.isEmpty && master.isNotEmpty
          ? 'MASTER'
          : _travelMode;

      final leadOption = initialMode == 'ONE_WAY'
          ? (oneWay.isNotEmpty ? oneWay.first : null)
          : (master.isNotEmpty ? master.first : null);

      AssistantExplanation? explanation;
      if (leadOption != null) {
        explanation = await api.explainJourney(
          option: leadOption,
          language: _language,
        );
      }

      if (mounted) {
        setState(() {
          _oneWayOptions = oneWay;
          _masterOptions = master;
          _pastOptions = result.pastOptions;
          _travelMode = initialMode;
          _nearestMasterHub = result.nearestMasterHub;
          _coverageNote = result.coverageNote;
          _explanation = explanation;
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

  Future<void> _refreshExplanation(String lang) async {
    setState(() => _language = lang);
    final currentList = _activeModeOptions;
    if (currentList.isEmpty) {
      setState(() => _explanation = null);
      return;
    }
    try {
      final exp = await ref.read(apiClientProvider).explainJourney(
            option: currentList.first,
            language: lang,
          );
      if (mounted) setState(() => _explanation = exp);
    } catch (_) {}
  }

  List<JourneyOption> get _activeModeOptions {
    final base = _travelMode == 'ONE_WAY'
        ? _oneWayOptions
        : (_travelMode == 'PAST' ? _pastOptions : _masterOptions);
    final list = List<JourneyOption>.from(base);
    if (_sortMode == 'CHEAPEST') {
      list.sort(
        (a, b) => a.totalEstimatedFareInr.compareTo(b.totalEstimatedFareInr),
      );
    }
    return list;
  }

  void _openMasterHubRecovery() {
    context.push(
      '/hubs',
      extra: {
        'destLat': _destLat,
        'destLng': _destLng,
        'destName': _destName,
      },
    );
  }

  Future<void> _changeOrigin() async {
    final changed = await context.push<bool>(
      '/search',
      extra: {'isSelectingOrigin': true, 'returnToCaller': true},
    );
    if (changed == true && mounted) {
      final originLabel =
          ref.read(currentLocationProvider).valueOrNull?.label ?? 'Selected area';
      final picked = await showTravelModePickerSheet(
        context,
        ref,
        locationLabel: originLabel,
      );
      if (!mounted) return;
      setState(() {
        _travelMode = 'ONE_WAY';
        _selectedMode =
            picked?.apiValue ?? ref.read(preferredTravelModeProvider).apiValue;
        _selectedOperator = 'ALL';
      });
      _loadJourneys();
    }
  }

  Future<void> _changeDestination() async {
    final chosen = await context.push<LocationResult>(
      '/search',
      extra: {'isSelectingOrigin': false, 'returnToCaller': true},
    );
    if (chosen != null && mounted) {
      setState(() {
        _destLat = chosen.lat;
        _destLng = chosen.lng;
        _destName = chosen.name;
        _travelMode = 'ONE_WAY';
      });
      _loadJourneys();
    }
  }

  void _swapOriginAndDestination() {
    final currentOrigin = ref.read(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;
    final oldOriginLat = currentOrigin.lat;
    final oldOriginLng = currentOrigin.lng;
    final oldOriginLabel = currentOrigin.label;

    ref.read(currentLocationProvider.notifier).selectPreset(
          LatLngPoint(lat: _destLat, lng: _destLng, label: _destName),
          promptTravelMode: false,
        );
    setState(() {
      _destLat = oldOriginLat;
      _destLng = oldOriginLng;
      _destName = oldOriginLabel;
      _travelMode = 'ONE_WAY';
    });
    _loadJourneys();
  }

  @override
  Widget build(BuildContext context) {
    final visibleOptions = _activeModeOptions;
    final originPoint = ref.watch(currentLocationProvider).valueOrNull ??
        MumbaiPresetLocation.andheriEast;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Trains, Buses & Timings',
                style: TextStyle(fontSize: 17)),
            Text(
              '${originPoint.label} → $_destName',
              style: const TextStyle(
                fontSize: 12,
                color: AppColors.textSecondary,
                fontWeight: FontWeight.w500,
              ),
              overflow: TextOverflow.ellipsis,
            ),
          ],
        ),
        actions: [
          TextButton.icon(
            onPressed: _openMasterHubRecovery,
            icon: const Icon(Icons.hub_rounded, size: 17),
            label: const Text('All Hubs'),
          ),
        ],
      ),
      body: Column(
        children: [
          // 1. Editable From / To / Swap bar + Two Primary Modes: ONE WAY vs MASTER
          Container(
            color: Colors.white,
            padding: const EdgeInsets.fromLTRB(16, 6, 16, 12),
            child: Column(
              children: [
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                  margin: const EdgeInsets.only(bottom: 10),
                  decoration: BoxDecoration(
                    color: AppColors.background,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: AppColors.border),
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            InkWell(
                              onTap: _changeOrigin,
                              child: Padding(
                                padding:
                                    const EdgeInsets.symmetric(vertical: 3),
                                child: Row(
                                  children: [
                                    const Icon(Icons.my_location_rounded,
                                        size: 15, color: AppColors.liveGreen),
                                    const SizedBox(width: 6),
                                    Expanded(
                                      child: Text(
                                        'From: ${originPoint.label}',
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          fontSize: 12.5,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                            const Divider(height: 8),
                            InkWell(
                              onTap: _changeDestination,
                              child: Padding(
                                padding:
                                    const EdgeInsets.symmetric(vertical: 3),
                                child: Row(
                                  children: [
                                    const Icon(Icons.place_rounded,
                                        size: 15, color: AppColors.primary),
                                    const SizedBox(width: 6),
                                    Expanded(
                                      child: Text(
                                        'To: $_destName',
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                          fontSize: 12.5,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 6),
                      IconButton(
                        tooltip: 'Swap Source & Destination',
                        onPressed: _swapOriginAndDestination,
                        icon: const Icon(Icons.swap_vert_rounded,
                            color: AppColors.primaryDark),
                      ),
                    ],
                  ),
                ),
                Row(
                  children: [
                    Expanded(
                      child: _ModeTabButton(
                        selected: _travelMode == 'ONE_WAY',
                        icon: Icons.schedule_rounded,
                        title: 'Upcoming (${_oneWayOptions.length})',
                        subtitle: 'Direct trains & buses',
                        onTap: () {
                          setState(() => _travelMode = 'ONE_WAY');
                          _refreshExplanation(_language);
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: _ModeTabButton(
                        selected: _travelMode == 'PAST',
                        icon: Icons.history_rounded,
                        title: 'Past (${_pastOptions.length})',
                        subtitle: 'Already departed',
                        onTap: () {
                          setState(() => _travelMode = 'PAST');
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: _ModeTabButton(
                        selected: _travelMode == 'MASTER',
                        icon: Icons.hub_rounded,
                        title: 'Junction (Hub) (${_masterOptions.length})',
                        subtitle: 'Via interchange',
                        onTap: () {
                          setState(() => _travelMode = 'MASTER');
                          _refreshExplanation(_language);
                        },
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                TransitModeSelectorBar(
                  selectedMode: TravelPreferenceMode.values.firstWhere(
                    (m) => m.apiValue == _selectedMode,
                    orElse: () => TravelPreferenceMode.all,
                  ),
                  onModeSelected: (mode) {
                    ref.read(preferredTravelModeProvider.notifier).state = mode;
                    setState(() {
                      _selectedMode = mode.apiValue;
                      _selectedOperator = 'ALL';
                    });
                    _loadJourneys();
                  },
                ),
                const SizedBox(height: 8),
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      for (final op in ['BEST', 'TMT', 'NMMT', 'MSRTC', 'IR']) ...[
                        ChoiceChip(
                          label: Text(op, style: const TextStyle(fontSize: 12)),
                          selected: _selectedOperator == op,
                          visualDensity: VisualDensity.compact,
                          onSelected: (_) {
                            setState(() {
                              _selectedOperator =
                                  _selectedOperator == op ? 'ALL' : op;
                              if (_selectedOperator == 'IR') {
                                _selectedMode = 'express_train';
                              } else if (_selectedOperator == 'MSRTC') {
                                _selectedMode = 'express_bus';
                              } else if (_selectedOperator != 'ALL') {
                                _selectedMode = 'city_bus';
                              }
                            });
                            _loadJourneys();
                          },
                        ),
                        const SizedBox(width: 6),
                      ],
                      const SizedBox(width: 6),
                      FilterChip(
                        label: const Text('Lowest Fare',
                            style: TextStyle(fontSize: 12)),
                        selected: _sortMode == 'CHEAPEST',
                        visualDensity: VisualDensity.compact,
                        onSelected: (v) => setState(
                          () => _sortMode = v ? 'CHEAPEST' : 'RECOMMENDED',
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),

          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _error != null
                    ? EmptyStateView(
                        icon: Icons.error_outline_rounded,
                        title: 'Could not plan journey',
                        subtitle: _error!,
                        actionLabel: 'Retry',
                        onAction: _loadJourneys,
                      )
                    : visibleOptions.isEmpty
                        ? ListView(
                            padding: const EdgeInsets.all(20),
                            children: [
                              EmptyStateView(
                                icon: _travelMode == 'ONE_WAY'
                                    ? Icons.directions_bus_outlined
                                    : Icons.hub_rounded,
                                title: _travelMode == 'ONE_WAY'
                                    ? 'No direct 1-bus or 1-train route found'
                                    : 'No multi-leg interchange found nearby',
                                subtitle: _coverageNote ??
                                    (_travelMode == 'ONE_WAY'
                                        ? 'No single route runs direct here. Switch to "Junction (Hub)" to see where to board and change!'
                                        : 'Try opening Junction (Hub) below to see high-frequency interchanges near you.'),
                                actionLabel: _travelMode == 'ONE_WAY' &&
                                        _masterOptions.isNotEmpty
                                    ? 'Switch to Junction (Hub)'
                                    : 'Open Junction (Hub)',
                                onAction: _travelMode == 'ONE_WAY' &&
                                        _masterOptions.isNotEmpty
                                    ? () {
                                        setState(() => _travelMode = 'MASTER');
                                        _refreshExplanation(_language);
                                      }
                                    : _openMasterHubRecovery,
                              ),
                              if (_nearestMasterHub != null)
                                Card(
                                  child: ListTile(
                                    leading: const Icon(Icons.hub_rounded,
                                        color: AppColors.navy),
                                    title: Text(_nearestMasterHub!.name,
                                        style: const TextStyle(
                                            fontWeight: FontWeight.w700)),
                                    subtitle: Text(
                                        '${_nearestMasterHub!.routeCount} routes • ${_nearestMasterHub!.walkingDistanceM} m away'),
                                    trailing: const Icon(
                                        Icons.chevron_right_rounded),
                                    onTap: _openMasterHubRecovery,
                                  ),
                                ),
                            ],
                          )
                        : ListView(
                            padding: const EdgeInsets.all(16),
                            children: [
                              if (_coverageNote != null &&
                                  _coverageNote!.isNotEmpty)
                                Container(
                                  margin: const EdgeInsets.only(bottom: 12),
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 14, vertical: 10),
                                  decoration: BoxDecoration(
                                    color: AppColors.scheduledAmberBg,
                                    borderRadius: BorderRadius.circular(14),
                                  ),
                                  child: Row(
                                    children: [
                                      const Icon(Icons.info_outline_rounded,
                                          size: 18,
                                          color: AppColors.scheduledAmber),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: Text(
                                          _coverageNote!,
                                          style: const TextStyle(
                                            fontSize: 12.5,
                                            fontWeight: FontWeight.w600,
                                            color: AppColors.textPrimary,
                                          ),
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              if (_explanation != null)
                                Container(
                                  margin: const EdgeInsets.only(bottom: 14),
                                  padding: const EdgeInsets.all(15),
                                  decoration: BoxDecoration(
                                    color: AppColors.primarySoft,
                                    borderRadius: BorderRadius.circular(18),
                                    border: Border.all(
                                        color: AppColors.primaryBorder),
                                  ),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Row(
                                        children: [
                                          const Icon(Icons.auto_awesome_rounded,
                                              color: AppColors.navy, size: 18),
                                          const SizedBox(width: 6),
                                          const Text(
                                            'Smart Guide',
                                            style: TextStyle(
                                              fontWeight: FontWeight.w800,
                                              color: AppColors.navy,
                                            ),
                                          ),
                                          const Spacer(),
                                          IconButton(
                                            tooltip: 'Listen',
                                            visualDensity:
                                                VisualDensity.compact,
                                            onPressed: () => _tts.speakText(
                                              languageCode: _language,
                                              text: _explanation!.summary,
                                            ),
                                            icon: const Icon(
                                                Icons.volume_up_rounded,
                                                color: AppColors.navy,
                                                size: 20),
                                          ),
                                          SegmentedButton<String>(
                                            segments: const [
                                              ButtonSegment(
                                                  value: 'en',
                                                  label: Text('EN')),
                                              ButtonSegment(
                                                  value: 'hi',
                                                  label: Text('हिं')),
                                              ButtonSegment(
                                                  value: 'mr',
                                                  label: Text('मर')),
                                            ],
                                            selected: {_language},
                                            onSelectionChanged: (val) =>
                                                _refreshExplanation(val.first),
                                            style: const ButtonStyle(
                                              visualDensity:
                                                  VisualDensity.compact,
                                            ),
                                          ),
                                        ],
                                      ),
                                      const SizedBox(height: 8),
                                      Text(
                                        _explanation!.summary,
                                        style: const TextStyle(
                                          fontSize: 13.5,
                                          height: 1.45,
                                          color: AppColors.textPrimary,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              if (visibleOptions.any((o) => !o.isPast)) ...[
                                Padding(
                                  padding: const EdgeInsets.only(bottom: 12),
                                  child: Builder(
                                    builder: (context) {
                                      final bestOpt = visibleOptions
                                          .firstWhere((o) => !o.isPast);
                                      return ElevatedButton.icon(
                                        onPressed: () {
                                          context.push(
                                            '/navigate',
                                            extra: {
                                              'option': bestOpt,
                                              'destName': _destName,
                                              'destLat': _destLat,
                                              'destLng': _destLng,
                                              'language': _language,
                                            },
                                          );
                                        },
                                        icon: const Icon(
                                            Icons.navigation_rounded),
                                        label: Text(
                                          'Start Auto-Tracking (${bestOpt.routeTitle ?? 'Best Route'} • in ${bestOpt.nextBusEtaMin} min)',
                                          overflow: TextOverflow.ellipsis,
                                        ),
                                      );
                                    },
                                  ),
                                ),
                              ],
                              Padding(
                                padding: const EdgeInsets.only(bottom: 10),
                                child: Text(
                                  _travelMode == 'ONE_WAY'
                                      ? 'Showing ${visibleOptions.length} upcoming direct route${visibleOptions.length == 1 ? '' : 's'} (tap 24h Timeline for daily runs & all stops)'
                                      : _travelMode == 'PAST'
                                          ? 'Showing ${visibleOptions.length} recently departed option${visibleOptions.length == 1 ? '' : 's'} • Tap any card for full 24h schedule'
                                          : 'Showing ${visibleOptions.length} connecting route${visibleOptions.length == 1 ? '' : 's'} (with interchange hub)',
                                  style: const TextStyle(
                                    fontSize: 13,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.textSecondary,
                                  ),
                                ),
                              ),
                              for (final option in visibleOptions)
                                Padding(
                                  padding: const EdgeInsets.only(bottom: 14),
                                  child: JourneyCard(
                                    option: option,
                                    onSelect: () {
                                      final firstLeg = option.legs
                                          .where((l) => l.isBus)
                                          .cast<JourneyLeg?>()
                                          .firstOrNull;
                                      if (option.isPast &&
                                          firstLeg?.routeId != null) {
                                        context.push(
                                          '/routes/${firstLeg!.routeId}/schedule',
                                          extra: {
                                            'stopId':
                                                firstLeg.boardStop?.stopId,
                                            'routeNumber': firstLeg.routeNumber,
                                            if (firstLeg.alightStop?.stopId !=
                                                null)
                                              'destStopId':
                                                  firstLeg.alightStop!.stopId,
                                            'destName': _destName,
                                          },
                                        );
                                        return;
                                      }
                                      context.push(
                                        '/navigate',
                                        extra: {
                                          'option': option,
                                          'destName': _destName,
                                          'destLat': _destLat,
                                          'destLng': _destLng,
                                          'language': _language,
                                        },
                                      );
                                    },
                                  ),
                                ),
                              if (_nearestMasterHub != null)
                                Card(
                                  color: const Color(0xFFFFFBEB),
                                  child: ListTile(
                                    leading: const Icon(Icons.alt_route_rounded,
                                        color: AppColors.scheduledAmber),
                                    title: const Text(
                                      'Missed your ride? View Junction (Hub)',
                                      style: TextStyle(
                                          fontWeight: FontWeight.w700,
                                          fontSize: 14),
                                    ),
                                    subtitle: Text(
                                      '${_nearestMasterHub!.name} (${_nearestMasterHub!.routeCount} routes, ${_nearestMasterHub!.walkingDistanceM} m away)',
                                    ),
                                    trailing: const Icon(
                                        Icons.chevron_right_rounded),
                                    onTap: _openMasterHubRecovery,
                                  ),
                                ),
                            ],
                          ),
          ),
        ],
      ),
    );
  }
}

class _ModeTabButton extends StatelessWidget {
  final bool selected;
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  const _ModeTabButton({
    required this.selected,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return Material(
      color: selected ? AppColors.navy : AppColors.background,
      borderRadius: BorderRadius.circular(14),
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(14),
            border: Border.all(
              color: selected ? AppColors.navy : AppColors.border,
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Icon(icon,
                      size: 16,
                      color: selected ? Colors.white : AppColors.navy),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      title,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 13.5,
                        fontWeight: FontWeight.w800,
                        color: selected ? Colors.white : AppColors.textPrimary,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 2),
              Text(
                subtitle,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 11,
                  color: selected
                      ? Colors.white.withValues(alpha: 0.85)
                      : AppColors.textSecondary,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
