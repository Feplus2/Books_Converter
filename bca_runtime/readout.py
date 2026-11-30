"""Freeze actual artifacts and retain independent, uncombined check results."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import uuid

from .runtime import ROOT
from .events import summarize, summarize_write_calls
from .storage import (RuntimeErrorBase, check_baseline, exclusive, now, read_json,
                      tree_manifest, write_json)


def classify_checks(checks, exam_available):
    """Execution and verdict stay separate; informational reads never accept books."""
    states = {}
    fields = {'formats': 'consistent', 'links': 'valid',
              'content_comparison': 'content_preserved', 'exam_verify': 'accepted'}
    for key, result in checks.items():
        state = {'execution': 'execution_error', 'verdict': 'unknown'}
        if key == 'exam_verify' and not exam_available:
            state['execution'] = 'not_executed'
            state['reason'] = '本书缺真实exam before/after；未执行金标比较，不是新书拒绝的独立理由'
        elif result.get('ok'):
            if key == 'quality_gate':
                verdict = (result.get('quality_gate') or {}).get('status')
                if verdict in ['pass', 'fail', 'pending_evidence']:
                    state.update(execution='completed', verdict=verdict)
            elif key == 'nav' and isinstance(result.get('nav'), list):
                state.update(execution='completed', verdict='information')
            elif key in fields and isinstance(result.get(fields[key]), bool):
                state.update(execution='completed', verdict='pass' if result[fields[key]] else 'fail')
        states[key] = state
    return states


def readout(run):
    run = Path(run).resolve()
    with exclusive(run):
        meta = check_baseline(run)
        work = run / meta['work']
        before = list((run / meta['baseline'] / 'epub').glob('*.epub'))
        after = list((work / 'epub').glob('*.epub'))
        if len(before) != 1 or len(after) != 1:
            raise RuntimeErrorBase('实际原草稿与当前成品须各有唯一EPUB')
        from bca import BcaContext, call_tool
        # Same evidence scope as the MCP actor, including its actual page previews.
        context = BcaContext(work, run / 'book', run / meta['pdf'])
        exam_before, exam_after = context.run_dir / 'report_before.json', context.run_dir / 'report_after.json'
        manifest = tree_manifest(work)
        checks = {}
        for key, name, params in [
                ('quality_gate', 'diagnose', {'include_quality_gate': True}),
                ('formats', 'check_format_consistency', {'max_samples': 1000}),
                ('nav', 'epub_inspect', {'mode': 'nav'}),
                ('links', 'epub_inspect', {'mode': 'validate'}),
                ('content_comparison', 'compare_epub_text', {'before': str(before[0]), 'after': str(after[0]), 'max_samples': 1000}),
                ('exam_verify', 'verify', {'before': str(exam_before), 'after': str(exam_after)})]:
            checks[key] = call_tool(name, params, context)
        qc = subprocess.run([sys.executable, str(ROOT / 'qc_book.py'), str(work)], cwd=ROOT,
                            capture_output=True, env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        if manifest != tree_manifest(work):
            raise RuntimeErrorBase('只读自验期间工作文件变化，拒绝封存混合版本')
        check_baseline(run)
        destination = run / 'readouts' / uuid.uuid4().hex
        destination.mkdir(parents=True)
        frozen = destination / work.name
        shutil.copytree(work, frozen)
        if tree_manifest(frozen) != manifest or tree_manifest(work) != manifest:
            raise RuntimeErrorBase('封存期间文件变化，保留未完成记录供检查')
        (destination / 'qc.log').write_bytes(qc.stdout + qc.stderr)
        report = {'time': now(), 'book_accepted': None, 'state': read_json(run / 'state.json'),
                  'checks': checks, 'qc_exit': qc.returncode, 'frozen': str(frozen), 'manifest': manifest,
                  'review_required': '须亲读实际nav、章首、源页与三格式，分项通过不自动接受整书；本报告无exam造数'}
        report['execution_statuses'] = classify_checks(checks, exam_before.is_file() and exam_after.is_file())
        report['attempt_metrics'] = []
        from bca.registry import list_tools
        write_names = {spec.name for spec in list_tools('write')}
        for attempt in sorted((run / 'attempts').glob('*')):
            event_file = attempt / 'events.jsonl'
            if event_file.exists():
                events = [json.loads(line) for line in event_file.read_text(encoding='utf-8').splitlines()]
                report['attempt_metrics'].append(dict(
                    attempt_id=attempt.name, **summarize(events),
                    write_audit=summarize_write_calls(events, write_names)))
        write_json(destination / 'report.json', report)
        return {'report': str(destination / 'report.json'), 'frozen': str(frozen), 'book_accepted': None}
