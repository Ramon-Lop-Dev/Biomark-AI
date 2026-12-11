const { IS_V2 } = require('../../config/databaseSchema');
// Coordina autenticación, perfiles, sesiones y auditoría.
const authRepo = require('./auth.repository');
const AppError = require('../../utils/AppError');
const auditService = require('../audit/audit.service');
const supabase = require('../../config/supabase');

/**
 * Crea las filas de dominio (usuarios + perfiles) para un auth_id que ya
 * existe en Supabase Auth (recién creado por signUp o por primer login
 * con Google). Si el insert de "perfiles" falla, revierte el insert de
 * "usuarios" (compensating transaction) para no dejar un usuario huérfano:
 * Supabase no permite una transacción real de dos inserts desde el
 * cliente JS, así que el rollback se hace a mano aquí.
 */
const aprovisionarUsuario = async (authId, correo, nombreCompleto) => {
  const correoNormalizado = correo.toLowerCase().trim();
  const { data: usuario, error: usuarioError } = await authRepo.createUsuario(authId, correoNormalizado);

  if (usuarioError) {
    if (usuarioError.code === '23505') { // unique_violation
      throw new AppError('Ya existe una cuenta con ese correo', 409);
    }
    throw new AppError('No se pudo crear el registro en usuarios', 500);
  }

  const { error: perfilError } = await authRepo.createPerfil(usuario.id, nombreCompleto || correoNormalizado);

  if (perfilError) {
    await authRepo.eliminarUsuario(usuario.id);
    throw new AppError('No se pudo crear el registro en perfiles', 500);
  }

  return usuario;
};

const registerUser = async (email, password, fullName, tipoCuenta = 'PERSONAL') => {
  const correoNormalizado = email.toLowerCase().trim();

  // Prevenir duplicados antes de crear usuario en Supabase Auth
  const { data: usuarioExistente } = await authRepo.findUsuarioByEmail(correoNormalizado);
  if (usuarioExistente) {
    throw new AppError('Ya existe una cuenta registrada con este correo electrónico. Por favor inicia sesión con tu contraseña o con Google.', 409);
  }

  const { data, error } = await authRepo.signUpWithPassword(correoNormalizado, password, fullName);

  if (error) {
    const status = error.message?.toLowerCase().includes('already registered') ? 409 : 400;
    throw new AppError(error.message, status);
  }

  const usuario = await aprovisionarUsuario(data.user.id, correoNormalizado, fullName);

  if (tipoCuenta === 'PROMOTOR') {
    const { error: roleRequestError } = await authRepo.createRoleRequest(usuario.id, 'PROMOTOR');
    if (roleRequestError) {
      throw new AppError('La cuenta fue creada, pero no se pudo registrar la solicitud de promotor', 500);
    }
  }

  await auditService.registrar({
    usuarioId: usuario.id,
    tipoEntidad: 'usuarios',
    idEntidad: usuario.id,
    accion: 'REGISTRO_EMAIL'
  });

  return {
    user_id: usuario.id,
    token: data.session?.access_token || null,
    refresh_token: data.session?.refresh_token || null,
    expires_in: data.session?.expires_in || null,
    email: correoNormalizado,
    nombre_completo: fullName || correoNormalizado.split('@')[0],
    rol: usuario.rol,
    centro_salud_id: usuario.centro_salud_id || null
  };
};

