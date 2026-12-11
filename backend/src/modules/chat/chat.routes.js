// Define el endpoint autenticado de conversación clínica.
const express = require('express');
const {
  listarSesionesChat,
  crearSesionChat,
  actualizarSesionChat,
  cerrarSesionChat,
  enviarMensajeChat,
  obtenerHistorialChat
} = require('./chat.controller');
const { verifyToken } = require('../../middleware/auth.middleware');
const { validate, validateParams } = require('../../middleware/validate.middleware');
const {
  createSessionSchema,
  updateSessionSchema,
  sessionIdSchema,
  sendMessageSchema
} = require('./chat.validator');

const router = express.Router();

router.use(verifyToken);
router.get('/sessions', listarSesionesChat);
router.post('/sessions', validate(createSessionSchema), crearSesionChat);
router.patch(
  '/sessions/:session_id',
  validateParams(sessionIdSchema),
  validate(updateSessionSchema),
  actualizarSesionChat
);
router.post(
  '/sessions/:session_id/close',
  validateParams(sessionIdSchema),
  cerrarSesionChat
);
router.get('/history', obtenerHistorialChat);
router.post('/', validate(sendMessageSchema), enviarMensajeChat);

module.exports = router;
