"""Explicit same-page heading leads, shared by tools, renderers and owner scans.

No text inference or mutations: an invalid batch resolves to no attachments.
Evidence is sealed inside the book, so rendering never follows an arbitrary path.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re

EVIDENCE_DIR = 'heading_evidence'
_HEX = re.compile(r'^[0-9a-f]{64}$')
_FIELDS = {'version', 'source_id', 'target_source_id', 'source_sha256',
           'target_sha256', 'page', 'layout', 'note', 'evidence'}


def block_sha256(block):
    return hashlib.sha256(json.dumps(block, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf8')).hexdigest()


def heading_unit_levels(blocks, toc_entries=None):
    # Lazy import avoids introducing BCA dependencies into the export pipeline.
    from stage3_epub import _spine_from_toc, _PARTITION_HINT
    partition, spine = _spine_from_toc(toc_entries)
    if spine is None:
        # Retain the pre-existing renderer's fallback for books with no relation.
        levels = sorted({b['level'] for b in blocks
                         if b.get('type') == 'title' and b.get('level', -1) > 0})
        partition, spine = None, (levels[0] if levels else 1)
        if len(levels) >= 2:
            titles = [(b.get('content') or '').strip() for b in blocks
                      if b.get('type') == 'title' and b.get('level') == levels[0]]
            if sum(bool(_PARTITION_HINT.match(t)) for t in titles) >= max(1, len(titles)//2):
                partition, spine = levels[0], levels[1]
    return partition, spine


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _bbox(block):
    box = block.get('bbox')
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) or not 0 <= v <= 1 for v in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise ValueError('bbox missing/invalid; no layout inference')
    return box


def sealed_evidence_path(workdir, digest):
    if not isinstance(digest, str) or not _HEX.fullmatch(digest):
        raise ValueError('invalid evidence sha256')
    root = Path(workdir).resolve()
    path = root / EVIDENCE_DIR / (digest + '.png')
    path.resolve().relative_to(root)  # Reject a symlink escaping the book.
    return path


def checked_sealed_evidence(evidence, page, workdir):
    if not isinstance(evidence, dict) or evidence.get('kind') != 'page_image':
        raise ValueError('page_image evidence required')
    if not _integer(evidence.get('page')) or evidence['page'] != page:
        raise ValueError('evidence page mismatch')
    digest = evidence.get('sha256')
    path = sealed_evidence_path(workdir, digest)
    expected = f'{EVIDENCE_DIR}/{digest}.png'
    if evidence.get('path') != expected:
        raise ValueError('evidence must use sealed book-relative path')
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError('evidence hash mismatch')
    return {'kind': 'page_image', 'path': expected, 'sha256': digest, 'page': page}


def validate_heading_attachments(blocks, records, body_start, body_end,
                                 toc_entries, workdir, footnote_bindings=None,
                                 evidence_checker=None):
    """Validate the entire batch; return source-by-target and normalized records.

    evidence_checker is a write-tool callback for run-dir artifacts; rendering uses
    only checked_sealed_evidence. Neither path mutates input blocks or records.
    """
    if not isinstance(records, list):
        raise ValueError('heading_attachments must be a list')
    if not records:
        return {}, []
    if not _integer(body_start) or not _integer(body_end) or body_start > body_end:
        raise ValueError('body range unavailable')
    if footnote_bindings is None:
        binding_file = Path(workdir) / 'footnote_bindings.json'
        if binding_file.exists():
            # A malformed/unreadable bindings file is not proof of no binding.
            footnote_bindings = json.loads(binding_file.read_text(encoding='utf-8-sig'))
    by_source = {}
    by_id = {}
    for index, b in enumerate(blocks):
        if not isinstance(b, dict):
            continue
        by_source.setdefault(b.get('source_id'), []).append((index, b))
        if _integer(b.get('id')):
            by_id.setdefault(b['id'], []).append(b)
    used = set()
    pairs = []
    for r in records:
        if not isinstance(r, dict) or set(r) != _FIELDS:
            raise ValueError('attachment must contain exactly ' + ', '.join(sorted(_FIELDS)))
        if not _integer(r['version']) or r['version'] != 1:
            raise ValueError('only attachment version=1 is supported')
        if r['layout'] != 'single_column_horizontal':
            raise ValueError('layout must be explicitly reviewed single_column_horizontal')
        if not isinstance(r['note'], str) or not r['note'].strip():
            raise ValueError('nonempty source-page review note required')
        sid, tid = r['source_id'], r['target_source_id']
        if (not isinstance(sid, str) or not sid.strip() or not isinstance(tid, str)
                or not tid.strip() or sid == tid or sid in used or tid in used):
            raise ValueError('self/duplicate/conflicting attachment identity')
        used.update((sid, tid))
        if len(by_source.get(sid, [])) != 1 or len(by_source.get(tid, [])) != 1:
            raise ValueError('source_id/target_source_id missing or ambiguous')
        (si, source), (ti, target) = by_source[sid][0], by_source[tid][0]
        for b, field in [(source, 'source_sha256'), (target, 'target_sha256')]:
            if not _integer(b.get('id')) or len(by_id.get(b['id'], [])) != 1:
                raise ValueError('block id missing or ambiguous')
            if r[field] != block_sha256(b):
                raise ValueError(field + ' stale; reread popo_list')
        page = r['page']
        if (not _integer(page) or not body_start <= page <= body_end
                or not _integer(source.get('page')) or not _integer(target.get('page'))
                or source['page'] != page or target['page'] != page or abs(si-ti) != 1):
            raise ValueError('requires adjacent blocks on one body page')
        if (source.get('type') not in ('text', 'title')
                or target.get('type') != 'title' or not _integer(target.get('level'))
                or target['level'] < 1
                or any(not isinstance(b.get('content'), str) or not b['content'].strip()
                       for b in (source, target))):
            raise ValueError('requires a text/title source and existing title target')
        box, tbox = _bbox(source), _bbox(target)
        if box[3] > tbox[1] or min(box[2], tbox[2]) <= max(box[0], tbox[0]):
            raise ValueError('source must be above target with overlapping horizontal span')
        from stage3_epub import _normalize
        if source.get('_anchored') or any(
                isinstance(t, dict) and _normalize(t.get('text') or '') == _normalize(source['content'])
                for t in (toc_entries or [])):
            raise ValueError('source is an independently anchored TOC heading')
        if (source.get('style') or source.get('style_group') or source.get('asset')
                or source.get('render_as_image') or source.get('image', -1) not in (-1, None)
                or source.get('contd', -1) not in (-1, None)):
            raise ValueError('source has style/asset/image/continuation conflict')
        source_id = source['id']
        for b in blocks:
            if (b.get('contd', -1) == source_id
                    or (b.get('image') == source_id and b.get('type') in
                        ('image_caption', 'image_footnote', 'table_caption', 'table_footnote'))):
                raise ValueError('source is referenced by continuation/caption/footnote')
        bindings = {} if footnote_bindings is None else footnote_bindings
        if not isinstance(bindings, dict):
            raise ValueError('footnote bindings unavailable')
        binding_rows = bindings.get('bindings', [])
        if not isinstance(binding_rows, list) or any(not isinstance(row, dict) for row in binding_rows):
            raise ValueError('footnote bindings malformed')
        for binding in binding_rows:
            if source_id in (binding.get('marker_block_id'), binding.get('note_block_id')):
                raise ValueError('source participates in a footnote binding')
        checked = (evidence_checker(r['evidence'], page) if evidence_checker else
                   checked_sealed_evidence(r['evidence'], page, workdir))
        pairs.append((source, target, dict(r, evidence=checked)))
    attached_sources = {source['id'] for source, _, _ in pairs}
    body = [b for b in blocks if body_start <= b.get('page', 0) <= body_end
            and b.get('id') not in attached_sources]
    _, spine = heading_unit_levels(body, toc_entries)
    if any(target['level'] > spine for _, target, _ in pairs):
        raise ValueError('target is a section, not a body part/chapter unit')
    return {target['id']: source for source, target, _ in pairs}, [r for _, _, r in pairs]


def resolve_heading_attachments(blocks, records, body_start, body_end, toc_entries,
                                workdir, footnote_bindings=None):
    if records is None or records == []:
        return {'by_target': {}, 'source_ids': set(), 'pending': [], 'records': []}
    try:
        targets, normalized = validate_heading_attachments(
            blocks, records, body_start, body_end, toc_entries, workdir, footnote_bindings)
        return {'by_target': targets, 'source_ids': {b['id'] for b in targets.values()},
                'pending': [], 'records': normalized}
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        return {'by_target': {}, 'source_ids': set(), 'records': [],
                'pending': [{'kind': 'heading_attachment_invalid', 'reason': str(exc)}]}
