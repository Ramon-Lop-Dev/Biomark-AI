const { IS_V2 } = require('../../config/databaseSchema');
// Ejecuta operaciones de autenticación y persistencia de usuarios.
const supabase = require('../../config/supabase');       // service_role: solo para tablas de dominio
const supabaseAuth = require('../../config/supabaseAuth'); // anon: solo para operaciones de Supabase Auth

// --- Supabase Auth (siempre con el cliente anon) ---

const signUpWithPassword = (email, password, fullName) =>
  supabaseAuth.auth.signUp({
    email,
    password,
    options: { data: { full_name: fullName } }
  });

const signInWithPassword = (email, password) =>
  supabaseAuth.auth.signInWithPassword({ email, password });

// Verifica un ID Token de Google directamente con Supabase Auth (Supabase
// a su vez lo valida contra Google). No requiere flujo de redirect, por
// eso funciona bien para apps móviles.
const signInWithGoogleIdToken = (idToken, accessToken) =>
  supabaseAuth.auth.signInWithIdToken({
    provider: 'google',
    token: idToken,
    access_token: accessToken
  });

// Revoca la sesión asociada a este access_token. Requiere el cliente de
// service_role (admin API) — el cliente anon no puede revocar sesiones
// de otros usuarios, solo la suya propia en memoria (que aquí no existe,
// porque el backend nunca mantiene sesión de cliente).
// scope 'global' invalida TODOS los refresh tokens de este usuario (todos
// sus dispositivos), no solo el de este access_token puntual.
const signOut = (accessToken) => supabase.auth.admin.signOut(accessToken, 'global');

// Cambia el access_token vencido por uno nuevo usando el refresh_token,
// sin pedir password de nuevo. Se usa el cliente anon porque es una
// operación de autenticación normal, no administrativa.
const refreshSession = (refreshToken) => supabaseAuth.auth.refreshSession({ refresh_token: refreshToken });

// Envía el correo de recuperación de contraseña (Supabase gestiona la
// plantilla y el enlace). Se usa el cliente anon: es lo mismo que haría
// cualquier cliente público, no requiere privilegios de admin.
const resetPasswordForEmail = (email, redirectTo) => supabaseAuth.auth.resetPasswordForEmail(email, {
  redirectTo
});

// Cambia la contraseña de un usuario ya identificado (por su id interno
// de Supabase Auth, NO el id de public.usuarios) usando la Admin API.
// Se usa en vez de auth.updateUser() porque el backend nunca mantiene una
// sesión activa del usuario que le permita llamar a ese método con el
// cliente anon — en su lugar, primero se valida el access_token de
// recuperación con supabase.auth.getUser() (ver auth.service.resetPassword)
// y luego se fuerza el cambio aquí con privilegios de admin.
const updateUserPasswordById = (authUserId, newPassword) =>
  supabase.auth.admin.updateUserById(authUserId, { password: newPassword });

const deleteAuthUser = (authUserId) => supabase.auth.admin.deleteUser(authUserId);

// --- Tablas de dominio (siempre con el cliente service_role) ---

const findUsuarioByAuthId = async (authId) => {
  if (IS_V2) {
    const { data, error } = await supabase
      .from('perfiles')
      .select('usuario_id, nombre_visible')
      .eq('usuario_id', authId)
      .maybeSingle();
    return {
      data: data ? { id: authId, rol: 'USUARIO', activo: true, correo: null, centro_salud_id: null } : null,
      error,
    };
  }
  return supabase.from('usuarios').select('*').eq('auth_id', authId).maybeSingle();
};

const findUsuarioByEmail = (correo) => {
  if (IS_V2) return Promise.resolve({ data: null, error: null });
  return supabase.from('usuarios').select('*').ilike('correo', correo.trim()).maybeSingle();
};

const actualizarAuthId = (usuarioId, authId) =>
  supabase.from('usuarios').update({ auth_id: authId, fecha_actualizacion: new Date().toISOString() }).eq('id', usuarioId).select().single();

const createUsuario = (authId, correo) => {
  if (IS_V2) return Promise.resolve({ data: { id: authId, correo, rol: 'USUARIO', activo: true, centro_salud_id: null }, error: null });
  return supabase.from('usuarios').insert({ auth_id: authId, correo }).select().single();
};

const createPerfil = (usuarioId, nombreCompleto) => {
  if (IS_V2) return supabase.from('perfiles').upsert({ usuario_id: usuarioId, nombre_visible: nombreCompleto }, { onConflict: 'usuario_id' });
  return supabase.from('perfiles').insert({ usuario_id: usuarioId, nombre_completo: nombreCompleto });
};

const createRoleRequest = (usuarioId, role) =>
  supabase.from('solicitudes_roles').insert({ usuario_id: usuarioId, rol_solicitado: role }).select().single();

const findUsuarioById = (usuarioId) =>
  supabase.from('usuarios').select('id, rol, activo').eq('id', usuarioId).single();

const findPendingRoleRequest = (usuarioId, role) =>
  supabase.from('solicitudes_roles').select('*').eq('usuario_id', usuarioId).eq('rol_solicitado', role).eq('estado', 'PENDIENTE').maybeSingle();

const findLatestRoleRequest = (usuarioId, role) =>
  supabase.from('solicitudes_roles').select('*').eq('usuario_id', usuarioId).eq('rol_solicitado', role).order('fecha_creacion', { ascending: false }).limit(1).maybeSingle();

const listRoleRequests = (role) =>
  supabase.from('solicitudes_roles').select('*, usuarios!solicitudes_roles_usuario_id_fkey(correo, rol, perfiles(nombre_completo))').eq('rol_solicitado', role).order('fecha_creacion', { ascending: false });

const findPendingRoleRequestById = (requestId, role) =>
  supabase.from('solicitudes_roles').select('*').eq('id', requestId).eq('rol_solicitado', role).eq('estado', 'PENDIENTE').maybeSingle();

const assignRole = (usuarioId, role) =>
  supabase.from('usuarios').update({ rol: role, fecha_actualizacion: new Date().toISOString() }).eq('id', usuarioId);

const reviewRoleRequest = (requestId, reviewerId, estado) =>
  supabase.from('solicitudes_roles').update({ estado, revisado_por: reviewerId, fecha_revision: new Date().toISOString() }).eq('id', requestId).eq('estado', 'PENDIENTE').select().single();

// Usado únicamente para revertir un insert en "usuarios" cuando el insert
// subsecuente en "perfiles" falla (ver auth.service.js: aprovisionarUsuario).
const eliminarUsuario = (usuarioId) => {
  if (IS_V2) return supabase.from('perfiles').delete().eq('usuario_id', usuarioId);
  return supabase.from('usuarios').delete().eq('id', usuarioId);
};

module.exports = {
  signUpWithPassword,
  signInWithPassword,
  signInWithGoogleIdToken,
  signOut,
  refreshSession,
  resetPasswordForEmail,
  updateUserPasswordById,
  deleteAuthUser,
  findUsuarioByAuthId,
  findUsuarioByEmail,
  actualizarAuthId,
  createUsuario,
  createPerfil,
  createRoleRequest,
  findUsuarioById,
  findPendingRoleRequest,
  findLatestRoleRequest,
  listRoleRequests,
  findPendingRoleRequestById,
  assignRole,
  reviewRoleRequest,
  eliminarUsuario
};
