import 'package:audioplayers/audioplayers.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:tracker/core/config/app_config.dart';

class ArrivalAlarmService {
  final FlutterTts _tts = FlutterTts();
  final AudioPlayer _player = AudioPlayer();
  final Dio _dio = Dio(
    BaseOptions(
      baseUrl: AppConfig.apiBaseUrl,
      connectTimeout: const Duration(seconds: 3),
      receiveTimeout: const Duration(seconds: 12),
    ),
  );
  bool _initialized = false;
  String? _activeVoiceName;

  String? get activeVoiceName => _activeVoiceName;

  Future<void> _ensureInit() async {
    if (_initialized) return;
    try {
      await _tts.setSpeechRate(kIsWeb ? 1.0 : 0.54);
      await _tts.setVolume(1.0);
      await _tts.setPitch(1.06);
      _initialized = true;
    } catch (_) {}
  }

  /// Picks the highest-quality voice; returns true if a Natural/Neural/Google human-like voice matched.
  Future<bool> _selectNaturalVoice(String languageCode) async {
    try {
      await _ensureInit();
      final targetPrefix = switch (languageCode) {
        'hi' => 'hi',
        'mr' => 'mr',
        _ => 'en',
      };
      final locale = switch (languageCode) {
        'hi' => 'hi-IN',
        'mr' => 'mr-IN',
        _ => 'en-IN',
      };
      await _tts.setLanguage(locale);

      dynamic rawVoices;
      for (int attempt = 0; attempt < 3; attempt++) {
        rawVoices = await _tts.getVoices;
        if (rawVoices is List && rawVoices.isNotEmpty) break;
        await Future<void>.delayed(const Duration(milliseconds: 160));
      }
      if (rawVoices is! List || rawVoices.isEmpty) return false;

      Map<String, String>? bestVoice;
      int bestScore = -1;
      bool bestIsNeural = false;

      for (final item in rawVoices) {
        if (item is! Map) continue;
        final name = (item['name'] ?? '').toString();
        final loc = (item['locale'] ?? '').toString();
        final nameL = name.toLowerCase();
        final locL = loc.toLowerCase().replaceAll('_', '-');

        if (!locL.startsWith(targetPrefix)) continue;

        final isNeural = nameL.contains('natural') ||
            nameL.contains('neural') ||
            nameL.contains('online') ||
            nameL.contains('google');

        int score = 1;
        if (locL == locale.toLowerCase() || locL.contains('-in')) {
          score += 20;
        }
        if (nameL.contains('natural') || nameL.contains('neural')) score += 60;
        if (nameL.contains('online')) score += 40;
        if (nameL.contains('google')) score += 35;
        if (nameL.contains('india') || nameL.contains('indian')) score += 15;
        for (final preferred in [
          'neerja',
          'swara',
          'aarohi',
          'prabhat',
          'madhur',
          'manohar',
          'ananya',
          'kavya',
          'raveena',
          'lekha',
        ]) {
          if (nameL.contains(preferred)) score += 35;
        }

        if (score > bestScore) {
          bestScore = score;
          bestVoice = {'name': name, 'locale': loc};
          bestIsNeural = isNeural;
        }
      }

      if (bestVoice != null) {
        _activeVoiceName = bestVoice['name'];
        await _tts.setVoice(bestVoice);
        return bestIsNeural;
      }
    } catch (_) {}
    return false;
  }

  static String messageFor({
    required String languageCode,
    required String stopName,
    required bool isEarlyWarning,
  }) {
    final cleanStop = stopName.replaceAll('/', ', ').trim();
    if (isEarlyWarning) {
      return switch (languageCode) {
        'hi' =>
          'सुनिए! अगला स्टॉप $cleanStop ही है। कृपया उतरने के लिए तैयार हो जाइए।',
        'mr' =>
          'लक्ष द्या! पुढचा थांबा $cleanStop आहे. कृपया उतरण्याची तयारी करा.',
        _ =>
          'Heads up! $cleanStop is the very next stop. Please get ready to step off.',
      };
    }
    return switch (languageCode) {
      'hi' =>
        'सर, आपका डेस्टिनेशन $cleanStop आ चुका है! कृपया अब बस से उतर जाइए।',
      'mr' =>
        'सर, तुमचे गंतव्यस्थान $cleanStop आले आहे! कृपया आता बसमधून उतरा.',
      _ =>
        'Sir, you have arrived at $cleanStop! Please step off the bus now.',
    };
  }

  Future<bool> _tryPlayBackendAudio({
    required String languageCode,
    required String text,
    required bool preferNeuralOnly,
  }) async {
    try {
      _dio.options.baseUrl = AppConfig.runtimeApiBaseUrl;
      final res = await _dio.get<List<int>>(
        '/assistant/speak',
        queryParameters: {
          'text': text,
          'language': languageCode,
          'prefer_neural_only': preferNeuralOnly,
        },
        options: Options(responseType: ResponseType.bytes),
      );
      final bytes = res.data;
      if (res.statusCode == 200 && bytes != null && bytes.isNotEmpty) {
        final engine = res.headers.value('x-voice-engine') ?? 'backend';
        _activeVoiceName = engine == 'gemini-human'
            ? 'Gemini Human Indian Voice'
            : 'Standard gTTS (Use Edge or Gemini key for human voice)';
        await _player.stop();
        await _player.play(BytesSource(Uint8List.fromList(bytes)));
        return true;
      }
    } catch (_) {}
    return false;
  }

  Future<void> speakText({
    required String languageCode,
    required String text,
  }) async {
    // 1. Best: Gemini Native Human Voice (if LLM_API_KEY configured on backend)
    final playedGemini = await _tryPlayBackendAudio(
      languageCode: languageCode,
      text: text,
      preferNeuralOnly: true,
    );
    if (playedGemini) return;

    // 2. Free & Natural: Browser/Device Neural Indian Voices (Edge Neerja/Swara/Aarohi or Chrome Google हिन्दी)
    final hasNaturalDeviceVoice = await _selectNaturalVoice(languageCode);
    if (hasNaturalDeviceVoice) {
      try {
        await _tts.stop();
        await _tts.speak(text);
        return;
      } catch (_) {}
    }

    // 3. Fallback: Backend gTTS (Indian co.in / hi / mr)
    final playedGtts = await _tryPlayBackendAudio(
      languageCode: languageCode,
      text: text,
      preferNeuralOnly: false,
    );
    if (playedGtts) return;

    // 4. Offline device TTS fallback
    try {
      await _ensureInit();
      await _tts.stop();
      await _tts.speak(text);
    } catch (_) {}
  }

  Future<String> triggerAlarm({
    required String languageCode,
    required String stopName,
    bool isEarlyWarning = false,
  }) async {
    final message = messageFor(
      languageCode: languageCode,
      stopName: stopName,
      isEarlyWarning: isEarlyWarning,
    );
    try {
      await SystemSound.play(SystemSoundType.alert);
      await HapticFeedback.heavyImpact();
      await Future<void>.delayed(const Duration(milliseconds: 180));
    } catch (_) {}
    await speakText(languageCode: languageCode, text: message);
    return message;
  }

  Future<void> dispose() async {
    try {
      await _player.dispose();
      await _tts.stop();
    } catch (_) {}
  }
}