const loginUser = async (email, password) => {
  const correoNormalizado = email.toLowerCase().trim();
  const { data, error } = await authRepo.signInWithPassword(correoNormalizado, password);

  if (error) {
    throw new AppError('Credenciales inválidas', 401);
  }

  const { data: usuario, error: usuarioError } = await authRepo.findUsuarioByAuthId(data.user.id);
  if (usuarioError || !usuario) throw new AppError('No se pudo cargar el perfil de la cuenta', 500);

  let nombreCompleto;
  if (IS_V2) {
    const { data: perfil } = await supabase
      .from('perfiles')
      .select('nombre_visible')
      .eq('usuario_id', data.user.id)
      .maybeSingle();
    nombreCompleto = perfil?.nombre_visible || data.user?.user_metadata?.full_name || correoNormalizado.split('@')[0];
  } else {
    const { data: perfil } = await supabase
      .from('perfiles')
      .select('nombre_completo')
      .eq('usuario_id', usuario.id)
      .maybeSingle();
    nombreCompleto = perfil?.nombre_completo || data.user?.user_metadata?.full_name || correoNormalizado.split('@')[0];
  }

  return {
    token: data.session.access_token,
    refresh_token: data.session.refresh_token,
    expires_in: data.session.expires_in || 3600,
    rol: IS_V2 ? 'USUARIO' : usuario.rol,
    email: IS_V2 ? (data.user.email || correoNormalizado) : usuario.correo,
    nombre_completo: nombreCompleto,
    centro_salud_id: usuario.centro_salud_id || null
  };
};

/**
 * Login (o registro implícito, si es la primera vez) con Google.
 * El cliente Flutter obtiene un ID Token nativo con google_sign_in y lo
 * manda aquí. Supabase valida ese token contra Google y devuelve una
 * sesión igual que con email/password.
 *
 * Si ya existía una cuenta con ese correo (creada con email/password), se
 * vincula el auth_id para mantener su mismo rol, centro de salud e historial.
 */
const loginWithGoogle = async (idToken, accessToken, fullNameFallback) => {
  const { data, error } = await authRepo.signInWithGoogleIdToken(idToken, accessToken);

  if (error) {
    throw new AppError(`No se pudo verificar la sesión de Google: ${error.message}`, 401);
  }

  const authUser = data.user;
  const correo = authUser.email;

  if (!correo) {
    throw new AppError('La cuenta de Google no tiene un correo verificado disponible', 400);
  }

  const correoNormalizado = correo.toLowerCase().trim();

  // 1. Buscar primero por auth_id devuelto por Supabase Auth
  const { data: usuarioPorAuthId, error: buscarError } = await authRepo.findUsuarioByAuthId(authUser.id);

  if (buscarError) {
    throw new AppError('Error al verificar el usuario en el sistema', 500);
  }

  let usuario = usuarioPorAuthId;
  let esNuevo = false;

  // 2. Si no se encontró por auth_id, buscar si ya existe una cuenta con este correo
  if (!usuario) {
    const { data: usuarioPorEmail } = await authRepo.findUsuarioByEmail(correoNormalizado);
    if (usuarioPorEmail) {
      // Vinculación segura de cuenta: actualiza auth_id preservando rol y datos sanitarios
      const { data: usuarioVinculado, error: vincularError } = await authRepo.actualizarAuthId(usuarioPorEmail.id, authUser.id);
      usuario = (!vincularError && usuarioVinculado) ? usuarioVinculado : { ...usuarioPorEmail, auth_id: authUser.id };
    } else {
      // 3. Si realmente es un usuario nuevo en el sistema, aprovisionar cuenta
      const nombreCompleto = authUser.user_metadata?.full_name || fullNameFallback || correoNormalizado;
      usuario = await aprovisionarUsuario(authUser.id, correoNormalizado, nombreCompleto);
      esNuevo = true;
    }
  }

  if (!usuario.activo) {
    throw new AppError('Esta cuenta ha sido desactivada', 403);
  }

  await auditService.registrar({
    usuarioId: usuario.id,
    tipoEntidad: 'usuarios',
    idEntidad: usuario.id,
    accion: esNuevo ? 'REGISTRO_GOOGLE' : 'LOGIN_GOOGLE'
  });

  const { data: perfil } = await supabase
    .from('perfiles')
    .select('nombre_completo')
    .eq('usuario_id', usuario.id)
    .maybeSingle();

  const nombreFinal = perfil?.nombre_completo || fullNameFallback || data.user?.user_metadata?.full_name || usuario.correo.split('@')[0];

  return {
    token: data.session.access_token,
    refresh_token: data.session.refresh_token,
    expires_in: data.session.expires_in || 3600,
    is_new_user: esNuevo,
    rol: IS_V2 ? 'USUARIO' : usuario.rol,
    email: IS_V2 ? (data.user.email || correoNormalizado) : usuario.correo,
    nombre_completo: nombreFinal,
    centro_salud_id: usuario.centro_salud_id || null
  };
};

