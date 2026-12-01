"""Verify deployment boundaries before any task can be registered in AWS."""
import base64
import copy
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.commit = 'a' * 40
        self.manifest = {'commit': self.commit, 'images': {
            name: f'docker.io/example/tero-{name}@sha256:' + 'b' * 64
            for name in ('admin', 'catalog', 'cart', 'checkout', 'orders', 'ui')}}

    def test_release_keeps_exact_digests_and_environment(self):
        result = load('ecs_release').prepare(self.manifest, self.commit, 'test')
        self.assertEqual(result['application_environment'], 'test')
        self.assertEqual(result['application_images'], self.manifest['images'])
        self.assertTrue(result['enable_application'])

    def test_mutable_or_wrong_release_is_rejected(self):
        invalid = copy.deepcopy(self.manifest)
        invalid['images']['ui'] = 'docker.io/example/tero-ui:latest'
        for manifest, commit, env in [(invalid, self.commit, 'dev'),
                                      (self.manifest, 'c' * 40, 'dev'),
                                      (self.manifest, self.commit, '../prod')]:
            with self.subTest(env=env), self.assertRaises(ValueError):
                load('ecs_release').prepare(manifest, commit, env)

    def test_shared_writer_replaces_only_selected_environment_with_exact_release(self):
        module = load('ecs_release')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'infra/environments'
            folder.mkdir(parents=True)
            for environment in ('dev', 'test', 'prod'):
                (folder / f'{environment}.app.tfvars.json').write_text('previous-release')
            destination = module.write_inputs(self.manifest, self.commit, 'test', root)
            self.assertEqual(json.loads(destination.read_text()),
                             module.prepare(self.manifest, self.commit, 'test'))
            self.assertEqual((folder / 'dev.app.tfvars.json').read_text(), 'previous-release')
            self.assertEqual((folder / 'prod.app.tfvars.json').read_text(), 'previous-release')
            self.assertFalse(destination.with_suffix('.json.tmp').exists())

    def test_shared_writer_preserves_previous_release_when_validation_fails(self):
        module = load('ecs_release')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'infra/environments'
            folder.mkdir(parents=True)
            destination = folder / 'test.app.tfvars.json'
            destination.write_text('previous-release')
            invalid = copy.deepcopy(self.manifest)
            invalid['images']['ui'] = 'docker.io/example/tero-ui:latest'
            for data, commit, environment in ((invalid, self.commit, 'test'),
                                               (self.manifest, '--help', 'test'),
                                               (self.manifest, self.commit, '../test')):
                with self.subTest(environment=environment), self.assertRaises(ValueError):
                    module.write_inputs(data, commit, environment, root)
                self.assertEqual(destination.read_text(), 'previous-release')
                self.assertFalse(destination.with_suffix('.json.tmp').exists())

    def test_manual_cli_writes_the_same_inputs_from_both_supported_locations(self):
        module = load('prepare-ecs')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            (root / 'release').mkdir()
            (root / 'infra/environments').mkdir(parents=True)
            for name in ('manifest.json', 'release/manifest.json'):
                (root / name).write_text(json.dumps(self.manifest))
                output = io.StringIO()
                with self.subTest(name=name), \
                     patch.object(module, '__file__', str(root / 'scripts/prepare-ecs.py')), \
                     patch.object(sys, 'argv', ['prepare-ecs.py', 'dev', '--manifest', name,
                                               '--commit', self.commit]), \
                     contextlib.redirect_stdout(output):
                    module.main()
                result = json.loads((root / 'infra/environments/dev.app.tfvars.json').read_text())
                self.assertEqual(result['application_images'], self.manifest['images'])
                self.assertEqual(result['application_commit'], self.commit)
                self.assertEqual(result['application_environment'], 'dev')
                self.assertIn('Todavia no se aplicaron cambios en AWS', output.getvalue())


