const { IS_V2 } = require('../../config/databaseSchema');
// Consulta y actualiza usuarios y perfiles en Supabase.
const supabase = require('../../config/supabase');

// Trae usuarios + su perfil relacionado (1:1) en una sola consulta.
const findUsuarioConPerfil = async (usuarioId) => {
  if (IS_V2) {
    const { data, error } = await supabase
      .from('perfiles')
      .select('usuario_id, nombre_visible, creado_en')
      .eq('usuario_id', usuarioId)
      .maybeSingle();
    if (error) return { data: null, error };
    return {
      data: data ? {
        id: usuarioId,
        correo: null,
        rol: 'USUARIO',
        activo: true,
        fecha_creacion: data.creado_en,
        perfiles: { nombre_visible: data.nombre_visible },
      } : null,
      error: null,
    };
  }
  return supabase
    .from('usuarios')
    .select('id, correo, rol, activo, fecha_creacion, perfiles(nombre_completo, fecha_nacimiento, sexo, telefono, direccion, municipio, foto_path, entrevista_completada, peso, altura, fuma, alcohol, actividad_fisica)')
    .eq('id', usuarioId)
    .single();
};

// Actualiza solo los campos recibidos en "cambios" (ya validados/saneados
// por Zod en users.validator.js). "fecha_actualizacion" se setea a mano
// porque la tabla no tiene trigger que lo haga automáticamente al hacer
// UPDATE (su DEFAULT now() solo aplica al INSERT).
const actualizarPerfil = (usuarioId, cambios) => {
  if (IS_V2) {
    const nombreVisible = cambios.nombre_visible || cambios.nombre_completo;
    const update = nombreVisible ? { nombre_visible: nombreVisible } : {};
    if (!Object.keys(update).length) return Promise.resolve({ data: null, error: null });
    return supabase
      .from('perfiles')
      .update(update)
      .eq('usuario_id', usuarioId)
      .select('usuario_id, nombre_visible, creado_en')
      .maybeSingle();
  }
  return supabase
    .from('perfiles')
    .update({ ...cambios, fecha_actualizacion: new Date().toISOString() })
    .eq('usuario_id', usuarioId)
    .select('nombre_completo, fecha_nacimiento, sexo, telefono, direccion, municipio, foto_path, entrevista_completada, peso, altura, fuma, alcohol, actividad_fisica')
    .maybeSingle();
};

const crearPerfil = (usuarioId, cambios) => {
  if (IS_V2) {
    return supabase
      .from('perfiles')
      .upsert({ usuario_id: usuarioId, nombre_visible: cambios.nombre_visible || cambios.nombre_completo || 'Usuario' }, { onConflict: 'usuario_id' })
      .select('usuario_id, nombre_visible, creado_en')
      .single();
  }
  return supabase
    .from('perfiles')
    .upsert({ usuario_id: usuarioId, ...cambios }, { onConflict: 'usuario_id' })
    .select('nombre_completo, fecha_nacimiento, sexo, telefono, direccion, municipio, foto_path, entrevista_completada, peso, altura, fuma, alcohol, actividad_fisica')
    .single();
};

const actualizarFotoPath = (usuarioId, fotoPath) =>
  supabase
    .from('perfiles')
    .update({ foto_path: fotoPath, fecha_actualizacion: new Date().toISOString() })
    .eq('usuario_id', usuarioId)
    .select('foto_path')
    .single();

module.exports = { findUsuarioConPerfil, actualizarPerfil, crearPerfil, actualizarFotoPath };
