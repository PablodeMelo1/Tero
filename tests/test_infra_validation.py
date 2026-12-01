"""Check validation orchestration in a sandbox without downloading providers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InfrastructureValidationTests(unittest.TestCase):
    def test_module_reuses_root_provider_and_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            (root / 'infra/modules/ecs-host').mkdir(parents=True)
            (root / 'infra/modules/ecs-app').mkdir(parents=True)
            (root / 'infra/modules/observability').mkdir(parents=True)
            (root / 'bin').mkdir()
            shutil.copy(ROOT / 'scripts/validate-infra.sh', root / 'scripts/validate-infra.sh')
            binary = root / 'bin/terraform'
            binary.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
with pathlib.Path('calls.jsonl').open('a') as log:
    log.write(json.dumps({'args': args, 'workspace': os.environ.get('TF_WORKSPACE'),
                          'data_dir': os.environ.get('TF_DATA_DIR')}) + '\\n')
if args[:2] == ['-chdir=infra', 'init']:
    provider = pathlib.Path('infra/.terraform/providers')
    provider.mkdir(parents=True)
    (provider / 'verified-provider').write_text('one-installed-copy')
    pathlib.Path('infra/.terraform.lock.hcl').write_text('verified-lock')
elif args[0].startswith('-chdir=infra/modules/') and args[1] == 'init':
    module = pathlib.Path(args[0].removeprefix('-chdir='))
    mirror = next((a.removeprefix('-plugin-dir=') for a in args if a.startswith('-plugin-dir=')), None)
    if mirror is None or pathlib.Path(mirror).resolve() != pathlib.Path('infra/.terraform/providers').resolve():
        sys.exit('Module would download another provider')
    if (module / '.terraform.lock.hcl').read_text() != 'verified-lock':
        sys.exit('Module must use the root provider selection and checksums')
    dest = module / '.terraform'
    dest.mkdir()
    (dest / 'providers').symlink_to(pathlib.Path(mirror), target_is_directory=True)
''')
            binary.chmod(0o755)
            env = dict(os.environ, PATH=str(root / 'bin') + ':' + os.environ['PATH'],
                       TF_DATA_DIR='/unexpected/backend', TF_WORKSPACE='prod')
            result = subprocess.run(['bash', str(root / 'scripts/validate-infra.sh')],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = [json.loads(line) for line in (root / 'calls.jsonl').read_text().splitlines()]
            self.assertTrue(all(c['data_dir'] is None and c['workspace'] == 'default' for c in calls))
            self.assertEqual(sum(c['args'][-1] == 'test' for c in calls), 4)
            self.assertTrue((root / 'infra/modules/ecs-host/.terraform/providers').is_symlink())
            self.assertTrue((root / 'infra/modules/ecs-app/.terraform/providers').is_symlink())
            self.assertEqual(len(list(root.rglob('verified-provider'))), 1)


if __name__ == '__main__':
    unittest.main()
