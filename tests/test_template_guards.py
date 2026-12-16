"""Controller-only negative checks: no guest task is permitted to run."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
ANSIBLE = shutil.which('ansible-playbook')


@unittest.skipUnless(ANSIBLE, 'Optional Ansible controller not installed')
class TemplateGuestGuardTests(unittest.TestCase):
    def reject(self, variables=None, extra=()):
        command = [ANSIBLE, '-i', str(ROOT / 'tests/template-guard-inventory.ini'),
                   'playbooks/template-guest.yml']
        if variables:
            command += ['-e', json.dumps(variables)]
        command += list(extra)
        result = subprocess.run(command, cwd=ROOT, env=dict(os.environ, ANSIBLE_NOCOLOR='1'),
                                text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn('Require explicit builder selection', result.stdout)
        self.assertIn('Select one disposable builder', result.stdout)
        self.assertNotIn('TASK [Gather guest identity', result.stdout)

    def test_default_is_disabled(self):
        self.reject()

    def test_mode_does_not_imply_permission(self):
        self.reject({'template_mode': 'prepare'})

    def test_multi_host_run_is_rejected(self):
        self.reject({'template_mode': 'prepare', 'template_allow_guest_changes': True,
                     'template_confirmation': 'PREPARE-lab-template-builder',
                     'template_expected_machine_id': '1' * 32})

    def test_check_mode_cannot_authorize_sealing(self):
        self.reject({'template_mode': 'seal', 'template_allow_guest_changes': True,
                     'template_confirmation': 'SEAL-lab-template-builder',
                     'template_expected_machine_id': '1' * 32},
                    ['--limit', 'lab-template-builder', '--check'])

    def test_wrong_confirmation_is_rejected(self):
        self.reject({'template_mode': 'seal', 'template_allow_guest_changes': True,
                     'template_confirmation': 'SEAL-some-other-builder',
                     'template_expected_machine_id': '1' * 32},
                    ['--limit', 'lab-template-builder'])

    def test_missing_expected_identity_is_rejected(self):
        self.reject({'template_mode': 'prepare', 'template_allow_guest_changes': True,
                     'template_confirmation': 'PREPARE-lab-template-builder'},
                    ['--limit', 'lab-template-builder'])


if __name__ == '__main__':
    unittest.main()
