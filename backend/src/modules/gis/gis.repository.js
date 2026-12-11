const supabase = require('../../config/supabase');
const { IS_V2 } = require('../../config/databaseSchema');

const listarCentrosSalud = () => IS_V2
  ? supabase.from('centros_salud').select('*').eq('verificado', true).order('nombre', { ascending: true })
  : supabase.from('centros_salud').select('*').order('nombre', { ascending: true });

const listarEventosComunitariosConCoordenadas = async () => IS_V2
  ? { data: [], error: null }
  : supabase.from('eventos_comunitarios').select('*').not('latitud', 'is', null).not('longitud', 'is', null).order('fecha_evento', { ascending: true });

const listarCentrosEnBbox = async ({ min_lon, min_lat, max_lon, max_lat, nivel_min, zoom }) => {
  if (IS_V2) {
    return supabase
      .from('centros_salud')
      .select('*')
      .eq('verificado', true)
      .gte('latitud', min_lat)
      .lte('latitud', max_lat)
      .gte('longitud', min_lon)
      .lte('longitud', max_lon)
      .gte('nivel_atencion', nivel_min || 1)
      .order('nivel_atencion', { ascending: false });
  }

  try {
    const rpcRes = await supabase.rpc('centros_en_bbox', { p_min_lon: min_lon, p_min_lat: min_lat, p_max_lon: max_lon, p_max_lat: max_lat, p_nivel_min: nivel_min || 1, p_zoom: zoom || 15 });
    if (!rpcRes.error && rpcRes.data && rpcRes.data.length > 0) return rpcRes;
  } catch (_) {}

  const direct = await supabase.from('centros_salud').select('*').eq('activo', true).gte('latitud', min_lat).lte('latitud', max_lat).gte('longitud', min_lon).lte('longitud', max_lon).order('nivel_atencion', { ascending: false });
  if (!direct.error && direct.data && direct.data.length > 0) return direct;
  return supabase.from('centros_salud').select('*').eq('activo', true).order('nivel_atencion', { ascending: false }).limit(60);
};

const listarCentrosCercanos = async ({ lat, lon, limite = 20 }) => {
  if (IS_V2) {
    const { data, error } = await supabase.from('centros_salud').select('*').eq('verificado', true).limit(1000);
    if (error || !data) return { data: [], error };
    const { distanciaKm } = require('../../utils/geo');
    const calculados = data.map((center) => {
      const km = distanciaKm(lat, lon, Number(center.latitud), Number(center.longitud));
      return { ...center, metros: Math.round(km * 1000), distancia_km: Math.round(km * 10) / 10 };
    }).sort((a, b) => a.metros - b.metros);
    return { data: calculados.slice(0, limite), error: null };
  }

  try {
    const rpcRes = await supabase.rpc('centros_cercanos', { p_lat: lat, p_lon: lon, p_limite: limite || 20 });
    if (!rpcRes.error && rpcRes.data && rpcRes.data.length > 0) return rpcRes;
  } catch (_) {}

  const { data, error } = await supabase.from('centros_salud').select('*').eq('activo', true);
  if (error || !data) return { data: [], error };
  const { distanciaKm } = require('../../utils/geo');
  const calculados = data.map((center) => {
    const km = distanciaKm(lat, lon, Number(center.latitud), Number(center.longitud));
    return { ...center, metros: Math.round(km * 1000), distancia_km: Math.round(km * 10) / 10 };
  }).sort((a, b) => a.metros - b.metros);
  return { data: calculados.slice(0, limite || 20), error: null };
};

const obtenerCentro = (id) => IS_V2
  ? supabase.from('centros_salud').select('*').eq('id', id).eq('verificado', true).maybeSingle()
  : supabase.from('centros_salud').select('*, centro_servicios(codigo, edad_min, edad_max, catalogo_servicios(codigo, etiqueta, sinonimos)), centro_horarios(id, dia_semana, hora_apertura, hora_cierre, cerrado)').eq('id', id).eq('activo', true).maybeSingle();

module.exports = { listarCentrosSalud, listarEventosComunitariosConCoordenadas, listarCentrosEnBbox, listarCentrosCercanos, obtenerCentro };
