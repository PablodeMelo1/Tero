"""Exercise promotion failures and shutdown without AWS or a listening socket."""
import copy
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('deploy_ecs', ROOT / 'scripts/deploy_ecs.py')
ecs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ecs)
SHA = 'a' * 40
INSTANCE = 'i-' + '1' * 17
VOLUME = 'vol-' + '2' * 17
ARN = f'arn:aws:ecs:us-east-1:{ecs.ACCOUNT}:task-definition/tero-test:2'
HOST = f'arn:aws:ecs:us-east-1:{ecs.ACCOUNT}:container-instance/tero-test/abc'


def manifest():
    return {'commit': SHA, 'images': {
        service: f'docker.io/test/tero-{service}@sha256:' + 'b' * 64 for service in ecs.SERVICES}}


def outputs(environment='test'):
    return {key: {'value': value} for key, value in {
        'account_id': ecs.ACCOUNT, 'region': ecs.REGION, 'environment': environment,
        'cluster_name': 'tero-' + environment, 'instance_id': INSTANCE, 'data_volume_id': VOLUME,
        'application': {'service_name': 'tero-' + environment, 'commit': SHA,
                        'task_definition_arn': ARN},
    }.items()}


def plan():
    task = {'family': 'tero-test', 'skip_destroy': True,
            'container_definitions': json.dumps([
                {'name': name, 'image': manifest()['images'][service]}
                for service, name in ecs.SERVICES.items()] + [{'name': 'db'}, {'name': 'redis'}]),
            'volume': [{'name': 'postgres', 'host_path': '/srv/tero/postgres'},
                       {'name': 'redis', 'host_path': '/srv/tero/redis'}]}
    service = {'name': 'tero-test', 'launch_type': 'EC2', 'desired_count': 1,
               'deployment_minimum_healthy_percent': 0, 'deployment_maximum_percent': 100}
    return {'resource_changes': [
        {'address': ecs.TASK_ADDRESS, 'mode': 'managed',
         'change': {'actions': ['delete', 'create'], 'after': task}},
        {'address': ecs.SERVICE_ADDRESS, 'mode': 'managed',
         'change': {'actions': ['update'], 'after': service}},
    ]}


def service():
    return {'services': [{'serviceName': 'tero-test', 'status': 'ACTIVE', 'taskDefinition': ARN,
                          'desiredCount': 1, 'runningCount': 1, 'pendingCount': 0,
                          'deployments': [{'rolloutState': 'COMPLETED', 'taskDefinition': ARN}]}]}


def tasks():
    containers = [{'name': name, 'image': manifest()['images'][key],
                   'lastStatus': 'RUNNING', 'healthStatus': 'HEALTHY'}
                  for key, name in ecs.SERVICES.items()]
    containers += [{'name': name, 'lastStatus': 'RUNNING', 'healthStatus': 'HEALTHY'}
                   for name in ('db', 'redis')]
    return {'tasks': [{'taskDefinitionArn': ARN, 'containerInstanceArn': HOST,
                       'lastStatus': 'RUNNING', 'healthStatus': 'HEALTHY', 'containers': containers}]}


