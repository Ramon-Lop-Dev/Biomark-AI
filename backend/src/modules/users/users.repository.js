const { IS_V2 } = require('../../config/databaseSchema');
// Consulta y actualiza usuarios y perfiles en Supabase.
const supabase = require('../../config/supabase');

// Trae usuarios + su perfil relacionado (1:1) en una sola consulta.
const findUsuarioConPerfil = async (usuarioId) => {
  if (IS_V2) {
    const [perfilResult, contextoResult] = await Promise.all([
      supabase
      .from('perfiles')
      .select('usuario_id, nombre_visible, creado_en')
      .eq('usuario_id', usuarioId)
      .maybeSingle(),
      supabase
        .from('contextos_medicos')
        .select('fecha_nacimiento, sexo, peso, altura, fuma, alcohol, actividad_fisica, entrevista_completada')
        .eq('usuario_id', usuarioId)
        .maybeSingle()
    ]);
    const { data, error } = perfilResult;
    if (error) return { data: null, error };
    let contextoData = contextoResult.data || {};
    if (contextoResult.error) {
      const fallback = await supabase
        .from('contextos_medicos')
        .select('fecha_nacimiento, alergias, medicamentos, antecedentes, embarazo')
        .eq('usuario_id', usuarioId)
        .maybeSingle();
      if (fallback.error) return { data: null, error: fallback.error };
      contextoData = fallback.data || {};
    }
    return {
      data: data ? {
        id: usuarioId,
        correo: null,
        rol: 'USUARIO',
        activo: true,
        fecha_creacion: data.creado_en,
        perfiles: {
          nombre_visible: data.nombre_visible,
          ...contextoData
        },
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
    const contextoFields = [
      'fecha_nacimiento',
      'sexo',
      'peso',
      'altura',
      'fuma',
      'alcohol',
      'actividad_fisica',
      'entrevista_completada'
    ];
    const contexto = Object.fromEntries(
      contextoFields.filter((field) => cambios[field] !== undefined).map((field) => [field, cambios[field]])
    );
    const operations = [];
    if (nombreVisible) {
      operations.push(
        supabase.from('perfiles').update({ nombre_visible: nombreVisible }).eq('usuario_id', usuarioId)
      );
    }
    if (Object.keys(contexto).length) {
      operations.push(
        supabase.from('contextos_medicos').upsert(
          { usuario_id: usuarioId, ...contexto, actualizado_en: new Date().toISOString() },
          { onConflict: 'usuario_id' }
        )
      );
    }
    if (!operations.length) return Promise.resolve({ data: null, error: null });
    return Promise.all(operations).then(async (results) => {
      const error = results.find((result) => result.error)?.error || null;
      if (error) return { data: null, error };
      const profile = await findUsuarioConPerfil(usuarioId);
      return profile;
    });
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