class ManifestPathTests(unittest.TestCase):
    def setUp(self):
        self.module = load('manifest')
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.root = self.base / 'project'
        self.root.mkdir()
        (self.root / 'release').mkdir()
        self.data = {'commit': 'a' * 40, 'images': {}}
        for path in (self.root / 'manifest.json', self.root / 'release/manifest.json'):
            path.write_text(json.dumps(self.data))

    def test_supported_relative_and_absolute_locations(self):
        for name in ('manifest.json', 'release/manifest.json'):
            for path in (Path(name), self.root / name):
                with self.subTest(path=path):
                    self.assertEqual(self.module.load_manifest(path, self.root), self.data)

    def test_traversal_outside_files_and_other_checkout_files_are_rejected(self):
        outside = self.base / 'manifest.json'
        outside.write_text(json.dumps(self.data))
        sibling = self.base / 'project-backup'
        sibling.mkdir()
        (sibling / 'manifest.json').write_text(json.dumps(self.data))
        for path in (Path('../manifest.json'), outside, sibling / 'manifest.json',
                     Path('release/../manifest.json'), Path('.env'), Path('other.json')):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.module.load_manifest(path, self.root)

    def test_file_symlinks_are_rejected_even_when_target_is_inside_checkout(self):
        source = self.root / 'manifest.json'
        source.unlink()
        outside = self.base / 'manifest.json'
        outside.write_text(json.dumps(self.data))
        for target in (outside, self.root / 'release/manifest.json'):
            source.symlink_to(target)
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'simbolicos'):
                self.module.load_manifest(source, self.root)
            source.unlink()

    def test_release_directory_symlink_is_rejected(self):
        (self.root / 'release/manifest.json').unlink()
        (self.root / 'release').rmdir()
        (self.root / 'release').symlink_to(self.base, target_is_directory=True)
        (self.base / 'manifest.json').write_text(json.dumps(self.data))
        with self.assertRaisesRegex(ValueError, 'simbolicos'):
            self.module.load_manifest(Path('release/manifest.json'), self.root)

    def test_invalid_manifest_does_not_replace_previous_environment_release(self):
        (self.root / 'scripts').mkdir()
        destination = self.root / 'infra/environments/dev.app.tfvars.json'
        destination.parent.mkdir(parents=True)
        destination.write_text('previous-release')
        module = load('prepare-ecs')
        for name, contents in (('../manifest.json', '{}'), ('manifest.json', '{invalid-json')):
            (self.root / name).write_text(contents)
            with patch.object(module, '__file__', str(self.root / 'scripts/prepare-ecs.py')), \
                 patch.object(sys, 'argv', ['prepare-ecs.py', 'dev', '--manifest', name,
                                           '--commit', 'a' * 40]), \
                 contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
                module.main()
            self.assertEqual(destination.read_text(), 'previous-release')
            self.assertFalse(destination.with_suffix('.json.tmp').exists())


