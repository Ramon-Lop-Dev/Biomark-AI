// Atiende mensajes de chat y delega la lógica clínica al servicio.
const chatService = require('./chat.service');
const asyncHandler = require('../../utils/asyncHandler');

const listarSesionesChat = asyncHandler(async (req, res) => {
    const resultado = await chatService.listarSesiones(req.usuarioId);
    return res.status(200).json(resultado);
});

const crearSesionChat = asyncHandler(async (req, res) => {
    const resultado = await chatService.crearSesion(req.usuarioId, req.body.title);
    return res.status(201).json(resultado);
});

const actualizarSesionChat = asyncHandler(async (req, res) => {
    const resultado = await chatService.actualizarTituloSesion(
        req.usuarioId,
        req.params.session_id,
        req.body.title
    );
    return res.status(200).json(resultado);
});

const cerrarSesionChat = asyncHandler(async (req, res) => {
    const resultado = await chatService.cerrarSesion(req.usuarioId, req.params.session_id);
    return res.status(200).json(resultado);
});

const enviarMensajeChat = asyncHandler(async (req, res) => {
    const { message, session_id, latitude, longitude } = req.body;
    const resultado = await chatService.enviarMensaje(req.usuarioId, message, session_id, latitude, longitude);
    return res.status(200).json(resultado);
});

const obtenerHistorialChat = asyncHandler(async (req, res) => {
    const resultado = await chatService.obtenerHistorial(req.usuarioId, req.query.session_id);
    return res.status(200).json(resultado);
});

module.exports = {
    listarSesionesChat,
    crearSesionChat,
    actualizarSesionChat,
    cerrarSesionChat,
    enviarMensajeChat,
    obtenerHistorialChat
};
