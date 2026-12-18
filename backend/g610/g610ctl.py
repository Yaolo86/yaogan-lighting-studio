"""Logitech G610 v1 local JSON interface. Use - for JSON from stdin."""
import argparse
import json
import sys

from g610_effect import read_lamps
from g610_ipc import FrameBus
from g610_settings import CHOICES, DEFAULTS, LIMITS, SWITCHES, profiles, read_settings, save_settings


def schema():
    props = {k: {'type': 'integer', 'minimum': lo, 'maximum': hi} for k, (lo, hi) in LIMITS.items()}
    props.update({k: {'enum': list(options)} for k, options in CHOICES.items()})
    props.update({k: {'type': 'boolean'} for k in SWITCHES})
    return {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        'title': 'G610 settings patch v1',
        'type': 'object',
        'additionalProperties': False,
        'properties': props,
        'default': DEFAULTS,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='cmd', required=True)
    for cmd in ('get', 'status', 'frame', 'layout', 'schema'):
        subs.add_parser(cmd)
    subs.add_parser('set').add_argument('json', nargs='?', default='-')
    profile = subs.add_parser('profile')
    profile.add_argument('action', choices=['list', 'save', 'apply', 'delete'])
    profile.add_argument('name', nargs='?', default='')
    args = parser.parse_args()
    if args.cmd == 'profile':
        return profiles(args.action, args.name)
    if args.cmd == 'get':
        return read_settings()
    if args.cmd == 'set':
        raw = sys.stdin.buffer.read(65537) if args.json == '-' else args.json.encode()
        if len(raw) > 65536:
            raise ValueError('JSON exceeds 64 KiB')
        return save_settings(json.loads(raw))
    if args.cmd == 'schema':
        return schema()
    if args.cmd == 'layout':
        return read_lamps()
    bus = FrameBus()
    try:
        frame = bus.read()
        if args.cmd == 'status':
            frame.pop('levels', None)
        return frame
    finally:
        bus.close()


if __name__ == '__main__':
    try:
        print(json.dumps({'version': 1, 'ok': True, 'data': main()}, separators=(',', ':'), ensure_ascii=False))
    except (ValueError, OSError) as exc:
        print(json.dumps({'version': 1, 'ok': False, 'error': str(exc)}, ensure_ascii=False))
        sys.exit(1)
