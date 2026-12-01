"""Verify download policy and signature gating without network or installation."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FINGERPRINT = '7959637124CE093AD501D47A2C4D4AFF6F6757EE'
FAKE_TOOL = '''#!/usr/bin/env python3
import json, os, pathlib, sys
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with pathlib.Path(os.environ['CALL_LOG']).open('a') as log:
    log.write(json.dumps([tool, args]) + '\\n')
if tool == 'curl':
    for option in ('--proto', '--proto-redir'):
        if args[args.index(option) + 1] != '=https':
            sys.exit(21)
    pathlib.Path(args[args.index('-o') + 1]).write_text('download fixture')
elif tool == 'gpg':
    if '--with-colons' in args:
        print('fpr:::::::::' + os.environ['KEY_FINGERPRINT'] + ':')
    elif '--verify' in args:
        sys.exit(int(os.environ['SIGNATURE_STATUS']))
elif tool == 'session-manager-plugin':
    print('1.2.896.0')
'''


class InstallerTests(unittest.TestCase):
    def run_installer(self, signature_status=0, fingerprint=FINGERPRINT):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for folder in ('scripts', '.ci', 'bin'):
            (root / folder).mkdir()
        shutil.copy(ROOT / 'scripts/install-ssm-plugin.sh', root / 'scripts')
        for name in ('curl', 'gpg', 'sudo', 'session-manager-plugin'):
            binary = root / 'bin' / name
            binary.write_text(FAKE_TOOL)
            binary.chmod(0o755)
        log = root / 'calls.jsonl'
        env = dict(os.environ, PATH=str(root / 'bin') + ':' + os.environ['PATH'],
                   CALL_LOG=str(log), SIGNATURE_STATUS=str(signature_status),
                   KEY_FINGERPRINT=fingerprint)
        result = subprocess.run(['bash', 'scripts/install-ssm-plugin.sh'], cwd=root,
                                env=env, capture_output=True, text=True, timeout=10)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        downloads = [args for tool, args in calls if tool == 'curl']
        self.assertEqual(len(downloads), 2)
        self.assertTrue(all('https://s3.amazonaws.com/session-manager-downloads/plugin/1.2.896.0/'
                            in ' '.join(args) for args in downloads))
        for args in downloads:
            self.assertFalse(Path(args[args.index('-o') + 1]).parent.exists())
        return result, calls

    def test_https_only_downloads_and_signature_verified_before_installation(self):
        result, calls = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stderr)
        verified = next(i for i, (tool, args) in enumerate(calls)
                        if tool == 'gpg' and '--verify' in args)
        installed = next(i for i, (tool, _) in enumerate(calls) if tool == 'sudo')
        self.assertLess(verified, installed)

    def test_bad_signature_blocks_installation_and_cleans_downloads(self):
        result, calls = self.run_installer(signature_status=13)
        self.assertEqual(result.returncode, 13)
        self.assertFalse(any(tool == 'sudo' for tool, _ in calls))

    def test_unexpected_key_blocks_verification_and_installation(self):
        result, calls = self.run_installer(fingerprint='A' * 40)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(any(tool == 'sudo' or '--verify' in args for tool, args in calls))


if __name__ == '__main__':
    unittest.main()
