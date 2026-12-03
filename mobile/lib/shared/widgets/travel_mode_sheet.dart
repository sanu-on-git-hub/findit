import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:tracker/core/location/location_service.dart';
import 'package:tracker/core/theme/app_theme.dart';

IconData iconForTravelMode(TravelPreferenceMode mode) {
  return switch (mode) {
    TravelPreferenceMode.all => Icons.commute_rounded,
    TravelPreferenceMode.bus => Icons.directions_bus_rounded,
    TravelPreferenceMode.cityBus => Icons.directions_bus_rounded,
    TravelPreferenceMode.expressBus => Icons.airport_shuttle_rounded,
    TravelPreferenceMode.train => Icons.directions_railway_rounded,
    TravelPreferenceMode.local => Icons.train_rounded,
    TravelPreferenceMode.expressTrain => Icons.directions_railway_rounded,
    TravelPreferenceMode.metro => Icons.subway_rounded,
    TravelPreferenceMode.mono => Icons.tram_rounded,
  };
}

/// Hierarchical Primary Tabs (`All` | `Bus` | `Train`) + Context Sub-Tabs.
class TransitModeSelectorBar extends StatelessWidget {
  final TravelPreferenceMode selectedMode;
  final ValueChanged<TravelPreferenceMode> onModeSelected;

  const TransitModeSelectorBar({
    super.key,
    required this.selectedMode,
    required this.onModeSelected,
  });

  @override
  Widget build(BuildContext context) {
    final activeCategory = selectedMode.category; // all | bus | train
    final subModes = activeCategory == 'all'
        ? const <TravelPreferenceMode>[]
        : TravelPreferenceMode.subModesForCategory(activeCategory);

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            _PrimaryTab(
              label: 'All',
              icon: Icons.commute_rounded,
              selected: activeCategory == 'all',
              onTap: () => onModeSelected(TravelPreferenceMode.all),
            ),
            const SizedBox(width: 8),
            _PrimaryTab(
              label: 'Bus',
              icon: Icons.directions_bus_rounded,
              selected: activeCategory == 'bus',
              onTap: () {
                if (activeCategory != 'bus') {
                  onModeSelected(TravelPreferenceMode.bus);
                }
              },
            ),
            const SizedBox(width: 8),
            _PrimaryTab(
              label: 'Train / Metro',
              icon: Icons.directions_railway_rounded,
              selected: activeCategory == 'train',
              onTap: () {
                if (activeCategory != 'train') {
                  onModeSelected(TravelPreferenceMode.train);
                }
              },
            ),
          ],
        ),
        if (subModes.isNotEmpty) ...[
          const SizedBox(height: 8),
          SizedBox(
            height: 36,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              itemCount: subModes.length,
              separatorBuilder: (_, __) => const SizedBox(width: 7),
              itemBuilder: (_, idx) {
                final sub = subModes[idx];
                final isSelected = selectedMode == sub;
                return ChoiceChip(
                  avatar: Icon(
                    iconForTravelMode(sub),
                    size: 14,
                    color: isSelected
                        ? AppColors.primaryDark
                        : AppColors.textSecondary,
                  ),
                  label: Text(
                    sub.shortLabel,
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight:
                          isSelected ? FontWeight.w800 : FontWeight.w600,
                    ),
                  ),
                  selected: isSelected,
                  visualDensity: VisualDensity.compact,
                  onSelected: (_) => onModeSelected(sub),
                );
              },
            ),
          ),
        ],
      ],
    );
  }
}

class _PrimaryTab extends StatelessWidget {
  final String label;
  final IconData icon;
  final bool selected;
  final VoidCallback onTap;