class TaskBoundariesTests(unittest.TestCase):
    def setUp(self):
        template = (ROOT / 'infra/modules/ecs-app/containers.json.tftpl').read_text()
        sql = base64.b64encode((ROOT / 'init-db.sql').read_bytes()).decode()
        variables = {'init_sql_base64': sql, 'region': 'us-east-1',
                     'log_group': '/tero/dev/application'}
        for name in ('admin', 'catalog', 'cart', 'checkout', 'orders', 'ui'):
            variables[f'image_{name}'] = f'docker.io/example/tero-{name}@sha256:' + 'b' * 64
        for name in ('db_password', 'admin_password', 'admin_jwt_secret'):
            variables[name] = 'arn:aws:ssm:us-east-1:975050188085:parameter/tero/dev/' + name.replace('_', '-')
        rendered = re.sub(r'\$\{([^}]+)\}', lambda match: variables[match[1]], template)
        self.containers = {c['name']: c for c in json.loads(rendered)}

    def test_only_ui_and_admin_publish_host_ports(self):
        ports = {name: c['portMappings'] for name, c in self.containers.items() if c.get('portMappings')}
        self.assertEqual(set(ports), {'ui', 'admin'})
        self.assertEqual(ports['ui'][0]['hostPort'], 8080)
        self.assertEqual(ports['admin'][0]['hostPort'], 8081)
        self.assertTrue(all(not c['privileged'] for c in self.containers.values()))

    def test_passwords_are_only_parameter_references(self):
        for container in self.containers.values():
            for variable in container['environment']:
                self.assertNotRegex(variable['name'], r'PASSWORD|SECRET')
            for secret in container['secrets']:
                self.assertTrue(secret['valueFrom'].startswith('arn:aws:ssm:us-east-1:975050188085:parameter/tero/dev/'))
        self.assertEqual(len(self.containers['admin']['secrets']), 3)
        self.assertEqual(len(self.containers['db']['secrets']), 1)

    def test_observed_ecs_empty_defaults_do_not_change_definition_semantics(self):
        # Reproduce the defaults seen in the interrupted Test deployment. The
        # provider reduces these top-level arrays, but not capabilities.add.
        observed = copy.deepcopy(list(self.containers.values()))
        for container in observed:
            for field in ('portMappings', 'mountPoints', 'volumesFrom', 'systemControls'):
                container.setdefault(field, [])
            capabilities = container.get('linuxParameters', {}).get('capabilities')
            if capabilities is not None:
                capabilities.setdefault('add', [])

        def comparable(containers):
            result = copy.deepcopy(containers)
            for container in result:
                for field in ('portMappings', 'mountPoints', 'volumesFrom', 'systemControls'):
                    if container.get(field) == []:
                        del container[field]
            return sorted(result, key=lambda container: container['name'])

        desired = comparable(list(self.containers.values()))
        self.assertEqual(desired, comparable(observed))
        # Normalizing default arrays must still expose real release/security changes.
        for field in ('image', 'secrets'):
            changed = copy.deepcopy(observed)
            admin = next(container for container in changed if container['name'] == 'admin')
            if field == 'image':
                admin['image'] = 'docker.io/example/tero-admin@sha256:' + 'c' * 64
            else:
                admin['secrets'][0]['valueFrom'] = 'arn:aws:ssm:us-east-1:975050188085:parameter/tero/prod/admin-password'
            self.assertNotEqual(desired, comparable(changed))

    def test_dependencies_form_a_readiness_dag(self):
        visited, visiting = set(), set()
        def visit(name):
            self.assertNotIn(name, visiting, 'Readiness dependency cycle')
            if name in visited:
                return
            visiting.add(name)
            container = self.containers[name]
            for dependency in container.get('dependsOn', []):
                target = dependency['containerName']
                self.assertEqual(dependency['condition'], 'HEALTHY')
                self.assertIn(target, container['links'])
                self.assertIn('healthCheck', self.containers[target])
                visit(target)
            visiting.remove(name)
            visited.add(name)
        for name in self.containers:
            visit(name)
        for container in self.containers.values():
            self.assertLessEqual(container['healthCheck']['retries'], 10)
            self.assertLessEqual(container['startTimeout'], 120)
            self.assertTrue(container['essential'])

    def test_stateful_containers_have_distinct_mounts_and_sql_is_not_truncated(self):
        self.assertEqual(self.containers['db']['mountPoints'][0]['sourceVolume'], 'postgres')
        self.assertEqual(self.containers['redis']['mountPoints'][0]['sourceVolume'], 'redis')
        command = self.containers['db']['command'][0]
        encoded = re.search(r"printf '%s' '([^']+)'", command)[1]
        self.assertEqual(base64.b64decode(encoded), (ROOT / 'init-db.sql').read_bytes())
        subprocess.run(['sh', '-n'], input=command, text=True, check=True)
        self.assertIn('exec /usr/local/bin/docker-entrypoint.sh postgres', command)

    def test_limits_leave_room_for_os_and_logs_have_bounded_buffers(self):
        self.assertLess(sum(c['memory'] for c in self.containers.values()), 3072)
        self.assertLessEqual(sum(c['cpu'] for c in self.containers.values()), 2048)
        for name, container in self.containers.items():
            self.assertLessEqual(container['memoryReservation'], container['memory'])
            self.assertEqual(container['logConfiguration']['options']['max-buffer-size'], '1m')
            if name not in ('db', 'redis'):
                self.assertTrue(container['readonlyRootFilesystem'])


