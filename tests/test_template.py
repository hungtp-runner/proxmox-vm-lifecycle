import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm_lifecycle.client import LifecycleError
from vm_lifecycle.template import main, template_plan, validate_manifest, verify_clones, verify_image


ROOT = Path(__file__).resolve().parents[1]


def manifest():
    return json.loads((ROOT / 'examples/template.json').read_text())


def evidence():
    return {
        'template_machine_id': '1' * 32,
        'template_ssh_fingerprints': ['SHA256:' + 'A' * 43],
        'clones': [
            {'name': 'lab-a', 'machine_id': '2' * 32, 'ssh_fingerprints': ['SHA256:' + 'B' * 43],
             'cloud_init_done': True, 'agent_active': True, 'ssh_key_login': True},
            {'name': 'lab-b', 'machine_id': '3' * 32, 'ssh_fingerprints': ['SHA256:' + 'C' * 43],
             'cloud_init_done': True, 'agent_active': True, 'ssh_key_login': True},
        ],
    }


class TemplateTests(unittest.TestCase):
    def test_selected_profile_is_ubuntu_2604(self):
        self.assertEqual(manifest()['os'], 'ubuntu-26.04')
        self.assertEqual(template_plan(manifest())['os'], 'ubuntu-26.04')

    def test_plan_has_no_process_or_network_side_effects(self):
        with patch('subprocess.run', side_effect=AssertionError('process forbidden')), \
                patch('socket.create_connection', side_effect=AssertionError('network forbidden')):
            result = template_plan(manifest())
        self.assertEqual(result['lifecycle_template_vmid'], 9000)
        self.assertFalse(result['image_bytes_verified'])
        self.assertIn('manually-shutdown-and-convert', result['steps'])

    def test_template_matches_lifecycle_create_example(self):
        create = json.loads((ROOT / 'examples/create.json').read_text())
        self.assertEqual(manifest()['vmid'], create['template_vmid'])
        self.assertEqual(manifest()['cloud_user'], create['cloud_user'])

    def test_manifest_rejects_missing_unknown_and_secret_fields(self):
        for change in ({'token': 'never-print-this'}, {'unknown': True}):
            with self.subTest(change=change), self.assertRaises(LifecycleError):
                validate_manifest(dict(manifest(), **change))
        spec = manifest(); del spec['image_sha256']
        with self.assertRaises(LifecycleError):
            validate_manifest(spec)

    def test_manifest_rejects_invalid_identity_and_profile(self):
        for field, value in [('vmid', True), ('vmid', 1), ('name', '../bad'), ('node', ''),
                             ('os', 'rocky-9'), ('os', 'ubuntu-24.04'),
                             ('cloud_user', 'root'), ('cloud_user', 'a' * 33),
                             ('image_sha256', 'latest')]:
            with self.subTest(field=field, value=value), self.assertRaises(LifecycleError):
                validate_manifest(dict(manifest(), **{field: value}))

    def test_image_hash_reads_actual_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / 'image.qcow2'
            image.write_bytes(b'synthetic-cloud-image\n')
            self.assertTrue(verify_image(manifest(), image)['image_bytes_verified'])
            image.write_bytes(b'tampered')
            with self.assertRaises(LifecycleError):
                verify_image(manifest(), image)

    def test_empty_missing_and_linked_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / 'image'
            image.touch()
            alias = Path(folder) / 'alias'; alias.symlink_to(image)
            for path in (image, alias, Path(folder) / 'missing', Path(folder)):
                with self.subTest(path=path), self.assertRaises((LifecycleError, OSError)):
                    verify_image(manifest(), path)

    def test_hashing_is_streamed(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / 'large'; payload = b'x' * (2 * 1024 * 1024 + 1)
            image.write_bytes(payload)
            spec = dict(manifest(), image_sha256=hashlib.sha256(payload).hexdigest())
            self.assertEqual(verify_image(spec, image)['bytes'], len(payload))

    def test_two_independent_clones_are_accepted_as_records_not_attestation(self):
        result = verify_clones(evidence())
        self.assertEqual(result['clones_checked'], 2)
        self.assertIn('does not contact', result['note'])

    def test_shared_machine_ids_are_rejected(self):
        for identity in ('1' * 32, '2' * 32):
            data = evidence(); data['clones'][1]['machine_id'] = identity
            with self.subTest(identity=identity), self.assertRaises(LifecycleError):
                verify_clones(data)

    def test_shared_host_keys_are_rejected_even_across_different_key_positions(self):
        for fingerprint in ('A', 'B'):
            data = evidence()
            data['clones'][1]['ssh_fingerprints'].append('SHA256:' + fingerprint * 43)
            with self.subTest(fingerprint=fingerprint), self.assertRaises(LifecycleError):
                verify_clones(data)

    def test_unready_or_nonboolean_clone_flags_are_rejected(self):
        for field in ('cloud_init_done', 'agent_active', 'ssh_key_login'):
            for value in (False, 'true', 1, None):
                data = evidence(); data['clones'][0][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(LifecycleError):
                    verify_clones(data)

    def test_invalid_or_incomplete_clone_records_are_rejected(self):
        records = []
        data = evidence(); data['clones'] = data['clones'][:1]; records.append(data)
        data = evidence(); data['clones'][0]['machine_id'] = '0' * 32; records.append(data)
        data = evidence(); data['clones'][0]['ssh_fingerprints'] = []; records.append(data)
        data = evidence(); data['clones'][1]['name'] = 'lab-a'; records.append(data)
        data = evidence(); del data['clones'][0]['agent_active']; records.append(data)
        data = evidence(); data['clones'][0]['password'] = 'no'; records.append(data)
        for data in records:
            with self.subTest(data=data), self.assertRaises(LifecycleError):
                verify_clones(data)

    def test_cli_error_is_sanitized(self):
        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / 'spec.json'
            spec.write_text(json.dumps(dict(manifest(), token='SENSITIVE')))
            output = io.StringIO()
            with contextlib.redirect_stderr(output):
                self.assertEqual(main(['plan', '--spec', str(spec)]), 1)
            self.assertNotIn('SENSITIVE', output.getvalue())

    def test_example_cli_runs_without_proxmox_credentials(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(['plan', '--spec', str(ROOT / 'examples/template.json')]), 0)
        self.assertEqual(json.loads(output.getvalue())['mode'], 'offline')


if __name__ == '__main__':
    unittest.main()
