// Envía mensajes al endpoint público de chat del backend y adapta sus respuestas.
import 'dart:convert';

import 'package:http/http.dart' as http;

class ChatApiException implements Exception {
  final String message;
  final int? statusCode;

  const ChatApiException(this.message, {this.statusCode});

  @override
  String toString() => message;
}

class HealthCenterRecommendation {
  final String? id;
  final String name;
  final double distanceKm;
  final String? address;
  final String? specialty;
  final double? latitude;
  final double? longitude;

  const HealthCenterRecommendation({
    this.id,
    required this.name,
    required this.distanceKm,
    this.address,
    this.specialty,
    this.latitude,
    this.longitude,
  });

  factory HealthCenterRecommendation.fromJson(Map<String, dynamic> json) {
    final distance = json['distancia_km'];
    final lat = json['latitud'];
    final lon = json['longitud'];
    return HealthCenterRecommendation(
      id: json['id'] as String?,
      name: json['nombre'] as String? ?? 'Centro de salud',
      distanceKm: distance is num ? distance.toDouble() : 0,
      address: json['direccion'] as String?,
      specialty: json['especialidad_coincidente'] as String?,
      latitude: lat is num ? lat.toDouble() : null,
      longitude: lon is num ? lon.toDouble() : null,
    );
  }

  Map<String, dynamic> toJson() => {
        if (id != null) 'id': id,
        'nombre': name,
        'distancia_km': distanceKm,
        if (address != null) 'direccion': address,
        if (specialty != null) 'especialidad_coincidente': specialty,
        if (latitude != null) 'latitud': latitude,
        if (longitude != null) 'longitud': longitude,
      };
}

class ProgressSuggestion {
  final String symptom;
  final String status;
  final int? intensity;

  const ProgressSuggestion({
    required this.symptom,
    required this.status,
    this.intensity,
  });

  factory ProgressSuggestion.fromJson(Map<String, dynamic> json) {
    return ProgressSuggestion(
      symptom: json['sintoma'] as String? ?? '',
      status: json['estado'] as String? ?? 'NO_SEGURO',
      intensity: (json['intensidad'] as num?)?.toInt(),
    );
  }
}

class ChatReply {
  final String sessionId;
  final String reply;
  final String riskLevel;
  final List<String> sources;
  final String? suggestedAction;
  final ProgressSuggestion? progressSuggestion;
  final HealthCenterRecommendation? recommendedCenter;
  final bool locationRequired;

  const ChatReply({
    required this.sessionId,
    required this.reply,
    required this.riskLevel,
    required this.sources,
    this.suggestedAction,
    this.progressSuggestion,
    this.recommendedCenter,
    this.locationRequired = false,
  });

  factory ChatReply.fromJson(Map<String, dynamic> json) {
    return ChatReply(
      sessionId: json['session_id'] as String? ?? '',
      reply: json['reply'] as String? ?? '',
      riskLevel: json['risk_level'] as String? ?? 'LOW',
      sources: (json['sources'] as List<dynamic>? ?? const [])
          .whereType<String>()
          .toList(),
      suggestedAction: json['suggested_action'] as String?,
      progressSuggestion: json['progress_suggestion'] is Map<String, dynamic>
          ? ProgressSuggestion.fromJson(
              json['progress_suggestion'] as Map<String, dynamic>,
            )
          : null,
      locationRequired: json['ubicacion_requerida'] as bool? ?? false,
        recommendedCenter: json['centro_sugerido'] is Map<String, dynamic>
          ? HealthCenterRecommendation.fromJson(json['centro_sugerido'] as Map<String, dynamic>)
          : null,
    );
  }
}

class ChatHistoryMessage {
  final String text;
  final bool isUser;
  final String? riskLevel;
  final String? mediaType;
  final String? mediaUrl;

  const ChatHistoryMessage({
    required this.text,
    required this.isUser,
    this.riskLevel,
    this.mediaType,
    this.mediaUrl,
  });

  factory ChatHistoryMessage.fromJson(Map<String, dynamic> json) {
    return ChatHistoryMessage(
      text: json['mensaje'] as String? ?? '',
      isUser: json['emisor'] == 'USUARIO',
      riskLevel: json['nivel_riesgo'] as String?,
      mediaType: json['media'] is Map<String, dynamic>
          ? (json['media'] as Map<String, dynamic>)['tipo'] as String?
          : null,
      mediaUrl: json['media'] is Map<String, dynamic>
          ? (json['media'] as Map<String, dynamic>)['url'] as String?
          : null,
    );
  }
}

class ChatSessionSummary {
  final String id;
  final String title;
  final DateTime createdAt;
  final DateTime updatedAt;
  final DateTime? closedAt;
  final String? lastMessage;
  final bool hasMessages;

  const ChatSessionSummary({
    required this.id,
    required this.title,
    required this.createdAt,
    required this.updatedAt,
    this.closedAt,
    this.lastMessage,
    this.hasMessages = false,
  });