class SecretCreationTests(unittest.TestCase):
    def setUp(self):
        self.module = load('ecs-secrets')
        self.calls = []
        self.account = '975050188085'
        self.existing = {}
        self.denied = None

    def invoke(self, args, region, payload=None):
        self.calls.append((args, region, payload))
        if args[0] == 'sts':
            return subprocess.CompletedProcess(args, 0, json.dumps({'Account': self.account}), '')
        if args[1] == 'get-parameter':
            name = args[-1]
            if name == self.denied:
                return subprocess.CompletedProcess(args, 1, '', '(AccessDeniedException)')
            if name in self.existing:
                return subprocess.CompletedProcess(args, 0, json.dumps({'Parameter': {'Type': self.existing[name]}}), '')
            return subprocess.CompletedProcess(args, 1, '', '(ParameterNotFound)')
        return subprocess.CompletedProcess(args, 0, '{}', '')

    def test_wrong_account_prevents_all_ssm_calls(self):
        self.account = '111111111111'
        with self.assertRaises(ValueError):
            self.module.ensure('dev', '975050188085', 'us-east-1', self.invoke)
        self.assertEqual(len(self.calls), 1)

    def test_existing_secrets_are_not_rotated(self):
        self.existing = {f'/tero/dev/{suffix}': 'SecureString' for suffix in
                         ('db-password', 'admin-password', 'admin-jwt-secret')}
        self.module.ensure('dev', self.account, 'us-east-1', self.invoke)
        self.assertFalse(any(c[2] for c in self.calls))

    def test_new_secrets_keep_values_out_of_argv_and_use_standard_tier(self):
        self.module.ensure('dev', self.account, 'us-east-1', self.invoke)
        writes = [c for c in self.calls if c[2]]
        self.assertEqual(len(writes), 3)
        for args, region, payload in writes:
            self.assertNotIn(payload['Value'], args)
            self.assertNotIn('Overwrite', payload)
            self.assertEqual(args[-2:], ['--cli-input-json', ''])
            self.assertEqual(payload['Tier'], 'Standard')
            self.assertEqual(payload['Type'], 'SecureString')
            self.assertGreaterEqual(len(payload['Value']), 48)

    def test_access_denied_or_wrong_type_prevents_partial_creation(self):
        self.denied = '/tero/dev/admin-password'
        with self.assertRaises(ValueError):
            self.module.ensure('dev', self.account, 'us-east-1', self.invoke)
        self.assertFalse(any(c[2] for c in self.calls))
        self.calls.clear()
        self.denied = None
        self.existing = {'/tero/dev/admin-password': 'String'}
        with self.assertRaises(ValueError):
            self.module.ensure('dev', self.account, 'us-east-1', self.invoke)
        self.assertFalse(any(c[2] for c in self.calls))

    def test_cli_reads_valid_private_file_and_cleanup_also_runs_after_failure(self):
        payload = {'Value': 'test-secret-not-a-real-credential', 'Name': '/tero/dev/db-password'}
        for status in (0, 1):
            with self.subTest(status=status):
                seen = []
                def cli(command, **kwargs):
                    argument = command[command.index('--cli-input-json') + 1]
                    self.assertTrue(argument.startswith('file:///'))
                    path = Path(argument.removeprefix('file://'))
                    seen.append(path)
                    self.assertEqual(json.loads(path.read_text()), payload)
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                    self.assertNotIn(payload['Value'], repr(command))
                    self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
                    self.assertNotIn('input', kwargs)
                    return subprocess.CompletedProcess(command, status, '{}', '')
                with patch.object(self.module.subprocess, 'run', side_effect=cli):
                    result = self.module.aws(['ssm', 'put-parameter', '--cli-input-json', ''],
                                             'us-east-1', payload)
                self.assertEqual(result.returncode, status)
                self.assertEqual(len(seen), 1)
                self.assertFalse(seen[0].exists())

    def test_private_file_is_removed_if_cli_cannot_start(self):
        seen = []
        def failure(command, **kwargs):
            path = Path(command[command.index('--cli-input-json') + 1].removeprefix('file://'))
            seen.append(path)
            self.assertTrue(path.exists())
            raise FileNotFoundError('aws not installed')
        with patch.object(self.module.subprocess, 'run', side_effect=failure):
            with self.assertRaises(FileNotFoundError):
                self.module.aws(['ssm', 'put-parameter', '--cli-input-json', ''],
                                'us-east-1', {'Value': 'test-secret'})
        self.assertFalse(seen[0].exists())

    def test_write_error_preserves_reason_and_redacts_secret_without_retry(self):
        original = self.invoke
        def failure(args, region, payload=None):
            result = original(args, region, payload)
            if payload:
                return subprocess.CompletedProcess(args, 1, '',
                    '(AccessDeniedException) ssm:PutParameter rejected ' + payload['Value'])
            return result
        with self.assertRaises(ValueError) as caught:
            self.module.ensure('dev', self.account, 'us-east-1', failure)
        self.assertIn('AccessDeniedException', str(caught.exception))
        self.assertIn('ssm:PutParameter', str(caught.exception))
        self.assertIn('[REDACTADO]', str(caught.exception))
        writes = [c for c in self.calls if c[2]]
        self.assertEqual(len(writes), 1)
        self.assertNotIn(writes[0][2]['Value'], str(caught.exception))

    def test_read_error_keeps_original_reason_and_prevents_writes(self):
        self.denied = '/tero/dev/admin-password'
        with self.assertRaisesRegex(ValueError, 'AccessDeniedException'):
            self.module.ensure('dev', self.account, 'us-east-1', self.invoke)
        self.assertFalse(any(c[2] for c in self.calls))

    def test_error_detail_has_safe_fallback_and_length_limit(self):
        result = subprocess.CompletedProcess([], 1, '', '')
        self.assertIn('no devolvio detalle', self.module.error_detail(result))
        result.stderr = '\x1b' + 'x' * 2100
        self.assertEqual(len(self.module.error_detail(result)), 2000)
        self.assertNotIn('\x1b', self.module.error_detail(result))


if __name__ == '__main__':
    unittest.main()
