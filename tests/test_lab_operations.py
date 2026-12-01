"""Exercise account/environment guards without AWS credentials or real instances."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = '975050188085'
INSTANCE = 'i-0123456789abcdef0'


class LabOperationsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / 'scripts').mkdir()
        (self.root / 'bin').mkdir()
        (self.root / 'infra/backends').mkdir(parents=True)
        (self.root / 'infra/.terraform/providers').mkdir(parents=True)
        (self.root / 'infra/.terraform.lock.hcl').write_text('verified-lock')
        for name in ('terraform.sh', 'lab-power.sh'):
            shutil.copy(ROOT / 'scripts' / name, self.root / 'scripts' / name)
        (self.root / 'calls.jsonl').touch()
        program = '''#!/usr/bin/env python3
import json, os, pathlib, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with pathlib.Path('calls.jsonl').open('a') as log:
    log.write(json.dumps({'command': name, 'args': args,
                          'data_dir': os.environ.get('TF_DATA_DIR')}) + '\\n')
if name == 'terraform':
    if 'output' in args:
        print(os.environ['MOCK_OUTPUTS'])
    if 'plan' in args:
        if os.environ.get('MOCK_PLAN_FAIL'):
            sys.exit(1)
        plan = next(a.removeprefix('-out=') for a in args if a.startswith('-out='))
        pathlib.Path('infra', plan).write_text('saved-plan')
elif args[:2] == ['sts', 'get-caller-identity']:
    print(os.environ.get('MOCK_ACCOUNT', '975050188085'))
elif args[:2] == ['ec2', 'describe-instances']:
    print(os.environ['MOCK_DESCRIPTION'])
'''
        for name in ('aws', 'terraform'):
            file = self.root / 'bin' / name
            file.write_text(program)
            file.chmod(0o755)
        outputs = {key: {'value': value} for key, value in {
            'account_id': ACCOUNT, 'environment': 'dev',
            'region': 'us-east-1', 'instance_id': INSTANCE,
        }.items()}
        description = {'Reservations': [{'Instances': [{
            'InstanceId': INSTANCE, 'State': {'Name': 'running'},
            'Tags': [{'Key': 'Project', 'Value': 'Tero'},
                     {'Key': 'Environment', 'Value': 'dev'}],
        }]}]}
        self.env = dict(os.environ,
                        PATH=str(self.root / 'bin') + ':' + os.environ['PATH'],
                        MOCK_OUTPUTS=json.dumps(outputs),
                        MOCK_DESCRIPTION=json.dumps(description),
                        TF_WORKSPACE='default')

    def run_script(self, name, *args, input=None):
        return subprocess.run(['bash', str(self.root / 'scripts' / name), *args],
                              cwd=self.root, env=self.env, input=input,
                              capture_output=True, text=True, timeout=10)

    def calls(self):
        return [json.loads(line) for line in (self.root / 'calls.jsonl').read_text().splitlines()]

    def mutations(self):
        return [c for c in self.calls() if c['command'] == 'aws' and
                c['args'][:2] in (['ec2', 'start-instances'], ['ec2', 'stop-instances'])]

    def test_status_never_changes_capacity(self):
        result = self.run_script('lab-power.sh', 'dev', 'status')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('running', result.stdout)
        self.assertFalse(self.mutations())

    def test_stop_waits_for_stopped_without_terminating_or_deleting_data(self):
        result = self.run_script('lab-power.sh', 'dev', 'stop')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.mutations()), 1)
        self.assertEqual(self.mutations()[0]['args'][:2], ['ec2', 'stop-instances'])
        self.assertTrue(any(c['args'][:3] == ['ec2', 'wait', 'instance-stopped'] for c in self.calls()))

    def test_stopped_instance_starts_and_waits_for_status_checks(self):
        description = json.loads(self.env['MOCK_DESCRIPTION'])
        description['Reservations'][0]['Instances'][0]['State']['Name'] = 'stopped'
        self.env['MOCK_DESCRIPTION'] = json.dumps(description)
        result = self.run_script('lab-power.sh', 'dev', 'start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.mutations()[0]['args'][:2], ['ec2', 'start-instances'])
        self.assertTrue(any(c['args'][:3] == ['ec2', 'wait', 'instance-status-ok'] for c in self.calls()))

    def test_wrong_account_blocks_changes(self):
        self.env['MOCK_ACCOUNT'] = '111111111111'
        self.assertNotEqual(self.run_script('lab-power.sh', 'dev', 'stop').returncode, 0)
        self.assertFalse(self.mutations())

    def test_wrong_state_environment_blocks_changes(self):
        self.assertNotEqual(self.run_script('lab-power.sh', 'prod', 'stop').returncode, 0)
        self.assertFalse(self.mutations())

    def test_wrong_instance_tags_block_changes(self):
        description = json.loads(self.env['MOCK_DESCRIPTION'])
        description['Reservations'][0]['Instances'][0]['Tags'][1]['Value'] = 'prod'
        self.env['MOCK_DESCRIPTION'] = json.dumps(description)
        self.assertNotEqual(self.run_script('lab-power.sh', 'dev', 'stop').returncode, 0)
        self.assertFalse(self.mutations())

    def test_no_host_does_not_create_one(self):
        outputs = json.loads(self.env['MOCK_OUTPUTS'])
        outputs['instance_id']['value'] = None
        self.env['MOCK_OUTPUTS'] = json.dumps(outputs)
        self.assertNotEqual(self.run_script('lab-power.sh', 'dev', 'start').returncode, 0)
        self.assertFalse(any(c['command'] == 'aws' for c in self.calls()))

    def test_invalid_actions_are_rejected_before_loading_state(self):
        for script, action in [('lab-power.sh', 'terminate'), ('terraform.sh', 'destroy')]:
            result = self.run_script(script, 'dev', action)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_each_environment_has_separate_backend_metadata(self):
        for environment in ('dev', 'test', 'prod'):
            (self.root / 'infra/backends' / (environment + '.hcl')).touch()
            result = self.run_script('terraform.sh', environment, 'init')
            self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        self.assertEqual(len({c['data_dir'] for c in calls}), 3)
        for environment, call in zip(('dev', 'test', 'prod'), calls):
            self.assertIn('-backend-config=backends/' + environment + '.hcl', call['args'])
            self.assertIn('-plugin-dir=' + str(self.root / 'infra/.terraform/providers'), call['args'])

    def test_init_requires_validated_provider_before_remote_backend(self):
        (self.root / 'infra/backends/dev.hcl').touch()
        shutil.rmtree(self.root / 'infra/.terraform/providers')
        result = self.run_script('terraform.sh', 'dev', 'init')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.calls())

    def test_plan_failure_removes_previous_plan(self):
        path = self.root / 'infra/plans/dev.tfplan'
        path.parent.mkdir()
        path.write_text('stale-plan')
        self.env['MOCK_PLAN_FAIL'] = '1'
        self.assertNotEqual(self.run_script('terraform.sh', 'dev', 'plan').returncode, 0)
        self.assertFalse(path.exists())

    def test_plan_loads_only_selected_environment_release(self):
        directory = self.root / 'infra/environments'
        directory.mkdir(exist_ok=True)
        (directory / 'dev.app.tfvars.json').write_text('{}')
        (directory / 'prod.app.tfvars.json').write_text('{}')
        result = self.run_script('terraform.sh', 'dev', 'plan')
        self.assertEqual(result.returncode, 0, result.stderr)
        call = self.calls()[-1]['args']
        self.assertIn('-var-file=environments/dev.app.tfvars.json', call)
        self.assertNotIn('-var-file=environments/prod.app.tfvars.json', call)

    def test_apply_requires_saved_plan_and_environment_confirmation(self):
        self.assertNotEqual(self.run_script('terraform.sh', 'dev', 'apply').returncode, 0)
        path = self.root / 'infra/plans/dev.tfplan'
        path.write_text('saved-plan')
        self.assertNotEqual(self.run_script('terraform.sh', 'dev', 'apply', input='prod\n').returncode, 0)
        self.assertFalse(any('apply' in c['args'] for c in self.calls()))
        result = self.run_script('terraform.sh', 'dev', 'apply', input='dev\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(path.exists())

    def test_non_default_workspace_is_rejected(self):
        self.env['TF_WORKSPACE'] = 'prod'
        self.assertNotEqual(self.run_script('terraform.sh', 'dev', 'output').returncode, 0)
        self.assertFalse(self.calls())


if __name__ == '__main__':
    unittest.main()
