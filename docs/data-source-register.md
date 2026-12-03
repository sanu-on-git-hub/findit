# TRACKER — Mumbai Data Source Register

| Operator | Coverage | Static Schedule Source | Live GPS Source | Adapter Path | Integration Notes |
|---|---|---|---|---|---|
| **BEST** | Mumbai City & Suburbs | Authorized BEST / GTFS feed (`stops`, `routes`, `trips`, `stop_times`) | Authorized BEST ITMS / GTFS-RT VehiclePositions & TripUpdates | `backend/app/integrations/best/` | Primary launch operator; verify license & freshness before production |
| **TMT** | Thane & Mumbai corridors | TMT schedule dataset / GTFS normalization | TMT authorized AVL/GPS feed (fallback to scheduled) | `backend/app/integrations/tmt/` | Scoped under `operator_code='TMT'` |
| **NMMT** | Navi Mumbai & Mumbai corridors | NMMT schedule dataset / GTFS normalization | NMMT authorized GPS feed (fallback to scheduled) | `backend/app/integrations/nmmt/` | Scoped under `operator_code='NMMT'` |
| **Other** | MMR regional extensions | Pluggable `BaseTransitAdapter` | Pluggable `BaseTransitAdapter` | `backend/app/integrations/other_operators/` | Add adapter + seed operator row; zero mobile changes required |

> **Policy:** Never scrape third-party consumer apps. Use authorized operator feeds, open civic datasets (e.g., OpenCity Mumbai for prototyping), or verified GTFS/GTFS-RT feeds.
