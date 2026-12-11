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

const crearSesion = (usuarioId) => IS_V2
  ? supabase.from('sesiones_chat').insert({ usuario_id: usuarioId }).select('id').single()
  : supabase.from('sesiones_chat').insert({ usuario_id: usuarioId }).select('id').single();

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

module.exports = { postChat, listarHistorialReciente, crearSesion, listarUltimaSesion, listarMensajesSesion, buscarSesionActiva, crearMensaje };
