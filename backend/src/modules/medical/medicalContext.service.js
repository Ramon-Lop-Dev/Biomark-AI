const { IS_V2 } = require('../../config/databaseSchema');
// Construye contexto clínico minimizado cuando existe consentimiento.
const supabase = require('../../config/supabase');

const obtenerContextoClinicoV2 = async (usuarioId) => {
  try {
    const { data: consent, error } = await supabase
      .from('consentimientos')
      .select('finalidad, aceptado')
      .eq('usuario_id', usuarioId)
      .eq('finalidad', 'orientacion')
      .eq('aceptado', true)
      .limit(1)
      .maybeSingle();
    if (error || !consent) return null;

    const [perfilRes, contextoRes] = await Promise.all([
      supabase.from('perfiles').select('usuario_id, nombre_visible').eq('usuario_id', usuarioId).maybeSingle(),
      supabase.from('contextos_medicos').select('fecha_nacimiento, sexo, peso, altura, fuma, alcohol, actividad_fisica, alergias, medicamentos, antecedentes, embarazo, historial, vacunas, sintomas, seguimiento').eq('usuario_id', usuarioId).maybeSingle(),
    ]);
    let contextoData = contextoRes.data || {};
    if (contextoRes.error) {
      const fallback = await supabase
        .from('contextos_medicos')
        .select('fecha_nacimiento, alergias, medicamentos, antecedentes, embarazo')
        .eq('usuario_id', usuarioId)
        .maybeSingle();
      if (fallback.error) return null;
      contextoData = fallback.data || {};
    }

    const contexto = contextoData;
    return {
      perfil: {
        nombre_visible: perfilRes.data?.nombre_visible || null,
        fecha_nacimiento: contexto.fecha_nacimiento || null,
        sexo: contexto.sexo || null,
        peso: contexto.peso || null,
        altura: contexto.altura || null,
        fuma: contexto.fuma || null,
        alcohol: contexto.alcohol || null,
        actividad_fisica: contexto.actividad_fisica || null
      },
      alergias: Array.isArray(contexto.alergias)
        ? contexto.alergias
        : contexto.alergias ? [{ alergeno: contexto.alergias, severidad: 'NO_ESPECIFICADA' }] : [],
      medicamentos: Array.isArray(contexto.medicamentos)
        ? contexto.medicamentos
        : contexto.medicamentos ? [{ nombre_medicamento: contexto.medicamentos }] : [],
      historial: Array.isArray(contexto.historial) ? contexto.historial : [],
      antecedentes_familiares: Array.isArray(contexto.antecedentes)
        ? contexto.antecedentes
        : contexto.antecedentes ? [{ nombre_condicion: contexto.antecedentes }] : [],
      vacunas: Array.isArray(contexto.vacunas) ? contexto.vacunas : [],
      sintomas: Array.isArray(contexto.sintomas) ? contexto.sintomas : [],
      seguimiento: Array.isArray(contexto.seguimiento) ? contexto.seguimiento : [],
    };
  } catch (error) {
    console.error('[MedicalContext] Error en esquema v2:', error.message);
    return null;
  }
};

const obtenerContextoClinico = async (usuarioId) => {
    if (IS_V2) return obtenerContextoClinicoV2(usuarioId);
    try {
        // 1. Verificar consentimiento explícito
        const { data: consent, error: consentError } = await supabase
            .from('consentimientos')
            .select('otorgado')
            .eq('usuario_id', usuarioId)
            .eq('tipo_consentimiento', 'CONTEXTO_MEDICO_IA')
            .single();

        // Si hay error o no dio permiso, devolvemos null silenciosamente
        if (consentError || !consent || !consent.otorgado) {
            return null; 
        }

        // 2. Ejecutar consultas en paralelo para máxima velocidad
        const [perfilRes, alergiasRes, medsRes, historialRes, antecedentesRes, vacunasRes, sintomasRes, seguimientoRes] = await Promise.all([
            supabase.from('perfiles').select('fecha_nacimiento, sexo').eq('usuario_id', usuarioId).maybeSingle(),
            supabase.from('alergias').select('alergeno, severidad').eq('usuario_id', usuarioId),
            supabase.from('medicamentos').select('nombre_medicamento, dosis, frecuencia').eq('usuario_id', usuarioId).is('fecha_fin', null),
            supabase.from('historial_medico').select('nombre_condicion, fecha_diagnostico').eq('usuario_id', usuarioId).limit(20),
            supabase.from('antecedentes_familiares').select('parentesco, nombre_condicion').eq('usuario_id', usuarioId).limit(20),
            supabase.from('vacunas').select('nombre_vacuna, numero_dosis, fecha_aplicacion').eq('usuario_id', usuarioId).order('fecha_aplicacion', { ascending: false }).limit(20),
            supabase.from('sintomas').select('nombre_sintoma, registros_sintomas(temperatura, presion_arterial, fecha_registro)').eq('usuario_id', usuarioId).limit(20),
            supabase.from('seguimiento_salud').select('sintoma, estado, intensidad, notas, fecha_registro').eq('usuario_id', usuarioId).order('fecha_registro', { ascending: false }).limit(10)
        ]);

        // 3. Retornar el objeto estructurado
        return {
            perfil: perfilRes.data || {},
            alergias: alergiasRes.data || [],
            medicamentos: medsRes.data || [],
            historial: historialRes.data || [],
            antecedentes_familiares: antecedentesRes.data || [],
            vacunas: vacunasRes.data || [],
            sintomas: sintomasRes.data || [],
            seguimiento: seguimientoRes.data || []
        };
    } catch (error) {
        console.error("[MedicalContext] Error al extraer datos:", error);
        return null; // Fallback: mejor sin contexto que tirar el servidor
    }
};

module.exports = { obtenerContextoClinico };