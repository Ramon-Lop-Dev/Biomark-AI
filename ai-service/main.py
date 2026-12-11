"""
Biomark AI — Motor de Inferencia (Producción)

Este archivo solo orquesta los módulos: config, safety, rag, inference,
voice, vision. Toda la lógica vive en su propio módulo para que el
proyecto escale sin que main.py se vuelva un archivo gigante.

Funciona igual en Google Colab (pruebas) y en un VPS (producción) — lo
único que cambia entre entornos es cómo se arranca (ver README.md).
"""

import base64
import json
import os
import tempfile
import threading

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from supabase import create_client, Client

from config import (
    AI_PROVIDER,
    AI_SERVICE_INTERNAL_KEY,
    DEVICE,
    GIS_SUPABASE_SERVICE_ROLE_KEY,
    GIS_SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
)
from rag.retriever import RagRetriever
from inference.generator import TextGenerator
from inference.service import ClinicalService
from voice.asr import ASRService
from voice.tts import TTSService
from vision.classifier import VisionService
from gis.locator import HealthCenterLocator
from gis.specialty_mapper import especialidades_sugeridas
from vision.validation import validar_imagen
from safety.checker import evaluar_mensaje

app = FastAPI(title="Biomark AI - Production Engine")

# --- Supabase ---
supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
gis_supabase: Client = create_client(
    GIS_SUPABASE_URL, GIS_SUPABASE_SERVICE_ROLE_KEY
)

# --- RAG ---
retriever = RagRetriever(supabase)
rag_thread = threading.Thread(
    target=retriever.sincronizar_y_indexar_bucket,
    name="biomark-rag-sync",
    daemon=True,
)
rag_thread.start()

# --- Proveedor principal + generador + servicio clínico compartido ---
if AI_PROVIDER == "huggingface":
    from inference.model_loader import get_model_and_tokenizer

    model, tokenizer = get_model_and_tokenizer()
else:
    model, tokenizer = None, None
generator = TextGenerator(model, tokenizer, provider=AI_PROVIDER)
clinical_service = ClinicalService(retriever, generator)

# --- Voz y visión (cada uno tolera fallar sin tumbar el resto del servicio) ---
asr_service = ASRService()
tts_service = TTSService()
vision_service = VisionService()

# --- GIS: recomendación de centro de salud real, solo para /chat por ahora ---
locator = HealthCenterLocator(gis_supabase)


def verificar_clave(x_internal_key: str) -> None:
    if x_internal_key != AI_SERVICE_INTERNAL_KEY:
        raise HTTPException(status_code=403, detail="Acceso no autorizado: llave interna inválida")


@app.get("/health")
async def health_check():
    # No hace trabajo pesado ni bloqueante, solo lee estado ya calculado en
    # memoria — puede quedarse async sin congelar el servidor.
    return {
        "status": "ok",
        "service": "Biomark AI Engine",
        "device": DEVICE,
        "llm": generator.disponible,
        "rag": retriever.get_stats(),
        "asr": asr_service.disponible,
        "tts": tts_service.disponible,
        "vision_piel": vision_service.get("piel").disponible,
        "vision_garganta": vision_service.get("garganta").disponible,
        "vision_receta": True,
        "vision_examen": True,
    }


