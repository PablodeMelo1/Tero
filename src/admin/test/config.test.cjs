const { test } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const credentials = Object.fromEntries(
  ['DB_PASSWORD', 'ADMIN_PASSWORD', 'ADMIN_JWT_SECRET']
    .map(name => [name, crypto.randomBytes(32).toString('hex')]),
);

function loadApp(overrides) {
  const env = { ...process.env, ...credentials, ...overrides };
  for (const [name, value] of Object.entries(env)) {
    if (value === undefined) delete env[name];
  }
  return spawnSync(process.execPath, ['-e', "require('./dist/app')"], {
    cwd: path.resolve(__dirname, '..'), env, encoding: 'utf8', timeout: 10000,
  });
}

test('admin rejects missing or blank secrets before starting', () => {
  for (const name of Object.keys(credentials)) {
    for (const value of [undefined, '', '   ']) {
      const result = loadApp({ [name]: value });
      assert.equal(result.status, 1, result.stderr);
      assert.ok(result.stderr.includes(`Missing required environment variable: ${name}`));
      for (const credential of Object.values(credentials)) {
        assert.ok(!result.stderr.includes(credential));
      }
    }
  }
});

test('admin accepts externally supplied secrets without connecting to the database', () => {
  const result = loadApp({});
  assert.equal(result.status, 0, result.stderr);
});