// Revoca la sesión (todos los refresh tokens del usuario, scope 'global'
// en el repository) — a partir de aquí el access_token actual sigue
// siendo válido hasta que expire por su cuenta (son JWT autocontenidos,
// no hay forma de invalidar uno puntual sin una lista de revocación
// aparte), pero ya no se podrá renovar con /auth/refresh.
const logoutUser = async (usuarioId, accessToken) => {
  const { error } = await authRepo.signOut(accessToken);

  if (error) {
    throw new AppError('No se pudo cerrar la sesión', 500);
  }

  await auditService.registrar({
    usuarioId,
    tipoEntidad: 'usuarios',
    idEntidad: usuarioId,
    accion: 'LOGOUT'
  });

  return { message: 'Sesión cerrada correctamente' };
};

const refreshToken = async (refreshToken) => {
  const { data, error } = await authRepo.refreshSession(refreshToken);

  if (error || !data.session) {
    throw new AppError('El refresh_token es inválido o ya expiró', 401);
  }

  return {
    token: data.session.access_token,
    refresh_token: data.session.refresh_token,
    expires_in: data.session.expires_in || 3600
  };
};

// SEGURIDAD: la respuesta es idéntica exista o no una cuenta con ese
// correo (mismo mensaje, mismo status 200) — de lo contrario este
// endpoint se convierte en un oráculo para enumerar qué correos están
// registrados en Biomark AI, algo especialmente sensible tratándose de
// una app de salud (revela quién es o no paciente/usuario de salud).
const MENSAJE_FORGOT_PASSWORD = 'Si existe una cuenta con ese correo, se enviaron instrucciones para restablecer la contraseña.';

const forgotPassword = async (email, redirectTo) => {
  const { error } = await authRepo.resetPasswordForEmail(email, redirectTo);

  if (error) {
    // Se loguea para diagnóstico interno, pero NUNCA se refleja al
    // cliente (ver nota de seguridad arriba) — salvo que sea un error de
    // infraestructura real (p. ej. Supabase caído), donde sí conviene
    // que el cliente sepa que falló y reintente.
    console.error('[Auth] Error al enviar correo de recuperación:', error.message);
    if (error.status && error.status >= 500) {
      throw new AppError('No se pudo procesar la solicitud, intenta de nuevo más tarde', 502);
    }
  }

  return { message: MENSAJE_FORGOT_PASSWORD };
};

// El access_token viene del enlace de recuperación que el usuario recibió
// por correo (Flutter lo captura vía deep link). Se valida con
// supabase.auth.getUser() -igual que hace el middleware normal- para
// resolver a qué usuario pertenece, y luego se fuerza la nueva
// contraseña con la Admin API (ver nota en auth.repository.updateUserPasswordById).
const resetPassword = async (accessToken, newPassword) => {
  const { data, error: getUserError } = await supabase.auth.getUser(accessToken);

  if (getUserError || !data.user) {
    throw new AppError('El enlace de recuperación es inválido o ya expiró', 401);
  }

  const { error } = await authRepo.updateUserPasswordById(data.user.id, newPassword);

  if (error) {
    throw new AppError('No se pudo actualizar la contraseña', 500);
  }

  const { data: usuario } = await authRepo.findUsuarioByAuthId(data.user.id);

  await auditService.registrar({
    usuarioId: usuario ? usuario.id : null,
    tipoEntidad: 'usuarios',
    idEntidad: usuario ? usuario.id : data.user.id,
    accion: 'RESET_PASSWORD'
  });

  return { message: 'Contraseña actualizada correctamente' };
};

