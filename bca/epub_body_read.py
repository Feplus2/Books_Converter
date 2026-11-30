"""Bounded DOM body reading, separate from legacy locate/text comparison."""
import hashlib
import posixpath
from urllib.parse import unquote, urlsplit
import zipfile

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .context import BcaError
from .pdf_tools import optional_int, required_str

MAX_XHTML_BYTES = 4_000_000
MAX_IMAGE_BYTES = 20_000_000
TEXT_CHUNK_CHARS = 4_000
MAX_OUTPUT_CHARS = 16_000
MAX_BLOCK_IMAGE_REFS = 64
LEAVES = {'p', 'pre', 'table', 'figcaption', 'dt', 'dd', 'svg'} | {'h' + str(i) for i in range(1, 7)}
CONTAINERS = {'body', 'div', 'section', 'article', 'aside', 'ul', 'ol', 'li', 'blockquote', 'figure', 'nav', 'main', 'header', 'footer'}


def local_name(node):
    return (node.name or '').rsplit(':', 1)[-1].lower() if isinstance(node, Tag) else ''


def clean_text(text):
    return ' '.join(text.split())


def image_sources(node):
    nodes = [node] if local_name(node) in {'img', 'image'} else node.find_all(lambda n: local_name(n) in {'img', 'image'})
    return [{'src': n.get('src', n.get('href', n.get('xlink:href', ''))), 'alt': n.get('alt', '')} for n in nodes]


def body_nodes(node):
    """Yield each paragraph once, preserving direct text between nested blocks."""
    tag = local_name(node)
    if tag in LEAVES or tag in {'img', 'image'}:
        text = node.get_text(' ' if tag == 'table' else '', strip=False)
        yield {'tag': tag, 'id': node.get('id'), 'text': clean_text(text), 'image_refs': image_sources(node)}
        return
    pending = []
    pending_images = []
    for child in node.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            pending.append(str(child))
            continue
        if not isinstance(child, Tag):
            continue
        name = local_name(child)
        nested = name in LEAVES | CONTAINERS | {'img', 'image'} or child.find(
            lambda n: local_name(n) in LEAVES | CONTAINERS | {'img', 'image'}) is not None
        if nested:
            text = clean_text(''.join(pending))
            if text or pending_images:
                yield {'tag': tag, 'id': node.get('id'), 'text': text, 'image_refs': pending_images}
            pending, pending_images = [], []
            yield from body_nodes(child)
        else:
            pending.append(child.get_text('', strip=False))
            pending_images.extend(image_sources(child))
    text = clean_text(''.join(pending))
    if text or pending_images:
        yield {'tag': tag, 'id': node.get('id'), 'text': text, 'image_refs': pending_images}


