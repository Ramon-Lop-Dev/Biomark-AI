const axios = require('axios');
const supabase = require('../../config/supabase');
const { IS_V2 } = require('../../config/databaseSchema');
const { AI_SERVICE_URL, AI_SERVICE_INTERNAL_KEY, asegurarConfiguracion } = require('../../config/aiServiceClient');

const postChat = (message, latitude, longitude, medicalContext, conversationHistory) => {
  asegurarConfiguracion();
  return axios.post(`${AI_SERVICE_URL}/chat`, {
    message,
    latitude,
    longitude,
    medical_context: medicalContext,
    conversation_history: conversationHistory,
  }, {
    headers: { 'X-Internal-Key': AI_SERVICE_INTERNAL_KEY, 'Content-Type': 'application/json' },
    timeout: 180000,
  });
};

const listarSesiones = async (usuarioId) => {
  if (IS_V2) {
    const rpcResult = await supabase.rpc(
      'listar_sesiones_chat_usuario',
      { p_usuario_id: usuarioId }
    );
    if (!rpcResult.error) return rpcResult;

    const [sesionesResult, mensajesResult] = await Promise.all([
      supabase
      .from('sesiones_chat')
      .select('id, titulo, creado_en, cerrada_en')
      .eq('usuario_id', usuarioId)
      .order('creado_en', { ascending: false })
      .limit(100),
      supabase
        .from('mensajes_chat')
        .select('sesion_id, contenido, creado_en')
        .eq('usuario_id', usuarioId)
        .order('creado_en', { ascending: false })
        .limit(500)
    ]);
    if (sesionesResult.error) {
      return sesionesResult;
    }
    if (mensajesResult.error) {
      return {
        data: (sesionesResult.data || []).map((sesion) => ({
          ...sesion,
          actualizado_en: sesion.creado_en,
          ultimo_mensaje_en: null,
          ultimo_mensaje: null,
          tiene_mensajes: sesion.titulo !== 'Nuevo chat'
        })),
        error: null
      };
    }

    const mensajesPorSesion = new Map();
    for (const mensaje of mensajesResult.data || []) {
      if (!mensajesPorSesion.has(mensaje.sesion_id)) {
        mensajesPorSesion.set(mensaje.sesion_id, mensaje);
      }
    }
    const sesiones = (sesionesResult.data || []).map((sesion) => {
      const ultimo = mensajesPorSesion.get(sesion.id);
      return {
        ...sesion,
        actualizado_en: ultimo?.creado_en || sesion.creado_en,
        ultimo_mensaje_en: ultimo?.creado_en || null,
        ultimo_mensaje: ultimo?.contenido || null,
        tiene_mensajes: Boolean(ultimo)
      };
    });
    sesiones.sort((a, b) =>
      new Date(b.actualizado_en).getTime() - new Date(a.actualizado_en).getTime()
    );
    return {
      data: sesiones,
      error: null
    };
  }
  return supabase
    .from('sesiones_chat')
    .select('id, fecha_inicio, fecha_fin')
    .eq('usuario_id', usuarioId)
    .order('fecha_inicio', { ascending: false })
    .limit(100);
};

const crearSesion = (usuarioId, titulo = 'Nuevo chat') => {
  if (IS_V2) {
    return supabase
      .from('sesiones_chat')
      .insert({ usuario_id: usuarioId, titulo })
      .select('id, titulo, creado_en, cerrada_en')
      .single();
  }
  return supabase
    .from('sesiones_chat')
    .insert({ usuario_id: usuarioId, fecha_inicio: new Date().toISOString() })
    .select('id, fecha_inicio, fecha_fin')
    .single();
};

const buscarSesionUsuario = (usuarioId, sesionId) => {
  if (IS_V2) {
    return supabase
      .from('sesiones_chat')
      .select('id, titulo, creado_en, cerrada_en')
      .eq('id', sesionId)
      .eq('usuario_id', usuarioId)
      .maybeSingle();
  }
  return supabase
    .from('sesiones_chat')
    .select('id, fecha_inicio, fecha_fin')
    .eq('id', sesionId)
    .eq('usuario_id', usuarioId)
    .maybeSingle();
};

