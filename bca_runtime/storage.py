"""Local run state, immutable baselines and a process-held exclusive lock."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import shutil
import uuid


class RuntimeErrorBase(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def within(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def tree_manifest(root):
    root = Path(root).resolve()
    files = []
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise RuntimeErrorBase('书籍目录含链接，拒绝跨目录复制或读取：' + str(path))
        if not within(path, root):
            raise RuntimeErrorBase('书籍路径超出输入目录：' + str(path))
        if path.is_file():
            files.append({'path': path.relative_to(root).as_posix(), 'sha256': sha256(path)})
    return files


def check_baseline(run):
    meta = read_json(Path(run) / 'run.json')
    for key, prefix in [('work', 'book/work'), ('baseline', 'book/baseline'), ('pdf', 'book/inputs')]:
        raw = Path(meta[key])
        target = Path(run) / raw
        if raw.is_absolute() or '..' in raw.parts or not within(target, Path(run) / prefix):
            raise RuntimeErrorBase('运行清单路径越界，拒绝继续：' + key)
    baseline = Path(run) / meta['baseline']
    if tree_manifest(baseline) != meta['baseline_manifest']:
        raise RuntimeErrorBase('起始草稿基线发生变化，拒绝继续或伪造对照')
    if sha256(Path(run) / meta['pdf']) != meta['pdf_sha256']:
        raise RuntimeErrorBase('授权PDF身份发生变化，拒绝继续')
    return meta


def prepare(source, pdf, run, *, allow_upload=False, baseline=None):
    source, pdf, run = Path(source).resolve(), Path(pdf).resolve(), Path(run).resolve()
    baseline_source = Path(baseline).resolve() if baseline is not None else source
    if baseline_source.name != source.name:
        raise RuntimeErrorBase('原草稿与当前工作副本必须保留同一书籍stem')
    if run.exists() or within(run, source) or within(run, baseline_source):
        raise RuntimeErrorBase('运行目录必须全新，且不能位于输入书籍目录内')
    if within(run, Path('D:/My_Library')):
        raise RuntimeErrorBase('开发端MVP运行目录不得写入用户书库')
    if not source.is_dir() or not pdf.is_file() or pdf.suffix.lower() != '.pdf':
        raise RuntimeErrorBase('需要已有草稿目录和真实PDF文件')
    if not isinstance(read_json(source / 'structure.json'), dict) or not isinstance(read_json(source / 'popo_blocks.json'), list):
        raise RuntimeErrorBase('输入不是有效的单书草稿')
    manifest = tree_manifest(source)
    if not isinstance(read_json(baseline_source / 'structure.json'), dict) or not isinstance(read_json(baseline_source / 'popo_blocks.json'), list):
        raise RuntimeErrorBase('原始baseline不是有效单书草稿')
    baseline_manifest = tree_manifest(baseline_source)
    preview_book = (source.parent.parent if source.parent.name == 'work'
                    and source.parent.parent.name == 'book' else None)
    preview_source = preview_book / '_bca_previews' if preview_book else None
    if preview_source is not None and preview_source.exists():
        if not preview_source.is_dir():
            raise RuntimeErrorBase('页图证据路径必须是目录')
        if within(run, preview_book):
            raise RuntimeErrorBase('运行目录不得位于输入页图证据根内')
        preview_manifest = tree_manifest(preview_source)
    else:
        preview_manifest = None
    if any(Path(item['path']).name.lower().startswith('.env')
           for item in manifest + baseline_manifest + (preview_manifest or [])):
        raise RuntimeErrorBase('输入书籍目录包含密钥配置，拒绝复制')
    pdf_sha = sha256(pdf)
    run.mkdir(parents=True, exist_ok=False)
    try:
        work = run / 'book/work' / source.name
        baseline = run / 'book/baseline' / source.name
        work.parent.mkdir(parents=True)
        baseline.parent.mkdir(parents=True)
        shutil.copytree(source, work)
        shutil.copytree(baseline_source, baseline)
        staged_pdf = run / 'book/inputs' / (source.name + '.pdf')
        staged_pdf.parent.mkdir()
        shutil.copy2(pdf, staged_pdf)
        if preview_manifest is not None:
            preview_target = run / 'book' / '_bca_previews'
            shutil.copytree(preview_source, preview_target)
            if tree_manifest(preview_target) != preview_manifest:
                raise RuntimeErrorBase('页图证据复制期间发生变化；保留未完成副本供检查')
        if tree_manifest(work) != manifest or tree_manifest(baseline) != baseline_manifest or sha256(staged_pdf) != pdf_sha:
            raise RuntimeErrorBase('输入复制期间发生变化；保留未完成副本供检查')
        meta = {'schema': 1, 'created': now(), 'source': str(source),
                'work': work.relative_to(run).as_posix(), 'baseline': baseline.relative_to(run).as_posix(),
                'pdf': staged_pdf.relative_to(run).as_posix(), 'pdf_sha256': pdf_sha,
                'baseline_source': str(baseline_source), 'baseline_manifest': baseline_manifest,
                'work_origin_manifest': manifest, 'upload_authorized': bool(allow_upload)}
        write_json(run / 'run.json', meta)
        write_json(run / 'state.json', {'status': 'prepared', 'time': now()})
        return meta
    except BaseException:
        write_json(run / 'prepare-failed.json', {'time': now(), 'status': 'prepare_failed'})
        raise


@contextmanager
def exclusive(run, *, create=True):
    """The OS releases this lock on crash; a stale PID never authorizes killing."""
    path = Path(run) / '.runner.lock'
    stream = path.open('a+b' if create else 'r+b')
    acquired = False
    try:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b'1')
            stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        acquired = True
        yield
    except OSError as exc:
        if not acquired:
            raise RuntimeErrorBase('已有宿主占用该运行目录') from exc
        raise
    finally:
        if acquired:
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_UN)
        stream.close()


def active(run):
    if not (Path(run) / '.runner.lock').exists():
        return False
    try:
        with exclusive(run, create=False):
            return False
    except RuntimeErrorBase:
        return True


def status(run):
    state = read_json(Path(run) / 'state.json')
    live = active(run)
    return dict(state, host_active=live, recovery_needed=(not live and state['status'] in ['starting', 'running', 'stopping']))


def request_stop(run):
    state = status(run)
    if not state['host_active']:
        raise RuntimeErrorBase('没有活动宿主；保留原状态，可检查后恢复会话')
    token = state.get('attempt_id')
    if not token:
        raise RuntimeErrorBase('活动宿主尚未登记回合，暂不发送停止请求')
    write_json(Path(run) / 'stop.request.json', {'attempt_id': token, 'time': now()})
    return {'stop_requested': True, 'attempt_id': token, 'atomic_rollback': False}
