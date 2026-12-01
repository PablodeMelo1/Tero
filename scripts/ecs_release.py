"""Prepare Terraform inputs from a validated release without launching a process."""
import json

from manifest import validate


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


def write_inputs(manifest, commit, environment, root):
    result = prepare(manifest, commit, environment)
    destination = root / 'infra/environments' / f'{environment}.app.tfvars.json'
    # Invalid input cannot replace the previous release.
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result, indent=2) + '\n')
    temporary.replace(destination)
    return destination
