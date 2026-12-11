"""
Servicio clínico central de Biomark AI.

Las tres vías de entrada del sistema — texto directo (/chat), audio
transcrito (/voice) y hallazgo visual (/vision) — deben pasar exactamente
por el mismo Safety Layer + RAG + generación de texto. Este módulo es ese
punto único, para que main.py no repita la misma lógica tres veces.
"""

import re
from typing import List, Tuple

from safety.checker import (
    MENSAJE_BLOQUEO,
    MENSAJE_URGENCIA,
    MENSAJE_FUERA_TEMA,
    clasificar_riesgo,
    evaluar_mensaje,
    es_tema_salud,
    safety_layer_check,
    validar_respuesta,
)
from rag.retriever import RagRetriever
from inference.generator import TextGenerator


class ClinicalService:
    def __init__(self, retriever: RagRetriever, generator: TextGenerator):
        self.retriever = retriever
        self.generator = generator

    @staticmethod
    def _texto_contextual(mensaje_usuario: str, conversation_history=None) -> str:
        mensajes_usuario = [
            turno.get("mensaje", "")
            for turno in (conversation_history or [])
            if turno.get("emisor", "USUARIO").upper() in {"USUARIO", "USER"}
        ]
        return " ".join([*mensajes_usuario[-5:], mensaje_usuario]).strip()

    @staticmethod
    def _acepta_recomendacion_centro(
        mensaje_usuario: str,
        conversation_history=None,
    ) -> bool:
        texto = re.sub(r"[¿?¡!.,]", "", mensaje_usuario.lower()).strip()
        afirmaciones = {
            "si",
            "sí",
            "claro",
            "dale",
            "por favor",
            "hazlo",
            "muéstramelo",
            "muestramelo",
            "ayúdame",
            "ayudame",
        }
        if texto not in afirmaciones:
            return False

        mensajes_asistente = [
            str(turno.get("mensaje", "")).lower()
            for turno in (conversation_history or [])
            if turno.get("emisor", "ASISTENTE").upper() in {"ASISTENTE", "ASSISTANT"}
        ]
        if not mensajes_asistente:
            return False
        ultimo = mensajes_asistente[-1]
        return (
            "centro" in ultimo
            and any(frase in ultimo for frase in ("te gustaría", "te gustaria", "ayudar", "buscar"))
        )

    @staticmethod
    def centro_ya_recomendado(conversation_history=None) -> bool:
        for turno in (conversation_history or []):
            if turno.get("emisor", "ASISTENTE").upper() not in {"ASISTENTE", "ASSISTANT"}:
                continue
            mensaje = str(turno.get("mensaje", "")).lower()
            if "centro recomendado para tu caso" in mensaje:
                return True
        return False

    def responder(
        self,
        mensaje_usuario: str,
        medical_context=None,
        conversation_history=None,
        image_data_url=None,
        location_available: bool = False,
        safety_decision=None,
    ) -> Tuple[str, str, List[str]]:
        """Retorna (respuesta, risk_level, fuentes) para cualquier mensaje
        de texto, sin importar si el mensaje se originó como texto, como
        transcripción de audio, o como descripción de un hallazgo visual."""
        texto_contextual = self._texto_contextual(mensaje_usuario, conversation_history)
        decision = safety_decision or evaluar_mensaje(
            mensaje_usuario,
            conversation_history,
        )
        if decision.blocked:
            return decision.response or MENSAJE_BLOQUEO, decision.risk_level, ["Safety Layer Policy"]
        riesgo_detectado = decision.risk_level

        texto = re.sub(r"[¿?¡!.,]", "", mensaje_usuario.strip().lower())
        saludos = {"hola", "buenas", "buenos dias", "buenos días", "buenas tardes", "buenas noches"}
        if texto in saludos:
            return (
                "Hola, soy Biomark AI. Puedo orientarte sobre tus síntomas, "
                "señales de alarma y el siguiente paso. ¿Qué estás sintiendo y desde cuándo?",
                "LOW",
                ["Biomark AI"],
            )

        contexto, fuentes = self.retriever.buscar_contexto_relevante(mensaje_usuario)
        try:
            respuesta = self.generator.generate_response(
                mensaje_usuario,
                contexto,
                medical_context,
                conversation_history,
                image_data_url,
                location_available,
            )
        except Exception as e:
            # Nunca dejar que un error de generación tumbe la petición con un
            # 500 crudo: eso el cliente lo termina viendo como una respuesta
            # rara o vacía. Se registra el error real y se devuelve un
            # mensaje seguro en su lugar.
            print(f"[ClinicalService] Error generando respuesta: {e}")
            respuesta = (
                "No logré generar una orientación clara para eso en este momento. "
                "¿Puedes reformular tu mensaje o describir el síntoma con más detalle?"
            )

        risk_level = riesgo_detectado
        if risk_level == "LOW" and contexto:
            risk_level = "MODERATE"
        if risk_level == "LOW":
            fuentes = ["Conocimiento general del modelo"]

        return validar_respuesta(respuesta, risk_level), risk_level, fuentes

    def sugerir_accion(self, mensaje_usuario: str, conversation_history=None):
        """Sugiere una siguiente acción no destructiva para que el cliente
        pueda pedir confirmación antes de escribir datos del usuario.

        No diagnostica ni crea recordatorios: solo clasifica la intención
        explícita del mensaje y devuelve None cuando no es suficientemente
        clara.
        """
        texto_contextual = self._texto_contextual(
            mensaje_usuario,
            conversation_history,
        ).lower()
        if self._acepta_recomendacion_centro(mensaje_usuario, conversation_history):
            return "SHOW_NEAREST_CENTER"
        terminos_evolucion = (
            "mejoré", "mejore", "estoy mejor", "me siento mejor", "ya no me duele",
            "empeoré", "empeore", "estoy peor", "me siento peor", "no mejoro", "sigo mal",
            "sigo igual", "estoy igual", "aún me duele", "aun me duele", "todavía tengo",
            "todavia tengo", "sigo con", "mejoría", "mejoria", "progreso",
            "evolución", "evolucion", "cómo voy", "como voy", "registrar síntoma",
            "registrar sintoma", "registrar síntomas", "registrar sintomas",
        )
        if any(term in texto_contextual for term in terminos_evolucion):
            return "REGISTER_PROGRESS"
        if any(term in texto_contextual for term in ("recordatorio", "cita médica", "cita medica", "que me recuerdes", "ponme una alarma", "crear recordatorio")):
            return "REGISTER_REMINDER"
        if any(term in texto_contextual for term in ("centro de salud", "centro salud", "a qué centro", "a que centro", "hospital", "clínica", "clinica", "dónde atenderme", "donde atenderme", "urgencias")):
            return "SHOW_NEAREST_CENTER"
        if any(term in texto_contextual for term in ("estoy tomando", "me recetaron", "medicamento", "pastilla", "medicina", "registrar medicamento")):
            return "REGISTER_MEDICATION"
        return None

    def sugerir_progreso(self, mensaje_usuario: str, conversation_history=None):
        """Extrae una sugerencia segura para prellenar el formulario de evolución."""
        texto_contextual = self._texto_contextual(
            mensaje_usuario,
            conversation_history,
        ).lower()
        if self.sugerir_accion(mensaje_usuario, conversation_history) != "REGISTER_PROGRESS":
            return None

        estado = "NO_SEGURO"
        if any(term in texto_contextual for term in ("mejoré", "mejore", "estoy mejor", "me siento mejor", "ya no me duele")):
            estado = "MEJORO"
        elif any(term in texto_contextual for term in ("empeoré", "empeore", "estoy peor", "me siento peor", "no mejoro")):
            estado = "EMPEORO"
        elif any(term in texto_contextual for term in ("sigo igual", "estoy igual", "igual que antes")):
            estado = "IGUAL"

        sintomas = (
            "dolor de garganta", "dolor de cabeza", "dolor abdominal",
            "dolor de estómago", "dolor de estomago", "fiebre", "tos",
            "diarrea", "vómito", "vomito", "mareo", "sarpullido",
            "erupción", "erupcion", "ardor", "hinchado",
        )
        sintoma = next(
            (item for item in sintomas if item in texto_contextual),
            None,
        )
        if sintoma is None:
            return None

        intensidad = None
        match = re.search(r"(?:intensidad|nivel)\s*(?:de)?\s*(\d{1,2})", texto_contextual)
        if match:
            valor = int(match.group(1))
            if 0 <= valor <= 10:
                intensidad = valor

        return {
            "sintoma": sintoma,
            "estado": estado,
            "intensidad": intensidad,
        }

    def debe_recomendar_centro(
        self,
        mensaje_usuario: str,
        risk_level: str,
        conversation_history=None,
    ) -> bool:
        """Indica cuándo la respuesta debe ofrecer búsqueda por ubicación."""
        if self.centro_ya_recomendado(conversation_history):
            return False
        texto = self._texto_contextual(mensaje_usuario, conversation_history).lower()
        if self._acepta_recomendacion_centro(mensaje_usuario, conversation_history):
            return True
        mensajes_usuario = [
            str(turno.get("mensaje", "")).lower()
            for turno in (conversation_history or [])
            if turno.get("emisor", "USUARIO").upper() in {"USUARIO", "USER"}
        ]
        entrevista_suficiente = (
            sum(
                1
                for dato in (
                    "desde", "hace", "durante", "días", "dias", "semana",
                    "intensidad", "leve", "moderado", "fuerte", "grave",
                    "acompaña", "acompan", "fiebre", "dolor", "tos",
                    "garganta", "vomito", "vómito", "diarrea",
                )
                if any(dato in mensaje for mensaje in mensajes_usuario)
            ) >= 2
        )
        sintomas = (
            "dolor", "fiebre", "tos", "garganta", "respirar", "respiración",
            "sangrado", "vomito", "vómito", "diarrea", "mareo", "desmayo",
            "embarazo", "convulsión", "convulsion", "herida", "erupción", "sarpullido",
        )
        solicita_centro = any(
            termino in texto
            for termino in (
                "centro de salud",
                "centro salud",
                "a qué centro",
                "a que centro",
                "hospital",
                "clínica",
                "clinica",
                "donde atenderme",
                "dónde atenderme",
            )
        )
        return (
            risk_level in ("CRITICAL", "HIGH")
            or solicita_centro
            or (
                risk_level == "MODERATE"
                and entrevista_suficiente
            )
        )