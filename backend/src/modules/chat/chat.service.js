// Coordina sesión, contexto médico, IA, persistencia y alertas del chat.
const chatRepo = require('./chat.repository');
const AppError = require('../../utils/AppError');
const auditService = require('../audit/audit.service');
const notificationsService = require('../notifications/notifications.service');
const chatMediaRepo = require('./chatMedia.repository');
const { mapearNivelRiesgo } = require('../../utils/nivelRiesgo');
const { obtenerContextoClinico } = require('../medical/medicalContext.service');

// nivel_riesgo que deben disparar una notificación al usuario, además de
// quedar solo registrados en el mensaje de chat.
const NIVELES_QUE_NOTIFICAN = ['ALTO', 'CRITICO'];

const normalizarSesion = (sesion) => {
  if (!sesion) return null;
  return {
    id: sesion.id,
    title: sesion.titulo || 'Nuevo chat',
    created_at: sesion.creado_en || sesion.fecha_inicio,
    closed_at: sesion.cerrada_en || sesion.fecha_fin || null,
    updated_at: sesion.actualizado_en || sesion.ultimo_mensaje_en || sesion.creado_en || sesion.fecha_inicio,
    last_message: sesion.ultimo_mensaje || null,
    has_messages: Boolean(sesion.tiene_mensajes)
  };
};

const generarTitulo = (mensaje) => {
  const titulo = mensaje.replace(/\s+/g, ' ').trim();
  return titulo.length > 60 ? `${titulo.slice(0, 57)}...` : titulo;
};

const listarSesiones = async (usuarioId) => {
  const { data, error } = await chatRepo.listarSesiones(usuarioId);
  if (error) throw new AppError('No se pudieron cargar los chats', 500);
  return {
    sessions: (data || [])
      .filter((sesion) => sesion.tiene_mensajes || sesion.titulo !== 'Nuevo chat')
      .map(normalizarSesion)
  };
};

const crearSesion = async (usuarioId, titulo) => {
  const { data, error } = await chatRepo.crearSesion(usuarioId, titulo || 'Nuevo chat');
  if (error || !data) throw new AppError('No se pudo crear el chat', 500);
  return { session: normalizarSesion(data) };
};

const actualizarTituloSesion = async (usuarioId, sessionId, titulo) => {
  const tituloLimpiado = titulo.trim();
  if (!tituloLimpiado) throw new AppError('El título no puede estar vacío', 400);
  const { data, error } = await chatRepo.actualizarTituloSesion(usuarioId, sessionId, tituloLimpiado);
  if (error || !data) throw new AppError('No se pudo renombrar el chat', 404);
  return { session: normalizarSesion(data) };
};

const cerrarSesion = async (usuarioId, sessionId) => {
  const { data, error } = await chatRepo.cerrarSesion(usuarioId, sessionId);
  if (error || !data) throw new AppError('No se pudo cerrar el chat', 404);
  return { session: normalizarSesion(data) };
};

// Resuelve a qué sesión pertenece este mensaje. Si el cliente manda un
// session_id, se busca ESA sesión y que sea del usuario autenticado y
// que siga abierta (ver chat.repository.buscarSesionActiva); si no
// existe, es de otro usuario, o ya se cerró, se abre una nueva
// silenciosamente en vez de romper la conversación — igual criterio de
// resiliencia que el resto del proyecto (nunca tumbar la experiencia del
// usuario por un dato de sesión obsoleto en el cliente).
const resolverSesion = async (usuarioId, sessionId) => {
  if (sessionId) {
    const { data, error } = await chatRepo.buscarSesionActiva(usuarioId, sessionId);
    if (!error && data) {
      return data.id;
    }
  }

  const { data: nuevaSesion, error: errorCrear } = await chatRepo.crearSesion(usuarioId);
  if (errorCrear || !nuevaSesion) {
    throw new AppError('No se pudo iniciar la sesión de chat', 500);
  }
  return nuevaSesion.id;
};

