const crypto = require('crypto');
const supabase = require('../../config/supabase');

const BUCKET = 'chat-media';
const URL_SECONDS = 60 * 60 * 24 * 30;

const normalizarMime = (mimeType) => {
  if (mimeType === 'audio/x-m4a') return 'audio/m4a';
  if (mimeType === 'audio/aac') return 'audio/mp4';
  return mimeType || 'application/octet-stream';
};

const extensionFor = (mimeType) => ({
  'image/jpeg': 'jpg',
  'image/png': 'png',
  'image/webp': 'webp',
  'image/gif': 'gif',
  'audio/m4a': 'm4a',
  'audio/mp4': 'm4a',
  'audio/mpeg': 'mp3',
  'audio/wav': 'wav',
  'audio/webm': 'webm',
  'audio/ogg': 'ogg'
}[mimeType] || 'bin');

const guardar = async ({
  usuarioId,
  sesionId,
  mensajeId,
  tipo,
  mime,
  buffer,
  filename
}) => {
  const mimeNormalizado = normalizarMime(mime);
  const extension = extensionFor(mimeNormalizado);
  const objectPath = `${usuarioId}/${sesionId}/${mensajeId}-${crypto.randomUUID()}.${extension}`;
  const { error: uploadError } = await supabase.storage
    .from(BUCKET)
    .upload(objectPath, buffer, {
      contentType: mimeNormalizado,
      cacheControl: '3600',
      upsert: false
    });

  if (uploadError) return { data: null, error: uploadError };

  const { data, error } = await supabase
    .from('archivos_chat')
    .insert({
      usuario_id: usuarioId,
      sesion_id: sesionId,
      mensaje_id: mensajeId,
      objeto: objectPath,
      tipo,
      mime: mimeNormalizado,
      bytes: buffer.length,
      estado: 'disponible'
    })
    .select('id, mensaje_id, tipo, mime, bytes, objeto, estado, creado_en')
    .single();

  if (error) {
    await supabase.storage.from(BUCKET).remove([objectPath]);
    return { data: null, error };
  }

  return { data: { ...data, filename: filename || null }, error: null };
};

const listarPorSesion = async (sesionId) => {
  const { data, error } = await supabase
    .from('archivos_chat')
    .select('id, mensaje_id, tipo, mime, bytes, objeto, estado, creado_en')
    .eq('sesion_id', sesionId)
    .eq('estado', 'disponible')
    .order('creado_en', { ascending: true });

  if (error || !data) return { data: [], error };

  const media = await Promise.all(data.map(async (archivo) => {
    const { data: signed, error: signedError } = await supabase.storage
      .from(BUCKET)
      .createSignedUrl(archivo.objeto, URL_SECONDS);
    if (signedError) return null;
    return {
      ...archivo,
      url: signed.signedUrl
    };
  }));

  return {
    data: media.filter(Boolean),
    error: null
  };
};

module.exports = { guardar, listarPorSesion };
