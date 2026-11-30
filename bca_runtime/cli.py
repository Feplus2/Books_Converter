"""Explicit developer commands, with no implicit model/network task."""
import argparse
import json
from pathlib import Path

from . import runtime, storage


def main(argv=None):
    parser = argparse.ArgumentParser(description='BCA开发端MVP：单书副本、DSH运行与恢复')
    commands = parser.add_subparsers(dest='command', required=True)
    configure = commands.add_parser('configure', help='核验显式运行时并保存摘要，不调用模型')
    configure.add_argument('--node', required=True)
    configure.add_argument('--dsh-bin', required=True)
    configure.add_argument('--output', required=True)
    prepare = commands.add_parser('prepare', help='复制已有草稿与PDF，保留原始baseline')
    prepare.add_argument('--source', required=True)
    prepare.add_argument('--pdf', required=True)
    prepare.add_argument('--run', required=True)
    prepare.add_argument('--baseline', help='独立只读复核时显式给原普通草稿；默认同source，stem须一致')
    prepare.add_argument('--allow-upload', action='store_true', help='确认已获本书内容发送DeepSeek的授权')
    for name in ['run', 'resume', 'status', 'stop', 'readout']:
        command = commands.add_parser(name)
        command.add_argument('--run', required=True)
        if name in ['run', 'resume']:
            command.add_argument('--focus', choices=['whole-book', 'source-coverage'], help='默认全书；source-coverage仅补查来源完整性，resume缺省沿用原范围')
        if name == 'run':
            command.add_argument('--runtime', required=True)
            command.add_argument('--readonly', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'configure':
            result = runtime.configure(args.node, args.dsh_bin, args.output)
        elif args.command == 'prepare':
            result = storage.prepare(args.source, args.pdf, args.run, allow_upload=args.allow_upload, baseline=args.baseline)
            result = {'run': str(Path(args.run).resolve()), 'status': 'prepared', 'upload_authorized': result['upload_authorized']}
        elif args.command == 'status':
            result = storage.status(args.run)
        elif args.command == 'stop':
            result = storage.request_stop(args.run)
        elif args.command == 'readout':
            from .readout import readout
            result = readout(args.run)
        else:
            from .runner import run_session
            if args.command == 'resume':
                previous = storage.read_json(Path(args.run) / 'state.json')
                result = run_session(args.run, previous['runtime_config'], readonly=previous['mode'] == 'readonly', resume=True, focus=args.focus)
            else:
                result = run_session(args.run, args.runtime, readonly=args.readonly, focus=args.focus)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result.get('status') == 'failed' else 0
    except Exception as exc:
        # Config and SDK failures may contain environment values; redact every error.
        from .events import Redactor
        print(json.dumps({'ok': False, 'error': Redactor()(str(exc)),
                          'optional_dependencies': 'requirements-bca-runtime.txt'}, ensure_ascii=False))
        return 1
