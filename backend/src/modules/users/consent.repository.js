// Persiste consentimientos asociados al usuario autenticado.
const supabase = require('../../config/supabase');
const { IS_V2 } = require('../../config/databaseSchema');

const listar = (usuarioId) => IS_V2
  ? supabase.from('consentimientos').select('id, finalidad, aceptado, version, registrado_en').eq('usuario_id', usuarioId)
  : supabase.from('consentimientos').select('id, tipo_consentimiento, otorgado').eq('usuario_id', usuarioId);

const buscar = (usuarioId, tipo) => IS_V2
  ? supabase.from('consentimientos').select('id, finalidad, aceptado, version, registrado_en').eq('usuario_id', usuarioId).eq('finalidad', tipo).maybeSingle()
  : supabase.from('consentimientos').select('id, tipo_consentimiento, otorgado').eq('usuario_id', usuarioId).eq('tipo_consentimiento', tipo).maybeSingle();

const actualizar = (id, otorgado) => IS_V2
  ? supabase.from('consentimientos').update({ aceptado: otorgado, registrado_en: new Date().toISOString() }).eq('id', id).select('id, finalidad, aceptado, version, registrado_en').single()
  : supabase.from('consentimientos').update({ otorgado }).eq('id', id).select('id, tipo_consentimiento, otorgado').single();

const crear = (usuarioId, tipo, otorgado) => IS_V2
  ? supabase.from('consentimientos').insert({ usuario_id: usuarioId, finalidad: tipo, aceptado: otorgado, version: '1.0' }).select('id, finalidad, aceptado, version, registrado_en').single()
  : supabase.from('consentimientos').insert({ usuario_id: usuarioId, tipo_consentimiento: tipo, otorgado }).select('id, tipo_consentimiento, otorgado').single();

module.exports = { listar, buscar, actualizar, crear };