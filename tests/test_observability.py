"""Validate log privacy and the alarm-to-notice contract without AWS or sockets."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import copy
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import sys
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AlarmNoticeTests(unittest.TestCase):
    def setUp(self):
        self.module = load('infra/modules/observability/lambda/handler.py', 'alarm_handler')
        self.environment = patch.dict(os.environ, {
            'EXPECTED_ACCOUNT': '975050188085', 'EXPECTED_REGION': 'us-east-1',
            'TERO_ENVIRONMENT': 'prod', 'ALARM_NAMES': json.dumps({
                'cpu': 'tero-prod-cpu-high', 'memory': 'tero-prod-memory-high'}),
            'DASHBOARD_NAME': 'tero-prod-operations',
            'TOPIC_ARN': 'arn:aws:sns:us-east-1:975050188085:tero-prod-operations',
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.event = {
            'source': 'aws.cloudwatch', 'accountId': '975050188085', 'region': 'us-east-1',
            'alarmArn': 'arn:aws:cloudwatch:us-east-1:975050188085:alarm:tero-prod-cpu-high',
            'alarmData': {'alarmName': 'tero-prod-cpu-high',
                          'state': {'value': 'ALARM', 'timestamp': '2026-12-01T12:00:00Z', 'reason': 'private-reason'},
                          'configuration': {'untrusted': 'private-configuration'}},
            'unexpected': 'private-extra',
        }

    def test_both_alarms_and_recovery_have_safe_actionable_notices(self):
        for kind in ('cpu', 'memory'):
            for state in ('ALARM', 'OK'):
                self.event['alarmArn'] = 'arn:aws:cloudwatch:us-east-1:975050188085:alarm:tero-prod-' + kind + '-high'
                self.event['alarmData']['alarmName'] = 'tero-prod-' + kind + '-high'
                self.event['alarmData']['state']['value'] = state
                notice = self.module.build_notice(self.event)
                self.assertEqual(notice['state'], state)
                self.assertEqual(notice['severity'], 'ERROR' if state == 'ALARM' else 'INFO')
                self.assertTrue(notice['response'])
                self.assertTrue(notice['runbook'].endswith('#' + kind))
                self.assertIn('tero-prod-operations', notice['dashboard'])
                self.assertNotIn('private', json.dumps(notice))
                if state == 'OK':
                    self.assertIn('ausencia de datos', notice['response'][0])

    def test_rejects_wrong_identity_state_or_time_before_publishing(self):
        for field, value in [('source', 'other'), ('accountId', '111111111111'),
                             ('region', 'us-west-2'), ('alarmArn', 'unrelated')]:
            event = copy.deepcopy(self.event)
            event[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.module.build_notice(event)
        for field, value in [('alarmName', 'tero-test-cpu-high')]:
            event = copy.deepcopy(self.event)
            event['alarmData'][field] = value
            with self.assertRaises(ValueError):
                self.module.build_notice(event)
        for field, value in [('value', 'INSUFFICIENT_DATA'), ('timestamp', 'not-a-date'),
                             ('timestamp', '2026-12-01T12:00:00')]:
            event = copy.deepcopy(self.event)
            event['alarmData']['state'][field] = value
            with self.assertRaises(ValueError):
                self.module.build_notice(event)
        with patch.object(self.module, 'sns_client') as client, self.assertLogs('tero.alarms', 'ERROR'):
            with self.assertRaisesRegex(RuntimeError, '^alarm_delivery_failed$'):
                self.module.lambda_handler({}, None)
        client.assert_not_called()

    def test_incident_identity_is_stable_for_duplicates_and_changes_for_recovery(self):
        first = self.module.build_notice(self.event)['incident_id']
        self.event['alarmData']['state']['timestamp'] = '2026-12-01T09:00:00-03:00'
        self.assertEqual(self.module.build_notice(self.event)['incident_id'], first)
        self.event['alarmData']['state']['value'] = 'OK'
        self.assertNotEqual(self.module.build_notice(self.event)['incident_id'], first)

    def test_delivery_publishes_only_sanitized_fields_and_records_receipt_after_success(self):
        client = Mock()
        with patch.object(self.module, 'sns_client', return_value=client), self.assertLogs('tero.alarms', 'INFO') as logs:
            result = self.module.lambda_handler(self.event, None)
        payload = client.publish.call_args.kwargs
        self.assertEqual(payload['TopicArn'], os.environ['TOPIC_ARN'])
        notice = json.loads(payload['Message'])
        self.assertEqual(result['incident_id'], notice['incident_id'])
        self.assertEqual(logs.records[0].incident_id, result['incident_id'])
        self.assertNotIn('private', repr(payload))

    def test_delivery_failure_propagates_safely_for_aws_retry_and_dlq(self):
        client = Mock()
        client.publish.side_effect = RuntimeError('private-sdk-error')
        with patch.object(self.module, 'sns_client', return_value=client), self.assertLogs('tero.alarms', 'ERROR') as logs:
            with self.assertRaisesRegex(RuntimeError, '^alarm_delivery_failed$') as caught:
                self.module.lambda_handler(self.event, None)
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)
        self.assertNotIn('private', repr(logs.output))
        self.assertEqual(logs.records[0].error_type, 'RuntimeError')
        self.assertEqual(client.publish.call_count, 1)

    def test_sdk_client_is_reused_with_region_timeouts_and_bounded_retries(self):
        boto = SimpleNamespace(client=Mock(return_value=Mock()))
        config = SimpleNamespace(Config=Mock(side_effect=lambda **kw: kw))
        with patch.dict(sys.modules, {'boto3': boto, 'botocore.config': config}):
            first = self.module.sns_client()
            self.assertIs(first, self.module.sns_client())
        boto.client.assert_called_once()
        kwargs = boto.client.call_args.kwargs
        self.assertEqual(kwargs['region_name'], 'us-east-1')
        self.assertEqual(kwargs['config']['retries']['total_max_attempts'], 2)
        self.assertLess(kwargs['config']['read_timeout'], 30)


class CartLoggingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = load('src/cart/app/observability.py', 'cart_observability')
        self.output = io.StringIO()
        handler = logging.StreamHandler(self.output)
        handler.setFormatter(self.module.SafeFormatter())
        self.logger = logging.getLogger('tero.http')
        previous = self.logger.handlers, self.logger.level, self.logger.propagate
        self.logger.handlers, self.logger.level, self.logger.propagate = [handler], logging.INFO, False
        self.addCleanup(self.restore_logger, previous)

    def restore_logger(self, previous):
        self.logger.handlers, self.logger.level, self.logger.propagate = previous

    async def test_route_template_and_status_are_logged_without_private_request_fields(self):
        async def app(scope, receive, send):
            scope['route'] = SimpleNamespace(path='/carts/{customer_id}/items/{item_id}')
            await send({'type': 'http.response.start', 'status': 404})
            await send({'type': 'http.response.body', 'body': b'private-response'})
        async def send(message):
            pass
        scope = {'type': 'http', 'method': 'GET', 'path': '/carts/private/items/private',
                 'query_string': b'token=private', 'headers': [(b'authorization', b'private')]}
        await self.module.RequestLogMiddleware(app)(scope, None, send)
        entry = json.loads(self.output.getvalue())
        self.assertEqual(entry['route'], '/carts/{customer_id}/items/{item_id}')
        self.assertEqual(entry['status'], 404)
        self.assertEqual(entry['severity'], 'WARN')
        self.assertEqual(entry['service'], 'cart')
        self.assertGreaterEqual(entry['duration_ms'], 0)
        self.assertNotIn('private', self.output.getvalue())

    async def test_unhandled_exception_is_logged_as_server_failure_and_propagated(self):
        async def app(scope, receive, send):
            raise ValueError('private-dsn')
        with self.assertRaises(ValueError):
            await self.module.RequestLogMiddleware(app)({'type': 'http', 'method': 'PRIVATE'}, None, None)
        entry = json.loads(self.output.getvalue())
        self.assertEqual(entry['status'], 500)
        self.assertEqual(entry['severity'], 'ERROR')
        self.assertEqual(entry['route'], '/unmatched')
        self.assertEqual(entry['method'], 'OTHER')
        self.assertNotIn('private', self.output.getvalue())

    async def test_health_metrics_and_non_http_scopes_do_not_emit_request_logs(self):
        calls = []
        async def app(scope, receive, send):
            calls.append(scope['type'])
        middleware = self.module.RequestLogMiddleware(app)
        for route in ('/health', '/metrics'):
            await middleware({'type': 'http', 'method': 'GET', 'route': SimpleNamespace(path=route)}, None, None)
        await middleware({'type': 'lifespan'}, None, None)
        self.assertEqual(len(calls), 3)
        self.assertEqual(self.output.getvalue(), '')

    def test_runtime_formatter_omits_message_arguments_and_tracebacks(self):
        record = logging.LogRecord('uvicorn.error', logging.ERROR, '', 1, 'private %s', ('private-password',), None)
        record.exc_text = 'private-stack'
        entry = json.loads(self.module.SafeFormatter().format(record))
        self.assertEqual(entry['event'], 'runtime')
        self.assertEqual(entry['component'], 'uvicorn.error')
        self.assertNotIn('private', json.dumps(entry))

    def test_configuration_installs_json_stdout_without_uvicorn_access_duplicates(self):
        root = logging.getLogger()
        handlers, level = root.handlers, root.level
        access = logging.getLogger('uvicorn.access')
        disabled = access.disabled
        try:
            with redirect_stdout(self.output):
                self.module.configure_logs()
                root.info('private')
            self.assertEqual(json.loads(self.output.getvalue())['event'], 'runtime')
            self.assertTrue(access.disabled)
        finally:
            root.handlers, root.level, access.disabled = handlers, level, disabled


class DeployedTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.module = load('scripts/check-observability.py', 'check_observability')
        self.outputs = {
            'account_id': '975050188085', 'environment': 'prod', 'region': 'us-east-1',
            'instance_id': 'i-0123456789abcdef0', 'cluster_name': 'tero-prod',
            'application': {'service_name': 'tero-prod', 'log_group_name': '/tero/prod/application'},
            'observability': {'alarm_names': {'cpu': 'tero-prod-cpu-high', 'memory': 'tero-prod-memory-high'},
                              'dashboard_name': 'tero-prod-operations', 'lambda_name': 'tero-prod-alarm-handler'},
        }
        self.account = '975050188085'
        self.host_state = 'running'
        self.empty_metrics = False
        self.widgets = 8
        self.missing_alarm = False
        self.wrong_action = False
        self.bad_threshold = False
        self.wrong_runtime = False
        self.services = set(self.module.SERVICES)
        self.bad_log = False
        self.calls = []

    def query(self, *args):
        self.calls.append(args)
        if args[0] == 'sts':
            return {'Account': self.account}
        if args[0] == 'ec2':
            return {'Reservations': [{'Instances': [{'InstanceId': self.outputs['instance_id'], 'State': {'Name': self.host_state}}]}]}
        if args[1] == 'get-metric-statistics':
            return {'Datapoints': [] if self.empty_metrics else [{'Timestamp': '2026-12-01T12:00:00Z', 'Average': 25.0}]}
        if args[1] == 'get-dashboard':
            return {'DashboardBody': json.dumps({'widgets': [{}] * self.widgets})}
        if args[1] == 'describe-alarms':
            action = 'arn:aws:lambda:us-east-1:975050188085:function:tero-prod-alarm-handler'
            alarms = []
            for kind, threshold, metric in [('cpu', 80, 'CPUUtilization'), ('memory', 85, 'MemoryUtilization')]:
                alarms.append({'AlarmName': 'tero-prod-' + kind + '-high', 'StateValue': 'OK',
                               'Namespace': 'AWS/ECS', 'MetricName': metric,
                               'Threshold': 1 if self.bad_threshold else threshold,
                               'Period': 60, 'EvaluationPeriods': 3, 'DatapointsToAlarm': 2,
                               'TreatMissingData': 'notBreaching',
                               'Dimensions': [{'Name': 'ServiceName', 'Value': 'tero-prod'}, {'Name': 'ClusterName', 'Value': 'tero-prod'}],
                               'AlarmActions': [] if self.wrong_action else [action], 'OKActions': [action]})
            return {'MetricAlarms': alarms[:1] if self.missing_alarm else alarms}
        if args[0] == 'logs':
            events = []
            for service in self.services:
                record = {'timestamp': '2026-12-01T12:00:00Z', 'event': 'http_request', 'service': service,
                          'environment': 'prod', 'severity': 'INFO', 'status': 200, 'route': '/template', 'duration_ms': 2.0}
                if self.bad_log:
                    record['body'] = 'private'
                events.append({'message': json.dumps(record)})
            return {'events': events}
        if args[0] == 'lambda':
            return {'State': 'Active', 'Runtime': 'python3.11' if self.wrong_runtime else 'python3.12',
                    'Role': 'arn:aws:iam::975050188085:role/LabRole'}
        raise AssertionError('Unexpected AWS operation: ' + repr(args))

    def test_evidence_requires_real_metrics_six_services_and_configured_alarm_actions(self):
        evidence = self.module.verify(15, self.query, self.outputs, datetime(2026, 12, 1, 12, 10, tzinfo=timezone.utc))
        self.assertEqual(set(evidence['http_logs_by_service']), self.module.SERVICES)
        self.assertEqual(set(evidence['metrics']), {'CPUUtilization', 'MemoryUtilization'})
        self.assertIn('no demuestra', evidence['scope'])
        self.assertFalse(any(arg in repr(self.calls) for arg in ('put-', 'start-instances', 'publish', 'invoke')))

    def test_window_account_state_and_disabled_observability_fail_before_telemetry_reads(self):
        for minutes in (0, 61):
            with self.assertRaises(ValueError):
                self.module.verify(minutes, self.query, self.outputs)
        self.assertEqual(self.calls, [])
        self.account = '111111111111'
        with self.assertRaises(ValueError):
            self.module.verify(15, self.query, self.outputs)
        self.assertEqual(len(self.calls), 1)
        self.account = '975050188085'
        original = copy.deepcopy(self.outputs)
        for key, value in [('environment', 'test'), ('observability', None)]:
            self.outputs = dict(original, **{key: value})
            with self.assertRaises(ValueError):
                self.module.verify(15, self.query, self.outputs)
        self.outputs = original
        self.host_state = 'stopped'
        with self.assertRaises(ValueError):
            self.module.verify(15, self.query, self.outputs)

    def test_missing_or_wrong_configuration_never_passes_as_cloud_evidence(self):
        for key, value in [('empty_metrics', True), ('widgets', 0), ('missing_alarm', True),
                           ('wrong_action', True), ('bad_threshold', True), ('wrong_runtime', True),
                           ('services', {'ui'}), ('bad_log', True)]:
            previous = getattr(self, key)
            setattr(self, key, value)
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.module.verify(15, self.query, self.outputs)
            setattr(self, key, previous)

    def test_cli_reads_outputs_and_saves_only_successful_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def command(args):
                if args[0] == 'bash':
                    return {key: {'value': value} for key, value in self.outputs.items()}
                self.assertIn('--no-cli-pager', args)
                return self.query(*args[1:args.index('--region')])
            with patch.object(self.module, 'ROOT', root), patch.object(self.module, 'run', side_effect=command), \
                 patch.object(sys, 'argv', ['check-observability.py']), redirect_stdout(io.StringIO()):
                self.assertEqual(self.module.main(), 0)
            saved = json.loads((root / 'reports/observability.json').read_text())
            self.assertEqual(saved['environment'], 'prod')
            self.assertNotIn('body', repr(saved))
        with patch.object(sys, 'argv', ['check-observability.py']), \
             patch.object(self.module, 'verify', side_effect=ValueError('incomplete')), \
             patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(self.module.main(), 1)

    def test_command_errors_are_not_silently_accepted(self):
        result = subprocess.CompletedProcess(['aws'], 0, '{"ok":true}', '')
        with patch.object(self.module.subprocess, 'run', return_value=result) as run:
            self.assertEqual(self.module.run(['aws', 'sts', 'get-caller-identity']), {'ok': True})
        self.assertFalse(run.call_args.kwargs.get('shell', False))
        with patch.object(self.module.subprocess, 'run', return_value=subprocess.CompletedProcess(['aws'], 1, '', 'denied')):
            with self.assertRaisesRegex(RuntimeError, 'denied'):
                self.module.run(['aws'])


if __name__ == '__main__':
    unittest.main()