def image_reference(archive, names, current_file, reference, cache):
    src = reference['src']
    result = {'src': src[:2048], 'alt': reference['alt'][:1000]}
    if len(src) > 2048:
        return dict(result, status='reference_too_long', src_truncated=True)
    parsed = urlsplit(src)
    if parsed.scheme or parsed.netloc:
        return dict(result, status='embedded_not_decoded' if parsed.scheme == 'data' else 'external_not_fetched')
    raw = unquote(parsed.path)
    member = posixpath.normpath(posixpath.join(posixpath.dirname(current_file), raw))
    if not raw or raw.startswith('/') or '\\' in raw or member == '..' or member.startswith('../'):
        return dict(result, status='invalid_asset_reference')
    result['member'] = member
    if names.count(member) != 1:
        return dict(result, status='missing_asset' if member not in names else 'ambiguous_asset')
    if member not in cache:
        info = archive.getinfo(member)
        if info.file_size > MAX_IMAGE_BYTES:
            cache[member] = {'status': 'asset_too_large', 'bytes': info.file_size}
        else:
            with archive.open(info) as stream:
                data = stream.read(MAX_IMAGE_BYTES + 1)
            cache[member] = ({'status': 'asset_too_large', 'bytes': len(data)} if len(data) > MAX_IMAGE_BYTES else
                             {'status': 'present', 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    return dict(result, **cache[member])


def read_body(epub_path, params):
    file = required_str(params, 'file')
    offset = optional_int(params, 'offset', 0, minimum=0)
    limit = optional_int(params, 'limit', 50, minimum=1)
    if limit > 200:
        raise BcaError('read limit 最大200')
    if (file.startswith('/') or '\\' in file or '..' in file.split('/')
            or posixpath.normpath(file) != file or urlsplit(file).scheme
            or not file.lower().endswith(('.xhtml', '.html', '.htm'))):
        raise BcaError('read file须是ZIP内精确的相对XHTML成员名')
    try:
        with zipfile.ZipFile(epub_path) as archive:
            names = archive.namelist()
            if names.count(file) != 1:
                raise BcaError('XHTML成员不存在或有重名歧义：{}；示例成员：{}'.format(
                    file, ', '.join(n for n in names if n.lower().endswith(('.xhtml', '.html', '.htm')))[:1500]))
            info = archive.getinfo(file)
            if info.file_size > MAX_XHTML_BYTES:
                raise BcaError('XHTML超过只读解压上限：{} bytes'.format(info.file_size))
            with archive.open(info) as stream:
                data = stream.read(MAX_XHTML_BYTES + 1)
            if len(data) > MAX_XHTML_BYTES:
                raise BcaError('XHTML超过只读解压上限')
            decoded = data.decode('utf-8', errors='replace')
            soup = BeautifulSoup(decoded, 'html.parser')
            head = soup.find(lambda n: local_name(n) == 'head')
            title = head.find(lambda n: local_name(n) == 'title') if head else None
            head_title = clean_text(title.get_text()) if title else ''
            for unwanted in list(soup.find_all(lambda n: local_name(n) in {'head', 'title', 'script', 'style', 'template', 'annotation', 'annotation-xml'} or n.has_attr('hidden'))):
                if unwanted.parent is not None:
                    unwanted.decompose()
            body = soup.find(lambda n: local_name(n) == 'body')
            if body is None:
                raise BcaError('XHTML没有body，不把head或文档碎片冒充正文')
            for br in body.find_all(lambda n: local_name(n) == 'br'):
                br.replace_with('\n')
            records = []
            block_count = 0
            for node in body_nodes(body):
                text, images = node['text'], node.pop('image_refs')
                if not text and not images:
                    continue
                for start in range(0, max(len(text), 1), TEXT_CHUNK_CHARS):
                    records.append(dict(node, index=len(records), block_index=block_count,
                                        text=text[start:start + TEXT_CHUNK_CHARS], text_offset=start,
                                        text_total_chars=len(text), text_continues=start + TEXT_CHUNK_CHARS < len(text),
                                        image_refs=images if start == 0 else []))
                block_count += 1
            output, chars, cache = [], 0, {}
            for record in records[offset:offset + limit]:
                if output and chars + len(record['text']) > MAX_OUTPUT_CHARS:
                    break
                row = dict(record)
                references = row.pop('image_refs')
                row['images'] = [image_reference(archive, names, file, ref, cache) for ref in references[:MAX_BLOCK_IMAGE_REFS]]
                row['image_refs_total'] = len(references)
                row['images_truncated'] = len(references) > MAX_BLOCK_IMAGE_REFS
                output.append(row)
                chars += len(row['text'])
            next_offset = offset + len(output)
            return {'epub': str(epub_path), 'file': file, 'head_title': head_title[:TEXT_CHUNK_CHARS],
                    'file_sha256': hashlib.sha256(data).hexdigest(), 'has_replacement_character': '\ufffd' in decoded,
                    'head_title_truncated': len(head_title) > TEXT_CHUNK_CHARS,
                    'scope': 'DOM body; excludes head/script/style/template/annotation/hidden; CSS and pixel layout not evaluated; image SHA proves identity, not visual correctness',
                    'body_blocks': output, 'body_blocks_total': block_count, 'total': len(records),
                    'offset': offset, 'truncated': next_offset < len(records),
                    'next_offset': next_offset if next_offset < len(records) else None}
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        raise BcaError('EPUB正文读取失败：{}'.format(exc)) from exc
