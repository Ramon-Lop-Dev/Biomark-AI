const supabase = require('../config/supabase');
const { IS_V2 } = require('../config/databaseSchema');

async function resolverUsuario(authId) {
  if (IS_V2) {
    const { data: perfil, error } = await supabase
      .from('perfiles')
      .select('usuario_id, nombre_visible')
      .eq('usuario_id', authId)
      .maybeSingle();

    if (error) throw Object.assign(new Error('No se pudo resolver el perfil de la cuenta'), { status: 500 });
    if (!perfil) throw Object.assign(new Error('Usuario no encontrado en el sistema'), { status: 404 });

    return {
      id: authId,
      rol: 'USUARIO',
      activo: true,
      estado_cuenta: 'ACTIVO',
      centro_salud_id: null,
      nombre_visible: perfil.nombre_visible || null,
    };
  }

  const { data, error } = await supabase
    .from('usuarios')
    .select('id, rol, activo, centro_salud_id, estado_cuenta')
    .eq('auth_id', authId)
    .single();

  if (error && (error.code === '42703' || error.message?.includes('column'))) {
    const fallback = await supabase
      .from('usuarios')
      .select('id, rol, activo')
      .eq('auth_id', authId)
      .single();
    if (!fallback.error && fallback.data) {
      return { ...fallback.data, centro_salud_id: null, estado_cuenta: 'ACTIVO' };
    }
  }

  if (error || !data) {
    const err = new Error('Usuario no encontrado en el sistema (tabla usuarios)');
    err.status = 404;
    throw err;
  }

  return data;
}

module.exports = { resolverUsuario };
