// Consulta y persiste historial, alergias, medicamentos y antecedentes.
const supabase = require('../../config/supabase');
const { IS_V2 } = require('../../config/databaseSchema');
const crypto = require('crypto');

const leerContextoV2 = async (usuarioId) => {
  const { data, error } = await supabase
    .from('contextos_medicos')
    .select('*')
    .eq('usuario_id', usuarioId)
    .maybeSingle();
  return { data: data || {}, error };
};

const actualizarCampoV2 = async (usuarioId, campo, valor) => {
  const { data, error } = await supabase
    .from('contextos_medicos')
    .upsert(
      { usuario_id: usuarioId, [campo]: valor, actualizado_en: new Date().toISOString() },
      { onConflict: 'usuario_id' }
    )
    .select('*')
    .single();
  return { data, error };
};

const crearElementoV2 = async (usuarioId, campo, elemento) => {
  const { data: contexto, error } = await leerContextoV2(usuarioId);
  if (error) return { data: null, error };
  const actual = Array.isArray(contexto[campo]) ? contexto[campo] : [];
  return actualizarCampoV2(usuarioId, campo, [
    ...actual,
    { id: crypto.randomUUID(), ...elemento }
  ]);
};

const limpiarCampoV2 = (usuarioId, campo) => actualizarCampoV2(usuarioId, campo, []);

const listarPorUsuario = (usuarioId) =>
  IS_V2
    ? leerContextoV2(usuarioId).then(({ data, error }) => ({
        data: (data.historial || []).map((item, index) => ({
          id: item.id || `historial-${index}`,
          ...item
        })),
        error
      }))
    : supabase
    .from('historial_medico')
    .select('*')
    .eq('usuario_id', usuarioId)
    .order('fecha_creacion', { ascending: false });

const crearRegistro = (usuarioId, { nombre_condicion, fecha_diagnostico, notas }) =>
  IS_V2
    ? crearElementoV2(usuarioId, 'historial', {
        nombre_condicion,
        fecha_diagnostico,
        notas,
        fecha_creacion: new Date().toISOString()
      }).then(({ data, error }) => ({
        data: data ? [data.historial[data.historial.length - 1]] : [],
        error
      }))
    : supabase
    .from('historial_medico')
    .insert([{ usuario_id: usuarioId, nombre_condicion, fecha_diagnostico, notas }])
    .select();

// --- alergias ---

const listarAlergiasPorUsuario = (usuarioId) =>
  IS_V2
    ? leerContextoV2(usuarioId).then(({ data, error }) => ({
        data: (data.alergias || []).map((item, index) => ({
          id: item.id || `alergia-${index}`,
          ...(typeof item === 'string' ? { alergeno: item } : item)
        })),
        error
      }))
    : supabase
    .from('alergias')
    .select('*')
    .eq('usuario_id', usuarioId)
    .order('fecha_creacion', { ascending: false });

const crearAlergia = (usuarioId, { alergeno, severidad, notas }) =>
  IS_V2
    ? crearElementoV2(usuarioId, 'alergias', {
        alergeno,
        severidad,
        notas,
        fecha_creacion: new Date().toISOString()
      }).then(({ data, error }) => ({
        data: data ? [data.alergias[data.alergias.length - 1]] : [],
        error
      }))
    : supabase
    .from('alergias')
    .insert([{ usuario_id: usuarioId, alergeno, severidad, notas }])
    .select();

// --- medicamentos ---

const listarMedicamentosPorUsuario = (usuarioId) =>
  IS_V2
    ? leerContextoV2(usuarioId).then(({ data, error }) => ({
        data: (data.medicamentos || []).map((item, index) => ({
          id: item.id || `medicamento-${index}`,
          ...(typeof item === 'string' ? { nombre_medicamento: item } : item)
        })),
        error
      }))
    : supabase
    .from('medicamentos')
    .select('*')
    .eq('usuario_id', usuarioId)
    .order('fecha_creacion', { ascending: false });

const crearMedicamento = (usuarioId, { nombre_medicamento, dosis, frecuencia, fecha_inicio, fecha_fin }) =>
  IS_V2
    ? crearElementoV2(usuarioId, 'medicamentos', {
        nombre_medicamento,
        dosis,
        frecuencia,
        fecha_inicio,
        fecha_fin,
        fecha_creacion: new Date().toISOString()
      }).then(({ data, error }) => ({
        data: data ? [data.medicamentos[data.medicamentos.length - 1]] : [],
        error
      }))
    : supabase
    .from('medicamentos')
    .insert([{ usuario_id: usuarioId, nombre_medicamento, dosis, frecuencia, fecha_inicio, fecha_fin }])
    .select();

