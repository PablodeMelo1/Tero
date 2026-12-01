"""Read-only evidence of deployed Prod telemetry; never starts EC2 or sends mail."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = '975050188085'
REGION = 'us-east-1'
SERVICES = {'ui', 'admin', 'catalog', 'cart', 'checkout', 'orders'}


def run(arguments):
    response = subprocess.run(arguments, cwd=ROOT, capture_output=True, text=True,
                              check=False, timeout=60)
    if response.returncode:
        raise RuntimeError(f'{arguments[0]} fallo: {response.stderr[-1000:]}')
    return json.loads(response.stdout)


def aws(*arguments):
    return run(['aws', *arguments, '--region', REGION, '--output', 'json',
                '--no-cli-pager', '--cli-connect-timeout', '5', '--cli-read-timeout', '20'])


def verify(minutes, query=aws, outputs=None, now=None):
    if not 1 <= minutes <= 60:
        raise ValueError('Usar una ventana entre 1 y 60 minutos')
    if query('sts', 'get-caller-identity').get('Account') != ACCOUNT:
        raise ValueError('La sesion no pertenece a la cuenta Academy esperada')
    if outputs is None:
        outputs = {key: item['value'] for key, item in
                   run(['bash', 'scripts/terraform.sh', 'prod', 'output']).items()}
    if (outputs.get('account_id'), outputs.get('environment'), outputs.get('region')) != (ACCOUNT, 'prod', REGION):
        raise ValueError('El estado no pertenece a Prod en la cuenta y region esperadas')
    operations = outputs.get('observability')
    if not operations or operations['alarm_names'] != {'cpu': 'tero-prod-cpu-high', 'memory': 'tero-prod-memory-high'}:
        raise ValueError('Aplicar primero la observabilidad de Prod')
    instance = outputs['instance_id']
    host = query('ec2', 'describe-instances', '--instance-ids', instance)['Reservations'][0]['Instances'][0]
    if host['State']['Name'] != 'running' or host['InstanceId'] != instance:
        raise ValueError('Encender Prod durante la validacion; el script no modifica capacidad')
    current = now or datetime.now(timezone.utc)
    since = current - timedelta(minutes=minutes)
    metrics = {}
    dimensions = json.dumps([{'Name': 'ClusterName', 'Value': outputs['cluster_name']},
                             {'Name': 'ServiceName', 'Value': outputs['application']['service_name']}])
    for metric in ('CPUUtilization', 'MemoryUtilization'):
        points = query('cloudwatch', 'get-metric-statistics', '--namespace', 'AWS/ECS',
                       '--metric-name', metric, '--dimensions', dimensions, '--period', '60',
                       '--statistics', 'Average', '--start-time', since.isoformat(),
                       '--end-time', current.isoformat())['Datapoints']
        if not points or any(not math.isfinite(point['Average']) or point['Average'] < 0 for point in points):
            raise ValueError('Faltan datos reales de ECS: ' + metric)
        metrics[metric] = {'datapoints': len(points), 'latest': max(points, key=lambda point: point['Timestamp'])}
    dashboard = query('cloudwatch', 'get-dashboard', '--dashboard-name', operations['dashboard_name'])
    if len(json.loads(dashboard['DashboardBody'])['widgets']) != 8:
        raise ValueError('El dashboard aplicado no coincide con los ocho paneles previstos')
    alarm_response = query('cloudwatch', 'describe-alarms', '--alarm-names', *operations['alarm_names'].values())
    alarms = {alarm['AlarmName']: alarm for alarm in alarm_response['MetricAlarms']}
    if set(alarms) != set(operations['alarm_names'].values()):
        raise ValueError('Falta alguna alarma de recursos')
    for kind, metric, threshold in [('cpu', 'CPUUtilization', 80), ('memory', 'MemoryUtilization', 85)]:
        alarm = alarms[operations['alarm_names'][kind]]
        if (alarm['Namespace'], alarm['MetricName'], alarm['Threshold'], alarm['Period'],
                alarm['EvaluationPeriods'], alarm['DatapointsToAlarm'], alarm['TreatMissingData']) != (
                    'AWS/ECS', metric, threshold, 60, 3, 2, 'notBreaching'):
            raise ValueError('La alarma difiere de Terraform: ' + kind)
        expected_action = f'arn:aws:lambda:{REGION}:{ACCOUNT}:function:tero-prod-alarm-handler'
        if (sorted(alarm['Dimensions'], key=lambda d: d['Name']) != sorted(json.loads(dimensions), key=lambda d: d['Name'])
                or alarm['AlarmActions'] != [expected_action] or alarm['OKActions'] != [expected_action]):
            raise ValueError('La alarma observa otro servicio o utiliza otra accion: ' + kind)
    events = query('logs', 'filter-log-events', '--log-group-name', outputs['application']['log_group_name'],
                   '--start-time', str(int(since.timestamp() * 1000)),
                   '--end-time', str(int(current.timestamp() * 1000)),
                   '--filter-pattern', '{ $.event = "http_request" }', '--max-items', '1000')['events']
    counts = Counter()
    for event in events:
        record = json.loads(event['message'])
        allowed = {'timestamp', 'severity', 'service', 'environment', 'event', 'component', 'method', 'route', 'status', 'duration_ms'}
        if (not set(record) <= allowed or record.get('environment') != 'prod' or record.get('service') not in SERVICES
                or record.get('event') != 'http_request' or record.get('severity') not in ('INFO', 'WARN', 'ERROR')
                or not isinstance(record.get('status'), int) or not 100 <= record['status'] <= 599
                or not isinstance(record.get('route'), str)
                or not isinstance(record.get('duration_ms'), (int, float))
                or not math.isfinite(record['duration_ms']) or record['duration_ms'] < 0
                or datetime.fromisoformat(record['timestamp'].replace('Z', '+00:00')).tzinfo is None):
            raise ValueError('Se encontro un registro HTTP fuera del contrato JSON')
        counts[record['service']] += 1
    if set(counts) != SERVICES:
        raise ValueError('Generar trafico en los seis servicios; faltan logs de: ' + ', '.join(sorted(SERVICES - set(counts))))
    function = query('lambda', 'get-function-configuration', '--function-name', operations['lambda_name'])
    if (function['State'], function['Runtime'], function['Role']) != (
            'Active', 'python3.12', f'arn:aws:iam::{ACCOUNT}:role/LabRole'):
        raise ValueError('La Lambda no esta activa con el runtime y LabRole esperados')
    return {'checked_at': current.isoformat(), 'since': since.isoformat(), 'environment': 'prod',
            'metrics': metrics, 'http_logs_by_service': dict(counts),
            'alarms': {name: alarm['StateValue'] for name, alarm in alarms.items()},
            'dashboard': operations['dashboard_name'], 'lambda': operations['lambda_name'],
            'scope': 'Lectura de telemetria/configuracion; no demuestra disparo de umbrales ni entrega SNS.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=int, default=15)
    args = parser.parse_args()
    destination = ROOT / 'reports/observability.json'
    destination.unlink(missing_ok=True)
    try:
        evidence = verify(args.minutes)
        destination.parent.mkdir(exist_ok=True)
        destination.write_text(json.dumps(evidence, indent=2) + '\n')
        print('Telemetria y configuracion comprobadas; evidencia en reports/observability.json')
        return 0
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        print(f'Validacion incompleta: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
