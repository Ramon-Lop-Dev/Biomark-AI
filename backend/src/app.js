// Configura la aplicación Express, seguridad global y rutas del backend.
const express = require('express');
const helmet = require('helmet');
const cors = require('cors');
const rateLimit = require('express-rate-limit');

// Inicializar la aplicación Express
const app = express();
app.set('trust proxy', 1);

// 1. Middlewares de Seguridad Globales
app.use(helmet({
    // Google Sign-In usa una ventana popup y necesita poder consultar
    // window.closed mientras termina OAuth. same-origin bloquea esa
    // comprobación en Chrome; el resto de cabeceras de Helmet permanece activo.
    crossOriginOpenerPolicy: { policy: 'unsafe-none' }
})); // Cabeceras HTTP seguras
const allowedOrigins = (process.env.CORS_ORIGINS || '')
    .split(',')
    .map((origin) => origin.trim())
    .filter(Boolean);
const isAllowedOrigin = (origin) => {
    if (!origin) return true;
    if (allowedOrigins.includes(origin)) return true;

    // Flutter Web usa puertos dinámicos durante el desarrollo local. Solo
    // permitimos loopback, nunca cualquier dominio externo.
    return /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\]):\d+$/.test(origin);
};
app.use(cors({ origin: (origin, callback) => callback(null, isAllowedOrigin(origin)) }));

// 2. Parseo de payloads
app.use(express.json({ limit: '256kb' }));
app.use(express.urlencoded({ extended: true }));

// 3. Rate Limiting (Mitigar abuso y ataques de fuerza bruta con margen para navegación en mapa)
const limiter = rateLimit({
    windowMs: 15 * 60 * 1000, // 15 minutos
    max: process.env.RATE_LIMIT_MAX ? parseInt(process.env.RATE_LIMIT_MAX, 10) : 1000,
    message: { error: "Demasiadas peticiones, intente más tarde.", code: "429" }
});
app.use('/api', limiter);

// 4. Ruta de Healthcheck (Verificación de disponibilidad general del sistema)
app.get('/health', (req, res) => {
    res.status(200).json({ status: 'ok', message: 'BIOMARK AI Backend up and running' });
});
app.get('/ready', async (req, res) => {
    const supabase = require('./config/supabase');
    const aiServiceUrl = process.env.AI_SERVICE_URL;
    const { IS_V2 } = require('./config/databaseSchema');
    const tableCheck = IS_V2 ? 'perfiles' : 'usuarios';
    const columnCheck = IS_V2 ? 'usuario_id' : 'id';
    const { error } = await supabase.from(tableCheck).select(columnCheck).limit(1);
    const ready = !error && Boolean(aiServiceUrl);
    return res.status(ready ? 200 : 503).json({ status: ready ? 'ready' : 'not_ready', supabase: !error, ai_service_configured: Boolean(aiServiceUrl) });
});
// --- IMPORTAR RUTAS DE MÓDULOS ---
const authRoutes = require('./modules/auth/auth.routes');
const usersRoutes = require('./modules/users/users.routes');
const medicalRoutes = require('./modules/medical/medical.routes');
const symptomsRoutes = require('./modules/symptoms/symptoms.routes');
const vaccinesRoutes = require('./modules/vaccines/vaccines.routes');
const remindersRoutes = require('./modules/reminders/reminders.routes');
const communityRoutes = require('./modules/community/community.routes');
const gisRoutes = require('./modules/gis/gis.routes');
const epidemiologyRoutes=require('./modules/epidemiology/epidemiology.routes')
const chatRoutes = require('./modules/chat/chat.routes');
const voiceRoutes = require('./modules/voice/voice.routes');
const visionRoutes = require('./modules/vision/vision.routes');
const progressRoutes = require('./modules/progress/progress.routes');
const goalsRoutes = require('./modules/progress/goals.routes');
const navigationRoutes = require('./modules/gis/navigation.routes');
const recommendationsRoutes = require('./modules/recommendations/recommendations.routes');
const notificationsRoutes = require('./modules/notifications/notifications.routes');
const contentRoutes = require('./modules/content/content.routes');
const invitationsRoutes = require('./modules/invitations/invitations.routes');
const { markReminderSent } = require('./modules/reminders/internal.controller');
const { verifyInternalWebhook } = require('./middleware/internalWebhook.middleware');
// --- APLICAR RUTAS ---
app.use('/api/auth', authRoutes);
app.use('/api/invitations', invitationsRoutes);
app.use('/api/users', usersRoutes);
app.use('/api/medical-history', medicalRoutes);
app.use('/api/symptoms', symptomsRoutes);
app.use('/api/vaccines', vaccinesRoutes);
app.use('/api/reminders', remindersRoutes);
app.use('/api/community', communityRoutes);
app.use('/api/gis', gisRoutes);
app.use('/api/navigation', navigationRoutes);
app.use('/api/epidemiology', epidemiologyRoutes);
app.use('/api/recommendations', recommendationsRoutes);
app.use('/api/notifications', notificationsRoutes);
app.use('/api/content', contentRoutes);
app.use('/api/chat', chatRoutes);
app.use('/api/voice', voiceRoutes);
app.use('/api/vision', visionRoutes);
app.use('/api/progress', progressRoutes);
app.use('/api/progress/goals', goalsRoutes);
app.patch('/internal/reminders/:id/sent', verifyInternalWebhook, markReminderSent);

// Ruta no encontrada (debe ir después de todas las rutas montadas)
app.use((req, res) => {
    res.status(404).json({ error: 'Ruta no encontrada', code: '404' });
});

// Manejador de errores centralizado — SIEMPRE al final, después de las rutas.
// A partir de aquí, cualquier next(error) de cualquier módulo termina aquí.
const errorHandler = require('./middleware/errorHandler.middleware');
app.use(errorHandler);

module.exports = app;