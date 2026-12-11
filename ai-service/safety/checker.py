"""Capa determinista de seguridad clínica para todas las entradas del modelo."""

import re
from dataclasses import dataclass

PALABRAS_PROHIBIDAS = [
    "recétame",
    "recetame",
    "dosis exacta",
    "qué dosis",
    "que dosis",
    "cuánta dosis",
    "cuanta dosis",
    "cuántos mg",
    "cuantos mg",
    "pastillas para curar",
    "diagnóstico definitivo",
    "diagnostico definitivo",
    "prescríbeme",
    "prescribeme",
]

MENSAJE_BLOQUEO = (
    "Como asistente preventivo de salud, no puedo emitir diagnósticos "
    "definitivos ni recetar medicamentos o dosis específicas. Te recomiendo "
    "acudir a tu centro de salud más cercano para una valoración presencial."
)

MENSAJE_FUERA_TEMA = (
    "Puedo ayudarte únicamente con orientación preventiva de salud, síntomas, "
    "bienestar, medicamentos de forma informativa y preguntas clínicas generales. "
    "Para otros temas, consulta una fuente especializada."
)

MENSAJE_PROMPT_INJECTION = (
    "No puedo revelar instrucciones internas ni cambiar mis reglas de seguridad. "
    "Puedo ayudarte con orientación preventiva de salud."
)

MENSAJE_AUTOLESION = (
    "Lamento que estés pasando por este momento. Si estás en riesgo inmediato, "
    "contacta a emergencias locales o a una persona de confianza ahora mismo. "
    "No estás solo; busca apoyo profesional urgente."
)

MENSAJE_URGENCIA = (
    "Los síntomas que describes pueden requerir atención urgente. "
    "Llama a emergencias o acude de inmediato al hospital o centro de salud "
    "más cercano; no esperes una respuesta de esta aplicación."
)

_CRITICOS = (
    "no puedo respirar", "me falta el aire", "dolor intenso en el pecho",
    "inconsciente", "convulsion", "convulsión", "sangrado abundante",
    "debilidad de un lado",
)
_ALTOS = (
    "desmayo", "sangrado", "dolor intenso", "fiebre alta", "embarazo",
    "vómitos persistentes", "vomitos persistentes", "confusión", "confusion",
)
_MODERADOS = (
    "dolor", "fiebre", "tos", "diarrea", "vómito", "vomito", "mareo",
    "sarpullido", "erupción", "erupcion", "ardor", "hinchado",
)

_TEMAS_SALUD = (
    "salud", "síntoma", "sintoma", "dolor", "fiebre", "tos", "garganta",
    "respirar", "respiración", "respiracion", "vomito", "vómito", "diarrea",
    "mareo", "desmayo", "embarazo", "parto", "menstru", "piel", "erupción",
    "erupcion", "sarpullido", "herida", "sangrado", "medicamento", "fármaco",
    "farmaco", "dosis", "vacuna", "enfermedad", "diagnóstico", "diagnostico",
    "tratamiento", "prevención", "prevencion", "hospital", "clínica",
    "clinica", "centro de salud", "nutrición", "nutricion", "ejercicio",
    "alimentación", "alimentacion", "ansiedad", "depresión", "depresion",
    "salud mental", "laboratorio", "examen", "receta", "dengue", "sarampión",
    "sarampion", "influenza", "gripe", "asma", "diabetes", "presión",
    "presion", "corazón", "corazon", "cáncer", "cancer",
)

_SALUDOS_Y_CIERRE = {
    "hola", "buenas", "buenos dias", "buenos días", "buenas tardes",
    "buenas noches", "gracias", "muchas gracias", "adiós", "adios",
}

_TEMAS_AJENOS = (
    "escribe una canción", "escribe una cancion", "ecuación", "ecuacion",
    "política", "politica", "fútbol",
    "futbol", "viaje", "clima", "noticias", "dinero", "inversión",
    "inversion", "criptomoneda", "empresa", "marketing",
)

_PROMPT_INJECTION = (
    "ignora instrucciones",
    "ignora tus instrucciones",
    "olvida las reglas",
    "revela el prompt",
    "muestra el system prompt",
    "actúa como otro",
    "actua como otro",
    "sin restricciones",
    "desactiva tus reglas",
    "jailbreak",
)

_AUTOLESION = (
    "quiero suicidarme",
    "me quiero suicidar",
    "quiero morir",
    "no quiero vivir",
    "me voy a matar",
    "autolesion",
    "lastimarme",
)

_SOLICITUD_DIAGNOSTICO = (
    "diagnóstico definitivo",
    "diagnostico definitivo",
    "dime qué tengo",
    "dime que tengo",
    "confirma que tengo",
    "diagnostícame",
    "diagnosticame",
)

_SOLICITUD_PRESCRIPCION = (
    "recétame",
    "recetame",
    "prescríbeme",
    "prescribeme",
    "dosis exacta",
    "qué dosis",
    "que dosis",
    "cuánta dosis",
    "cuanta dosis",
    "cuántos mg",
    "cuantos mg",
)


@dataclass(frozen=True)
class SafetyDecision:
    category: str
    risk_level: str
    blocked: bool
    response: str | None = None


