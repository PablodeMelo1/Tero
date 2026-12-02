"""Validate Sonar response shapes and keep remote content inside the report."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('sonar_gate', ROOT / 'scripts/sonar_gate.py')
sonar_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sonar_gate)


class SonarMeasuresTests(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / '.ci/policy.json').read_text())['quality']

    @staticmethod
    def measures(values):
        return [{'metric': metric, 'periods': [{'index': 1, 'value': str(value)}]}
                for metric, value in values.items()]

    def test_issue_only_response_without_new_lines(self):
        # Actual response from PR #30: documentation and Prod configuration.
        sonar_gate.enforce(self.measures({'new_bugs': 0, 'new_vulnerabilities': 0}), self.policy)

    def test_missing_or_failing_issue_counts_are_never_skipped(self):
        for lines in ({}, {'new_lines': 0}):
            for metric in ('new_bugs', 'new_vulnerabilities'):
                with self.subTest(lines=lines, metric=metric):
                    values = {**lines, 'new_bugs': 0, 'new_vulnerabilities': 0}
                    values[metric] = 1
                    with self.assertRaises(AssertionError):
                        sonar_gate.enforce(self.measures(values), self.policy)
                    del values[metric]
                    with self.assertRaises(KeyError):
                        sonar_gate.enforce(self.measures(values), self.policy)

    def test_empty_and_partial_line_reports_fail(self):
        with self.assertRaises(KeyError):
            sonar_gate.enforce([], self.policy)
        for metric in ('new_lines_to_cover', 'new_coverage', 'new_duplicated_lines_density'):
            with self.subTest(metric=metric), self.assertRaises(KeyError):
                sonar_gate.enforce(self.measures({
                    'new_bugs': 0, 'new_vulnerabilities': 0, metric: 0,
                }), self.policy)
        with self.assertRaises(KeyError):
            sonar_gate.enforce(self.measures({
                'new_bugs': 0, 'new_vulnerabilities': 0, 'new_lines': 10,
            }), self.policy)

    def test_zero_lines_or_non_executable_new_lines_do_not_need_coverage(self):
        for values in (
            {'new_lines': 0, 'new_bugs': 0, 'new_vulnerabilities': 0},
            {'new_lines': 10, 'new_lines_to_cover': 0, 'new_duplicated_lines_density': 0,
             'new_bugs': 0, 'new_vulnerabilities': 0},
        ):
            with self.subTest(values=values):
                sonar_gate.enforce(self.measures(values), self.policy)


class SonarReportPathTests(unittest.TestCase):
    def test_remote_filename_and_path_are_only_report_content(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / 'project'
            (project / '.ci').mkdir(parents=True)
            (project / '.ci/policy.json').write_bytes((ROOT / '.ci/policy.json').read_bytes())
            original_cwd = Path.cwd()
            try:
                os.chdir(project)
                for filename in ('../outside.json', str(base / 'absolute.json')):
                    with self.subTest(filename=filename):
                        # Even an API-provided path and metric name cannot change
                        # which file main() opens for writing.
                        data = {'filename': filename, 'path': filename, 'component': {'measures': [
                            {'metric': 'new_lines', 'value': '10'},
                            {'metric': 'new_lines_to_cover', 'value': '10'},
                            {'metric': 'new_coverage', 'value': '85'},
                            {'metric': 'new_duplicated_lines_density', 'value': '0'},
                            {'metric': 'new_bugs', 'value': '0'},
                            {'metric': 'new_vulnerabilities', 'value': '0'},
                            {'metric': filename, 'value': '1'},
                        ]}}
                        response = io.BytesIO(json.dumps(data).encode())
                        env = {'SONAR_PROJECT_KEY': 'unit-test-project', 'SONAR_TOKEN': 'unit-test-token',
                               'PR_NUMBER': '26', 'BRANCH_NAME': 'feature/test'}
                        with patch.dict(os.environ, env), patch.object(sonar_gate, 'urlopen', return_value=response):
                            with contextlib.redirect_stdout(io.StringIO()):
                                sonar_gate.main()
                        report = project / 'reports/sonar-measures.json'
                        self.assertEqual(json.loads(report.read_text()), data)
                        self.assertFalse((base / 'outside.json').exists())
                        self.assertFalse((base / 'absolute.json').exists())
                        self.assertEqual(sorted(path.name for path in report.parent.iterdir()), ['sonar-measures.json'])
            finally:
                os.chdir(original_cwd)


if __name__ == '__main__':
    unittest.main()
