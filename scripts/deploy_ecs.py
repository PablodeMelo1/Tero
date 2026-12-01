"""Deploy a verified release to existing Academy infrastructure and test over SSM."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from ecs_release import write_inputs
from manifest import load_manifest, validate

ACCOUNT = '975050188085'
REGION = 'us-east-1'
SERVICES = {'admin': 'admin', 'catalog': 'catalog', 'cart': 'carts',
            'checkout': 'checkout', 'orders': 'orders', 'ui': 'ui'}
ROOT = Path(__file__).resolve().parents[1]
SERVICE_ADDRESS = 'module.application[0].aws_ecs_service.app'
TASK_ADDRESS = 'module.application[0].aws_ecs_task_definition.app'


def identity(outputs, environment):
    values = {key: item['value'] for key, item in outputs.items()}
    if (values['account_id'], values['region'], values['environment'], values['cluster_name']) != (
            ACCOUNT, REGION, environment, 'tero-' + environment):
        raise ValueError('El estado no pertenece a la cuenta, region y ambiente esperados')
    for key, pattern in (('instance_id', r'i-[0-9a-f]{17}'), ('data_volume_id', r'vol-[0-9a-f]{17}')):
        if not isinstance(values.get(key), str) or not re.fullmatch(pattern, values[key]):
            raise ValueError('El ambiente necesita host y disco existentes: ' + key)
    if values.get('application', {}).get('service_name') != 'tero-' + environment:
        raise ValueError('Crear y validar la aplicacion antes de habilitar su CD')
    return values


def check_plan(plan, manifest, environment):
    """CD only updates the existing service and registers retained task revisions."""
    changes = []
    for resource in plan['resource_changes']:
        actions = resource['change']['actions']
        if actions == ['no-op'] or (resource['mode'] == 'data' and actions == ['read']):
            continue
        address = resource['address']
        if address == SERVICE_ADDRESS and actions == ['update']:
            after = resource['change']['after']
            if (after['name'], after['launch_type'], after['desired_count'],
                    after['deployment_minimum_healthy_percent'], after['deployment_maximum_percent']) != (
                    'tero-' + environment, 'EC2', 1, 0, 100):
                raise ValueError('El plan cambia la identidad o capacidad del servicio')
        elif address == TASK_ADDRESS and actions in (['create', 'delete'], ['delete', 'create'], ['update']):
            after = resource['change']['after']
            if after['family'] != 'tero-' + environment or after['skip_destroy'] is not True:
                raise ValueError('La revision debe conservar familia e historial')
            containers = {c['name']: c for c in json.loads(after['container_definitions'])}
            if set(containers) != set(SERVICES.values()) | {'db', 'redis'}:
                raise ValueError('La tarea debe contener los ocho contenedores esperados')
            for service, name in SERVICES.items():
                if containers[name]['image'] != manifest['images'][service]:
                    raise ValueError('La tarea no contiene los digests de la release')
            if {(v['name'], v['host_path']) for v in after['volume']} != {
                    ('postgres', '/srv/tero/postgres'), ('redis', '/srv/tero/redis')}:
                raise ValueError('El plan cambia los paths de datos persistentes')
        else:
            raise ValueError('CD rechaza cambios de infraestructura o destrucciones: ' + address)
        changes.append({'address': address, 'actions': actions})
    return changes


def service_ready(response, expected_arn, environment):
    if response.get('failures') or len(response.get('services', [])) != 1:
        raise ValueError('ECS no devolvio el servicio esperado')
    service = response['services'][0]
    deployments = service['deployments']
    return (service['serviceName'] == 'tero-' + environment and service['status'] == 'ACTIVE'
            and service['taskDefinition'] == expected_arn and service['desiredCount'] == 1
            and service['runningCount'] == 1 and service['pendingCount'] == 0
            and len(deployments) == 1 and deployments[0]['rolloutState'] == 'COMPLETED'
            and deployments[0]['taskDefinition'] == expected_arn)


def check_service(response, expected_arn, environment):
    if not service_ready(response, expected_arn, environment):
        raise ValueError('La release no esta estable; comprobar fallos o rollback del circuit breaker')


def check_tasks(response, expected_arn, instance_arn, manifest):
    if response.get('failures') or len(response.get('tasks', [])) != 1:
        raise ValueError('Se esperaba exactamente una tarea del servicio')
    task = response['tasks'][0]
    containers = {c['name']: c for c in task['containers']}
    if (task['taskDefinitionArn'] != expected_arn or task['containerInstanceArn'] != instance_arn
            or task['lastStatus'] != 'RUNNING' or task['healthStatus'] != 'HEALTHY'
            or len(task['containers']) != 8 or set(containers) != set(SERVICES.values()) | {'db', 'redis'}
            or any(c['lastStatus'] != 'RUNNING' or c.get('healthStatus') != 'HEALTHY'
                   for c in containers.values())):
        raise ValueError('La tarea o sus ocho contenedores no estan sanos en el host esperado')
    for service, name in SERVICES.items():
        if containers[name]['image'] != manifest['images'][service]:
            raise ValueError('ECS esta ejecutando otra imagen: ' + name)
    return [{'name': c['name'], 'status': c['lastStatus'], 'health': c['healthStatus']}
            for c in containers.values()]


class Deployment:
    def __init__(self, environment, root=ROOT):
        self.environment = environment
        self.root = root
        self.reports = root / 'reports'
        self.reports.mkdir(exist_ok=True)
        self.tf_env = dict(os.environ, TF_WORKSPACE='default',
                           TF_DATA_DIR=str(root / 'infra/.terraform' / environment))

    def run(self, command, *, input=None, report=None):
        result = subprocess.run(command, cwd=self.root, env=self.tf_env, input=input,
                                capture_output=True, text=True, check=False)
        if report:
            (self.reports / report).write_text(result.stdout + result.stderr)
        if result.returncode:
            # CLI errors retain the cause (including Academy revocation); never print env.
            raise RuntimeError(f'{command[0]} fallo ({result.returncode}): {result.stderr[-3000:]}')
        return result.stdout

    def aws(self, *arguments):
        return json.loads(self.run(['aws', *arguments, '--region', REGION,
                                    '--output', 'json', '--no-cli-pager']))

    def terraform(self, action, **kwargs):
        return self.run(['bash', 'scripts/terraform.sh', self.environment, action], **kwargs)

    def outputs(self):
        return identity(json.loads(self.terraform('output')), self.environment)

    def wait_service(self, cluster, expected_arn):
        # The CLI services-stable waiter only checks deployment/task counts;
        # one running task can still belong to an IN_PROGRESS rollout.
        for attempt in range(61):
            response = self.aws('ecs', 'describe-services', '--cluster', cluster,
                                '--services', 'tero-' + self.environment)
            (self.reports / 'ecs-service.json').write_text(json.dumps({
                'expected_task_definition': expected_arn, 'response': response,
            }, indent=2) + '\n')
            if service_ready(response, expected_arn, self.environment):
                return
            service = response['services'][0]
            terminal = (service['serviceName'] != 'tero-' + self.environment
                        or service['status'] != 'ACTIVE'
                        or service['taskDefinition'] != expected_arn
                        or service['desiredCount'] != 1
                        or any(d.get('taskDefinition') == expected_arn
                               and d.get('rolloutState') == 'FAILED'
                               for d in service['deployments']))
            if terminal:
                raise ValueError('ECS rechazo la release o cambio de revision; '
                                 'consultar reports/ecs-service.json')
            if attempt == 60:
                raise RuntimeError('Timeout esperando la revision ECS COMPLETED; '
                                   'consultar reports/ecs-service.json')
            if attempt == 0:
                print('Esperando la revision ECS COMPLETED; estado en reports/ecs-service.json',
                      flush=True)
            time.sleep(10)

    def wait_online(self, instance):
        for _ in range(60):
            info = self.aws('ssm', 'describe-instance-information', '--filters',
                            json.dumps([{'Key': 'InstanceIds', 'Values': [instance]}]))
            if any(i['InstanceId'] == instance and i['PingStatus'] == 'Online'
                   for i in info['InstanceInformationList']):
                return
            time.sleep(5)
        raise RuntimeError('El host no se registro Online en SSM')

    def check_mount(self, values):
        # Fixed read-only command. Only the validated hexadecimal EBS ID is interpolated.
        if not re.fullmatch(r'vol-[0-9a-f]{17}', values['data_volume_id']):
            raise ValueError('ID de volumen invalido para la comprobacion SSM')
        serial = values['data_volume_id'].replace('-', '')
        command = ("set -eu; test \"$(findmnt -n -o FSTYPE /srv/tero)\" = xfs; "
                   "device=$(findmnt -n -o SOURCE /srv/tero); "
                   f'test "$(lsblk -dn -o SERIAL "$device" | tr -d "[:space:]")" = {serial}; '
                   'findmnt /srv/tero')
        sent = self.aws('ssm', 'send-command', '--instance-ids', values['instance_id'],
                        '--document-name', 'AWS-RunShellScript', '--timeout-seconds', '120',
                        '--parameters', json.dumps({'commands': [command]}))
        command_id = sent['Command']['CommandId']
        for _ in range(60):
            try:
                result = self.aws('ssm', 'get-command-invocation', '--command-id', command_id,
                                  '--instance-id', values['instance_id'])
            except RuntimeError as error:
                if 'InvocationDoesNotExist' not in str(error):
                    raise
                time.sleep(2)
                continue
            if result['Status'] == 'Success' and result['ResponseCode'] == 0:
                (self.reports / 'mount.log').write_text(result['StandardOutputContent'])
                return
            if result['Status'] not in ('Pending', 'InProgress', 'Delayed'):
                raise RuntimeError('El montaje persistente no se verifico: ' + result['Status'])
            time.sleep(2)
        raise RuntimeError('Timeout al comprobar el montaje de datos')

    @contextmanager
    def tunnels(self, instance):
        processes = []
        try:
            for remote, local in ((8080, 18080), (8081, 18081)):
                with (self.reports / f'ssm-{local}.log').open('w') as log:
                    process = subprocess.Popen([
                        'aws', 'ssm', 'start-session', '--target', instance, '--region', REGION,
                        '--document-name', 'AWS-StartPortForwardingSession', '--parameters',
                        json.dumps({'portNumber': [str(remote)], 'localPortNumber': [str(local)]})],
                        cwd=self.root, env=self.tf_env, stdout=log, stderr=log, start_new_session=True)
                processes.append(process)
            for port in (18080, 18081):
                for _ in range(60):
                    if any(p.poll() is not None for p in processes):
                        raise RuntimeError('El tunel SSM termino antes de las pruebas')
                    try:
                        with urlopen(f'http://127.0.0.1:{port}/health', timeout=3) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        pass
                    time.sleep(3)
                else:
                    raise RuntimeError('Timeout esperando el tunel y la aplicacion')
            yield
        finally:
            for process in processes:
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                            process.wait(timeout=5)
                    except ProcessLookupError:
                        pass  # The session may have exited between poll and killpg.

    def deploy(self, manifest_path, commit):
        manifest = load_manifest(manifest_path, self.root)
        validate(manifest, commit)
        if self.aws('sts', 'get-caller-identity')['Account'] != ACCOUNT:
            raise ValueError('La sesion AWS pertenece a otra cuenta')
        write_inputs(manifest, commit, self.environment, self.root)
        backend = self.root / 'infra/backends' / (self.environment + '.hcl')
        if not backend.exists():
            backend.write_text(backend.with_suffix('.hcl.example').read_text())
        self.terraform('init', report='terraform-init.log')
        values = self.outputs()
        self.terraform('plan', report='terraform-plan.log')
        plan = json.loads(self.run(['terraform', '-chdir=infra', 'show', '-json',
                                    'plans/' + self.environment + '.tfplan']))
        changes = check_plan(plan, manifest, self.environment)
        evidence = {'environment': self.environment, 'commit': commit,
                    'instance_id': values['instance_id'], 'changes': changes, 'status': 'prepared'}
        evidence_path = self.reports / 'deployment.json'
        evidence_path.write_text(json.dumps(evidence, indent=2) + '\n')
        # Mark before start: cleanup also covers a partially successful start command.
        (self.root / '.ecs-operation.json').write_text(json.dumps({
            'environment': self.environment, 'instance_id': values['instance_id']}))
        self.run(['bash', 'scripts/lab-power.sh', self.environment, 'start'], report='power-start.log')
        self.wait_online(values['instance_id'])
        self.check_mount(values)
        self.terraform('apply', input=self.environment + '\n', report='terraform-apply.log')
        after = self.outputs()
        expected_arn = after['application']['task_definition_arn']
        if after['application']['commit'] != commit or after['instance_id'] != values['instance_id']:
            raise ValueError('Los outputs cambiaron de release o de host')
        self.wait_service(values['cluster_name'], expected_arn)
        task_arns = self.aws('ecs', 'list-tasks', '--cluster', values['cluster_name'],
                             '--service-name', 'tero-' + self.environment)['taskArns']
        if len(task_arns) != 1:
            raise ValueError('Se esperaba exactamente una tarea en ECS')
        task_response = self.aws('ecs', 'describe-tasks', '--cluster', values['cluster_name'],
                                 '--tasks', task_arns[0])
        instance_arn = task_response['tasks'][0]['containerInstanceArn']
        hosts = self.aws('ecs', 'describe-container-instances', '--cluster', values['cluster_name'],
                         '--container-instances', instance_arn)
        if (hosts.get('failures') or len(hosts['containerInstances']) != 1
                or hosts['containerInstances'][0]['ec2InstanceId'] != values['instance_id']):
            raise ValueError('La tarea fue colocada en otro host')
        evidence['containers'] = check_tasks(task_response, expected_arn, instance_arn, manifest)
        with self.tunnels(values['instance_id']):
            self.run(['python3', 'scripts/smoke.py', 'http://127.0.0.1:18080',
                      'http://127.0.0.1:18081'], report='smoke.log')
            if self.environment == 'test':
                self.run(['python3', 'scripts/e2e.py', 'http://127.0.0.1:18080'], report='e2e.log')
                for name, port in (('ui', 18080), ('admin', 18081)):
                    self.run(['bash', 'scripts/zap.sh', f'http://127.0.0.1:{port}',
                              str(self.reports), name], report='dast-' + name + '.log')
        evidence.update(status='validated', task_definition_arn=expected_arn)
        evidence_path.write_text(json.dumps(evidence, indent=2) + '\n')
        print(f'Release {commit} validada en ECS {self.environment}')

    def cleanup(self):
        marker = self.root / '.ecs-operation.json'
        if not marker.exists():
            print('No se intento encender un host; no hay capacidad que detener')
            return
        operation = json.loads(marker.read_text())
        values = self.outputs()
        if operation != {'environment': self.environment, 'instance_id': values['instance_id']}:
            raise ValueError('El marcador de apagado no coincide con el host del estado')
        description = self.aws('ec2', 'describe-instances', '--instance-ids', values['instance_id'])
        if description['Reservations'][0]['Instances'][0]['State']['Name'] == 'pending':
            self.run(['aws', 'ec2', 'wait', 'instance-running', '--instance-ids',
                      values['instance_id'], '--region', REGION])
        self.run(['bash', 'scripts/lab-power.sh', self.environment, 'stop'], report='power-stop.log')
        (self.reports / 'shutdown.json').write_text(json.dumps({
            'environment': self.environment, 'instance_id': values['instance_id'], 'state': 'stopped'},
            indent=2) + '\n')
        marker.unlink()
        print('Host detenido; los discos conservados siguen facturandose')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('deploy', 'cleanup'))
    parser.add_argument('environment', choices=('dev', 'test', 'prod'))
    parser.add_argument('--manifest', type=Path, default=Path('manifest.json'))
    parser.add_argument('--commit')
    args = parser.parse_args()
    deployment = Deployment(args.environment)
    if args.action == 'deploy':
        deployment.deploy(args.manifest, args.commit or '')
    else:
        deployment.cleanup()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, RuntimeError) as error:
        sys.exit(str(error))
