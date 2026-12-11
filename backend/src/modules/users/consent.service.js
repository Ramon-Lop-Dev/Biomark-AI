// Coordina consentimiento idempotente y auditoría de privacidad.
const repository = require('./consent.repository');
const AppError = require('../../utils/AppError');
const auditService = require('../audit/audit.service');
const { IS_V2 } = require('../../config/databaseSchema');

const normalizarTipo = (tipo) => {
  if (!IS_V2) return tipo;
  if (tipo === 'CONTEXTO_MEDICO_IA') return 'orientacion';
  if (tipo === 'UBICACION') return 'ubicacion';
  return tipo;
};

const normalizarConsentimiento = (consentimiento) => {
  if (!consentimiento) return consentimiento;
  if (!IS_V2) return consentimiento;
  return {
    ...consentimiento,
    tipo_consentimiento:
      consentimiento.finalidad === 'orientacion'
        ? 'CONTEXTO_MEDICO_IA'
        : consentimiento.finalidad === 'ubicacion'
          ? 'UBICACION'
          : consentimiento.finalidad,
    otorgado: consentimiento.aceptado
  };
};

const listar = async (usuarioId) => {
  const { data, error } = await repository.listar(usuarioId);
  if (error) throw new AppError('No se pudieron obtener los consentimientos', 500);
  return (data || []).map(normalizarConsentimiento);
};

const guardar = async (usuarioId, tipo, otorgado) => {
  const tipoNormalizado = normalizarTipo(tipo);
  const existente = await repository.buscar(usuarioId, tipoNormalizado);
  if (existente.error) throw new AppError('No se pudo consultar el consentimiento', 500);
  const resultado = existente.data
    ? await repository.actualizar(existente.data.id, otorgado)
    : await repository.crear(usuarioId, tipoNormalizado, otorgado);
  if (resultado.error) throw new AppError('No se pudo guardar el consentimiento', 500);
  await auditService.registrar({
    usuarioId,
    tipoEntidad: 'consentimientos',
    idEntidad: resultado.data.id,
    accion: otorgado ? 'CONSENTIMIENTO_OTORGADO' : 'CONSENTIMIENTO_REVOCADO',
    detalle: { tipo_consentimiento: tipoNormalizado }
  });
  return normalizarConsentimiento(resultado.data);
};

module.exports = { listar, guardar };