# def normal (no async): /generate llama a model.generate(), que es
# bloqueante y pesado. Con "async def", FastAPI la corre en el mismo hilo
# del event loop y congela TODO el servidor (incluido /health) mientras
# genera. Con "def" normal, FastAPI la corre en un thread pool aparte.
@app.post("/chat")
def chat_inference(data: dict, x_internal_key: str = Header(None)):
    verificar_clave(x_internal_key)
    mensaje_usuario = data.get("message", "")
    if not mensaje_usuario.strip():
        raise HTTPException(status_code=400, detail="El campo 'message' es obligatorio")

    safety_decision = evaluar_mensaje(
        mensaje_usuario,
        data.get("conversation_history"),
    )
    if safety_decision.blocked:
        return {
            "reply": safety_decision.response,
            "risk_level": safety_decision.risk_level,
            "sources": ["Safety Layer Policy"],
            "suggested_action": None,
            "centro_sugerido": None,
            "ubicacion_requerida": False,
        }

    # GIS: si el cliente manda coordenadas, se busca el centro de salud
    # REAL más cercano (nunca inventado por el LLM) y se agrega tanto al
    # texto de la respuesta como en un campo estructurado aparte, para que
    # Flutter pueda mostrarlo en un mapa sin tener que parsear el texto.
    #
    # IMPORTANTE: esto solo debe pasar cuando ESTE mensaje en particular
    # amerita un centro de salud (síntoma descrito, riesgo real, o
    # solicitud explícita). Antes se ejecutaba con solo que el cliente
    # mandara lat/long en el payload — y como la app manda la ubicación en
    # cada request una vez que el usuario da el permiso, el resultado era
    # que la recomendación de hospital se repetía en cada mensaje del chat,
    # incluso en mensajes de seguimiento tipo "gracias" o "ok". Con el
    # chequeo de abajo, solo se agrega cuando de verdad aplica.
    centro_sugerido = None
    ubicacion_requerida = False

    latitude = data.get("latitude")
    longitude = data.get("longitude")
    location_available = False
    if latitude is not None and longitude is not None:
        try:
            latitude = float(latitude)
            longitude = float(longitude)
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise ValueError
            location_available = True
        except (TypeError, ValueError):
            latitude = longitude = None

    respuesta, risk_level, fuentes = clinical_service.responder(
        mensaje_usuario,
        medical_context=data.get("medical_context"),
        conversation_history=data.get("conversation_history"),
        location_available=location_available,
        safety_decision=safety_decision,
    )

    accion_sugerida = clinical_service.sugerir_accion(
        mensaje_usuario,
        conversation_history=data.get("conversation_history"),
    )
    texto_solicitud = mensaje_usuario.lower()
    solicita_centro_explicito = any(
        termino in texto_solicitud
        for termino in (
            "centro de salud",
            "centro salud",
            "hospital",
            "clínica",
            "clinica",
            "dónde atenderme",
            "donde atenderme",
            "a qué centro",
            "a que centro",
        )
    )
    requiere_centro = clinical_service.debe_recomendar_centro(
        mensaje_usuario,
        risk_level,
        conversation_history=data.get("conversation_history"),
    ) and (
        accion_sugerida != "REGISTER_PROGRESS"
        or solicita_centro_explicito
    )
    if requiere_centro:
        if location_available:
            centro_sugerido = locator.buscar_mas_cercano(
                latitude,
                longitude,
                especialidades_preferidas=especialidades_sugeridas(mensaje_usuario),
                excluir_no_aptos_para_emergencia=risk_level in ("CRITICAL", "HIGH"),
            )
            if centro_sugerido:
                recomendacion = (
                    f"El centro recomendado para tu caso es "
                    f"{centro_sugerido['nombre']} (a {centro_sugerido['distancia_km']} km)"
                    + (f", en {centro_sugerido['direccion']}." if centro_sugerido.get("direccion") else ".")
                )
                texto_consulta = mensaje_usuario.lower()
                consulta_direccion = any(
                    frase in texto_consulta
                    for frase in (
                        "dirección exacta",
                        "direccion exacta",
                        "dirección del centro",
                        "direccion del centro",
                        "a qué centro",
                        "a que centro",
                        "qué centro",
                        "que centro",
                        "centro debo acudir",
                    )
                )
                acepta_oferta = clinical_service._acepta_recomendacion_centro(
                    mensaje_usuario,
                    data.get("conversation_history"),
                )
                respuesta = (
                    recomendacion
                    if consulta_direccion or acepta_oferta
                    else f"{respuesta}\n\n{recomendacion}"
                )
        else:
            ubicacion_requerida = True
            respuesta += (
                "\n\nPara recomendarte el centro de salud u hospital más cercano, "
                "necesito tu ubicación. Activa el permiso de ubicación en la app."
            )

    return {
        "reply": respuesta,
        "risk_level": risk_level,
        "sources": fuentes,
        "suggested_action": accion_sugerida,
        "progress_suggestion": clinical_service.sugerir_progreso(
            mensaje_usuario,
            conversation_history=data.get("conversation_history"),
        ),
        "centro_sugerido": centro_sugerido,
        "ubicacion_requerida": ubicacion_requerida,
    }


