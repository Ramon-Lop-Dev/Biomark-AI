// Persiste el seguimiento de evolución confirmado por el usuario.
const supabase = require('../../config/supabase');
const { IS_V2 } = require('../../config/databaseSchema');
const crypto = require('crypto');

const listarPorUsuario = (usuarioId) => IS_V2
  ? supabase
    .from('contextos_medicos')
    .select('seguimiento')
    .eq('usuario_id', usuarioId)
    .maybeSingle()
    .then(({ data, error }) => ({
      data: (data?.seguimiento || []).map((item, index) => ({
        id: item.id || `seguimiento-${index}`,
        ...item
      })),
      error
    }))
  : supabase
    .from('seguimiento_salud')
    .select('*')
    .eq('usuario_id', usuarioId)
    .order('fecha_registro', { ascending: false });

const crear = async (usuarioId, payload) => {
  if (IS_V2) {
    const { data: contexto, error: contextoError } = await supabase
      .from('contextos_medicos')
      .select('seguimiento')
      .eq('usuario_id', usuarioId)
      .maybeSingle();
    if (contextoError) return { data: null, error: contextoError };

    const registro = {
      id: crypto.randomUUID(),
      ...payload,
      fecha_registro: new Date().toISOString()
    };
    const seguimiento = Array.isArray(contexto?.seguimiento)
      ? [...contexto.seguimiento, registro]
      : [registro];
    const { data, error } = await supabase
      .from('contextos_medicos')
      .upsert({
        usuario_id: usuarioId,
        seguimiento,
        actualizado_en: new Date().toISOString()
      }, { onConflict: 'usuario_id' })
      .select('seguimiento')
      .single();
    return {
      data: data ? registro : null,
      error
    };
  }

  return supabase
    .from('seguimiento_salud')
    .insert([{ usuario_id: usuarioId, ...payload }])
    .select()
    .single();
};

module.exports = { listarPorUsuario, crear };
