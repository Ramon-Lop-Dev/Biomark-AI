// Valida los tipos y estados de consentimiento permitidos.
const { z } = require('zod');

const consentSchema = z.object({
  tipo_consentimiento: z.enum([
    'CONTEXTO_MEDICO_IA',
    'orientacion',
    'UBICACION',
    'ubicacion',
    'NOTIFICACIONES_PUSH',
    'piloto'
  ]),
  otorgado: z.boolean()
});

module.exports = { consentSchema };