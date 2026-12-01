const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { logEvent, proxyLogger, requestLog, requestError } = require('../dist/observability');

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

test('proxy logs keep fixed families, redact input and record finish once', t => {
  const lines = [];
  capture(t, lines, false);
  const previous = process.env.TERO_ENVIRONMENT;
  process.env.TERO_ENVIRONMENT = 'prod';
  t.after(() => { if (previous === undefined) delete process.env.TERO_ENVIRONMENT; else process.env.TERO_ENVIRONMENT = previous; });
  for (const [path, status] of [['/api/carts/private-customer', 200], ['/api/orders', 503], ['/unknown-private', 404]]) {
    const res = Object.assign(new EventEmitter(), { writableFinished: true, statusCode: status });
    let next = false;
    requestLog({ path, method: 'GET', originalUrl: path + '?password=private',
      headers: { cookie: 'token=private' }, body: { password: 'private' } }, res, () => { next = true; });
    assert.ok(next);
    res.emit('finish'); res.emit('close');
  }
  const entries = lines.map(line => JSON.parse(line));
  assert.equal(entries.length, 3);
  assert.deepEqual(entries.map(e => e.severity), ['INFO', 'ERROR', 'WARN']);
  assert.deepEqual(entries.map(e => e.route), ['/api/carts/*', '/api/orders/*', '/static-or-unmatched']);
  for (const entry of entries) {
    assert.equal(entry.service, 'ui'); assert.equal(entry.environment, 'prod');
    assert.ok(Number.isFinite(Date.parse(entry.timestamp)));
    assert.ok(entry.duration_ms >= 0);
  }
  assert.doesNotMatch(lines.join(''), /private|password|cookie/);
});

test('health is quiet, aborted requests and proxy errors remain safe', t => {
  const lines = [];
  capture(t, lines);
  const health = Object.assign(new EventEmitter(), { writableFinished: true, statusCode: 200 });
  requestLog({ path: '/health', method: 'GET' }, health, () => {});
  health.emit('finish'); health.emit('close');
  assert.equal(lines.length, 0);
  const aborted = Object.assign(new EventEmitter(), { writableFinished: false });
  requestLog({ path: '/api/catalog', method: 'SECRET' }, aborted, () => {});
  aborted.emit('close');
  assert.equal(lines[0].status, 499); assert.equal(lines[0].method, 'OTHER');
  for (const method of ['info', 'warn', 'error']) proxyLogger[method]('https://private:password@target');
  logEvent('INFO', 'server_started', { port: 8080 });
  assert.doesNotMatch(JSON.stringify(lines), /private|password/);
});

test('unexpected errors return a generic response without printing their contents', () => {
  const res = { headersSent: false, status(code) { this.code = code; return this; }, json(value) { this.body = value; } };
  requestError(new Error('password=private'), {}, res, () => {});
  assert.equal(res.code, 500); assert.deepEqual(res.body, { error: 'Request failed' });
  requestError(Object.assign(new Error('private range'), { status: 416 }), {}, res, () => {});
  assert.equal(res.code, 416);
  requestError(Object.assign(new Error('private'), { status: 999 }), {}, res, () => {});
  assert.equal(res.code, 500);
  res.headersSent = true; res.destroy = () => { res.destroyed = true; };
  requestError(new Error('private'), {}, res, () => {});
  assert.ok(res.destroyed);
});