const actualizarTituloSesion = (usuarioId, sesionId, titulo) => {
  if (IS_V2) {
    return supabase
      .from('sesiones_chat')
      .update({ titulo })
      .eq('id', sesionId)
      .eq('usuario_id', usuarioId)
      .select('id, titulo, creado_en, cerrada_en')
      .single();
  }
  return Promise.resolve({ data: null, error: new Error('Renombrar sesiones no está disponible en el esquema legacy') });
};

const cerrarSesion = (usuarioId, sesionId) => {
  if (IS_V2) {
    return supabase
      .from('sesiones_chat')
      .update({ cerrada_en: new Date().toISOString() })
      .eq('id', sesionId)
      .eq('usuario_id', usuarioId)
      .is('cerrada_en', null)
      .select('id, titulo, creado_en, cerrada_en')
      .single();
  }
  return supabase
    .from('sesiones_chat')
    .update({ fecha_fin: new Date().toISOString() })
    .eq('id', sesionId)
    .eq('usuario_id', usuarioId)
    .is('fecha_fin', null)
    .select('id, fecha_inicio, fecha_fin')
    .single();
};

const listarHistorialReciente = async (sesionChatId, limite = 10) => {
  if (IS_V2) {
    const response = await supabase
      .from('mensajes_chat')
      .select('rol, contenido, creado_en')
      .eq('sesion_id', sesionChatId)
      .order('creado_en', { ascending: false })
      .limit(limite);
    if (response.error) return response;
    return { data: (response.data || []).map((m) => ({
      emisor: m.rol === 'assistant' ? 'ASISTENTE' : 'USUARIO',
      mensaje: m.contenido,
      nivel_riesgo: null,
      fecha_creacion: m.creado_en,
    })), error: null };
  }
  return supabase.from('mensajes_chat').select('emisor, mensaje, fecha_creacion').eq('sesion_chat_id', sesionChatId).order('fecha_creacion', { ascending: false }).limit(limite);
};

const listarUltimaSesion = (usuarioId) => IS_V2
  ? supabase.from('sesiones_chat').select('id, creado_en').eq('usuario_id', usuarioId).order('creado_en', { ascending: false }).limit(1).maybeSingle()
  : supabase.from('sesiones_chat').select('id, fecha_creacion').eq('usuario_id', usuarioId).order('fecha_creacion', { ascending: false }).limit(1).maybeSingle();

const listarMensajesSesion = async (sesionId, limite = 50) => {
  if (IS_V2) {
    const response = await supabase
      .from('mensajes_chat')
      .select('id, sesion_id, usuario_id, rol, contenido, creado_en')
      .eq('sesion_id', sesionId)
      .order('creado_en', { ascending: true })
      .limit(limite);
    if (response.error) return response;
    return { data: (response.data || []).map((m) => ({
      id: m.id,
      emisor: m.rol === 'assistant' ? 'ASISTENTE' : 'USUARIO',
      mensaje: m.contenido,
      nivel_riesgo: null,
      fecha_creacion: m.creado_en,
    })), error: null };
  }
  return supabase.from('mensajes_chat').select('id, emisor, mensaje, nivel_riesgo, fecha_creacion').eq('sesion_chat_id', sesionId).order('fecha_creacion', { ascending: true }).limit(limite);
};

const buscarSesionActiva = (usuarioId, sesionId) => IS_V2
  ? supabase.from('sesiones_chat').select('id').eq('id', sesionId).eq('usuario_id', usuarioId).is('cerrada_en', null).maybeSingle()
  : supabase.from('sesiones_chat').select('id').eq('id', sesionId).eq('usuario_id', usuarioId).is('fecha_fin', null).maybeSingle();

const crearMensaje = ({ sesionChatId, emisor, mensaje, nivelRiesgo, usuarioId }) => {
  if (IS_V2) {
    const payload = {
      sesion_id: sesionChatId,
      usuario_id: usuarioId,
      rol: emisor === 'ASISTENTE' ? 'assistant' : 'user',
      contenido: mensaje,
    };

    return supabase.from('mensajes_chat').insert(payload).select().single();
  }
  return supabase.from('mensajes_chat').insert({ sesion_chat_id: sesionChatId, emisor, mensaje, nivel_riesgo: nivelRiesgo }).select().single();
};

module.exports = {
  postChat,
  listarSesiones,
  crearSesion,
  buscarSesionUsuario,
  actualizarTituloSesion,
  cerrarSesion,
  listarHistorialReciente,
  listarUltimaSesion,
  listarMensajesSesion,
  buscarSesionActiva,
  crearMensaje
};
