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
  String? _activeVoiceName;
  String? _lastVoicePreset;
  bool? _backendNeuralAvailable;

  String? get activeVoiceName => _activeVoiceName;

  Future<void> _ensureInit({String voicePreset = 'natural'}) async {
    if (_lastVoicePreset == voicePreset) return;
    try {
      final double rate;
      final double pitch;
      switch (voicePreset) {
        case 'clear':
          rate = kIsWeb ? 0.86 : 0.44;
          pitch = 0.98;
          break;
        case 'fast':
          rate = kIsWeb ? 1.14 : 0.62;
          pitch = 1.05;
          break;
        default:
          rate = kIsWeb ? 0.98 : 0.52;
          pitch = 1.04;
      }
      await _tts.setSpeechRate(rate);
      await _tts.setVolume(1.0);
      await _tts.setPitch(pitch);
      _lastVoicePreset = voicePreset;
    } catch (_) {}
  }

  /// Lists device/browser TTS voices matching [languageCode].
  Future<List<Map<String, String>>> listVoicesForLanguage(
    String languageCode,
  ) async {
    try {
      final targetPrefix = switch (languageCode) {
        'hi' => 'hi',
        'mr' => 'mr',
        _ => 'en',
      };
      dynamic rawVoices;
      for (int attempt = 0; attempt < 3; attempt++) {
        rawVoices = await _tts.getVoices;
        if (rawVoices is List && rawVoices.isNotEmpty) break;
        await Future<void>.delayed(const Duration(milliseconds: 140));
      }
      if (rawVoices is! List || rawVoices.isEmpty) return const [];

      final scored = <({int score, Map<String, String> voice})>[];
      for (final item in rawVoices) {
        if (item is! Map) continue;
        final name = (item['name'] ?? '').toString().trim();
        final loc = (item['locale'] ?? '').toString().trim();
        if (name.isEmpty) continue;
        final locL = loc.toLowerCase().replaceAll('_', '-');
        if (!locL.startsWith(targetPrefix)) continue;

        scored.add((
          score: _scoreVoice(name: name, locL: locL, languageCode: languageCode),
          voice: {'name': name, 'locale': loc},
        ));
      }
      scored.sort((a, b) => b.score.compareTo(a.score));
      return scored.map((e) => e.voice).toList();
    } catch (_) {
      return const [];
    }
  }

  int _scoreVoice({
    required String name,
    required String locL,
    required String languageCode,
  }) {
    final nameL = name.toLowerCase();
    final targetLocale = switch (languageCode) {
      'hi' => 'hi-in',
      'mr' => 'mr-in',
      _ => 'en-in',
    };
    int score = 1;
    if (locL == targetLocale || locL.contains('-in')) {
      score += 25;
    }
    if (nameL.contains('natural') ||
        nameL.contains('neural') ||
        nameL.contains('wavenet') ||
        nameL.contains('studio')) {
      score += 65;
    }
    if (nameL.contains('online') || nameL.contains('network')) score += 40;
    if (nameL.contains('google')) score += 35;
    if (nameL.contains('enhanced') || nameL.contains('premium')) score += 30;
    if (nameL.contains('india') || nameL.contains('indian')) score += 18;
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
      'veena',
      'rishi',
      'heera',
      'ravi',
      'kalpana',
      'hemant',
    ]) {
      if (nameL.contains(preferred)) score += 35;
    }
    if (nameL.contains('espeak') || nameL.contains('robot')) score -= 30;
    return score;
  }

  /// Picks the highest-quality device voice; returns true if a usable device voice was selected.
  Future<bool> _selectBestDeviceVoice(
    String languageCode, {
    String voicePreset = 'natural',
    String? preferredVoiceName,
    bool requireNeural = false,
  }) async {
    try {
      await _ensureInit(voicePreset: voicePreset);
      final locale = switch (languageCode) {
        'hi' => 'hi-IN',
        'mr' => 'mr-IN',
        _ => 'en-IN',
      };
      await _tts.setLanguage(locale);

      final voices = await listVoicesForLanguage(languageCode);
      if (voices.isEmpty) return false;

      Map<String, String>? chosen;
      if (preferredVoiceName != null && preferredVoiceName.trim().isNotEmpty) {
        for (final v in voices) {
          if (v['name'] == preferredVoiceName) {
            chosen = v;
            break;
          }
        }
      }
      chosen ??= voices.first;

      final chosenLower = (chosen['name'] ?? '').toLowerCase();
      final isNeural = chosenLower.contains('natural') ||
          chosenLower.contains('neural') ||
          chosenLower.contains('online') ||
          chosenLower.contains('google') ||
          chosenLower.contains('wavenet') ||
          chosenLower.contains('enhanced') ||
          chosenLower.contains('network');

      if (requireNeural && !isNeural) {
        return false;
      }

      _activeVoiceName = chosen['name'];
      await _tts.setVoice(chosen);
      return true;
    } catch (_) {}
    return false;
  }

  static ({String en, String hi, String mr, String enPlace, String hiPlace, String mrPlace})
      _localizedVehicleTerms(String vehicleWord) {
    final v = vehicleWord.trim().toLowerCase();
    if (v.contains('metro')) {
      return (
        en: 'metro',
        hi: 'मेट्रो',
        mr: 'मेट्रो',
        enPlace: 'station',
        hiPlace: 'स्टेशन',
        mrPlace: 'स्टेशन',
      );
    }
    if (v.contains('monorail') || v == 'mono') {
      return (
        en: 'monorail',
        hi: 'मोनोरेल',
        mr: 'मोनोरेल',
        enPlace: 'station',
        hiPlace: 'स्टेशन',
        mrPlace: 'स्टेशन',
      );
    }
    if (v.contains('express') && v.contains('train')) {
      return (
        en: 'express train',
        hi: 'एक्सप्रेस ट्रेन',
        mr: 'एक्सप्रेस ट्रेन',
        enPlace: 'station',
        hiPlace: 'स्टेशन',
        mrPlace: 'स्टेशन',
      );
    }
    if (v.contains('local') || v.contains('train') || v.contains('rail')) {
      return (
        en: v.contains('local') ? 'local train' : 'train',
        hi: v.contains('local') ? 'लोकल ट्रेन' : 'ट्रेन',
        mr: v.contains('local') ? 'लोकल ट्रेन' : 'ट्रेन',
        enPlace: 'station',
        hiPlace: 'स्टेशन',
        mrPlace: 'स्टेशन',
      );
    }
    return (
      en: 'bus',
      hi: 'बस',
      mr: 'बस',
      enPlace: 'stop',
      hiPlace: 'स्टॉप',
      mrPlace: 'थांबा',
    );
  }

  static String messageFor({
    required String languageCode,
    required String stopName,
    required bool isEarlyWarning,
    String vehicleWord = 'bus',
  }) {
    final cleanStop = stopName.replaceAll('/', ', ').trim();
    final terms = _localizedVehicleTerms(vehicleWord);
    if (isEarlyWarning) {
      return switch (languageCode) {
        'hi' =>
          'सुनिए! ${terms.hi} का अगला ${terms.hiPlace} $cleanStop ही है। कृपया उतरने के लिए तैयार हो जाइए।',
        'mr' =>
          'लक्ष द्या! पुढचा ${terms.mrPlace} $cleanStop आहे. कृपया ${terms.mr}मधून उतरण्याची तयारी करा.',
        _ =>
          'Heads up! $cleanStop is the very next ${terms.enPlace}. Please get ready to get off the ${terms.en}.',
      };
    }
    return switch (languageCode) {
      'hi' =>
        'सर, आपका डेस्टिनेशन $cleanStop आ चुका है! कृपया अब ${terms.hi} से उतर जाइए।',
      'mr' =>
        'सर, तुमचे गंतव्यस्थान $cleanStop आले आहे! कृपया आता ${terms.mr}मधून उतरा.',
      _ =>
        'Sir, you have arrived at $cleanStop! Please get off the ${terms.en} now.',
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
        if (preferNeuralOnly) _backendNeuralAvailable = true;
        _activeVoiceName = engine == 'gemini-human'
            ? 'Gemini Human Indian Voice'
            : 'Indian Server Voice (gTTS)';
        await _player.stop();
        await _player.play(BytesSource(Uint8List.fromList(bytes)));
        return true;
      }
    } catch (_) {
      if (preferNeuralOnly) _backendNeuralAvailable = false;
    }
    return false;
  }

  Future<void> speakText({
    required String languageCode,
    required String text,
    String voicePreset = 'natural',
    String? preferredVoiceName,
  }) async {
    // 0. Explicit Server IN mode or Clear preset when server requested
    if (voicePreset == 'server') {
      final playedServer = await _tryPlayBackendAudio(
        languageCode: languageCode,
        text: text,
        preferNeuralOnly: false,
      );
      if (playedServer) return;
    }

    // 1. Best: Gemini Native Human Voice (if configured on backend; avoid re-probing if known unavailable)
    if (voicePreset != 'device' && _backendNeuralAvailable != false) {
      final playedGemini = await _tryPlayBackendAudio(
        languageCode: languageCode,
        text: text,
        preferNeuralOnly: true,
      );
      if (playedGemini) return;
    }

    // 2. Device / Browser Natural or Installed Voice (Edge Neerja/Swara/Aarohi, Android Google/Samsung, iOS Siri, etc.)
    final selectedDevice = await _selectBestDeviceVoice(
      languageCode,
      voicePreset: voicePreset,
      preferredVoiceName: preferredVoiceName,
    );
    if (selectedDevice) {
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

    // 4. Offline generic TTS fallback
    try {
      await _ensureInit(voicePreset: voicePreset);
      await _tts.stop();
      await _tts.speak(text);
    } catch (_) {}
  }

  Future<String> triggerAlarm({
    required String languageCode,
    required String stopName,
    bool isEarlyWarning = false,
    String vehicleWord = 'bus',
    String voicePreset = 'natural',
    String? preferredVoiceName,
  }) async {
    final message = messageFor(
      languageCode: languageCode,
      stopName: stopName,
      isEarlyWarning: isEarlyWarning,
      vehicleWord: vehicleWord,
    );
    try {
      await SystemSound.play(SystemSoundType.alert);
      await HapticFeedback.heavyImpact();
      await Future<void>.delayed(const Duration(milliseconds: 180));
    } catch (_) {}
    await speakText(
      languageCode: languageCode,
      text: message,
      voicePreset: voicePreset,
      preferredVoiceName: preferredVoiceName,
    );
    return message;
  }

  Future<void> dispose() async {
    try {
      await _player.dispose();
      await _tts.stop();
    } catch (_) {}
  }
}
