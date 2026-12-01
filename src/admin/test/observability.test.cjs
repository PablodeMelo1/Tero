const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { adminError, adminEvent, auditRequest, safeAsync } = require('../dist/observability');

function capture(t, target, parse = true) {
  const original = process.stdout.write.bind(process.stdout);
  t.mock.method(process.stdout, 'write', (value, ...args) => {
    if (typeof value === 'string' && value.startsWith('{"timestamp":')) {
      target.push(parse ? JSON.parse(value) : value);
      return true;
    }
    // Preserve the test runner's binary event stream and TAP output.
    return original(value, ...args);
  });
}

test('admin logs templates and rejection status while keeping credentials private', t => {
  const entries = [];
  capture(t, entries);
  for (const status of [200, 401, 500]) {
    const response = Object.assign(new EventEmitter(), { statusCode: status, writableFinished: true });
    auditRequest({ method: 'POST', route: { path: '/admin/api/products/:id' },
      originalUrl: '/admin/api/products/private?token=private', headers: { cookie: 'private' },
      body: { password: 'private' } }, response, () => {});
    response.emit('finish'); response.emit('close');
  }
  assert.equal(entries.length, 3);
  assert.deepEqual(entries.map(e => e.severity), ['INFO', 'WARN', 'ERROR']);
  assert.ok(entries.every(e => e.route === '/admin/api/products/:id' && e.service === 'admin'));
  assert.doesNotMatch(JSON.stringify(entries), /private|password|cookie/);
});

test('unmatched and interrupted requests are bounded; health stays quiet', t => {
  const entries = [];
  capture(t, entries);
  const health = Object.assign(new EventEmitter(), { statusCode: 200, writableFinished: true });
  auditRequest({ method: 'GET', route: { path: '/health' } }, health, () => {});
  health.emit('finish'); health.emit('close'); assert.equal(entries.length, 0);
  const response = Object.assign(new EventEmitter(), { writableFinished: false });
  auditRequest({ method: 'PRIVATE' }, response, () => {}); response.emit('close');
  assert.equal(entries[0].status, 499); assert.equal(entries[0].method, 'OTHER');
  assert.equal(entries[0].route, '/unmatched');
  adminEvent('INFO', 'server_started', { port: 8081 });
});

test('parser and runtime errors return safe responses, including after headers', () => {
  const response = { headersSent: false, status(code) { this.code = code; return this; }, json(body) { this.body = body; } };
  adminError(new SyntaxError('private body'), {}, response, () => {});
  assert.equal(response.code, 400);
  adminError(new Error('private SQL'), {}, response, () => {});
  assert.equal(response.code, 500); assert.deepEqual(response.body, { error: 'Request failed' });
  adminError(Object.assign(new Error('private body'), { status: 413 }), {}, response, () => {});
  assert.equal(response.code, 413);
  adminError(Object.assign(new Error('private'), { status: 999 }), {}, response, () => {});
  assert.equal(response.code, 500);
  response.headersSent = true; response.destroy = () => { response.destroyed = true; };
  adminError(new Error('private'), {}, response, () => {}); assert.ok(response.destroyed);
});

test('database promise rejections reach the safe Express error handler', async () => {
  const failure = new Error('private SQL and credentials');
  let forwarded;
  safeAsync(async () => { throw failure; })({}, {}, error => { forwarded = error; });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(forwarded, failure);
});
