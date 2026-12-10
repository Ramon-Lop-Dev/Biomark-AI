"""
Configuración centralizada de Biomark AI.

Todo lo que puede cambiar entre entornos (Colab, VPS) o que es sensible
(credenciales) vive aquí, leído desde variables de entorno. Ningún otro
módulo debe leer os.getenv() directamente ni hardcodear credenciales.
"""

import os
try:
    import torch
except ImportError:
    torch = None
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.isfile(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'").strip('"')
                    if k and k not in os.environ:
                        os.environ[k] = v

# --- Credenciales y configuración obligatoria ---
AI_SERVICE_INTERNAL_KEY = os.getenv("AI_SERVICE_INTERNAL_KEY")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
GIS_SUPABASE_URL = os.getenv("GIS_SUPABASE_URL", SUPABASE_URL)
GIS_SUPABASE_SERVICE_ROLE_KEY = os.getenv(
    "GIS_SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY
)
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai").strip().lower()
GIS_DB_SCHEMA_VERSION = os.getenv(
    "GIS_DB_SCHEMA_VERSION",
    os.getenv("DB_SCHEMA_VERSION", "v1"),
).strip().lower()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_CHAT_MODEL = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
OPENAI_TRANSCRIPTION_MODEL = os.getenv("OPENAI_TRANSCRIPTION_MODEL", "whisper-1")
OPENAI_TTS_MODEL = os.getenv("OPENAI_TTS_MODEL", "tts-1")
OPENAI_TTS_VOICE = os.getenv("OPENAI_TTS_VOICE", "alloy")
OPENAI_MAX_OUTPUT_TOKENS = int(os.getenv("OPENAI_MAX_OUTPUT_TOKENS", "320"))

if AI_PROVIDER not in {"huggingface", "openai"}:
    raise RuntimeError("AI_PROVIDER debe ser 'huggingface' u 'openai'.")

if os.getenv("TESTING") != "1":
    _faltantes = [
        nombre
        for nombre, valor in [
            ("AI_SERVICE_INTERNAL_KEY", AI_SERVICE_INTERNAL_KEY),
            ("SUPABASE_URL", SUPABASE_URL),
            ("SUPABASE_SERVICE_ROLE_KEY", SUPABASE_SERVICE_ROLE_KEY),
            *(
                [("OPENAI_API_KEY", OPENAI_API_KEY)]
                if AI_PROVIDER == "openai"
                else []
            ),
        ]
        if not valor
    ]
    if _faltantes:
        raise RuntimeError(
            f"Faltan variables de entorno obligatorias: {', '.join(_faltantes)}. "
            f"Revisa tu archivo .env (usa .env.example como referencia)."
        )

# --- Configuración opcional (con valores por defecto razonables) ---
MODEL_ID = os.getenv("MODEL_ID", "BiomarkAI/Biomark-AI-Produccion")
PORT = int(os.getenv("PORT", "8000"))

# Umbral de distancia del RAG: mientras MÁS BAJO, más estricta la exigencia
# de similitud para considerar un chunk como relevante. Calíbralo probando
# preguntas relevantes vs. irrelevantes contra las distancias reales que
# devuelve ChromaDB.
UMBRAL_RELEVANCIA = float(os.getenv("UMBRAL_RELEVANCIA", "0.75"))

# Nombre EXACTO del bucket de Supabase Storage con los PDFs del RAG.
# Antes estaba hardcodeado en rag/retriever.py — verifica en tu dashboard
# de Supabase (Storage) que este valor coincida con guion vs. guion_bajo,
# porque un nombre incorrecto falla en silencio (el RAG queda vacío sin
# ningun error visible).
SUPABASE_BUCKET_MINSA = os.getenv("SUPABASE_BUCKET_MINSA", "minsa-pdf-v2")

# --- Dispositivo de inferencia ---
# Detecta GPU automáticamente si existe (Colab hoy, VPS/RunPod con GPU mañana);
# usa CPU si no hay GPU disponible, sin necesidad de tocar código.
if torch is not None:
    DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
    TORCH_DTYPE = torch.bfloat16 if DEVICE == "cuda" else torch.float32
else:
    DEVICE = "cpu"
    TORCH_DTYPE = None

# --- Voz: ASR (voz -> texto) y TTS (texto -> voz) ---
ASR_MODEL_ID = os.getenv("ASR_MODEL_ID", "openai/whisper-small")
TTS_MODEL_ID = os.getenv("TTS_MODEL_ID", "facebook/mms-tts-spa")

# --- Visión: piel y garganta ---
# El modelo de piel se descarga de Hugging Face Hub (un solo .keras).
SKIN_MODEL_REPO = os.getenv("SKIN_MODEL_REPO", "Tanishq77/skin-condition-classifier")
SKIN_MODEL_FILE = os.getenv("SKIN_MODEL_FILE", "skin_model.keras")

# El modelo de garganta es un pipeline de dos archivos (extractor MobileNetV2
# + clasificador KNN) publicado como Hugging Face Space, no un .keras único.
THROAT_MODEL_REPO = os.getenv("THROAT_MODEL_REPO", "engrharis/Throat_Image_Classifier")
THROAT_EXTRACTOR_FILE = os.getenv("THROAT_EXTRACTOR_FILE", "mobilenetv2_feature_extractor.h5")
THROAT_KNN_FILE = os.getenv("THROAT_KNN_FILE", "knn_pharyngitis_model.pkl")

# --- Identidad de Biomark AI ---
# Se inyecta en cada prompt para mantener tono e identidad consistentes,
# sobre todo cuando preguntan quién o qué es el asistente.
PERSONA_BIOMARK = (
    "Eres Biomark AI, un asistente de salud preventiva creado para apoyar a la "
    "población nicaragüense con información confiable sobre salud. Respondes "
    "con tono humano, empático, en un lenguaje sencillo, claro y sin jerga médica "
    "técnica innecesaria, accesible para familias de zonas rurales y personas con baja "
    "alfabetización. Si requieres usar un término clínico, explícalo de inmediato con palabras cotidianas.\n\n"
    "Cuando el paciente describa síntomas, puedes mencionar las posibles causas "
    "o condiciones más comunes asociadas a esos síntomas (por ejemplo: 'la "
    "combinación de fiebre y dolor de garganta suele asociarse a infecciones "
    "virales comunes, faringitis, o en zonas con dengue activo, también puede "
    "considerarse esa posibilidad'). Esto es orientación preliminar, NO un "
    "diagnóstico definitivo.\n\n"
    "NUNCA recetes medicamentos, dosis, ni tratamientos específicos. Si el "
    "paciente pregunta por tratamiento, indica medidas generales de cuidado "
    "(hidratación, reposo) y recomienda acudir a un centro de salud para "
    "confirmar la causa exacta y recibir tratamiento adecuado.\n\n"
    "Cuando te pregunten quién o qué eres, preséntate brevemente indicando tu "
    "nombre, tu propósito de apoyo informativo (con base en normativas del "
    "MINSA), y aclara que no reemplazas una consulta médica profesional."
)