// --- antecedentes_familiares ---

const listarAntecedentesPorUsuario = (usuarioId) =>
  IS_V2
    ? leerContextoV2(usuarioId).then(({ data, error }) => ({
        data: (data.antecedentes || []).map((item, index) => ({
          id: item.id || `antecedente-${index}`,
          ...(typeof item === 'string' ? { nombre_condicion: item } : item)
        })),
        error
      }))
    : supabase
    .from('antecedentes_familiares')
    .select('*')
    .eq('usuario_id', usuarioId)
    .order('fecha_creacion', { ascending: false });

const crearAntecedente = (usuarioId, { parentesco, nombre_condicion, notas }) =>
  IS_V2
    ? crearElementoV2(usuarioId, 'antecedentes', {
        parentesco,
        nombre_condicion,
        notas,
        fecha_creacion: new Date().toISOString()
      }).then(({ data, error }) => ({
        data: data ? [data.antecedentes[data.antecedentes.length - 1]] : [],
        error
      }))
    : supabase
    .from('antecedentes_familiares')
    .insert([{ usuario_id: usuarioId, parentesco, nombre_condicion, notas }])
    .select();

  const eliminarHistorial = (usuarioId) => IS_V2 ? limpiarCampoV2(usuarioId, 'historial') : supabase.from('historial_medico').delete().eq('usuario_id', usuarioId);
  const eliminarAlergias = (usuarioId) => IS_V2 ? limpiarCampoV2(usuarioId, 'alergias') : supabase.from('alergias').delete().eq('usuario_id', usuarioId);
  const eliminarMedicamentos = (usuarioId) => IS_V2 ? limpiarCampoV2(usuarioId, 'medicamentos') : supabase.from('medicamentos').delete().eq('usuario_id', usuarioId);
  const eliminarAntecedentes = (usuarioId) => IS_V2 ? limpiarCampoV2(usuarioId, 'antecedentes') : supabase.from('antecedentes_familiares').delete().eq('usuario_id', usuarioId);
  const eliminarVacunas = (usuarioId) => IS_V2 ? limpiarCampoV2(usuarioId, 'vacunas') : supabase.from('vacunas').delete().eq('usuario_id', usuarioId);
  const listarVacunasPorUsuario = (usuarioId) => IS_V2
    ? leerContextoV2(usuarioId).then(({ data, error }) => ({
        data: (data.vacunas || []).map((item, index) => ({
          id: item.id || `vacuna-${index}`,
          ...(typeof item === 'string' ? { nombre_vacuna: item } : item)
        })),
        error
      }))
    : supabase.from('vacunas').select('*').eq('usuario_id', usuarioId).order('fecha_aplicacion', { ascending: false });
  const crearVacuna = (usuarioId, { nombre_vacuna, fecha_aplicacion, numero_dosis }) =>
    IS_V2
      ? crearElementoV2(usuarioId, 'vacunas', {
          nombre_vacuna,
          fecha_aplicacion: fecha_aplicacion || new Date().toISOString().split('T')[0],
          numero_dosis: numero_dosis || 1,
          fecha_creacion: new Date().toISOString()
        }).then(({ data, error }) => ({
          data: data ? [data.vacunas[data.vacunas.length - 1]] : [],
          error
        }))
      : supabase.from('vacunas').insert([{ usuario_id: usuarioId, nombre_vacuna, fecha_aplicacion: fecha_aplicacion || new Date().toISOString().split('T')[0], numero_dosis: numero_dosis || 1 }]).select();

module.exports = {
  listarPorUsuario,
  crearRegistro,
  listarAlergiasPorUsuario,
  crearAlergia,
  listarMedicamentosPorUsuario,
  crearMedicamento,
  listarAntecedentesPorUsuario,
  crearAntecedente,
  eliminarHistorial,
  eliminarAlergias,
  eliminarMedicamentos,
  eliminarAntecedentes,
  eliminarVacunas,
  listarVacunasPorUsuario,
  crearVacuna
};
