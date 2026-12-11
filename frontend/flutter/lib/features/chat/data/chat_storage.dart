// Almacenamiento local persistente del historial de chat usando SharedPreferences.
import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import '../domain/chat_message.dart';

class ChatStorage {
  static const _keyMessagesPrefix = 'biomark_chat_messages_cache';
  static const _keySessionIdPrefix = 'biomark_chat_session_id';

  static String _accountKey(String accountEmail) {
    final normalized = accountEmail.trim().toLowerCase();
    return base64Url.encode(utf8.encode(normalized));
  }

  static String _messagesKey(String accountEmail, String sessionId) =>
      '${_keyMessagesPrefix}_${_accountKey(accountEmail)}_$sessionId';

  static String _sessionKey(String accountEmail) =>
      '${_keySessionIdPrefix}_${_accountKey(accountEmail)}';

  /// Guarda la lista de mensajes y opcionalmente el sessionId activo.
  static Future<void> saveMessages(
    List<ChatMessage> messages, {
    required String accountEmail,
    required String sessionId,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_sessionKey(accountEmail), sessionId);
      // Conservar un límite razonable de los últimos 100 mensajes
      final toSave = messages.length > 100
          ? messages.sublist(messages.length - 100)
          : messages;

      final serialized = toSave.map((m) => jsonEncode(m.toJson())).toList();
      await prefs.setStringList(
        _messagesKey(accountEmail, sessionId),
        serialized,
      );
    } catch (_) {
      // Falla silenciosa para no interrumpir el flujo de usuario
    }
  }

  /// Recupera los mensajes guardados localmente y el sessionId.
  static Future<({String? sessionId, List<ChatMessage> messages})> loadMessages({
    required String accountEmail,
    required String sessionId,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final rawList =
          prefs.getStringList(_messagesKey(accountEmail, sessionId)) ?? [];

      final messages = <ChatMessage>[];
      for (final raw in rawList) {
        try {
          final decoded = jsonDecode(raw);
          if (decoded is Map<String, dynamic>) {
            messages.add(ChatMessage.fromJson(decoded));
          }
        } catch (_) {}
      }

      return (sessionId: sessionId, messages: messages);
    } catch (_) {
      return (sessionId: null, messages: <ChatMessage>[]);
    }
  }

  /// Borra el historial local del chat.
  static Future<void> clear({
    required String accountEmail,
    required String sessionId,
  }) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_messagesKey(accountEmail, sessionId));
    } catch (_) {}
  }
}
