import 'package:flutter/material.dart';

class AppColors {
  // Executive Transit Design System: Midnight Slate + Cobalt Blue + Emerald Live
  static const navy = Color(0xFF0F172A);
  static const navySoft = Color(0xFF1E293B);

  static const primary = Color(0xFF2563EB);
  static const primaryDark = Color(0xFF1D4ED8);
  static const primarySoft = Color(0xFFEFF6FF);
  static const primaryBorder = Color(0xFFBFDBFE);

  static const background = Color(0xFFF8FAFC);
  static const surface = Colors.white;
  static const border = Color(0xFFE2E8F0);
  static const textPrimary = Color(0xFF0F172A);
  static const textSecondary = Color(0xFF64748B);

  static const liveGreen = Color(0xFF16A34A);
  static const liveGreenBg = Color(0xFFECFDF5);
  static const scheduledAmber = Color(0xFFD97706);
  static const scheduledAmberBg = Color(0xFFFEF3C7);
  static const heavyRed = Color(0xFFDC2626);
  static const heavyRedBg = Color(0xFFFEF2F2);

  // Distinct Pan-India operator brand colors for instant visual scanning
  static const bestCrimson = Color(0xFFDC2626);
  static const tmtTeal = Color(0xFF0E7490);
  static const nmmtIndigo = Color(0xFF4338CA);
}

class AppTheme {
  static ThemeData light() {
    final base = ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(
        seedColor: AppColors.primary,
        primary: AppColors.primary,
        secondary: AppColors.navySoft,
        surface: AppColors.surface,
      ),
      scaffoldBackgroundColor: AppColors.background,
    );

    return base.copyWith(
      appBarTheme: const AppBarTheme(
        backgroundColor: AppColors.surface,
        foregroundColor: AppColors.textPrimary,
        elevation: 0,
        scrolledUnderElevation: 0.5,
        surfaceTintColor: Colors.transparent,
        centerTitle: false,
        titleTextStyle: TextStyle(
          color: AppColors.textPrimary,
          fontSize: 18,
          fontWeight: FontWeight.w800,
          letterSpacing: -0.2,
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: AppColors.border,
        thickness: 1,
        space: 1,
      ),
      cardTheme: CardThemeData(
        color: AppColors.surface,
        elevation: 0.5,
        shadowColor: const Color(0x0D0F172A),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(16),
          side: const BorderSide(color: AppColors.border),
        ),
      ),
      chipTheme: base.chipTheme.copyWith(
        selectedColor: AppColors.primarySoft,
        backgroundColor: AppColors.surface,
        side: const BorderSide(color: AppColors.border),
        checkmarkColor: AppColors.primaryDark,
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: AppColors.surface,
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: AppColors.primary, width: 1.6),
        ),
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          backgroundColor: AppColors.navy,
          foregroundColor: Colors.white,
          elevation: 0,
          minimumSize: const Size.fromHeight(48),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          textStyle: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700),
        ),
      ),
      textButtonTheme: TextButtonThemeData(
        style: TextButton.styleFrom(
          foregroundColor: AppColors.primaryDark,
          textStyle: const TextStyle(fontWeight: FontWeight.w700),
        ),
      ),
    );
  }

  static Color operatorColor(String code) {
    switch (code.toUpperCase()) {
      case 'BEST':
        return AppColors.bestCrimson;
      case 'TMT':
      case 'WBTC':
        return AppColors.tmtTeal;
      case 'NMMT':
      case 'BMTC':
        return AppColors.nmmtIndigo;
      case 'DTC':
      case 'APSRTC':
        return const Color(0xFF047857);
      case 'PMPML':
      case 'AMTS':
        return const Color(0xFF0284C7);
      case 'TSRTC':
      case 'GSRTC':
        return const Color(0xFF0F766E);
      case 'MTC':
      case 'TNSTC':
        return const Color(0xFF9F1239);
      case 'RSRTC':
      case 'MSRTC':
      case 'STATE BUS':
        return const Color(0xFFB45309);
      case 'UPSRTC':
      case 'HRTC':
      case 'CTU':
        return const Color(0xFF0369A1);
      case 'KSRTC':
      case 'JKSRTC':
        return const Color(0xFFBE123C);
      case 'OSRTC':
      case 'BSRTC':
      case 'ASTC':
      case 'JCTSL':
        return const Color(0xFF6D28D9);
      case 'KDMT':
        return const Color(0xFF7C3AED);
      case 'VVMT':
        return const Color(0xFF0F766E);
      case 'WR':
        return const Color(0xFF1D4ED8);
      case 'CR':
        return const Color(0xFFB91C1C);
      case 'HR':
        return const Color(0xFF0D9488);
      case 'TH':
        return const Color(0xFF059669);
      case 'METRO':
        return const Color(0xFF0284C7);
      case 'MONO':
        return const Color(0xFF9333EA);
      case 'IR':
        return const Color(0xFF0F172A);
      case 'RAIL':
        return const Color(0xFF3730A3);
      default:
        return AppColors.navySoft;
    }
  }
}