class DeploymentPolicies(unittest.TestCase):
    def test_state_must_identify_existing_host_in_exact_environment_and_account(self):
        self.assertEqual(ecs.identity(outputs(), 'test')['instance_id'], INSTANCE)
        for key, value in (('environment', 'prod'), ('account_id', '111111111111'),
                           ('region', 'us-west-2'), ('instance_id', None),
                           ('data_volume_id', 'vol-shell-command'), ('application', {})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                invalid = outputs()
                invalid[key]['value'] = value
                ecs.identity(invalid, 'test')

    def test_plan_only_accepts_release_update_and_retained_task_replacement(self):
        self.assertEqual(len(ecs.check_plan(plan(), manifest(), 'test')), 2)
        for actions in (['create', 'delete'], ['update']):
            candidate = plan()
            candidate['resource_changes'][0]['change']['actions'] = actions
            ecs.check_plan(candidate, manifest(), 'test')
        noop = {'resource_changes': [
            {'mode': 'managed', 'change': {'actions': ['no-op']}},
            {'mode': 'data', 'change': {'actions': ['read']}},
        ]}
        self.assertEqual(ecs.check_plan(noop, manifest(), 'test'), [])

    def test_plan_rejects_host_network_disk_creations_deletions_and_service_replacement(self):
        for address in ('module.host.aws_instance.this[0]', 'module.host.aws_ebs_volume.data[0]',
                        'module.network.aws_vpc.this', ecs.SERVICE_ADDRESS):
            for actions in (['create'], ['delete'], ['delete', 'create'], ['update']):
                if address == ecs.SERVICE_ADDRESS and actions == ['update']:
                    continue
                invalid = {'resource_changes': [{'address': address, 'mode': 'managed',
                                                'change': {'actions': actions}}]}
                with self.subTest(address=address, actions=actions), self.assertRaises(ValueError):
                    ecs.check_plan(invalid, manifest(), 'test')

    def test_plan_rejects_wrong_images_family_capacity_and_data_paths(self):
        for target, field, value in (
                (0, 'family', 'tero-prod'), (0, 'skip_destroy', False),
                (0, 'volume', [{'name': 'postgres', 'host_path': '/tmp/new-db'}]),
                (0, 'container_definitions', json.dumps([{'name': 'db'}])),
                (1, 'name', 'tero-prod'), (1, 'desired_count', 2), (1, 'launch_type', 'FARGATE')):
            invalid = plan()
            invalid['resource_changes'][target]['change']['after'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                ecs.check_plan(invalid, manifest(), 'test')
        invalid = plan()
        after = invalid['resource_changes'][0]['change']['after']
        containers = json.loads(after['container_definitions'])
        containers[0]['image'] = 'docker.io/test/tero-admin:latest'
        after['container_definitions'] = json.dumps(containers)
        with self.assertRaises(ValueError):
            ecs.check_plan(invalid, manifest(), 'test')

    def test_stability_on_previous_revision_is_not_a_successful_release(self):
        ecs.check_service(service(), ARN, 'test')
        for key, value in (('taskDefinition', ARN[:-1] + '1'), ('runningCount', 0),
                           ('pendingCount', 1), ('status', 'DRAINING')):
            invalid = service()
            invalid['services'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                ecs.check_service(invalid, ARN, 'test')
        for invalid in ({'services': []}, {'failures': [{'reason': 'MISSING'}]}):
            with self.assertRaises(ValueError):
                ecs.check_service(invalid, ARN, 'test')

    def test_eight_healthy_containers_must_run_exact_images_on_exact_host_and_revision(self):
        self.assertEqual(len(ecs.check_tasks(tasks(), ARN, HOST, manifest())), 8)
        for key, value in (('taskDefinitionArn', ARN[:-1] + '1'), ('containerInstanceArn', 'other'),
                           ('lastStatus', 'STOPPED'), ('healthStatus', 'UNHEALTHY')):
            invalid = tasks()
            invalid['tasks'][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                ecs.check_tasks(invalid, ARN, HOST, manifest())
        for change in ('missing', 'unhealthy', 'wrong-image', 'duplicate'):
            invalid = tasks()
            containers = invalid['tasks'][0]['containers']
            if change == 'missing': containers.pop()
            if change == 'unhealthy': containers[0]['healthStatus'] = 'UNKNOWN'
            if change == 'wrong-image': containers[0]['image'] = 'latest'
            if change == 'duplicate': containers.append(copy.deepcopy(containers[0]))
            with self.subTest(change=change), self.assertRaises(ValueError):
                ecs.check_tasks(invalid, ARN, HOST, manifest())
        with self.assertRaises(ValueError):
            ecs.check_tasks({'tasks': [], 'failures': []}, ARN, HOST, manifest())


class Operations(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / 'infra/backends').mkdir(parents=True)
        (self.root / 'infra/environments').mkdir()
        for environment in ('dev', 'test', 'prod'):
            (self.root / f'infra/backends/{environment}.hcl.example').write_text('bucket = "test"')
        self.manifest = self.root / 'manifest.json'
        self.manifest.write_text(json.dumps(manifest()))
        self.deploy = ecs.Deployment('test', self.root)

    def test_cli_errors_keep_cause_and_reports_without_printing_environment(self):
        completed = subprocess.CompletedProcess([], 1, '', 'explicit deny: voc-cancel-cred')
        with patch.object(ecs.subprocess, 'run', return_value=completed), self.assertRaisesRegex(RuntimeError, 'voc-cancel-cred'):
            self.deploy.run(['aws', 'ecs'], report='error.log')
        self.assertIn('explicit deny', (self.root / 'reports/error.log').read_text())

    def test_wait_service_waits_for_completed_even_with_one_running_task(self):
        pending = service()
        pending['services'][0].update(runningCount=0, pendingCount=1)
        pending['services'][0]['deployments'][0]['rolloutState'] = 'IN_PROGRESS'
        running = service()
        running['services'][0]['deployments'][0]['rolloutState'] = 'IN_PROGRESS'
        multiple = copy.deepcopy(running)
        multiple['services'][0]['deployments'].append({
            'taskDefinition': ARN[:-1] + '1', 'rolloutState': 'FAILED'})
        self.deploy.aws = MagicMock(side_effect=[pending, multiple, running, service()])
        with patch.object(ecs.time, 'sleep') as sleep:
            self.deploy.wait_service('tero-test', ARN)
        self.assertEqual(self.deploy.aws.call_count, 4)
        self.assertEqual(sleep.call_count, 3)
        sleep.assert_called_with(10)
        report = json.loads((self.root / 'reports/ecs-service.json').read_text())
        self.assertEqual(report['expected_task_definition'], ARN)
        self.assertEqual(report['response'], service())

    def test_wait_service_blocks_rollback_failed_rollout_and_invalid_service(self):
        rollback = service()
        rollback['services'][0]['taskDefinition'] = ARN[:-1] + '1'
        failed = service()
        failed['services'][0]['deployments'][0].update(
            rolloutState='FAILED', rolloutStateReason='deployment circuit breaker triggered')
        inactive = service()
        inactive['services'][0]['status'] = 'DRAINING'
        wrong_name = service()
        wrong_name['services'][0]['serviceName'] = 'tero-prod'
        wrong_capacity = service()
        wrong_capacity['services'][0]['desiredCount'] = 2
        for response in (rollback, failed, inactive, wrong_name, wrong_capacity,
                         {'services': []}, {'failures': [{'reason': 'MISSING'}]}):
            self.deploy.aws = MagicMock(return_value=response)
            with self.subTest(response=response), patch.object(ecs.time, 'sleep') as sleep:
                with self.assertRaises(ValueError):
                    self.deploy.wait_service('tero-test', ARN)
                sleep.assert_not_called()
                report = json.loads((self.root / 'reports/ecs-service.json').read_text())
                self.assertEqual(report['response'], response)

    def test_wait_service_times_out_and_preserves_last_rollout_reason(self):
        response = service()
        response['services'][0]['deployments'][0].update(
            rolloutState='IN_PROGRESS', rolloutStateReason='ECS deployment in progress.')
        self.deploy.aws = MagicMock(return_value=response)
        with patch.object(ecs.time, 'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError, 'Timeout.*COMPLETED'):
                self.deploy.wait_service('tero-test', ARN)
        self.assertEqual(self.deploy.aws.call_count, 61)
        self.assertEqual(sleep.call_count, 60)
        report = json.loads((self.root / 'reports/ecs-service.json').read_text())
        self.assertEqual(report['response'], response)

    def test_wait_service_does_not_retry_revoked_aws_credentials(self):
        self.deploy.aws = MagicMock(side_effect=RuntimeError('ExpiredToken'))
        with patch.object(ecs.time, 'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError, 'ExpiredToken'):
                self.deploy.wait_service('tero-test', ARN)
        sleep.assert_not_called()

    def mock_calls(self, *, bad_plan=False, rollback=False, wrong_host=False):
        def run(command, **kwargs):
            if command[0] == 'terraform':
                candidate = plan()
                if bad_plan:
                    candidate['resource_changes'][1]['change']['actions'] = ['delete']
                return json.dumps(candidate)
            if command[:2] == ['bash', 'scripts/terraform.sh']:
                if command[-1] == 'output': return json.dumps(outputs())
                if command[-1] == 'apply': self.assertEqual(kwargs['input'], 'test\n')
            return ''

        def aws(*arguments):
            if arguments[:2] == ('sts', 'get-caller-identity'): return {'Account': ecs.ACCOUNT}
            if arguments[:2] == ('ecs', 'describe-services'):
                response = service()
                if rollback: response['services'][0]['taskDefinition'] = ARN[:-1] + '1'
                return response
            if arguments[:2] == ('ecs', 'list-tasks'): return {'taskArns': ['task']}
            if arguments[:2] == ('ecs', 'describe-tasks'): return tasks()
            if arguments[:2] == ('ecs', 'describe-container-instances'):
                return {'containerInstances': [{'ec2InstanceId': 'other' if wrong_host else INSTANCE}]}
            raise AssertionError(arguments)
        self.deploy.run = MagicMock(side_effect=run)
        self.deploy.aws = MagicMock(side_effect=aws)
        self.deploy.wait_online = MagicMock()
        self.deploy.check_mount = MagicMock()
        self.deploy.tunnels = MagicMock()

    def test_test_release_runs_mount_smoke_e2e_and_both_dast_scans(self):
        self.mock_calls()
        self.deploy.deploy(self.manifest, SHA)
        evidence = json.loads((self.root / 'reports/deployment.json').read_text())
        self.assertEqual(evidence['status'], 'validated')
        self.assertEqual(evidence['task_definition_arn'], ARN)
        calls = [call.args[0] for call in self.deploy.run.call_args_list]
        self.assertFalse(any('scripts/prepare-ecs.py' in call for call in calls))
        self.assertFalse(any('--manifest' in call or '--commit' in call for call in calls))
        inputs = json.loads((self.root / 'infra/environments/test.app.tfvars.json').read_text())
        self.assertEqual(inputs['application_commit'], SHA)
        self.assertEqual(inputs['application_environment'], 'test')
        self.assertEqual(inputs['application_images'], manifest()['images'])
        self.assertTrue(any('scripts/e2e.py' in call for call in calls))
        self.assertEqual(len([c for c in calls if 'scripts/zap.sh' in c]), 2)
        self.deploy.check_mount.assert_called_once()
        self.assertTrue((self.root / '.ecs-operation.json').exists())

    def test_invalid_release_plan_or_account_never_starts_capacity(self):
        self.mock_calls(bad_plan=True)
        with self.assertRaises(ValueError): self.deploy.deploy(self.manifest, SHA)
        self.assertFalse((self.root / '.ecs-operation.json').exists())
        self.assertFalse(any('scripts/lab-power.sh' in c.args[0] for c in self.deploy.run.call_args_list))
        self.deploy.aws.return_value = {'Account': '111111111111'}
        self.deploy.aws.side_effect = None
        with self.assertRaisesRegex(ValueError, 'otra cuenta'): self.deploy.deploy(self.manifest, SHA)
        with self.assertRaises(ValueError): self.deploy.deploy(self.manifest, 'c' * 40)

    def test_cli_payloads_are_rejected_before_any_aws_or_process_call(self):
        self.mock_calls()
        for path, commit in ((Path('--help'), SHA),
                             (Path('$(touch sentinel)/manifest.json'), SHA),
                             (Path('../manifest.json'), SHA),
                             (self.manifest, '--help'),
                             (self.manifest, '$(touch sentinel)')):
            with self.subTest(path=path, commit=commit), self.assertRaises(ValueError):
                self.deploy.deploy(path, commit)
        self.deploy.run.assert_not_called()
        self.deploy.aws.assert_not_called()
        self.assertFalse((self.root / 'sentinel').exists())
        self.assertFalse((self.root / 'infra/environments/test.app.tfvars.json').exists())

    def test_failed_release_after_start_keeps_cleanup_marker_and_blocks_validation(self):
        for flags in ({'rollback': True}, {'wrong_host': True}):
            self.mock_calls(**flags)
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                self.deploy.deploy(self.manifest, SHA)
            self.assertTrue((self.root / '.ecs-operation.json').exists())
            self.deploy.tunnels.assert_not_called()

    def test_dev_and_prod_only_run_read_only_smoke_without_synthetic_orders_or_dast(self):
        for environment in ('dev', 'prod'):
            self.mock_calls()
            old_run = self.deploy.run.side_effect
            old_aws = self.deploy.aws.side_effect
            def rename(value):
                return json.loads(json.dumps(value).replace('tero-test', 'tero-' + environment)
                                  .replace('"test"', '"' + environment + '"'))
            def run(command, **kwargs):
                if command[0] == 'terraform': return json.dumps(rename(plan()))
                if command[:2] == ['bash', 'scripts/terraform.sh']:
                    if command[-1] == 'output': return json.dumps(rename(outputs()))
                    if command[-1] == 'apply':
                        self.assertEqual(kwargs['input'], environment + '\n')
                        return ''
                return old_run(command, **kwargs)
            self.deploy.environment = environment
            self.deploy.run.side_effect = run
            self.deploy.aws.side_effect = lambda *args: rename(old_aws(*args))
            self.deploy.deploy(self.manifest, SHA)
            calls = [c.args[0] for c in self.deploy.run.call_args_list]
            self.assertTrue(any('scripts/smoke.py' in call for call in calls))
            self.assertFalse(any('scripts/e2e.py' in call or 'scripts/zap.sh' in call for call in calls))

    def test_e2e_failure_blocks_promotion_and_preserves_marker_for_shutdown(self):
        self.mock_calls()
        old_run = self.deploy.run.side_effect
        def run(command, **kwargs):
            if 'scripts/e2e.py' in command:
                raise RuntimeError('E2E failed')
            return old_run(command, **kwargs)
        self.deploy.run.side_effect = run
        with self.assertRaisesRegex(RuntimeError, 'E2E failed'):
            self.deploy.deploy(self.manifest, SHA)
        self.assertEqual(json.loads((self.root / 'reports/deployment.json').read_text())['status'], 'prepared')
        self.assertTrue((self.root / '.ecs-operation.json').exists())

    def test_wrong_post_apply_commit_is_rejected(self):
        self.mock_calls()
        before = ecs.identity(outputs(), 'test')
        after = copy.deepcopy(before)
        after['application']['commit'] = 'c' * 40
        self.deploy.outputs = MagicMock(side_effect=[before, after])
        with self.assertRaisesRegex(ValueError, 'release o de host'):
            self.deploy.deploy(self.manifest, SHA)
        self.deploy.tunnels.assert_not_called()

    def test_cleanup_is_noop_before_start_and_checks_state_before_stopping(self):
        self.deploy.outputs = MagicMock(return_value=ecs.identity(outputs(), 'test'))
        self.deploy.run = MagicMock()
        self.deploy.cleanup()
        self.deploy.run.assert_not_called()
        marker = self.root / '.ecs-operation.json'
        marker.write_text(json.dumps({'environment': 'prod', 'instance_id': INSTANCE}))
        with self.assertRaises(ValueError): self.deploy.cleanup()
        self.deploy.run.assert_not_called()
        marker.write_text(json.dumps({'environment': 'test', 'instance_id': INSTANCE}))
        self.deploy.aws = MagicMock(return_value={'Reservations': [{'Instances': [{'State': {'Name': 'pending'}}]}]})
        self.deploy.cleanup()
        self.assertFalse(marker.exists())
        self.assertEqual(self.deploy.run.call_args.args[0], ['bash', 'scripts/lab-power.sh', 'test', 'stop'])

    def test_cleanup_failure_retains_marker_for_operator_and_does_not_hide_expiry(self):
        marker = self.root / '.ecs-operation.json'
        marker.write_text(json.dumps({'environment': 'test', 'instance_id': INSTANCE}))
        self.deploy.outputs = MagicMock(side_effect=RuntimeError('voc-cancel-cred'))
        with self.assertRaisesRegex(RuntimeError, 'voc-cancel-cred'): self.deploy.cleanup()
        self.assertTrue(marker.exists())

    def test_ssm_online_wait_and_timeout(self):
        self.deploy.aws = MagicMock(side_effect=[{'InstanceInformationList': []},
            {'InstanceInformationList': [{'InstanceId': INSTANCE, 'PingStatus': 'Online'}]}])
        with patch.object(ecs.time, 'sleep'): self.deploy.wait_online(INSTANCE)
        self.deploy.aws = MagicMock(return_value={'InstanceInformationList': []})
        with patch.object(ecs.time, 'sleep'), self.assertRaises(RuntimeError): self.deploy.wait_online(INSTANCE)

    def test_mount_checks_real_volume_serial_and_handles_eventual_consistency(self):
        self.deploy.aws = MagicMock(side_effect=[{'Command': {'CommandId': 'id'}},
            RuntimeError('InvocationDoesNotExist'), {'Status': 'InProgress'},
            {'Status': 'Success', 'ResponseCode': 0, 'StandardOutputContent': '/srv/tero xfs'}])
        with patch.object(ecs.time, 'sleep'):
            self.deploy.check_mount(ecs.identity(outputs(), 'test'))
        sent = self.deploy.aws.call_args_list[0].args
        command = json.loads(sent[-1])['commands'][0]
        self.assertIn(VOLUME.replace('-', ''), command)
        self.assertNotIn('mkfs', command)
        self.assertEqual((self.root / 'reports/mount.log').read_text(), '/srv/tero xfs')
        for failure in (RuntimeError('AccessDenied'), {'Status': 'Failed', 'ResponseCode': 1}):
            self.deploy.aws = MagicMock(side_effect=[{'Command': {'CommandId': 'id'}}, failure])
            with self.assertRaises(RuntimeError): self.deploy.check_mount(ecs.identity(outputs(), 'test'))
        self.deploy.aws = MagicMock(side_effect=[{'Command': {'CommandId': 'id'}}] + [{'Status': 'Pending'}] * 60)
        with patch.object(ecs.time, 'sleep'), self.assertRaisesRegex(RuntimeError, 'Timeout'):
            self.deploy.check_mount(ecs.identity(outputs(), 'test'))
        with self.assertRaises(ValueError): self.deploy.check_mount({'data_volume_id': 'vol-; rm'})

    def test_tunnels_close_both_process_groups_even_when_checks_fail(self):
        processes = [MagicMock(pid=11), MagicMock(pid=12)]
        for process in processes: process.poll.return_value = None
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(ecs.subprocess, 'Popen', side_effect=processes) as spawn, \
                patch.object(ecs, 'urlopen', return_value=response), patch.object(ecs.os, 'killpg') as kill:
            with self.assertRaisesRegex(RuntimeError, 'test failed'):
                with self.deploy.tunnels(INSTANCE): raise RuntimeError('test failed')
        self.assertEqual(kill.call_count, 2)
        for call in spawn.call_args_list:
            self.assertIn('AWS-StartPortForwardingSession', call.args[0])
            self.assertTrue(call.kwargs['start_new_session'])

    def test_tunnel_failure_timeout_and_forced_process_cleanup(self):
        process = MagicMock(pid=11)
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired('aws', 5), 0, 0]
        with patch.object(ecs.subprocess, 'Popen', return_value=process), \
                patch.object(ecs, 'urlopen', side_effect=URLError('not ready')), \
                patch.object(ecs.time, 'sleep'), patch.object(ecs.os, 'killpg') as kill:
            with self.assertRaisesRegex(RuntimeError, 'Timeout'):
                with self.deploy.tunnels(INSTANCE): self.fail('must not yield')
        self.assertTrue(any(c.args[1] == signal.SIGKILL for c in kill.call_args_list))
        process.poll.return_value = 1
        with patch.object(ecs.subprocess, 'Popen', return_value=process):
            with self.assertRaisesRegex(RuntimeError, 'termino'):
                with self.deploy.tunnels(INSTANCE): self.fail('must not yield')

    def test_tunnel_cleanup_tolerates_process_exit_race(self):
        process = MagicMock(pid=11)
        process.poll.return_value = None
        response = MagicMock()
        response.__enter__.return_value.status = 200
        with patch.object(ecs.subprocess, 'Popen', return_value=process), \
                patch.object(ecs, 'urlopen', return_value=response), \
                patch.object(ecs.os, 'killpg', side_effect=ProcessLookupError):
            with self.deploy.tunnels(INSTANCE): pass

    def test_entrypoint_dispatches_cleanup_and_deploy_with_validated_arguments(self):
        for arguments in (['cleanup', 'test'], ['deploy', 'test', '--commit', SHA]):
            with patch.object(ecs.sys, 'argv', ['deploy_ecs.py', *arguments]), \
                    patch.object(ecs, 'Deployment') as deployment:
                ecs.main()
                if arguments[0] == 'cleanup': deployment.return_value.cleanup.assert_called_once()
                else: deployment.return_value.deploy.assert_called_once()


if __name__ == '__main__':
    unittest.main()
