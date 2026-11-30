"""Context adapter for the shared heading attachment contract; not a tool."""
from heading_attachments import resolve_heading_attachments
from .context import BcaError, read_json


def heading_inputs(ctx, structure=None):
    from stage3_epub import _body_range
    from .scan_tools import _contd_stage1_total_pages
    data = ctx.structure if structure is None else structure
    if data.get('engine') not in ('popo', 'hybrid', 'vlm-hybrid'):
        raise ValueError('heading attachments require a Popo body engine')
    total, _, reason = _contd_stage1_total_pages(ctx)
    if reason is not None:
        raise ValueError('heading body scope unavailable: ' + reason)
    start, end = _body_range(data, total)
    path = ctx.workdir/'footnote_bindings.json'
    bindings = read_json(path) if path.exists() else None
    # Check fresh disk data, not an old context cache after another writer.
    return (read_json(ctx.popo_blocks_path), start, end, data.get('toc_entries') or [],
            str(ctx.workdir), bindings)


def heading_state(ctx):
    records = ctx.structure.get('heading_attachments')
    if records is None or records == []:
        return {'by_target': {}, 'source_ids': set(), 'pending': [], 'records': []}
    try:
        structure = read_json(ctx.structure_path)
        records = structure.get('heading_attachments')
        blocks, start, end, toc, workdir, bindings = heading_inputs(ctx, structure)
        return resolve_heading_attachments(blocks, records, start, end, toc, workdir, bindings)
    except (BcaError, ValueError, TypeError, OSError) as exc:
        return {'by_target': {}, 'source_ids': set(), 'records': [],
                'pending': [{'kind': 'heading_attachment_invalid', 'reason': str(exc)}]}
