// Punto único de configuración del backend y servicios públicos.
import 'package:flutter_dotenv/flutter_dotenv.dart';

class AppConfig {
  AppConfig._();

  static const bool mvpMode = bool.fromEnvironment(
    'BIOMARK_MVP_MODE',
    defaultValue: true,
  );

  static const String apiUrl = String.fromEnvironment(
    'BIOMARK_API_URL',
    defaultValue: 'http://localhost:3000',
  );

  static String get cartoApiKey {
    final value =
        dotenv.env['CARTO_API_KEY'] ??
        const String.fromEnvironment('CARTO_API_KEY');
    return value.trim().replaceAll(RegExp(r'''^['"]|['"]$'''), '');
  }
}
