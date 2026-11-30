"""Bounded, static reading of the current book's actual products and referenced rasters.

No evaluation of TeX, no remote fetches, no arbitrary input path, no ZIP extraction.
Unsupported syntax is evidence of an unobserved reference, never proof of absence.
"""
import hashlib
import io
from pathlib import Path
import posixpath
import re
import stat
from urllib.parse import unquote, urlsplit
import uuid
import warnings
import zipfile

from bs4 import BeautifulSoup

from .context import BcaError
from .pdf_tools import optional_int, required_str

MAX_TEXT_BYTES = 4_000_000
MAX_XHTML_BYTES = 4_000_000
MAX_IMAGE_BYTES = 20_000_000
MAX_IMAGE_PIXELS = 20_000_000
MAX_EPUB_BYTES = 200_000_000
MAX_ZIP_MEMBERS = 10_000
MAX_OUTPUT_CHARS = 16_000
MAX_REFS = 64
MAX_PREVIEW_BYTES = 240_000  # base64 plus metadata must fit the existing 512K MCP bus.
_MD_IMAGE = re.compile(r'!\[[^\]\n]*\]\((<[^>\n]+>|[^()\n]+)\)')
_TEX_IMAGE = re.compile(r'\\includegraphics\*?(?:\[[^\]\n]*\])?\{([^{}\n]*)\}')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(root, path):
    """All lexical components must stay in the root and be real directories/files."""
    root, path = Path(root).absolute(), Path(path).absolute()
    try:
        parts = path.relative_to(root).parts
        path.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        raise BcaError('成品路径越界')
    current = root
    for part in ('', *parts):
        current = current / part
        if part == '..' or current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
            raise BcaError('成品路径不能包含目录穿越、符号链接或junction')
    return path


def read_bytes(path, cap):
    if not path.is_file() or path.stat().st_size > cap:
        raise BcaError('成品不存在或超过读取大小上限')
    with path.open('rb') as stream:
        data = stream.read(cap + 1)
    if len(data) > cap:
        raise BcaError('成品超过读取大小上限')
    return data


def main_product(ctx, kind):
    if kind not in {'md','tex','epub'}:
        raise BcaError('成品格式必须为md/tex/epub')
    directory = safe_path(ctx.workdir, ctx.workdir / kind)
    candidates = list(directory.glob('*.' + kind))
    if kind == 'md':
        candidates += [p / 'index.md' for p in directory.glob('*_md') if (p / 'index.md').exists()]
    if len(candidates) != 1:
        raise BcaError('当前书{}主成品必须恰好一份；找到{}'.format(kind,len(candidates)))
    path = safe_path(ctx.workdir,candidates[0])
    if not path.is_file():
        raise BcaError('主成品不是普通文件')
    return path


def text_product(ctx, kind):
    path = main_product(ctx,kind)
    raw = read_bytes(path,MAX_TEXT_BYTES)
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        raise BcaError('成品不是有效UTF-8；不替换损坏字符冒充原文')
    return path,raw,text


def references(text,kind):
    # Ignore source comments, and Markdown code fences, while keeping exact offsets.
    scanned = re.sub(r'<!--.*?-->',lambda m:' '*len(m.group()),text,flags=re.S) if kind=='md' else text
    if kind=='md':
        scanned = re.sub(r'(?m)^(`{3,}|~{3,}).*?\n.*?^\1[^\n]*(?:\n|$)',
                         lambda m:' '*len(m.group()),scanned,flags=re.S)
    else:
        scanned = re.sub(r'(?<!\\)%[^\n]*',lambda m:' '*len(m.group()),scanned)
    pattern = _MD_IMAGE if kind == 'md' else _TEX_IMAGE
    covered = []
    for match in pattern.finditer(scanned):
        covered.append(match.span())
        source = match.group(1)
        if kind == 'md' and source.startswith('<') and source.endswith('>'):
            source = source[1:-1]
        try:
            local_reference(source)
            status = 'static_reference_only'
        except BcaError:
            status = 'unsupported_or_external_not_fetched'
        yield {'src':source[:2048],'src_truncated':len(source)>2048,
               'offset':match.start(),'line':text.count('\n',0,match.start())+1,'status':status}
    if kind=='tex':
        for match in re.finditer(r'\\includegraphics\b',scanned):
            if not any(start<=match.start()<end for start,end in covered):
                yield {'src':None,'offset':match.start(),'line':text.count('\n',0,match.start())+1,
                       'status':'unsupported_static_syntax','snippet':text[match.start():match.start()+160]}


