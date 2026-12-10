import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/theme/app_theme.dart';
import 'package:tracker/features/bus_arrivals/arrival_board_screen.dart';
import 'package:tracker/features/bus_routes/route_schedule_screen.dart';
import 'package:tracker/features/bus_stops/nearby_stops_screen.dart';
import 'package:tracker/features/destination_search/destination_search_screen.dart';
import 'package:tracker/features/home/home_screen.dart';
import 'package:tracker/features/hubs/master_hub_screen.dart';
import 'package:tracker/features/journey_planner/destination_results_screen.dart';
import 'package:tracker/features/live_tracking/journey_navigation_screen.dart';
import 'package:tracker/features/trains/train_hub_screen.dart';
import 'package:tracker/features/welcome/welcome_screen.dart';
import 'package:tracker/shared/models/transit_models.dart';

final _router = GoRouter(
  initialLocation: '/welcome',
  routes: [
    GoRoute(
      path: '/welcome',
      builder: (_, __) => const WelcomeScreen(),
    ),
    GoRoute(
      path: '/',
      builder: (_, __) => const HomeScreen(),
    ),
    GoRoute(
      path: '/nearby-stops',
      builder: (_, __) => const NearbyStopsScreen(),
    ),
    GoRoute(
      path: '/search',
      builder: (_, state) {
        final args = (state.extra as Map<String, dynamic>?) ?? {};
        return DestinationSearchScreen(
          isSelectingOrigin: args['isSelectingOrigin'] as bool? ?? false,
          returnToCaller: args['returnToCaller'] as bool? ?? false,
        );
      },
    ),
    GoRoute(
      path: '/results',
      builder: (_, state) {
        final args = state.extra as Map<String, dynamic>;
        return DestinationResultsScreen(
          destLat: args['destLat'] as double,
          destLng: args['destLng'] as double,
          destName: args['destName'] as String,
        );
      },
    ),
    GoRoute(
      path: '/stops/:stopId/arrivals',
      builder: (_, state) {
        final raw = state.extra;
        if (raw is Map<String, dynamic>) {
          return ArrivalBoardScreen(
            stopId: state.pathParameters['stopId']!,
            stopName: (raw['stopName'] as String?) ?? 'Bus Stop',
            initialDestLat: raw['destLat'] as double?,
            initialDestLng: raw['destLng'] as double?,
            initialDestName: raw['destName'] as String?,
          );
        }
        return ArrivalBoardScreen(
          stopId: state.pathParameters['stopId']!,
          stopName: (raw as String?) ?? 'Bus Stop',
        );
      },
    ),
    GoRoute(
      path: '/routes/:routeId/schedule',
      builder: (_, state) {
        final args = (state.extra as Map<String, dynamic>?) ?? {};
        return RouteScheduleScreen(
          routeId: state.pathParameters['routeId']!,
          stopId: args['stopId'] as String?,
          routeNumberHint: args['routeNumber'] as String?,
          destStopId: args['destStopId'] as String?,
          destName: args['destName'] as String?,
        );
      },
    ),
    GoRoute(
      path: '/hubs',
      builder: (_, state) {
        final args = (state.extra as Map<String, dynamic>?) ?? {};
        return MasterHubScreen(
          destLat: args['destLat'] as double?,
          destLng: args['destLng'] as double?,
          destName: args['destName'] as String?,
        );
      },
    ),
    GoRoute(
      path: '/trains',
      builder: (_, state) {
        final args = (state.extra as Map<String, dynamic>?) ?? {};
        return TrainHubScreen(
          initialTab: args['tab'] as int? ?? 0,
          initialOperator: args['operator'] as String?,
        );
      },
    ),
    GoRoute(
      path: '/buses',
      builder: (_, state) {
        final args = (state.extra as Map<String, dynamic>?) ?? {};
        return TrainHubScreen(
          isBusMode: true,
          initialTab: args['tab'] as int? ?? 0,
          initialOperator: args['operator'] as String?,
        );
      },
    ),
    GoRoute(
      path: '/navigate',
      builder: (_, state) {
        final args = state.extra as Map<String, dynamic>;
        return JourneyNavigationScreen(
          option: args['option'] as JourneyOption,
          destName: args['destName'] as String,
          destLat: args['destLat'] as double?,
          destLng: args['destLng'] as double?,
          initialLanguage: (args['language'] as String?) ?? 'en',
          initialBoarded: args['initialBoarded'] as bool? ?? false,
          initialStopIndex: args['initialStopIndex'] as int? ?? 0,
        );
      },
    ),
  ],
);

class TrackerApp extends StatelessWidget {
  const TrackerApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp.router(
      title: 'Findit',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      routerConfig: _router,
    );
  }
}
