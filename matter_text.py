"""Shared, fail-closed source identity for explicitly reviewed matter text.

This is a display request, never an automatic header/aside classifier.
"""
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def record_sha(value):
    return sha(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8'))


def bbox_key(value):
    if not isinstance(value,(list,tuple)) or len(value)!=4 or any(isinstance(v,bool) for v in value):
        raise ValueError('matter_text需要精确有效bbox')
    try:
        values = tuple(Decimal(str(v)) for v in value)
        if not all(v.is_finite() and v>=0 for v in values):
            raise ValueError('bbox非有限数或负数')
        scale = Decimal(1) if max(values)<=1 else Decimal(1000)
        values = tuple(v/scale for v in values)
        if max(values)>1 or values[0]>=values[2] or values[1]>=values[3]:
            raise ValueError('bbox越界或为空')
        return values
    except (InvalidOperation,TypeError):
        raise ValueError('bbox不是数字')


def plain_source(text):
    if not isinstance(text,str):
        raise ValueError('缺少来源文字')
    if r'\$' in text:
        if '$' in text.replace(r'\$',''):
            raise ValueError('美元与数学混排不能机械反转义')
    return text.replace(r'\$','$').replace(r'\_','_').strip()


def in_matter(structure,page):
    def contains(item):
        start,end = item.get('page_start'),item.get('page_end')
        return (isinstance(start,int) and not isinstance(start,bool) and isinstance(end,int)
                and not isinstance(end,bool) and start<=page<=end)
    for item in structure.get('noise_ranges') or []:
        if isinstance(item,dict) and (contains(item) or page in (item.get('pages') or [])):
            return False
    # Explicit body intervals must not overlap an asserted matter interval.
    def body_intervals(items):
        for item in items:
            if isinstance(item,dict):
                yield item
                yield from body_intervals(item.get('children') or [])
    if any(contains(it) for it in body_intervals(structure.get('body') or [])):
        return False
    return any(isinstance(it,dict) and it.get('keep',True) is True and contains(it)
               for key in ['front_matter','back_matter'] for it in structure.get(key) or [])


def source_identity(block,blocks,raw,structure):
    page = block.get('page')
    if not isinstance(page,int) or isinstance(page,bool) or page<1 or not in_matter(structure,page):
        raise ValueError('块不在明确keep且非noise/正文的前后页')
    from stage3_epub import _body_range
    total=max((b.get('page_idx',-1)+1 for b in raw),default=0)
    start,end=_body_range(structure,total)
    if start<=page<=end:
        raise ValueError('块位于实际正文范围（含outline回收），不启用前后页标记')
    if block.get('type')!='text' or not isinstance(block.get('content'),str) or not block['content'].strip():
        raise ValueError('matter_text首版仅允许非空Popo text')
    sid = block.get('source_id')
    if not isinstance(sid,str) or not sid or sum(b.get('source_id')==sid for b in blocks)!=1:
        raise ValueError('source_id缺失或不唯一')
    key = bbox_key(block.get('bbox'))
    def same_box(b,popo=False):
        try:
            return (b.get('page') if popo else b.get('page_idx',-1)+1)==page and bbox_key(b.get('bbox'))==key
        except (ValueError,TypeError):
            return False
    if sum(same_box(b,True) for b in blocks)!=1:
        raise ValueError('Popo同页bbox位置不唯一')
    matches = [(i,b) for i,b in enumerate(raw) if same_box(b)]
    if len(matches)!=1:
        raise ValueError('Stage1同页精确bbox不唯一')
    index,source = matches[0]
    if source.get('type') not in {'header','aside_text'} or not sid.endswith(':'+str(index)):
        raise ValueError('原类型或source_id索引不对应真实Stage1块')
    if plain_source(source.get('text'))!=block['content'].strip():
        raise ValueError('Popo文字与来源或保守机械反转义不一致')
    # _idx is added only by the render-time page classifier, not persisted Stage1.
    source = {k:v for k,v in source.items() if k!='_idx'}
    return {'version':1,'source_id':sid,'stage1_index':index,'page':page,
            'raw_sha256':record_sha(source),
            'popo_sha256':record_sha({k:v for k,v in block.items() if k!='matter_text'})}


def checked_asset(workdir,evidence,page):
    if not isinstance(evidence,dict) or evidence.get('kind')!='page_image' or evidence.get('page')!=page:
        raise ValueError('页图证据页码/类型不匹配')
    raw = evidence.get('path')
    if not isinstance(raw,str) or not raw.startswith('_bca_evidence/matter_text/'):
        raise ValueError('证据不是专用书内资产')
    from bca.artifact_read import safe_path,read_bytes
    path = safe_path(Path(workdir),Path(workdir)/raw)
    data = read_bytes(path,20_000_000)
    if sha(data)!=evidence.get('sha256'):
        raise ValueError('页图证据已失效')
    return path


def header_precedes_body(source, raw):
    if source.get('type') != 'header':
        return False
    try:
        bottom = bbox_key(source.get('bbox'))[3]
        body_top = [bbox_key(block.get('bbox'))[1] for block in raw
                    if block is not source and block.get('type') in ('text', 'paragraph')
                    and block.get('page_idx') == source.get('page_idx')]
        return bool(body_top) and all(bottom <= top for top in body_top)
    except (ValueError, TypeError):
        return False


def apply_reviewed_text(pages,blocks,structure,workdir):
    """Render-time local override only. Every stale/ambiguous record is ignored.
    Only a reviewed header above all ordinary text keeps its leading position."""
    if not workdir:
        return 0
    raw = [b for group in pages.values() for b in group]
    # Recover original flat order from classifier positions; never guess a missing index.
    try:
        raw = sorted(raw,key=lambda b:int(b['_idx']))
        if [int(b['_idx']) for b in raw]!=list(range(len(raw))):
            return 0
    except (KeyError,TypeError,ValueError):
        return 0
    accepted = []
    for block in blocks:
        record = block.get('matter_text')
        if not isinstance(record,dict):
            continue
        try:
            identity = source_identity(block,blocks,raw,structure)
            if {k:v for k,v in record.items() if k!='evidence'}!=identity:
                continue
            checked_asset(workdir,record.get('evidence'),block['page'])
            accepted.append((raw[identity['stage1_index']],block))
        except Exception:
            # BcaError is intentionally caught as well; malformed evidence cannot rescue noise.
            continue
    for source,block in accepted:
        source['_matter_header_first']=header_precedes_body(source,raw)
        source['type']='text'
        source['text']=block['content']
        source['_matter_text_display']=True
    return len(accepted)
