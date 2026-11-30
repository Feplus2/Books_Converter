"""Bounded secret-free host evidence, independent of the model's conclusions."""
import hashlib
import json
import os
import re
import threading


class Redactor:
    def __init__(self):
        self.secrets = sorted({value for key, value in os.environ.items()
                               if any(word in key.lower() for word in ['api_key', 'token', 'secret', 'password'])
                               and len(value) >= 8}, key=len, reverse=True)

    def __call__(self, value):
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, '[REDACTED]')
            # Upload/download signatures are short-lived credentials too.
            value = re.sub(r'https?://[^\s<>"\']+\?[^\s<>"\']+',
                           lambda match: match.group(0).split('?', 1)[0] + '?[REDACTED_QUERY]', value)
            return re.sub(r'sk-[A-Za-z0-9_-]{12,}|Bearer\s+[^\s"\\]+', '[REDACTED]', value)
        if isinstance(value, list):
            return [self(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key.lower() in ['api_key', 'apikey', 'authorization', 'access_token', 'password', 'secret', 'credential']:
                    result[key] = '[REDACTED]'
                elif key in ['data', 'url', 'bytes', 'base64'] and isinstance(item, str) and (len(item) > 10000 or item.startswith('data:')):
                    result[key] = {'elided_bytes': len(item), 'sha256': hashlib.sha256(item.encode()).hexdigest()}
                else:
                    result[key] = self(item)
            return result
        return value


def offered_tools(events):
    names = set()
    for event in events:
        if event.get('type') == 'request/header':
            for tool in event.get('data', {}).get('header', {}).get('tools', []):
                names.add(tool['name'])
    return sorted(names)


def summarize(events):
    """Count distinct calls/steps; repeated equal usage on different steps counts twice."""
    calls = {}
    usage = {}
    image_blocks = 0
    for event in events:
        data = event.get('data') or {}
        if event.get('type') == 'tool/call':
            calls[data.get('callId', event.get('seq'))] = data.get('name')
        if event.get('type') == 'assistant/message' and isinstance(data.get('usage'), dict):
            usage[(data.get('turn'), data.get('step'))] = data['usage']
        if event.get('type') == 'tool/result':
            content = (data.get('message') or data).get('content') or []
            image_blocks += sum(b.get('type') == 'image' for b in content if isinstance(b, dict))
    totals = {}
    for sample in usage.values():
        for key, value in sample.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                totals[key] = totals.get(key, 0) + value
    return {'tool_calls': len(calls), 'inline_image_blocks': image_blocks,
            'usage_reported_steps': len(usage), 'usage_total': totals,
            'billing_scope': 'SDK reported usage only; interrupted in-flight requests may be absent; no price or balance claim'}


def summarize_write_calls(events, write_names):
    """Audit independent dry-run/apply pairs without interpreting tool results."""
    write_names = set(write_names)
    pending = {}
    pairs = []
    unpaired = []
    invalid = []
    counts = {'dry_run_calls': 0, 'apply_calls': 0}
    for event in events:
        if event.get('type') != 'tool/call':
            continue
        data = event.get('data') or {}
        name = (data.get('name') or '').removeprefix('mcp__bca__')
        if name not in write_names:
            continue
        call = {'seq': event.get('seq'), 'tool': name, 'call_id': data.get('callId')}
        raw = data.get('arguments') or {}
        try:
            args = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(args, dict):
                raise ValueError('arguments must be an object')
            if name == 'snapshot' and args.get('action', 'diff') in ('diff', 'list'):
                continue
            dry = (False if name == 'snapshot' and args.get('action') == 'create'
                   else args.get('dry_run', True))
            if not isinstance(dry, bool):
                raise ValueError('dry_run must be boolean')
        except (TypeError, ValueError):
            invalid.append(call)
            continue
        normalized = dict(args)
        normalized.pop('dry_run', None)
        key = (name, json.dumps(normalized, ensure_ascii=False, sort_keys=True))
        if dry:
            counts['dry_run_calls'] += 1
            pending.setdefault(key, []).append(call)
            continue
        counts['apply_calls'] += 1
        if pending.get(key):
            before = pending[key].pop(0)
            pairs.append({'dry_seq': before['seq'], 'apply_seq': call['seq'], 'tool': name})
        else:
            unpaired.append(call)
    return {
        'counts': counts,
        'pairs': pairs,
        'unpaired_apply_calls': unpaired,
        'unused_dry_run_calls': sorted(
            (call for calls in pending.values() for call in calls),
            key=lambda call: (call['seq'] is None, call['seq'])),
        'invalid_calls': invalid,
        'all_apply_calls_have_prior_matching_dry_run': not unpaired and not invalid,
    }


class RequestResponder(threading.Thread):
    def __init__(self, client):
        super().__init__(name='bca-runtime-requests', daemon=True)
        self.client = client
        self.records = []
        self.halted = threading.Event()

    def run(self):
        while not self.halted.is_set():
            try:
                request = self.client.next_request()
            except Exception:
                return
            record = {'method': request.method, 'decision': 'refused'}
            try:
                self.client.respond_error(request.id, code=-32601,
                                          message='Developer BCA runner refuses additional runtime capabilities')
            except Exception as exc:
                record['error'] = type(exc).__name__
            self.records.append(record)

    def stop(self):
        self.halted.set()