  const _PrimaryTab({
    required this.label,
    required this.icon,
    required this.selected,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 8),
          decoration: BoxDecoration(
            color: selected ? AppColors.primary : Colors.white,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(
              color: selected ? AppColors.primaryDark : AppColors.border,
              width: selected ? 1.5 : 1,
            ),
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                icon,
                size: 17,
                color: selected ? Colors.white : AppColors.textPrimary,
              ),
            const SizedBox(width: 6),
              Text(
                label,
                style: TextStyle(
                  fontSize: 13.5,
                  fontWeight: FontWeight.w800,
                  color: selected ? Colors.white : AppColors.textPrimary,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Bottom-docked `All | Bus | Train` bar that opens Bus or Rail/Metro/Mono sub-tabs right above it when tapped.
class TransitBottomDockBar extends StatefulWidget {
  final TravelPreferenceMode selectedMode;
  final ValueChanged<TravelPreferenceMode> onModeSelected;

  const TransitBottomDockBar({
    super.key,
    required this.selectedMode,
    required this.onModeSelected,
  });

  @override
  State<TransitBottomDockBar> createState() => _TransitBottomDockBarState();
}

class _TransitBottomDockBarState extends State<TransitBottomDockBar> {
  bool _subTrayExpanded = false;

  @override
  void didUpdateWidget(covariant TransitBottomDockBar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.selectedMode.category == 'all') {
      _subTrayExpanded = false;
    } else if (oldWidget.selectedMode.category != widget.selectedMode.category) {
      _subTrayExpanded = true;
    }
  }

  void _handleCategoryTap(String category) {
    if (category == 'all') {
      setState(() => _subTrayExpanded = false);
      widget.onModeSelected(TravelPreferenceMode.all);
      return;
    }
    final activeCategory = widget.selectedMode.category;
    if (activeCategory == category) {
      setState(() => _subTrayExpanded = !_subTrayExpanded);
    } else {
      setState(() => _subTrayExpanded = true);
      widget.onModeSelected(
        category == 'bus'
            ? TravelPreferenceMode.bus
            : TravelPreferenceMode.train,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final activeCategory = widget.selectedMode.category;
    final subModes = activeCategory == 'all'
        ? const <TravelPreferenceMode>[]
        : TravelPreferenceMode.subModesForCategory(activeCategory);
    final showSubTray = _subTrayExpanded && subModes.isNotEmpty;

    return SafeArea(
      top: false,
      child: Container(
        decoration: const BoxDecoration(
          color: Colors.white,
          border: Border(top: BorderSide(color: AppColors.border)),
          boxShadow: [
            BoxShadow(
              color: Color(0x14000000),
              blurRadius: 12,
              offset: Offset(0, -3),
            ),
          ],
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (showSubTray)
              Container(
                width: double.infinity,
                padding: const EdgeInsets.fromLTRB(12, 8, 8, 6),
                decoration: const BoxDecoration(
                  color: AppColors.primarySoft,
                  border: Border(bottom: BorderSide(color: AppColors.border)),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Text(
                          activeCategory == 'bus'
                              ? 'BUS SUB-OPTIONS'
                              : 'TRAIN, EXPRESS, METRO & MONORAIL',
                          style: const TextStyle(
                            fontSize: 10.5,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 0.6,
                            color: AppColors.primaryDark,
                          ),
                        ),
                        const Spacer(),
                        if (activeCategory == 'train')
                          Padding(
                            padding: const EdgeInsets.only(right: 8),
                            child: InkWell(
                              borderRadius: BorderRadius.circular(10),
                              onTap: () => context.push('/trains', extra: {
                                'tab': 0,
                                'operator': widget.selectedMode ==
                                        TravelPreferenceMode.expressTrain
                                    ? 'IR'
                                    : widget.selectedMode ==
                                            TravelPreferenceMode.metro
                                        ? 'METRO'
                                        : widget.selectedMode ==
                                                TravelPreferenceMode.mono
                                            ? 'MONO'
                                            : null,
                              }),
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 8, vertical: 3),
                                decoration: BoxDecoration(
                                  color: AppColors.navy,
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: const Text(
                                  'All Trains Hub →',
                                  style: TextStyle(
                                    color: Colors.white,
                                    fontSize: 10.5,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                              ),
                            ),
                          ),
                        InkWell(
                          borderRadius: BorderRadius.circular(12),
                          onTap: () =>
                              setState(() => _subTrayExpanded = false),
                          child: const Padding(
                            padding: EdgeInsets.symmetric(
                                horizontal: 6, vertical: 2),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  'Hide',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.textSecondary,
                                  ),
                                ),
                                Icon(Icons.keyboard_arrow_down_rounded,
                                    size: 16, color: AppColors.textSecondary),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    SizedBox(
                      height: 36,
                      child: ListView.separated(
                        scrollDirection: Axis.horizontal,
                        itemCount: subModes.length,
                        separatorBuilder: (_, __) => const SizedBox(width: 7),
                        itemBuilder: (_, idx) {
                          final sub = subModes[idx];
                          final isSelected = widget.selectedMode == sub;
                          return ChoiceChip(
                            avatar: Icon(
                              iconForTravelMode(sub),
                              size: 14,
                              color: isSelected
                                  ? Colors.white
                                  : AppColors.primaryDark,
                            ),
                            label: Text(
                              sub.shortLabel,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: isSelected
                                    ? Colors.white
                                    : AppColors.textPrimary,
                              ),
                            ),
                            selected: isSelected,
                            selectedColor: AppColors.primary,
                            backgroundColor: Colors.white,
                            visualDensity: VisualDensity.compact,
                            onSelected: (_) => widget.onModeSelected(sub),
                          );
                        },
                      ),
                    ),
                  ],
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
              child: Row(
                children: [
                  _DockItem(
                    label: 'All',
                    icon: Icons.commute_rounded,
                    selected: activeCategory == 'all',
                    onTap: () => _handleCategoryTap('all'),
                  ),
                  const SizedBox(width: 8),
                  _DockItem(
                    label: activeCategory == 'bus' &&
                            widget.selectedMode != TravelPreferenceMode.bus
                        ? 'Bus • ${widget.selectedMode.shortLabel}'
                        : 'Bus',
                    icon: Icons.directions_bus_rounded,
                    selected: activeCategory == 'bus',
                    hasSubMenu: true,
                    expanded: showSubTray && activeCategory == 'bus',
                    onTap: () => _handleCategoryTap('bus'),
                  ),
                  const SizedBox(width: 8),
                  _DockItem(
                    label: activeCategory == 'train' &&
                            widget.selectedMode != TravelPreferenceMode.train
                        ? widget.selectedMode.shortLabel
                        : 'Train / Metro',
                    icon: Icons.directions_railway_rounded,
                    selected: activeCategory == 'train',
                    hasSubMenu: true,
                    expanded: showSubTray && activeCategory == 'train',
                    onTap: () => _handleCategoryTap('train'),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _DockItem extends StatelessWidget {
  final String label;
  final IconData icon;
  final bool selected;
  final bool hasSubMenu;
  final bool expanded;
  final VoidCallback onTap;

  const _DockItem({
    required this.label,
    required this.icon,
    required this.selected,
    required this.onTap,
    this.hasSubMenu = false,
    this.expanded = false,
  });

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 6),
          decoration: BoxDecoration(
            color: selected ? AppColors.navy : AppColors.background,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
              color: selected ? AppColors.navy : AppColors.border,
            ),
            boxShadow: selected
                ? const [
                    BoxShadow(
                      color: Color(0x1F0F172A),
                      blurRadius: 6,
                      offset: Offset(0, 2),
                    ),
                  ]
                : null,
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                icon,
                size: 18,
                color: selected ? Colors.white : AppColors.textPrimary,
              ),
              const SizedBox(width: 5),
              Flexible(
                child: Text(
                  label,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w800,
                    color: selected ? Colors.white : AppColors.textPrimary,
                  ),
                ),
              ),
              if (hasSubMenu) ...[
                const SizedBox(width: 2),
                Icon(
                  expanded
                      ? Icons.keyboard_arrow_down_rounded
                      : Icons.keyboard_arrow_up_rounded,
                  size: 15,
                  color: selected ? Colors.white70 : AppColors.textSecondary,
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

Future<TravelPreferenceMode?> showTravelModePickerSheet(
  BuildContext context,
  WidgetRef ref, {
  required String locationLabel,
}) {
  final currentMode = ref.read(preferredTravelModeProvider);
  return showModalBottomSheet<TravelPreferenceMode>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (ctx) => SafeArea(
      child: DraggableScrollableSheet(
        expand: false,
        initialChildSize: 0.72,
        minChildSize: 0.45,
        maxChildSize: 0.92,
        builder: (_, scrollController) => ListView(
          controller: scrollController,
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
          children: [
            Text(
              'Location set: $locationLabel',
              style: const TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w700,
                color: AppColors.liveGreen,
              ),
            ),
            const SizedBox(height: 4),
            const Text(
              'How would you like to travel?',
              style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 4),
            const Text(
              'Pick Bus, Train, Metro, Monorail, or Interstate Express to see nearest stations & exact timings.',
              style: TextStyle(color: AppColors.textSecondary, fontSize: 13),
            ),
            const SizedBox(height: 12),
            for (final section in [
              (null, [TravelPreferenceMode.all]),
              (
                'BUS OPTIONS',
                TravelPreferenceMode.subModesForCategory('bus')
              ),
              (
                'TRAIN, METRO & MONORAIL',
                TravelPreferenceMode.subModesForCategory('train')
              ),
            ]) ...[
              if (section.$1 != null)
                Padding(
                  padding: const EdgeInsets.fromLTRB(2, 10, 2, 6),
                  child: Text(
                    section.$1!,
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w800,
                      color: AppColors.textSecondary,
                      letterSpacing: 0.6,
                    ),
                  ),
                ),
              for (final mode in section.$2)
                Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                    side: BorderSide(
                      color: currentMode == mode
                          ? AppColors.primary
                          : AppColors.border,
                      width: currentMode == mode ? 1.8 : 1,
                    ),
                  ),
                  child: ListTile(
                    leading: CircleAvatar(
                      backgroundColor: currentMode == mode
                          ? AppColors.primary
                          : AppColors.primarySoft,
                      child: Icon(
                        iconForTravelMode(mode),
                        color: currentMode == mode
                            ? Colors.white
                            : AppColors.primaryDark,
                      ),
                    ),
                    title: Text(
                      mode.title,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    subtitle: Text(mode.subtitle,
                        style: const TextStyle(fontSize: 12.5)),
                    trailing: currentMode == mode
                        ? const Icon(Icons.check_circle_rounded,
                            color: AppColors.primary)
                        : const Icon(Icons.chevron_right_rounded),
                    onTap: () {
                      ref.read(preferredTravelModeProvider.notifier).state =
                          mode;
                      Navigator.pop(ctx, mode);
                    },
                  ),
                ),
            ],
          ],
        ),
      ),
    ),
  );
}