const requestPromoterRole = async (usuarioId) => {
  const { data: usuario, error: usuarioError } = await authRepo.findUsuarioById(usuarioId);
  if (usuarioError) throw new AppError('No se pudo verificar el usuario', 500);
  if (usuario.rol === 'PROMOTOR') throw new AppError('Ya tienes el rol de promotor', 409);

  const { data: pending, error: pendingError } = await authRepo.findPendingRoleRequest(usuarioId, 'PROMOTOR');
  if (pendingError) throw new AppError('No se pudo verificar la solicitud existente', 500);
  if (pending) throw new AppError('Ya tienes una solicitud de promotor pendiente', 409);

  const { data, error } = await authRepo.createRoleRequest(usuarioId, 'PROMOTOR');
  if (error) throw new AppError('No se pudo registrar la solicitud de promotor', 500);
  return data;
};

const getMyPromoterRequest = async (usuarioId) => {
  const { data, error } = await authRepo.findLatestRoleRequest(usuarioId, 'PROMOTOR');
  if (error) throw new AppError('No se pudo consultar la solicitud de promotor', 500);
  return data;
};

const listPromoterRequests = async () => {
  const { data, error } = await authRepo.listRoleRequests('PROMOTOR');
  if (error) throw new AppError('No se pudieron cargar las solicitudes de promotor', 500);
  return data;
};

const reviewPromoterRequest = async (adminId, requestId, estado) => {
  const { data: request, error: requestError } = await authRepo.findPendingRoleRequestById(requestId, 'PROMOTOR');
  if (requestError) throw new AppError('No se pudo verificar la solicitud', 500);
  if (!request) throw new AppError('La solicitud no existe o ya fue revisada', 404);

  if (estado === 'APROBADA') {
    const { error: roleError } = await authRepo.assignRole(request.usuario_id, 'PROMOTOR');
    if (roleError) throw new AppError('No se pudo asignar el rol de promotor', 500);
  }

  const { data, error } = await authRepo.reviewRoleRequest(requestId, adminId, estado);
  if (error) throw new AppError('No se pudo actualizar la solicitud', 500);
  await auditService.registrar({
    usuarioId: adminId,
    tipoEntidad: 'solicitudes_roles',
    idEntidad: requestId,
    accion: estado === 'APROBADA' ? 'APROBACION_PROMOTOR' : 'RECHAZO_PROMOTOR',
    detalle: { usuario_id: request.usuario_id }
  });
  return data;
};

const deleteAccount = async (usuarioId) => {
  // Limpieza de archivos del usuario en Supabase Storage (fotos de perfil y médicas)
  try {
    const buckets = ['fotos-perfil', 'imagenes-medicas'];
    for (const bucket of buckets) {
      const { data: files } = await supabase.storage.from(bucket).list(usuarioId);
      if (files && files.length > 0) {
        const paths = files.map((f) => `${usuarioId}/${f.name}`);
        await supabase.storage.from(bucket).remove(paths);
      }
    }
  } catch (err) {
    console.warn('[deleteAccount] Advertencia limpiando archivos de storage:', err?.message || err);
  }

  const { data: authId, error } = await supabase.rpc('eliminar_cuenta_usuario', {
    p_usuario_id: usuarioId
  });
  if (error || !authId) {
    throw new AppError('No se pudo eliminar la cuenta y sus datos', 500);
  }

  const { error: authError } = await authRepo.deleteAuthUser(authId);
  if (authError) {
    throw new AppError('Los datos fueron eliminados, pero no se pudo cerrar la cuenta de acceso', 500);
  }
  return { message: 'Cuenta y datos eliminados correctamente' };
};

module.exports = {
  registerUser,
  loginUser,
  loginWithGoogle,
  logoutUser,
  refreshToken,
  forgotPassword,
  resetPassword,
  requestPromoterRole,
  getMyPromoterRequest,
  listPromoterRequests,
  reviewPromoterRequest,
  deleteAccount
};