def local_reference(src):
    if not isinstance(src,str) or not src or len(src)>2048 or '\x00' in src:
        raise BcaError('图片引用为空或超长')
    parsed = urlsplit(src)
    path = unquote(parsed.path)
    if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or not path
            or path.startswith('/') or '\\' in path or ':' in path):
        raise BcaError('图片只允许无宏的本地相对引用，不访问外链')
    return path


def read_text(ctx,params):
    kind = required_str(params,'read_format')
    if kind not in {'md','tex'}:
        raise BcaError('read_format仅允许md/tex')
    path,raw,text = text_product(ctx,kind)
    offset = optional_int(params,'offset',0,minimum=0)
    limit = optional_int(params,'limit',50,minimum=1)
    if limit > 200 or offset > len(text):
        raise BcaError('read limit最多200行片段，offset不能越过原文尾部')
    result = []
    position = 0
    budget = MAX_OUTPUT_CHARS
    cursor = offset
    for line_no,line in enumerate(text.splitlines(keepends=True),1):
        end = position + len(line)
        if end <= offset:
            position = end
            continue
        start = max(0,offset-position)
        fragment = line[start:start+budget]
        if not fragment:
            break
        result.append({'line':line_no,'char_start':start,'text':fragment,
                       'line_continues':start+len(fragment)<len(line)})
        budget -= len(fragment)
        cursor = position+start+len(fragment)
        position = end
        if not budget or len(result) >= limit:
            break
    refs = [r for r in references(text,kind) if offset <= r['offset'] < cursor]
    return {'mode':'read','read_format':kind,'file':path.relative_to(ctx.workdir).as_posix(),
            'sha256':digest(raw),'bytes':len(raw),'total_chars':len(text),
            'offset':offset,'next_offset':cursor if cursor<len(text) else None,
            'lines':result,'image_refs':refs[:MAX_REFS],'image_refs_truncated':len(refs)>MAX_REFS,
            'note':'实际UTF-8原文；offset为字符位置，行片段保留换行。静态图片引用不代表像素核验；TeX不编译、不执行宏。'}


def zip_member(archive,name,cap):
    if archive.namelist().count(name) != 1:
        raise BcaError('ZIP成员不存在或存在重名歧义')
    info = archive.getinfo(name)
    if stat.S_ISLNK(info.external_attr >> 16) or info.file_size > cap:
        raise BcaError('ZIP成员为符号链接或超过解压上限')
    with archive.open(info) as stream:
        data = stream.read(cap+1)
    if len(data)>cap:
        raise BcaError('ZIP成员超过解压上限')
    return data


