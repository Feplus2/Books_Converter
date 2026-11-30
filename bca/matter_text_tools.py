"""Explicit single-block matter display request; not a new registered tool."""
import copy
from pathlib import Path

from matter_text import source_identity,sha
from .context import BcaError,write_json_atomic
from .evidence import checked_page_evidence
from .pdf_tools import optional_bool,required_int_list
from .safety_tools import create_snapshot
from .artifact_read import safe_path,read_bytes


def update_matter_text(ctx,params):
    ids = required_int_list(params,'ids')
    if len(ids)!=1:
        raise BcaError('matter_text每次只处理一个显式块')
    selected = [b for b in ctx.popo_blocks if b.get('id')==ids[0]]
    if len(selected)!=1:
        raise BcaError('块id缺失或重复')
    enabled = optional_bool(params,'enabled',True)
    dry = optional_bool(params,'dry_run',True)
    reason = params.get('reason')
    if not isinstance(reason,str) or not reason.strip():
        raise BcaError('reason须为非空字符串')
    block = selected[0]
    asset_data = None
    if enabled:
        evidence = checked_page_evidence(ctx,params.get('page_evidence'),'matter_text')
        if evidence['page']!=block.get('page'):
            raise BcaError('页图证据必须对应本块实际页')
        if not isinstance(evidence.get('note'),str) or not evidence['note'].strip():
            raise BcaError('matter_text页图证据必须有亲读说明note')
        path = safe_path(ctx.run_dir,Path(evidence['resolved_path']))
        asset_data = read_bytes(path,20_000_000)
        try:
            from PIL import Image
            import io
            with Image.open(io.BytesIO(asset_data)) as image:
                if image.width*image.height>20_000_000:
                    raise ValueError('页图像素超过上限')
                image.verify()
        except Exception as exc:
            raise BcaError('页图证据不是可验证的限尺寸图片：'+type(exc).__name__)
        try:
            new = source_identity(block,ctx.popo_blocks,ctx.discover_stage1()['content_list'],ctx.structure)
        except ValueError as exc:
            raise BcaError(str(exc))
        relative = '_bca_evidence/matter_text/'+sha(asset_data)+'.png'
        new['evidence'] = {'kind':'page_image','page':evidence['page'],'sha256':sha(asset_data),
                           'path':relative,'note':evidence['note']}
        target = safe_path(ctx.workdir,ctx.workdir/relative)
        if target.exists() and read_bytes(target,20_000_000)!=asset_data:
            raise BcaError('书内证据资产发生哈希身份冲突')
    else:
        new = None
    change = {'id':ids[0],'field':'matter_text','before':block.get('matter_text'),'after':new}
    payload = {'op':'matter_text','dry_run':dry,'written':False,'changes':[change],'backup':None}
    if dry:
        return payload
    snapshot = create_snapshot(ctx,label='matter_text',files=['popo_blocks.json'])
    created = False
    try:
        if enabled and not target.exists():
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(asset_data)
            created = True
        blocks = copy.deepcopy(ctx.popo_blocks)
        for item in blocks:
            if item.get('id')==ids[0]:
                if new is None:item.pop('matter_text',None)
                else:item['matter_text']=new
        write_json_atomic(ctx.popo_blocks_path,blocks)
    except Exception:
        if created:target.unlink(missing_ok=True)
        raise
    ctx.invalidate()
    ctx.record_action('popo_update',{'op':'matter_text','ids':ids,'enabled':enabled,'reason':reason},
                      '单块前后页显示标记',extra={'snapshot':snapshot['snapshot']})
    payload.update(written=True,backup=snapshot['snapshot'],backup_dir=snapshot['dir'])
    return payload
