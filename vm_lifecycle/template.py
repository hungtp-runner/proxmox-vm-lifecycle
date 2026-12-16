"""Offline golden-template planning, image hashing and clone-evidence checks.

This module has no Proxmox client, process runner or network access.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from .client import LifecycleError
from .engine import integer


def label(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,61}[a-z0-9]|[a-z]', value):
        raise LifecycleError('Invalid lab identity')
    return value


def validate_manifest(spec):
    fields = {'vmid', 'name', 'node', 'os', 'image_sha256', 'cloud_user'}
    if not isinstance(spec, dict) or set(spec) != fields:
        raise LifecycleError('Template manifest requires exactly the documented fields')
    integer(spec['vmid'], 'template VMID', 100)
    for field in ('name', 'node', 'cloud_user'):
        label(spec[field])
    if spec['cloud_user'] == 'root' or len(spec['cloud_user']) > 32:
        raise LifecycleError('Use a non-root bootstrap account')
    if spec['os'] != 'ubuntu-26.04':
        raise LifecycleError('Only the Ubuntu 26.04 preparation profile is implemented')
    if not isinstance(spec['image_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', spec['image_sha256']):
        raise LifecycleError('A pinned SHA256 is required')
    return spec


def template_plan(spec):
    validate_manifest(spec)
    return {
        'vmid': spec['vmid'], 'name': spec['name'], 'node': spec['node'],
        'os': spec['os'],
        'mode': 'offline', 'image_bytes_verified': False,
        'steps': ['verify-image-sha256', 'manually-import-cloud-image',
                  'boot-isolated-builder', 'prepare-guest', 'review-before-sealing',
                  'seal-guest', 'manually-shutdown-and-convert', 'verify-two-clones'],
        'lifecycle_template_vmid': spec['vmid'],
        'cloud_user': spec['cloud_user'],
    }


def verify_image(spec, path):
    validate_manifest(spec)
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise LifecycleError('Image must be a regular file, not a symlink')
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
            size += len(block)
    if not size or digest.hexdigest() != spec['image_sha256']:
        raise LifecycleError('Image checksum mismatch or empty image')
    return {'image_bytes_verified': True, 'sha256': digest.hexdigest(), 'bytes': size}


def machine_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{32}', value) or value == '0' * 32:
        raise LifecycleError('Invalid machine ID')
    return value


def fingerprints(values):
    if (not isinstance(values, list) or not values
            or any(not isinstance(v, str) or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}', v) for v in values)
            or len(set(values)) != len(values)):
        raise LifecycleError('Require unique SHA256 SSH host-key fingerprints')
    return set(values)


def verify_clones(evidence):
    if not isinstance(evidence, dict) or set(evidence) != {'template_machine_id', 'template_ssh_fingerprints', 'clones'}:
        raise LifecycleError('Invalid clone evidence schema')
    seen_ids = {machine_id(evidence['template_machine_id'])}
    seen_keys = fingerprints(evidence['template_ssh_fingerprints'])
    seen_names = set()
    clones = evidence['clones']
    if not isinstance(clones, list) or len(clones) < 2:
        raise LifecycleError('At least two independently booted clones are required')
    fields = {'name', 'machine_id', 'ssh_fingerprints', 'cloud_init_done', 'agent_active', 'ssh_key_login'}
    for clone in clones:
        if not isinstance(clone, dict) or set(clone) != fields:
            raise LifecycleError('Invalid clone record')
        name = label(clone['name'])
        identity = machine_id(clone['machine_id'])
        keys = fingerprints(clone['ssh_fingerprints'])
        if name in seen_names or identity in seen_ids or keys & seen_keys:
            raise LifecycleError('Clones must not share template or sibling identities')
        if any(clone[field] is not True for field in ('cloud_init_done', 'agent_active', 'ssh_key_login')):
            raise LifecycleError('Clone readiness checks must all pass')
        seen_names.add(name)
        seen_ids.add(identity)
        seen_keys.update(keys)
    return {'evidence_checks_passed': True, 'clones_checked': len(clones),
            'note': 'Checks supplied records only; does not contact or attest guests.'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for command in ('plan', 'verify-image'):
        child = commands.add_parser(command)
        child.add_argument('--spec', type=Path, required=True)
        if command == 'verify-image':
            child.add_argument('--image', type=Path, required=True)
    commands.add_parser('verify-clones').add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'verify-clones':
            result = verify_clones(json.loads(args.evidence.read_text()))
        else:
            spec = json.loads(args.spec.read_text())
            result = template_plan(spec) if args.command == 'plan' else verify_image(spec, args.image)
        print(json.dumps(result, indent=2))
        return 0
    except (LifecycleError, OSError, ValueError, TypeError, KeyError):
        print('Template check failed: validate manifest, image or clone evidence.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