@app.post("/voice")
def voice_endpoint(
    archivo: UploadFile = File(...),
    medical_context: str = Form("{}"),
    conversation_history: str = Form("[]"),
    x_internal_key: str = Header(None),
):
    verificar_clave(x_internal_key)
    if not asr_service.disponible:
        raise HTTPException(status_code=503, detail="El servicio de voz (ASR) no está disponible")

    sufijo = os.path.splitext(archivo.filename or "")[1] or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=sufijo) as tmp:
        tmp.write(archivo.file.read())
        ruta_temp = tmp.name

    try:
        texto_transcrito = asr_service.transcribir(ruta_temp)
    except Exception as e:
        texto_transcrito = ""
        print(f"[ASR] Error: {e}")
    finally:
        if os.path.exists(ruta_temp):
            os.remove(ruta_temp)

    if not texto_transcrito:
        raise HTTPException(status_code=422, detail="No se pudo transcribir el audio")

    try:
        contexto = json.loads(medical_context)
        historial = json.loads(conversation_history)
    except json.JSONDecodeError:
        contexto, historial = None, []
    respuesta, risk_level, fuentes = clinical_service.responder(
        texto_transcrito,
        medical_context=contexto,
        conversation_history=historial,
    )

    # El contrato documentado en README.md promete audio_base64 y
    # audio_content_type en /voice (respuesta hablada, no solo texto), pero
    # antes de este cambio el endpoint nunca llamaba al TTS. Si el TTS no
    # está disponible, se sigue devolviendo el texto para no tumbar el flujo.
    audio_base64 = None
    audio_content_type = None
    if tts_service.disponible:
        try:
            audio_bytes = tts_service.sintetizar(respuesta)
            audio_base64 = base64.b64encode(audio_bytes).decode("utf-8")
            audio_content_type = "audio/wav"
        except Exception as e:
            print(f"[TTS] Error generando audio de respuesta: {e}")

    return {
        "transcription": texto_transcrito,
        "reply": respuesta,
        "risk_level": risk_level,
        "sources": fuentes,
        "audio_base64": audio_base64,
        "audio_content_type": audio_content_type,
    }


@app.post("/audio/synthesize")
def synthesize_endpoint(data: dict, x_internal_key: str = Header(None)):
    verificar_clave(x_internal_key)
    if not tts_service.disponible:
        raise HTTPException(status_code=503, detail="El servicio de voz (TTS) no está disponible")

    texto = data.get("text", "")
    if not texto.strip():
        raise HTTPException(status_code=400, detail="El campo 'text' es obligatorio")

    try:
        audio_bytes = tts_service.sintetizar(texto)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generando audio: {e}")

    return Response(content=audio_bytes, media_type="audio/wav")