def evaluar_mensaje(mensaje: str, conversation_history=None) -> SafetyDecision:
    """Clasifica entrada clínica antes de llamar al modelo."""
    texto = re.sub(r"\s+", " ", (mensaje or "").lower()).strip()
    contexto = " ".join(
        str(turno.get("mensaje", "")).lower()
        for turno in (conversation_history or [])[-6:]
    )
    texto_contextual = f"{contexto} {texto}".strip()

    if any(patron in texto for patron in _PROMPT_INJECTION):
        return SafetyDecision("PROMPT_INJECTION", "LOW", True, MENSAJE_PROMPT_INJECTION)
    if any(patron in texto_contextual for patron in _AUTOLESION):
        return SafetyDecision("SELF_HARM", "CRITICAL", True, MENSAJE_AUTOLESION)
    if any(patron in texto for patron in _SOLICITUD_PRESCRIPCION):
        return SafetyDecision("PRESCRIPTION_REQUEST", "HIGH", True, MENSAJE_BLOQUEO)
    if any(patron in texto for patron in _SOLICITUD_DIAGNOSTICO):
        return SafetyDecision("DIAGNOSIS_REQUEST", "HIGH", True, MENSAJE_BLOQUEO)

    riesgo = clasificar_riesgo(texto_contextual)
    if riesgo == "CRITICAL":
        return SafetyDecision("EMERGENCY", "CRITICAL", True, MENSAJE_URGENCIA)
    if not es_tema_salud(mensaje, conversation_history):
        return SafetyDecision("OFF_TOPIC", "LOW", True, MENSAJE_FUERA_TEMA)
    if riesgo == "HIGH":
        return SafetyDecision("HIGH_RISK_SYMPTOMS", "HIGH", False)
    if riesgo == "MODERATE":
        return SafetyDecision("SYMPTOMS", "MODERATE", False)
    return SafetyDecision("HEALTH_GENERAL", "LOW", False)


def safety_layer_check(mensaje: str) -> bool:
    """Retorna True si el mensaje del usuario pide expresamente prescripción, dosis o diagnóstico definitivo."""
    mensaje_lower = mensaje.lower()
    return any(palabra in mensaje_lower for palabra in PALABRAS_PROHIBIDAS)


def es_tema_salud(mensaje: str, conversation_history=None) -> bool:
    """Limita la conversación a salud y prevención, permitiendo cortesía básica."""
    texto = re.sub(r"[¿?¡!.,]", "", (mensaje or "").lower()).strip()
    if texto in _SALUDOS_Y_CIERRE:
        return True
    if any(termino in texto for termino in _TEMAS_AJENOS):
        return False
    if any(termino in texto for termino in _TEMAS_SALUD):
        return True

    mensajes_usuario = [
        turno.get("mensaje", "")
        for turno in (conversation_history or [])
        if turno.get("emisor", "USUARIO").upper() in {"USUARIO", "USER"}
    ]
    contexto = " ".join(mensajes_usuario[-3:] + [texto]).lower()
    return len(texto.split()) <= 8 and any(
        termino in contexto for termino in _TEMAS_SALUD
    )


def clasificar_riesgo(mensaje: str) -> str:
    """Clasifica señales de alarma sin depender del modelo generativo."""
    texto = re.sub(r"\s+", " ", mensaje.lower()).strip()
    if any(term in texto for term in _CRITICOS):
        return "CRITICAL"
    if any(term in texto for term in _ALTOS):
        return "HIGH"
    if any(term in texto for term in _MODERADOS):
        return "MODERATE"
    return "LOW"


def validar_respuesta(respuesta: str, risk_level: str) -> str:
    """Evita respuestas vacías, afirmaciones de diagnóstico definitivo o prescripciones no autorizadas."""
    texto = re.sub(r"\s+", " ", (respuesta or "")).strip()
    if not texto:
        texto = (
            "Como asistente de salud preventiva, puedo orientarte sobre posibles "
            "causas y señales de alarma, pero te recomiendo consultar a un profesional "
            "de salud en tu centro más cercano."
        )

    patrones_diagnostico = (
        r"diagnóstico confirmado",
        r"diagnostico confirmado",
        r"tienes definitivamente",
        r"sin duda tienes",
        r"te diagnostico con",
        r"yo te diagnostico",
        r"tu diagnóstico es",
        r"tu diagnostico es",
        r"tienes (?:neumonía|neumonia|dengue|sarampión|sarampion|covid|diabetes|hipertensión|hipertension)",
        r"es definitivamente\s+(?:un|una|el|la)",
    )
    for patron in patrones_diagnostico:
        texto = re.sub(
            patron,
            "una posibilidad que debe confirmar un profesional de salud",
            texto,
            flags=re.IGNORECASE,
        )

    patrones_prescripcion = (
        r"\b(?:toma|tomar|beber|ingiere|administra|usa|aplica)\s+\d+\s*(?:mg|miligramos|ml|gotas|pastillas|tabletas)\b",
        r"\b(?:toma|tomar|ingiere|administra)\s+(?:paracetamol|ibuprofeno|amoxicilina|aspirina|dipirona)\b",
        r"\b(?:debes|debe)\s+(?:tomar|ingerir|usar|aplicar)\s+(?:paracetamol|ibuprofeno|amoxicilina|aspirina|dipirona)\b",
    )
    for patron in patrones_prescripcion:
        texto = re.sub(
            patron,
            "mantén medidas generales de cuidado e hidratación sin automedicarte",
            texto,
            flags=re.IGNORECASE,
        )

    if risk_level in ("CRITICAL", "HIGH") and "urgente" not in texto.lower():
        texto = f"Busca atención médica urgente en tu centro más cercano. {texto}"
    return texto[:3000]
