# TRACKER — Product Requirements Document (MVP)

## 1. Product Vision
Make public bus travel across Mumbai as effortless as ordering a cab: open **TRACKER**, share your location, pick your destination, and immediately see which bus to catch, when it arrives, and step-by-step boarding and alighting guidance.

## 2. Core Principle
> **The user should not need to understand bus routes. The application understands them and guides the user.**

## 3. Target Geography & Operators (MVP)
- **City / Region:** Mumbai Metropolitan Region (MMR)
- **Operators:** BEST, TMT, NMMT, and additional regional operators via an operator-agnostic internal data model
- **Mode:** Public buses only (MVP)

## 4. MVP Modules & Priorities
| Module | MVP Capability | Priority |
|---|---|---|
| Location | Detect current GPS position & manual location fallback | Critical |
| Bus Stops | Discover nearby stops with walking distance & route summary | Critical |
| Destination | Fast search across Mumbai stops, landmarks, and saved places | Critical |
| Bus Arrivals | Upcoming buses with explicit **Live GPS** vs **Scheduled** tags | Critical |
| Route Matching | Direct and 1-transfer multi-operator journeys ranked by time & walk | Critical |
| AI Assistant | Plain-language recommendation & step-by-step journey explanation | High |
| Daily Commute | Saved Home, Office, College, and custom favourite places | High |

## 5. Five Core Screens
1. **Home:** Current location status, destination search, saved places quick-pills (`Home`, `Office`, `College`), nearby stops preview.
2. **Nearby Bus Stops:** Configurable radius filter (`300m`, `500m`, `1km`), walking time/distance, serving routes and travel direction.
3. **Destination Results:** Top 3 recommended options (Direct, 1-Transfer, Alternative) with total time, walk distance, operator badges, and arrival countdown.
4. **Bus Arrival Board:** Real-time/scheduled countdown board per stop with explicit `LIVE GPS` / `SCHEDULED` badges and destination headsigns.
5. **Journey Navigation:** Active step-by-step companion (walk to stop, boarding alert, stop counter, get-off alert, final walk).