def referenced_asset(ctx,params):
    kind = required_str(params,'artifact_format')
    src = required_str(params,'src')
    relative = local_reference(src)
    if kind in {'md','tex'}:
        if 'file' in params:
            raise BcaError('md/tex图片不接受file；只读唯一主成品实际引用')
        path,_,text = text_product(ctx,kind)
        if not any(r['src']==src and r['status']=='static_reference_only' for r in references(text,kind)):
            raise BcaError('图片未被当前主成品静态引用或引用语法不受支持')
        if '..' in Path(relative).parts:
            raise BcaError('本地图片引用不可包含目录穿越')
        asset = safe_path(path.parent,path.parent / relative)
        return read_bytes(asset,MAX_IMAGE_BYTES), {'format':kind,'product':path.relative_to(ctx.workdir).as_posix(),
                    'src':src,'file':asset.relative_to(ctx.workdir).as_posix()}
    if kind != 'epub':
        raise BcaError('artifact_format仅允许epub/md/tex')
    path = main_product(ctx,'epub')
    if path.stat().st_size>MAX_EPUB_BYTES:
        raise BcaError('EPUB超过只读ZIP大小上限')
    file = required_str(params,'file')
    if (file.startswith('/') or '\\' in file or ':' in file or '..' in file.split('/')
            or posixpath.normpath(file)!=file or not file.lower().endswith(('.xhtml','.html','.htm'))):
        raise BcaError('file须是ZIP内精确相对XHTML成员')
    with zipfile.ZipFile(path) as archive:
        if len(archive.infolist())>MAX_ZIP_MEMBERS:
            raise BcaError('ZIP成员数量超过只读上限')
        raw = zip_member(archive,file,MAX_XHTML_BYTES)
        try:
            soup = BeautifulSoup(raw.decode('utf-8'),'html.parser')
        except UnicodeDecodeError:
            raise BcaError('XHTML不是有效UTF-8')
        refs = [n.get('src',n.get('href',n.get('xlink:href'))) for n in soup.find_all(
            lambda n: (n.name or '').rsplit(':',1)[-1].lower() in {'img','image'})]
        if src not in refs:
            raise BcaError('图片未被指定XHTML实际引用')
        member = posixpath.normpath(posixpath.join(posixpath.dirname(file),relative))
        if member=='..' or member.startswith('../'):
            raise BcaError('图片引用越出ZIP')
        return zip_member(archive,member,MAX_IMAGE_BYTES), {'format':kind,
                    'product':path.relative_to(ctx.workdir).as_posix(),'xhtml':file,'src':src,'member':member}


def preview_image(ctx,params):
    from PIL import Image
    raw,identity = referenced_asset(ctx,params)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                width,height = source.size
                if width*height>MAX_IMAGE_PIXELS:
                    raise BcaError('图片像素超过只读上限')
                source.load()
                preview = source.convert('RGBA' if 'A' in source.getbands() else 'RGB')
                preview.thumbnail((1536,1536))
    except BcaError:
        raise
    except Exception as exc:
        raise BcaError('成品引用不是支持的安全栅格图片：{}'.format(type(exc).__name__))
    raw_out = params.get('out_dir')
    if raw_out is not None and (not isinstance(raw_out,str) or not raw_out.strip()):
        raise BcaError('out_dir须是非空字符串')
    out = Path(raw_out) if raw_out else ctx.run_dir/'_bca_previews'
    if not out.is_absolute():
        out = ctx.run_dir/out
    out = safe_path(ctx.run_dir,out)
    if out.resolve().is_relative_to(ctx.workdir.resolve()) or any(p in {'baseline','inputs'} for p in out.relative_to(ctx.run_dir).parts):
        raise BcaError('成品预览禁止进入work/baseline/inputs')
    while True:
        encoded=io.BytesIO()
        preview.save(encoded,format='PNG')
        preview_bytes=encoded.getvalue()
        if len(preview_bytes)<=MAX_PREVIEW_BYTES:
            break
        factor=min(.85,(MAX_PREVIEW_BYTES/len(preview_bytes))**.5*.9)
        preview=preview.resize((max(1,int(preview.width*factor)),max(1,int(preview.height*factor))),Image.Resampling.LANCZOS)
    out.mkdir(parents=True,exist_ok=True)
    target = out/('artifact-'+uuid.uuid4().hex+'.png')
    target.write_bytes(preview_bytes)
    return {'mode':'artifact','asset':dict(identity,sha256=digest(raw),bytes=len(raw),width=width,height=height),
            'images':[{'mode':'artifact','pages':[],'path':str(target),'width':preview.width,
                       'height':preview.height,'sha256':digest(target.read_bytes()),'page_px':[]}],
            'notes':['原资产SHA与PNG预览SHA分别报告；预览自动缩小至240K字节以内，仍须核实际有效像素，不执行TeX或加载外部资源。图片由现有MCP图像通道传递，受其数量/字节预算与elided状态约束。']}
