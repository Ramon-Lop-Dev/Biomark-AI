// Coordina análisis visual, persistencia y auditoría clínica.
const visionRepo = require('./vision.repository');
const AppError = require('../../utils/AppError');
const auditService = require('../audit/audit.service');
const chatService = require('../chat/chat.service');
const chatRepo = require('../chat/chat.repository');
const chatMediaRepo = require('../chat/chatMedia.repository');

const TIPOS_VALIDOS = ['piel', 'garganta', 'receta', 'examen'];

const analizarImagen = async (usuarioId, file, tipo, sessionId) => {
  if (!tipo || !TIPOS_VALIDOS.includes(tipo)) {
    throw new AppError(`El parámetro 'tipo' debe ser uno de: ${TIPOS_VALIDOS.join(', ')}`, 400);
  }

  if (!file) {
    throw new AppError("Se requiere una imagen en el campo 'archivo'", 400);
  }

  try {
    const sesionId = await chatService.resolverSesion(usuarioId, sessionId);
    const { data } = await visionRepo.postVision(file.buffer, file.originalname, file.mimetype, tipo);
    const resultadoClinico = {
      tipo_analisis: data.tipo_analisis,
      condicion_detectada: data.condicion_detectada,
      confidence_percentage: data.confidence_percentage,
      biomark_recommendation: data.biomark_recommendation,
      risk_level: data.risk_level,
      sources: data.sources
    };

    const {
      tipo_analisis,
      condicion_detectada,
      confidence_percentage,
      biomark_recommendation,
      risk_level,
      sources
    } = resultadoClinico;

    const { data: mensajeUsuario, error: errorMensajeUsuario } = await chatRepo.crearMensaje({
      usuarioId,
      sesionChatId: sesionId,
      emisor: 'USUARIO',
      mensaje: `Imagen enviada para análisis: ${tipo}`,
      nivelRiesgo: null
    });
    if (errorMensajeUsuario) {
      console.error('[Vision] No se pudo registrar el mensaje visual:', errorMensajeUsuario.message);
    } else if (mensajeUsuario) {
      const { error: errorArchivo } = await chatMediaRepo.guardar({
        usuarioId,
        sesionId,
        mensajeId: mensajeUsuario.id,
        tipo: 'imagen',
        mime: file.mimetype || 'image/jpeg',
        buffer: file.buffer,
        filename: file.originalname
      });
      if (errorArchivo) {
        console.error('[Vision] No se pudo guardar la imagen del chat:', errorArchivo.message);
      }
    }

    const { data: mensajeAsistente, error: errorMensajeAsistente } = await chatRepo.crearMensaje({
      usuarioId,
      sesionChatId: sesionId,
      emisor: 'ASISTENTE',
      mensaje: biomark_recommendation,
      nivelRiesgo
    });
    if (errorMensajeAsistente) {
      console.error('[Vision] No se pudo registrar la respuesta visual:', errorMensajeAsistente.message);
    }

    // CORRECCIÓN: antes este resultado solo quedaba en registros_auditoria
    // (no consultable como parte del expediente clínico). Ahora se
    // persiste en eventos_medicos + imagenes_medicas, que es para lo que
    // existen esas tablas. Si algo de esta cadena falla (subida a
    // Storage, o cualquiera de los dos inserts), se loguea y se sigue: el
    // usuario ya recibió su resultado clínico del AI Service y eso nunca
    // debe perderse por un problema de persistencia secundaria.
    let eventoMedicoId = null;
    try {
      const { data: evento, error: errorEvento } = await visionRepo.crearEventoMedico(
        usuarioId,
        `Análisis de imagen (${tipo}): ${condicion_detectada || 'sin condición detectada'}`
      );

      if (errorEvento || !evento) {
        throw new Error(errorEvento ? errorEvento.message : 'No se pudo crear el evento médico');
      }
      eventoMedicoId = evento.id;

      const { url, error: errorSubida } = await visionRepo.subirImagen(
        usuarioId,
        file.buffer,
        file.originalname,
        file.mimetype
      );

      if (errorSubida || !url) {
        throw new Error(errorSubida ? errorSubida.message : 'No se pudo subir la imagen a Storage');
      }

      const { error: errorImagen } = await visionRepo.crearImagenMedica(eventoMedicoId, {
        url_imagen: url,
        clasificacion: condicion_detectada || null,
        confianza: typeof confidence_percentage === 'number' ? confidence_percentage : null
      });

      if (errorImagen) {
        throw new Error(errorImagen.message);
      }
    } catch (errorPersistencia) {
      console.error('[Vision] No se pudo persistir el resultado clínico:', errorPersistencia.message);
    }

    await auditService.registrar({
      usuarioId,
      tipoEntidad: 'imagenes_medicas',
      idEntidad: eventoMedicoId || usuarioId,
      accion: 'ANALISIS_IMAGEN',
      detalle: { tipo_analisis, condicion_detectada, risk_level }
    });

    return {
      session_id: sesionId,
      tipo_analisis,
      condicion_detectada,
      confidence_percentage,
      reply: biomark_recommendation,
      risk_level,
      sources
    };
  } catch (error) {
    if (error instanceof AppError) throw error;
    const detalleIA = error.response?.data?.detail;
    console.error(
      'Error al comunicarse con el AI Service (vision):',
      detalleIA || error.message
    );
    const status = error.response ? error.response.status : 503;
    throw new AppError(
      detalleIA || 'El servicio de análisis de imágenes no está disponible temporalmente',
      status
    );
  }
};

module.exports = { analizarImagen };
