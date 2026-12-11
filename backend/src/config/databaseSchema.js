const SCHEMA_VERSION = (process.env.DB_SCHEMA_VERSION || 'v1').trim().toLowerCase();

if (!['v1', 'v2'].includes(SCHEMA_VERSION)) {
  throw new Error("DB_SCHEMA_VERSION debe ser 'v1' o 'v2'");
}

module.exports = {
  SCHEMA_VERSION,
  IS_V2: SCHEMA_VERSION === 'v2',
  IS_V1: SCHEMA_VERSION === 'v1',
};
