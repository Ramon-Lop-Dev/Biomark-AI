const test = require('node:test');
const assert = require('node:assert/strict');
const {
  createSessionSchema,
  updateSessionSchema,
  sessionIdSchema
} = require('../src/modules/chat/chat.validator');

test('chat session schemas accept valid titles and UUIDs', () => {
  const sessionId = 'a4dc13ea-a35a-4ddf-b345-9c32f1571f19';

  assert.deepEqual(
    sessionIdSchema.parse({ session_id: sessionId }),
    { session_id: sessionId }
  );
  assert.deepEqual(
    createSessionSchema.parse({ title: '  Dolor de garganta  ' }),
    { title: 'Dolor de garganta' }
  );
  assert.deepEqual(
    updateSessionSchema.parse({ title: 'Seguimiento clínico' }),
    { title: 'Seguimiento clínico' }
  );
});

test('chat session schemas reject invalid identifiers and empty titles', () => {
  assert.equal(sessionIdSchema.safeParse({ session_id: 'no-es-un-uuid' }).success, false);
  assert.equal(createSessionSchema.safeParse({ title: '' }).success, false);
  assert.equal(updateSessionSchema.safeParse({ title: '   ' }).success, false);
});