const enviarMensaje = async (usuarioId, message, sessionId, latitude, longitude) => {
  const sesionId = await resolverSesion(usuarioId, sessionId);

  // Se guarda el mensaje del usuario ANTES de llamar al AI Service: si
  // el AI Service falla o tarda, el mensaje ya quedó a salvo.
  const { error: errorMsgUsuario } = await chatRepo.crearMensaje({
      usuarioId,
    sesionChatId: sesionId,
    emisor: 'USUARIO',
    mensaje: message,
    nivelRiesgo: null // el riesgo lo evalúa el AI Service sobre la respuesta, no sobre lo que escribe el usuario
  });

  if (errorMsgUsuario) {
    console.error('[Chat] No se pudo persistir el mensaje del usuario:', errorMsgUsuario.message);
    throw new AppError('No se pudo guardar tu mensaje de chat', 500);
  }

  const { data: sesionActual } = await chatRepo.buscarSesionUsuario(usuarioId, sesionId);
  if (sesionActual && (!sesionActual.titulo || sesionActual.titulo === 'Nuevo chat')) {
    const { error: errorTitulo } = await chatRepo.actualizarTituloSesion(
      usuarioId,
      sesionId,
      generarTitulo(message)
    );
    if (errorTitulo) {
      console.error('[Chat] No se pudo generar el título automático:', errorTitulo.message);
    }
  }

  try {
    const [contextoClinico, { data: historial, error: errorHistorial }] = await Promise.all([
      obtenerContextoClinico(usuarioId),
      chatRepo.listarHistorialReciente(sesionId)
    ]);
    if (errorHistorial) console.error('[Chat] No se pudo cargar el historial reciente:', errorHistorial.message);
    const conversationHistory = (historial || []).reverse();
    const ultimoTurno = conversationHistory[conversationHistory.length - 1];
    if (ultimoTurno && ultimoTurno.emisor === 'USUARIO' && ultimoTurno.mensaje === message) {
      conversationHistory.pop();
    }
    const { data } = await chatRepo.postChat(
      message,
      latitude,
      longitude,
      contextoClinico,
      conversationHistory
    );
     const {
      reply,
      risk_level,
      sources,
      suggested_action,
      progress_suggestion,
      centro_sugerido,
      ubicacion_requerida
    } = data;

    const nivelRiesgo = mapearNivelRiesgo(risk_level);

    const { data: mensajeAsistente, error: errorMsgAsistente } = await chatRepo.crearMensaje({
      usuarioId,
      sesionChatId: sesionId,
      emisor: 'ASISTENTE',
      mensaje: reply,
      nivelRiesgo
    });

    if (errorMsgAsistente) {
      console.error('[Chat] No se pudo persistir la respuesta del asistente:', errorMsgAsistente.message);
      throw new AppError('La respuesta se generó, pero no se pudo guardar el historial', 500);
    }

    await auditService.registrar({
      usuarioId,
      tipoEntidad: 'mensajes_chat',
      idEntidad: mensajeAsistente ? mensajeAsistente.id : sesionId,
      accion: 'MENSAJE_CHAT',
      detalle: {
        risk_level,
        nivel_riesgo: nivelRiesgo,
        centro_recomendado: centro_sugerido
          ? {
              id: centro_sugerido.id,
              especialidad_coincidente: centro_sugerido.especialidad_coincidente || null,
              distancia_km: centro_sugerido.distancia_km
            }
          : null,
        contexto_medico_compartido: Boolean(contextoClinico),
        campos_contexto: contextoClinico ? Object.keys(contextoClinico) : [],
        mensajes_historial_compartidos: conversationHistory.length
      }
    });

    // Si el nivel de riesgo es ALTO/CRITICO, se dispara una notificación
    // (tipo SISTEMA) además de quedar registrado en el mensaje del chat.
    // No bloquea la respuesta al usuario: notificationsService.notificar
    // nunca lanza (ver notifications.service.js).
    if (NIVELES_QUE_NOTIFICAN.includes(nivelRiesgo)) {
      await notificationsService.notificar({
        usuarioId,
        tipo: 'SISTEMA',
        mensaje: 'Detectamos un nivel de riesgo elevado en tu conversación con Biomark AI. Te recomendamos buscar atención médica lo antes posible.'
      });
    }

     return {
      session_id: sesionId,
      reply,
      risk_level,
      sources,
      suggested_action: suggested_action || null,
      progress_suggestion: progress_suggestion || null,
      centro_sugerido: centro_sugerido || null,
      ubicacion_requerida: Boolean(ubicacion_requerida)
    };
  } catch (error) {
    if (error instanceof AppError) throw error;
    console.error('Error al comunicarse con el AI Service (chat):', error.message);
    const status = error.response ? error.response.status : 503;
    throw new AppError('El servicio de Inteligencia Artificial no está disponible temporalmente', status);
  }
};

const obtenerHistorial = async (usuarioId, sessionId) => {
  let sesion = sessionId;
  if (sesion) {
    const { data, error } = await chatRepo.buscarSesionUsuario(usuarioId, sesion);
    if (error || !data) throw new AppError('La sesión de chat no existe', 404);
  } else {
    const { data, error } = await chatRepo.listarUltimaSesion(usuarioId);
    if (error) throw new AppError('No se pudo cargar el historial del chat', 500);
    sesion = data?.id;
  }

  if (!sesion) return { session_id: null, messages: [] };
  const [{ data, error }, mediaResult] = await Promise.all([
    chatRepo.listarMensajesSesion(sesion),
    chatMediaRepo.listarPorSesion(sesion)
  ]);
  if (error) throw new AppError('No se pudo cargar el historial del chat', 500);
  if (mediaResult.error) {
    console.error('[Chat] No se pudieron cargar archivos de la conversación:', mediaResult.error.message);
  }
  const mediaPorMensaje = new Map(
    (mediaResult.data || []).map((archivo) => [archivo.mensaje_id, archivo])
  );
  return {
    session_id: sesion,
    messages: (data || []).map(({ id, emisor, mensaje, nivel_riesgo }) => ({
      id,
      emisor,
      mensaje,
      nivel_riesgo,
      media: mediaPorMensaje.get(id) || null
    }))
  };
};

// resolverSesion se exporta para que voice.service.js la reutilice (Voice
// comparte sesiones_chat/mensajes_chat con Chat — no es un dominio propio,
// ver corrección aplicada en voice.service.js).
module.exports = {
  listarSesiones,
  crearSesion,
  actualizarTituloSesion,
  cerrarSesion,
  enviarMensaje,
  resolverSesion,
  obtenerHistorial
};
