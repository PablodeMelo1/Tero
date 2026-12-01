"""Prepare environment-specific Terraform inputs from an immutable CI release."""
import argparse
import json
from pathlib import Path
import sys

from manifest import load_manifest, validate


def prepare(manifest, commit, environment):
    if environment not in ('dev', 'test', 'prod'):
        raise ValueError('Ambiente invalido')
    validate(manifest, commit)
    return {
        'enable_application': True,
        'application_environment': environment,
        'application_commit': commit,
        'application_images': manifest['images'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment', choices=('dev', 'test', 'prod'))
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    result = prepare(load_manifest(args.manifest, root), args.commit, args.environment)
    destination = root / 'infra/environments' / f'{args.environment}.app.tfvars.json'
    # Validate before opening the previous release; invalid input cannot replace it.
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result, indent=2) + '\n')
    temporary.replace(destination)
    print(f'Release {args.commit} preparada para {args.environment}: {destination}')
    print('Todavia no se aplicaron cambios en AWS. Revisar terraform plan.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
