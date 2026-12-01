"""Prepare environment-specific Terraform inputs from an immutable CI release."""
import argparse
from pathlib import Path
import sys

from ecs_release import write_inputs
from manifest import load_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment', choices=('dev', 'test', 'prod'))
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    destination = write_inputs(load_manifest(args.manifest, root), args.commit, args.environment, root)
    print(f'Release {args.commit} preparada para {args.environment}: {destination}')
    print('Todavia no se aplicaron cambios en AWS. Revisar terraform plan.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as error:
        sys.exit(str(error))
