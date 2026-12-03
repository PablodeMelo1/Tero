"""Validate the local security boundary with the real Compose configuration parser."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SECRET_NAMES = ('DB_PASSWORD', 'ADMIN_PASSWORD', 'ADMIN_JWT_SECRET')


@unittest.skipUnless(shutil.which('docker'), 'Docker Compose CLI is required')
class LocalComposeTests(unittest.TestCase):
    def setUp(self):
        self.credentials = {name: secrets.token_hex(32) for name in SECRET_NAMES}
        self.values = dict(self.credentials, ADMIN_USERNAME='test-admin')

    def render(self, overrides=None, env_file=None):
        env = {key: value for key, value in os.environ.items()
               if key not in self.values and not key.startswith('COMPOSE_')}
        env.update(self.values)
        for name, value in (overrides or {}).items():
            if value is None:
                env.pop(name, None)
            else:
                env[name] = value
        with tempfile.NamedTemporaryFile() as empty:
            return subprocess.run(
                ['docker', 'compose', '--env-file', str(env_file or empty.name),
                 '-f', str(ROOT / 'docker-compose.yml'), 'config', '--format', 'json'],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=30,
            )

    def test_missing_or_empty_credentials_block_configuration(self):
        for name in self.values:
            for value in (None, ''):
                with self.subTest(name=name, missing=value is None):
                    result = self.render({name: value})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f'{name} is required', result.stderr)

    def test_blank_example_cannot_start_a_stack_with_shared_credentials(self):
        for example in (ROOT / '.env.example', *(ROOT / 'deploy').glob('*.env.example')):
            with self.subTest(example=example.name):
                result = self.render(dict.fromkeys(self.values), example)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('is required', result.stderr)

    def test_external_credentials_reach_their_consumers_without_recursive_interpolation(self):
        # Environment values are data, including dollar signs and shell metacharacters.
        values = {name: value + "$literal#'\\" for name, value in self.credentials.items()}
        result = self.render(values)
        self.assertEqual(result.returncode, 0, result.stderr)
        services = json.loads(result.stdout)['services']
        for service, key in (
            ('db', 'POSTGRES_PASSWORD'), ('catalog', 'RETAIL_CATALOG_PERSISTENCE_PASSWORD'),
            ('carts', 'CART_POSTGRES_PASSWORD'), ('orders', 'RETAIL_ORDERS_PERSISTENCE_PASSWORD'),
            ('admin', 'DB_PASSWORD'),
        ):
            # Compose may escape dollars as $$ when serializing a reusable model.
            self.assertEqual(services[service]['environment'][key].replace('$$', '$'), values['DB_PASSWORD'])
        for name in ('ADMIN_PASSWORD', 'ADMIN_JWT_SECRET'):
            self.assertEqual(services['admin']['environment'][name].replace('$$', '$'), values[name])

    def test_only_ui_and_admin_publish_host_ports_and_only_on_loopback(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        services = json.loads(result.stdout)['services']
        published = {name: service['ports'] for name, service in services.items() if service.get('ports')}
        self.assertEqual(set(published), {'ui', 'admin'})
        for ports in published.values():
            self.assertEqual(len(ports), 1)
            self.assertEqual(ports[0]['host_ip'], '127.0.0.1')
        for name in ('db', 'redis'):
            self.assertNotEqual(services[name].get('network_mode'), 'host')


if __name__ == '__main__':
    unittest.main()
