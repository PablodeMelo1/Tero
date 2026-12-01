const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { LoggerMiddleware } = require('../dist/middleware/logger.middleware');
const { SafeLogger } = require('../dist/logger');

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

test('checkout logs HTTP results without customer IDs, IPs, queries or exception payloads', t => {
  const entries = [];
  capture(t, entries);
  const middleware = new LoggerMiddleware();
  for (const status of [200, 404, 500]) {
    const response = Object.assign(new EventEmitter(), { statusCode: status, writableFinished: true });
    middleware.use({ method: 'GET', route: { path: '/checkout/:customerId' },
      ip: 'private', originalUrl: '/checkout/private?token=private', get: () => 'private' }, response, () => {});
    response.emit('finish'); response.emit('close');
  }
  assert.equal(entries.length, 3);
  assert.deepEqual(entries.map(e => e.severity), ['INFO', 'WARN', 'ERROR']);
  assert.ok(entries.every(e => e.route === '/checkout/:customerId' && e.duration_ms >= 0 && e.service === 'checkout'));
  const logger = new SafeLogger();
  for (const method of ['log', 'warn', 'error', 'debug', 'verbose', 'fatal']) logger[method](new Error('password=private'));
  assert.doesNotMatch(JSON.stringify(entries), /private|password/);
});

test('health is quiet and interruptions are recorded once without raw paths', t => {
  const entries = [];
  capture(t, entries);
  const middleware = new LoggerMiddleware();
  const health = Object.assign(new EventEmitter(), { statusCode: 200, writableFinished: true });
  middleware.use({ method: 'GET', route: { path: '/health' } }, health, () => {});
  health.emit('finish'); health.emit('close'); assert.equal(entries.length, 0);
  const response = Object.assign(new EventEmitter(), { writableFinished: false });
  middleware.use({ method: 'PRIVATE' }, response, () => {}); response.emit('close');
  assert.equal(entries[0].status, 499); assert.equal(entries[0].method, 'OTHER');
  assert.equal(entries[0].route, '/unmatched');
});
