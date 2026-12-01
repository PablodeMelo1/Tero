"""Create missing ECS secrets without overwriting passwords or printing values."""
import argparse
import json
import re
import secrets
import subprocess
import sys
import tempfile


def aws(arguments, region, payload=None):
    command = ['aws', *arguments, '--region', region, '--output', 'json', '--no-cli-pager']
    if payload is None:
        return subprocess.run(command, capture_output=True, text=True, check=False)
    # AWS CLI's documented file input avoids the stdin parsing failure in CloudShell.
    # The context creates a private 0600 file and removes it after return/error.
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                     prefix='tero-ecs-secret-', suffix='.json') as source:
        json.dump(payload, source)
        source.flush()
        command[command.index('--cli-input-json') + 1] = 'file://' + source.name
        return subprocess.run(command, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, check=False)


def error_detail(result, secret_values=()):
    """Retain the AWS/CLI failure reason while removing generated secret values."""
    message = (result.stderr or '').strip()
    for value in secret_values:
        if value:
            message = message.replace(value, '[REDACTADO]')
    message = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', message)
    return message[:2000] or 'AWS CLI no devolvio detalle del error'


def ensure(environment, account_id, region, invoke=aws):
    if environment not in ('dev', 'test', 'prod') or not re.fullmatch(r'[0-9]{12}', account_id):
        raise ValueError('Ambiente o cuenta invalidos')
    if region not in ('us-east-1', 'us-west-2'):
        raise ValueError('Region fuera del alcance Academy')
    identity = invoke(['sts', 'get-caller-identity'], region)
    if identity.returncode:
        raise ValueError(f'No se pudo consultar la identidad AWS; no se crearon secretos.\n{error_detail(identity)}')
    if json.loads(identity.stdout)['Account'] != account_id:
        raise ValueError('La identidad AWS no coincide con la cuenta esperada; no se crearon secretos')

    # Inspect every parameter before creating any; never silently rotate a database password.
    missing = []
    for suffix in ('db-password', 'admin-password', 'admin-jwt-secret'):
        name = f'/tero/{environment}/{suffix}'
        result = invoke(['ssm', 'get-parameter', '--name', name], region)
        if result.returncode == 0:
            parameter = json.loads(result.stdout)['Parameter']
            if parameter['Type'] != 'SecureString':
                raise ValueError(f'{name} existe y no es SecureString; no se modifico')
            print(f'Conservado: {name}')
        elif '(ParameterNotFound)' in result.stderr:
            missing.append(name)
        else:
            raise ValueError(f'No se pudo consultar {name}; no se crearon secretos.\n{error_detail(result)}')

    for name in missing:
        payload = {
            'Name': name, 'Type': 'SecureString', 'Tier': 'Standard',
            'Value': secrets.token_urlsafe(48),
            'Tags': [{'Key': 'Project', 'Value': 'Tero'},
                     {'Key': 'Environment', 'Value': environment}],
        }
        # aws() supplies a private JSON file; the value never appears in argv/history.
        result = invoke(['ssm', 'put-parameter', '--cli-input-json', ''], region, payload)
        if result.returncode:
            detail = error_detail(result, (payload['Value'],))
            raise ValueError(f'No se pudo crear {name}; no se sobrescribio ningun parametro. Reejecutar conserva los ya creados.\n{detail}')
        print(f'Creado: {name}')
    print('Valores conservados en Parameter Store. No compartir sus valores en el chat.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment', choices=('dev', 'test', 'prod'))
    parser.add_argument('--account-id', required=True)
    parser.add_argument('--region', default='us-east-1')
    args = parser.parse_args()
    ensure(args.environment, args.account_id, args.region)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