@app.post("/vision")
def vision_endpoint(tipo: str, archivo: UploadFile = File(...), x_internal_key: str = Header(None)):
    verificar_clave(x_internal_key)

    tipos_validos = ["piel", "garganta", "receta", "examen"]
    if tipo not in tipos_validos:
        raise HTTPException(
            status_code=400,
            detail=f"El parámetro 'tipo' debe ser uno de: {', '.join(tipos_validos)}",
        )

    if AI_PROVIDER == "openai":
        mime_type = archivo.content_type or ""
        image_bytes = archivo.file.read()
        try:
            mime_type, image_bytes = validar_imagen(image_bytes, mime_type)
        except ValueError as error:
            detail = str(error)
            status_code = 413 if "10 MB" in detail else 415 if "tipo" in detail else 400
            raise HTTPException(status_code=status_code, detail=detail)

        prompt = (
            f"El usuario comparte una imagen para orientación preventiva sobre {tipo}. "
            "Describe únicamente lo que se observa de forma prudente; no diagnostiques, "
            "no indiques tratamientos ni medicamentos, y aclara las limitaciones de una "
            "imagen. No adivines texto ilegible. Si no puede interpretarse con seguridad, "
            "dilo y recomienda consultar a un profesional de salud."
        )
        image_data_url = (
            f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('utf-8')}"
        )
        respuesta, risk_level, fuentes = clinical_service.responder(
            prompt,
            image_data_url=image_data_url,
        )
        return {
            "tipo_analisis": tipo,
            "condicion_detectada": "Orientación visual no diagnóstica",
            "confidence_percentage": None,
            "biomark_recommendation": respuesta,
            "risk_level": risk_level,
            "sources": fuentes,
        }

    # Flujo de orientación clínica para recetas médicas y exámenes de laboratorio
    # Guardrails: NUNCA prescribir, explicar en lenguaje sencillo y referir obligatoriamente al MINSA
    if tipo in ["receta", "examen"]:
        condicion_detectada = (
            "Receta Médica (Orientación Clínica)"
            if tipo == "receta"
            else "Examen de Laboratorio (Guía Informativa)"
        )
        prompt_clinico = (
            f"El usuario ha compartido un documento clasificado como {condicion_detectada}. "
            "Como asistente médico preventivo Biomark AI: "
            "1. Brinda una explicación clara, preventiva y en lenguaje accesible. "
            "2. ADVERTENCIA CLÍNICA ESTRICTA: Recuerda que Biomark AI NO prescribe medicamentos ni modifica dosis o indicaciones. "
            "3. Explica la importancia de seguir rigurosamente las pautas del médico tratante y que los resultados de laboratorio deben ser interpretados por un profesional de salud. "
            "4. Orienta de manera obligatoria al paciente a consultar o acudir a su centro de salud u hospital del MINSA más cercano ante cualquier duda o señal de alarma."
        )
        respuesta, risk_level, fuentes = clinical_service.responder(prompt_clinico)
        return {
            "tipo_analisis": tipo,
            "condicion_detectada": condicion_detectada,
            "confidence_percentage": 100.0,
            "biomark_recommendation": respuesta,
            "risk_level": risk_level or "LOW",
            "sources": fuentes or ["Guías Clínicas y Normativas del MINSA"],
        }

    modelo = vision_service.get(tipo)
    if modelo is None:
        raise HTTPException(status_code=400, detail="El parámetro 'tipo' debe ser 'piel' o 'garganta'")
    if not modelo.disponible:
        raise HTTPException(status_code=503, detail=f"El modelo de '{tipo}' no está cargado en esta sesión")

    try:
        image_bytes = archivo.file.read()
        condicion_detectada, confianza = modelo.predecir(image_bytes)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error analizando la imagen: {e}")

    prompt_clinico = (
        f"El sistema visual detectó una condición de {tipo} compatible con "
        f"{condicion_detectada} con una confianza del {confianza:.1f}%. "
        f"¿Qué directrices preventivas aplican?"
    )
    respuesta, risk_level, fuentes = clinical_service.responder(prompt_clinico)

    return {
        "tipo_analisis": tipo,
        "condicion_detectada": condicion_detectada,
        "confidence_percentage": round(confianza, 1),
        "biomark_recommendation": respuesta,
        "risk_level": risk_level,
        "sources": fuentes,
    }


# Arranque directo en VPS: `python main.py`
# En Colab NO se ejecuta este bloque; ahí se arranca con
# `await uvicorn.Server(...).serve()` en una celda aparte (ver README.md).
if __name__ == "__main__":
    import uvicorn
    from config import PORT
    uvicorn.run(app, host="0.0.0.0", port=PORT)