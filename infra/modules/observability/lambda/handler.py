"""CloudWatch alarm action: validate, enrich and publish an operational notice."""
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from urllib.parse import quote

LOGGER = logging.getLogger('tero.alarms')
LOGGER.setLevel(logging.INFO)
_sns = None

RESPONSES = {
    'cpu': [
        'Confirmar que Prod esta encendido y revisar CPU ECS, trafico y logs por servicio.',
        'Revisar procesos por SSM y comparar con la release anterior; reducir carga controlada si corresponde.',
        'Si coincide con una release defectuosa, seguir el procedimiento de recuperacion; comprobar metricas y smoke.',
    ],
    'memory': [
        'Confirmar que Prod esta encendido y revisar memoria ECS y eventos OOM de la tarea.',
        'Consultar docker stats por SSM e identificar el contenedor; preservar PostgreSQL y Redis.',
        'Revisar limites o una posible fuga; no borrar volumenes. Comprobar metricas y smoke tras la intervencion.',
    ],
}


def build_notice(event):
    """Use an allowlist; raw reasons, configuration and extra payload are omitted."""
    account = os.environ['EXPECTED_ACCOUNT']
    region = os.environ['EXPECTED_REGION']
    environment = os.environ['TERO_ENVIRONMENT']
    names = json.loads(os.environ['ALARM_NAMES'])
    data = event.get('alarmData', {})
    name = data.get('alarmName')
    kind = next((key for key, value in names.items() if value == name), None)
    if (event.get('source') != 'aws.cloudwatch' or event.get('accountId') != account
            or event.get('region') != region or kind not in RESPONSES
            or event.get('alarmArn') != f'arn:aws:cloudwatch:{region}:{account}:alarm:{name}'):
        raise ValueError('alarm_identity_rejected')
    state = data.get('state', {})
    value = state.get('value')
    if value not in ('ALARM', 'OK'):
        raise ValueError('alarm_state_rejected')
    occurred = datetime.fromisoformat(state['timestamp'].replace('Z', '+00:00'))
    if occurred.tzinfo is None:
        raise ValueError('alarm_timestamp_requires_timezone')
    timestamp = occurred.astimezone(timezone.utc).isoformat()
    incident_id = hashlib.sha256(f'{name}|{timestamp}|{value}'.encode()).hexdigest()[:24]
    return {
        'event': 'alarm_notification', 'service': 'alarm-handler', 'environment': environment,
        'severity': 'ERROR' if value == 'ALARM' else 'INFO',
        'incident_id': incident_id, 'alarm': name, 'state': value,
        'occurred_at': timestamp,
        'dashboard': f'https://{region}.console.aws.amazon.com/cloudwatch/home?region={region}#dashboards:name={quote(os.environ["DASHBOARD_NAME"], safe="")}',
        'runbook': f'https://github.com/PablodeMelo1/Tero/blob/main/docs/observability.md#{kind}',
        'response': RESPONSES[kind] if value == 'ALARM' else [
            'La alarma volvio a OK. Verificar datos recientes y smoke: la ausencia de datos por apagado tambien se trata como no incidente.',
        ],
    }


def sns_client():
    global _sns
    if _sns is None:
        import boto3
        from botocore.config import Config
        _sns = boto3.client('sns', region_name=os.environ['EXPECTED_REGION'], config=Config(
            connect_timeout=3, read_timeout=5, retries={'mode': 'standard', 'total_max_attempts': 2},
        ))
    return _sns


def lambda_handler(event, _context):
    try:
        notice = build_notice(event)
        sns_client().publish(
            TopicArn=os.environ['TOPIC_ARN'],
            Subject=f'Tero {notice["environment"]}: {notice["alarm"]} {notice["state"]}',
            Message=json.dumps(notice, ensure_ascii=False),
        )
    except Exception as error:
        # Lambda retries and finally sends the original AWS alarm event to SQS.
        # Never print the raw input or SDK exception, including in the traceback.
        LOGGER.error('alarm_delivery_failed', extra={
            'service': 'alarm-handler', 'severity': 'ERROR', 'error_type': type(error).__name__,
        })
        raise RuntimeError('alarm_delivery_failed') from None
    LOGGER.info('alarm_notification', extra=notice)
    return {'incident_id': notice['incident_id'], 'state': notice['state']}