  factory ChatSessionSummary.fromJson(Map<String, dynamic> json) {
    return ChatSessionSummary(
      id: json['id'] as String? ?? '',
      title: json['title'] as String? ?? 'Nuevo chat',
      createdAt: DateTime.tryParse(json['created_at'] as String? ?? '') ??
          DateTime.fromMillisecondsSinceEpoch(0),
      updatedAt: DateTime.tryParse(json['updated_at'] as String? ?? '') ??
          DateTime.tryParse(json['created_at'] as String? ?? '') ??
          DateTime.fromMillisecondsSinceEpoch(0),
      closedAt: DateTime.tryParse(json['closed_at'] as String? ?? ''),
      lastMessage: json['last_message'] as String?,
      hasMessages: json['has_messages'] as bool? ?? false,
    );
  }
}

class ChatApi {
  ChatApi({
    required this.baseUrl,
    required this.accessToken,
    http.Client? client,
  }) : _client = client ?? http.Client();

  final String baseUrl;
  final String accessToken;
  final http.Client _client;

  Future<ChatReply> sendMessage({
    required String message,
    String? sessionId,
    double? latitude,
    double? longitude,
  }) async {
    final payload = <String, dynamic>{'message': message};
    if (sessionId != null) payload['session_id'] = sessionId;
    if (latitude != null && longitude != null) {
      payload['latitude'] = latitude;
      payload['longitude'] = longitude;
    }

    final response = await _client
        .post(
          Uri.parse('${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat'),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer $accessToken',
          },
          body: jsonEncode(payload),
        )
        .timeout(const Duration(seconds: 90));

    Map<String, dynamic> body = const {};
    if (response.body.isNotEmpty) {
      final decoded = jsonDecode(response.body);
      if (decoded is Map<String, dynamic>) body = decoded;
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      final error = body['error'] ?? body['message'] ?? body['detail'];
      throw ChatApiException(
        error is String
            ? error
            : 'No se pudo obtener una respuesta de Biomark AI.',
        statusCode: response.statusCode,
      );
    }

    return ChatReply.fromJson(body);
  }

  Future<List<ChatSessionSummary>> loadSessions() async {
    final response = await _client.get(
      Uri.parse('${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat/sessions'),
      headers: {'Authorization': 'Bearer $accessToken'},
    ).timeout(const Duration(seconds: 30));
    final decoded = response.body.isEmpty ? const {} : jsonDecode(response.body);
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        decoded is! Map<String, dynamic>) {
      throw const ChatApiException('No se pudieron cargar los chats.');
    }
    return (decoded['sessions'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(ChatSessionSummary.fromJson)
        .toList();
  }

  Future<ChatSessionSummary> createSession({String? title}) async {
    final response = await _client
        .post(
          Uri.parse('${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat/sessions'),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer $accessToken',
          },
          body: jsonEncode(title == null ? const {} : {'title': title}),
        )
        .timeout(const Duration(seconds: 30));
    final decoded = response.body.isEmpty ? const {} : jsonDecode(response.body);
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        decoded is! Map<String, dynamic> ||
        decoded['session'] is! Map<String, dynamic>) {
      throw const ChatApiException('No se pudo crear el chat.');
    }
    return ChatSessionSummary.fromJson(
      decoded['session'] as Map<String, dynamic>,
    );
  }

  Future<ChatSessionSummary> closeSession(String sessionId) async {
    final response = await _client
        .post(
          Uri.parse(
            '${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat/sessions/$sessionId/close',
          ),
          headers: {'Authorization': 'Bearer $accessToken'},
        )
        .timeout(const Duration(seconds: 30));
    final decoded = response.body.isEmpty ? const {} : jsonDecode(response.body);
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        decoded is! Map<String, dynamic> ||
        decoded['session'] is! Map<String, dynamic>) {
      throw const ChatApiException('No se pudo cerrar el chat.');
    }
    return ChatSessionSummary.fromJson(
      decoded['session'] as Map<String, dynamic>,
    );
  }

  Future<ChatSessionSummary> renameSession(
    String sessionId,
    String title,
  ) async {
    final response = await _client
        .patch(
          Uri.parse(
            '${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat/sessions/$sessionId',
          ),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer $accessToken',
          },
          body: jsonEncode({'title': title}),
        )
        .timeout(const Duration(seconds: 30));
    final decoded = response.body.isEmpty ? const {} : jsonDecode(response.body);
    if (response.statusCode < 200 ||
        response.statusCode >= 300 ||
        decoded is! Map<String, dynamic> ||
        decoded['session'] is! Map<String, dynamic>) {
      throw const ChatApiException('No se pudo renombrar el chat.');
    }
    return ChatSessionSummary.fromJson(
      decoded['session'] as Map<String, dynamic>,
    );
  }

  Future<({String? sessionId, List<ChatHistoryMessage> messages})> loadHistory({
    String? sessionId,
  }) async {
    final uri = Uri.parse(
      '${baseUrl.replaceFirst(RegExp(r'/$'), '')}/api/chat/history',
    ).replace(queryParameters: {
      'session_id': ?sessionId,
    });
    final response = await _client.get(
      uri,
      headers: {'Authorization': 'Bearer $accessToken'},
    ).timeout(const Duration(seconds: 30));
    final decoded = response.body.isEmpty ? const {} : jsonDecode(response.body);
    if (response.statusCode < 200 || response.statusCode >= 300 || decoded is! Map<String, dynamic>) {
      throw const ChatApiException('No se pudo cargar el historial del chat.');
    }
    return (
      sessionId: decoded['session_id'] as String?,
      messages: (decoded['messages'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(ChatHistoryMessage.fromJson)
          .toList(),
    );
  }

  void dispose() => _client.close();
}
