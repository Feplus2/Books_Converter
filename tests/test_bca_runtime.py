"""Developer host recovery and fail-closed boundaries; no model requests."""
from pathlib import Path
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bca import TOOLS
from bca_runtime import storage
from bca_runtime.adapter.guard import Guard, GuardError
from bca_runtime.events import Redactor, summarize
from bca_runtime.runner import run_session
from bca_runtime import runtime


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / '原始书名'
        self.source.mkdir()
        storage.write_json(self.source / 'structure.json', {})
        storage.write_json(self.source / 'popo_blocks.json', [])
        (self.source / 'epub').mkdir()
        (self.source / 'epub/book.epub').write_bytes(b'original epub')
        self.pdf = self.root / 'book.pdf'
        self.pdf.write_bytes(b'%PDF-original')
        self.run = self.root / 'run'
        self.meta = storage.prepare(self.source, self.pdf, self.run, allow_upload=True)
        self.work = self.run / self.meta['work']
        self.settings = {'node': 'explicit-node', 'dsh_bin': 'explicit-dsh', 'provider': 'deepseek-official',
                         'model': 'deepseek-flash', 'endpoint': 'https://api.deepseek.com/anthropic'}

    def execute(self, factory, **kwargs):
        return run_session(self.run, self.root / 'runtime.json', _factory=factory,
                           _validate=lambda _: self.settings, **kwargs)


class StorageTest(Fixture):
    def test_readout_matches_actor_scope_and_marks_missing_exam_unexecuted(self):
        from bca import BcaContext, call_tool
        from bca_runtime.readout import readout
        import fitz
        with zipfile.ZipFile(self.source / 'epub/book.epub', 'w') as archive:
            archive.writestr('EPUB/chapter.xhtml', '<html><head><title>Test</title></head><body><h1>Test</h1><p>Body.</p></body></html>')
        pdf = self.root / 'real.pdf'
        document = fitz.open()
        document.new_page().insert_text((40,40), 'Body.')
        document.save(pdf)
        document.close()
        run = self.root / 'real-run'
        meta = storage.prepare(self.source, pdf, run)
        work = run / meta['work']
        actor = BcaContext(work, run / 'book', run / meta['pdf'])
        expected = call_tool('verify', {}, actor)
        original = storage.tree_manifest(work)
        (run / 'attempts' / 'attempt-a').mkdir(parents=True)
        event = {'type': 'tool/call', 'seq': 7, 'data': {
            'callId': 'unpaired-render', 'name': 'mcp__bca__render_outputs',
            'arguments': json.dumps({'dry_run': False, 'formats': ['epub']})}}
        (run / 'attempts' / 'attempt-a' / 'events.jsonl').write_text(
            json.dumps(event) + '\n', encoding='utf-8')
        report = storage.read_json(readout(run)['report'])
        audit = report['attempt_metrics'][0].get('write_audit')
        self.assertIsNotNone(audit)
        self.assertEqual(audit['unpaired_apply_calls'], [
            {'seq': 7, 'tool': 'render_outputs', 'call_id': 'unpaired-render'}])
        self.assertEqual(report['checks']['exam_verify'], expected)
        self.assertEqual(report['execution_statuses']['exam_verify']['execution'], 'not_executed')
        self.assertIsNone(report['book_accepted'])
        self.assertEqual(original, storage.tree_manifest(work))

    def test_independent_review_retains_original_baseline_and_current_candidate(self):
        baseline = self.root / 'original' / self.source.name
        baseline.parent.mkdir()
        shutil.copytree(self.source, baseline)
        (self.source / 'epub/book.epub').write_bytes(b'candidate epub')
        destination = self.root / 'review'
        meta = storage.prepare(self.source, self.pdf, destination, allow_upload=True, baseline=baseline)
        self.assertEqual((destination / meta['work'] / 'epub/book.epub').read_bytes(), b'candidate epub')
        self.assertEqual((destination / meta['baseline'] / 'epub/book.epub').read_bytes(), b'original epub')
        storage.check_baseline(destination)

    def test_prepare_preserves_run_previews_without_recursive_copy(self):
        from bca import BcaContext
        from bca.evidence import checked_page_evidence

        source_book = self.root / 'source-run' / 'book'
        source_work = source_book / 'work' / self.source.name
        source_work.parent.mkdir(parents=True)
        shutil.copytree(self.source, source_work)
        preview = source_book / '_bca_previews' / '20261114-202744' / 'page_p010.png'
        preview.parent.mkdir(parents=True)
        preview.write_bytes(b'page-image-evidence')
        evidence = {'kind': 'page_image', 'detail': 'p10注文页图',
                    'path': '_bca_previews/20261114-202744/page_p010.png',
                    'sha256': storage.sha256(preview), 'page': 10}
        storage.write_json(source_work / 'footnote_bindings.json', {
            'version': 1, 'book': self.source.name,
            'bindings': [{'marker_block_id': 1, 'page': 9, 'marker': '[1]',
                          'note_block_id': 2, 'confidence': 'medium',
                          'evidence': [evidence]}],
        })

        destination = self.root / 'review-with-previews'
        meta = storage.prepare(source_work, self.pdf, destination, allow_upload=True)
        actor = BcaContext(destination / meta['work'], destination / 'book',
                           destination / meta['pdf'])
        checked = checked_page_evidence(actor, evidence, 'footnote')
        self.assertEqual(checked['path'], evidence['path'])
        self.assertEqual(checked['sha256'], evidence['sha256'])
        self.assertEqual(checked['page'], 10)
        self.assertEqual((destination / 'book' / evidence['path']).read_bytes(),
                         b'page-image-evidence')
        self.assertEqual(preview.read_bytes(), b'page-image-evidence')

        plain_run = self.root / 'plain-review'
        storage.prepare(self.source, self.pdf, plain_run)
        self.assertFalse((plain_run / 'book' / '_bca_previews').exists())
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.prepare(source_work, self.pdf, source_book / 'nested-review')
        self.assertFalse((source_book / 'nested-review').exists())

    def test_baseline_from_other_stem_refused_without_copying(self):
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.prepare(self.source, self.pdf, self.root / 'review', baseline=self.root / 'other')
        self.assertFalse((self.root / 'review').exists())
    def test_copies_preserve_source_and_basename(self):
        original = storage.tree_manifest(self.source)
        self.assertEqual(self.work.name, self.source.name)
        self.assertEqual(storage.tree_manifest(self.work), original)
        (self.work / 'popo_blocks.json').write_text('[{"id":1}]', encoding='utf-8')
        self.assertEqual(storage.tree_manifest(self.source), original)
        storage.check_baseline(self.run)

    def test_existing_destination_or_recursive_copy_refused(self):
        original = storage.tree_manifest(self.run)
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.prepare(self.source, self.pdf, self.run)
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.prepare(self.source, self.pdf, self.source / 'nested')
        self.assertEqual(storage.tree_manifest(self.run), original)

    def test_tampered_baseline_and_pdf_refuse_before_model(self):
        for path in [self.run / self.meta['baseline'] / 'structure.json', self.run / self.meta['pdf']]:
            original = path.read_bytes()
            path.write_bytes(b'changed')
            with self.assertRaises(storage.RuntimeErrorBase):
                self.execute(lambda **_: self.fail('model must not start'))
            path.write_bytes(original)

    def test_manifest_path_escape_refused(self):
        meta = dict(self.meta, baseline=str(self.source))
        storage.write_json(self.run / 'run.json', meta)
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.check_baseline(self.run)

    def test_no_upload_consent_refuses_before_model(self):
        storage.write_json(self.run / 'run.json', dict(self.meta, upload_authorized=False))
        with self.assertRaises(storage.RuntimeErrorBase):
            self.execute(lambda **_: self.fail('model must not start'))

    def test_process_lock_blocks_concurrent_writer_and_releases(self):
        with storage.exclusive(self.run):
            self.assertTrue(storage.active(self.run))
            with self.assertRaises(storage.RuntimeErrorBase):
                with storage.exclusive(self.run):
                    self.fail('must not acquire')
        self.assertFalse(storage.active(self.run))

    def test_dead_host_status_reports_recovery_without_killing(self):
        storage.write_json(self.run / 'state.json', {'status': 'running', 'session_id': 's1'})
        state = storage.status(self.run)
        self.assertTrue(state['recovery_needed'])
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.request_stop(self.run)

    def test_secret_file_rejected_without_destination(self):
        (self.source / '.env').write_text('secret', encoding='utf-8')
        destination = self.root / 'second'
        with self.assertRaises(storage.RuntimeErrorBase):
            storage.prepare(self.source, self.pdf, destination)
        self.assertFalse(destination.exists())


class FakeHarness:
    def __init__(self, *, extra_tool=False, block=False, mutate=None, **kwargs):
        self.env = kwargs['env']
        self.extra_tool, self.block, self.mutate = extra_tool, block, mutate
        self.closed = threading.Event()
        self.entered = threading.Event()
        self.preflight_permitted = None
        self.task_permitted = None
        self.task_calls = 0
        self.resumed = None
        self.client = SimpleNamespace(next_request=self.no_request, _proc=SimpleNamespace(poll=lambda: 0))

    @staticmethod
    def no_request():
        raise RuntimeError('transport closed')

    def start(self):
        pass

    def close(self):
        self.closed.set()

    def start_session(self):
        self.id = 'same-session'
        self.turn = 0
        return self

    def resume_session(self, session_id):
        self.resumed = session_id
        return self.start_session()

    def run(self, prompt, on_notification):
        self.turn += 1
        self.last_prompt = prompt
        permitted = Path(self.env['BCA_RUNTIME_WRITE_PERMIT']).exists()
        if self.turn == 1:
            self.preflight_permitted = permitted
            names = ['mcp__bca__' + name for name in TOOLS]
            if self.extra_tool:
                names.append('native_exec')
            events = [{'type': 'request/header', 'data': {'header': {'tools': [{'name': n} for n in names]}}}]
        else:
            self.task_calls += 1
            self.task_permitted = permitted
            self.entered.set()
            if self.mutate:
                self.mutate()
            if self.block:
                if not self.closed.wait(10):
                    raise RuntimeError('test timed out')
                raise RuntimeError('transport closed during task')
            events = [{'type': 'assistant/message', 'data': {'text': os.environ.get('BCA_TEST_SECRET', 'done')}}]
        for event in events:
            on_notification(SimpleNamespace(method='session.event', payload={'sessionId': self.id, 'event': event}))
        return SimpleNamespace(events=events, finish_reason='completed',
                               final_response=os.environ.get('BCA_TEST_SECRET', 'done'))


class RunnerTest(Fixture):
    def test_default_whole_book_requires_source_checks_without_narrowing_scope(self):
        state = self.execute(self.factory())
        self.assertEqual(state['focus'], 'whole-book')
        self.assertIn('全书任务中的来源完整性必做步骤', self.harness.last_prompt)
        self.assertIn('每个空识别文字框必须', self.harness.last_prompt)
        self.assertNotIn('本轮范围限定为', self.harness.last_prompt)

    def test_default_source_workflow_does_not_filter_out_matter_roles(self):
        self.execute(self.factory())
        for token in ['types=["text"]', 'popo_diff_stage1', 'stage1_only']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_rereads_omitted_source_regions(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        self.assertIn('render_page的image_elided/omitted_pages', prompt)
        start = prompt.index('render_page的image_elided/omitted_pages')
        clause = prompt[start:prompt.index('。', start)]
        for token in ['待核空框', '原bbox', '不能只读同页其它区域', '保持待证']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_requires_source_gate_before_repairs(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        for token in ['修复动作前', 'source_block_coverage', '只需记账',
                      'popo_insert(mode="stage1")', 'MD/TeX']:
            with self.subTest(token=token):
                self.assertIn(token, prompt)
        self.assertLess(prompt.index('修复动作前'), prompt.index('render_outputs'))

    def test_default_workflow_requires_note_identity_and_continuation_order(self):
        self.execute(self.factory())
        for token in ['back_matter.notes', '无号续段', '下一章标题前']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_restores_proven_heading_level_before_attachment(self):
        self.execute(self.factory())
        for token in ['已是 title', 'level=-1', '部/章主标题', '恢复有效 level',
                      '不能单凭 title_level', 'structure_rebuild 不是必经步骤',
                      '不默认重建整树']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_restores_missing_heading_attachment_source_first(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        self.assertIn('先导来源仍在Stage1但不在Popo', prompt)
        start = prompt.index('先导来源仍在Stage1但不在Popo')
        clause = prompt[start:prompt.index('。', start)]
        for token in ['popo_insert(mode="stage1")', '保留source_label',
                      '再写heading_attachments', '不得对不存在的Popo块建立归属']:
            with self.subTest(token=token):
                self.assertIn(token, clause)
        self.assertLess(clause.index('popo_insert(mode="stage1")'),
                        clause.index('再写heading_attachments'))

    def test_default_workflow_attaches_existing_chapter_number_sources(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        self.assertIn('已在Popo的text先导', prompt)
        start = prompt.index('原页已证的章号／部号')
        clause = prompt[start:prompt.index('。', start)]
        for token in ['source_label=header/page_number', '必须重读SHA', '建立归属',
                      '不得作为运行页眉或普通页码排除', '逐章核实际章首']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_disposes_heading_lead_source_gaps(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        self.assertIn('若source_heading_lead_coverage.total>0', prompt)
        start = prompt.index('若source_heading_lead_coverage.total>0')
        clause = prompt[start:prompt.index('。', start)]
        for token in ['stage1_idx', 'page', '原页', 'source_label=header/page_number',
                      'OCR漏识别', '原source_id', 'popo_insert(mode="stage1")',
                      'popo_insert_text', '合成', '先审归档', '重读新块SHA',
                      'heading_attachments', '不得重复插入']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_reviews_exact_book_title_running_heads(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        self.assertIn('readability_scan的book_title_match=true', prompt)
        start = prompt.index('readability_scan的book_title_match=true')
        clause = prompt[start:prompt.index('。', start)]
        for token in ['repeated_header_text', '原页', '不得仅凭重复次数', '独立章题',
                      'popo_remove', 'Stage1', 'PDF', 'dry_run', '实际三格式']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_rejects_crosspage_sentence_as_heading(self):
        self.execute(self.factory())
        for token in ['已有正级 title', '跨页续行', '未完句', '恢复 text',
                      '真实 contd', '不将未完句当新章', 'page_edge_unterminated',
                      'next_block.type=title', '两页原图', '不得只看 title 所在页']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_reviews_excluded_sources_and_graphic_imprints(self):
        self.execute(self.factory())
        for token in ['keep=false', '自动nav不能替代印刷目录', '页码',
                      '图形社标不等于OCR箭头文字', '真实裁图']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_requires_toc_exclusion_reconciliation(self):
        self.execute(self.factory())
        for token in ['source_toc_exclusion_coverage', '用于nav',
                      'format consistent', '具体排除依据']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_reviews_reverse_index_ranges_without_guessing(self):
        self.execute(self.factory())
        for token in ['source_index_range_coverage', '倒序页码',
                      '不得自动补数字', '合法缩写区间']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_restores_proven_notes_subheading_level(self):
        self.execute(self.factory())
        for token in ['主NOTES', '注节而非正文新章', '主标题level不变',
                      '仅恢复其子级level', 'title_level不能代替页图']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_preserves_collection_and_barcode_sources(self):
        self.execute(self.factory())
        for token in ['馆藏贴标', '条码', 'EAN', '非作者正文', 'back_matter',
                      '不得因渲染缺陷撤销已证后页范围']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_reviews_matter_contd_against_source_pages(self):
        self.execute(self.factory())
        for token in ['前后页', '显式 contd', '独立书目', '出版信息',
                      '不得仅因非句末', '仅清除被原页否证的 contd',
                      '保留合法跨页续段', '具体未决原因']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_does_not_treat_empty_body_contd_chain_as_bookwide_clearance(self):
        self.execute(self.factory())
        for token in ['paragraph_continuation', 'review', 'contd_chain=0',
                      '正文范围', '前后页', '原页', '三格式', '逐项核销',
                      '不自动清除 contd']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_syncs_proven_source_text_correction_hash(self):
        self.execute(self.factory())
        for token in ['source_text_correction=true', 'source_text_policy="aggressive"',
                      '重新 popo_list', 'source_sha256', 'target_sha256',
                      '不得只改文字使既有归属失效']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_checks_whole_attachment_region_before_crop(self):
        self.execute(self.factory())
        for token in ['完整附属区域', '所有可见行', '浅色', '机器条码',
                      '邻近来源行', '不得重叠重复', '覆盖不全须补缺失区域']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_crosschecks_proven_ocr_errors_before_correction(self):
        self.execute(self.factory())
        for token in ['pdf_read(mode="page", vlm=false)', '来源体例',
                      '必须按已证错字执行', '不得把保守缺省当作跳过理由']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_preserves_distinct_title_punctuation(self):
        self.execute(self.factory())
        for token in ['同一标题在正文与印刷目录中的标点可各自不同',
                      '不得为统一体例改源字', '分别按各页原图与原文保留']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_covers_fully_unrecognized_attachment_regions(self):
        self.execute(self.factory())
        for token in ['不得只围绕空文本框', '完全漏识别行', '旧裁图bbox',
                      '未覆盖的可见内容']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_reviews_explicit_contd_entering_source_line_group(self):
        self.execute(self.factory())
        for token in ['自动行组守卫不覆盖显式 contd', '进入首行的 contd',
                      '独立缩进诗行', '正文与前后页']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_does_not_merge_missing_lines_into_neighbor_block(self):
        self.execute(self.factory())
        for token in ['漏识别行', '相邻已有块', '来源行边界', 'source_id',
                      'pdf_crop_image', '不得用合成文本', '不得并入相邻已有块的content']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_restores_proven_source_line_boundaries(self):
        self.execute(self.factory())
        for token in ['独立来源段', '不是自然换行', '保留为真实首行',
                      'popo_insert_text(type=text,level=-1,after_id=原块id)',
                      '原source_id、bbox及类型不动', '多行沿新块id顺序锚定',
                      'bca_insert_text/bbox=null', '不得以合成文本代替未亲读原文',
                      '整段stage1_only', 'popo_insert(mode="stage1")']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_requires_actual_source_text_correction(self):
        self.execute(self.factory())
        for token in ['报告中的规范化写法不能代替源字更正', 'source_text_correction=true',
                      'source_text_policy="aggressive"', 'source_sha256', 'target_sha256',
                      '实际三格式']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_rejects_inconsistent_part_letter_ocr(self):
        self.execute(self.factory())
        for token in ['连续编号', '字母I/l', '文字层', '不得只凭单张页图']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_requires_dry_run_for_every_batch(self):
        self.execute(self.factory())
        for token in ['任何批量写操作', '独立 dry_run', '快照不替代 dry_run']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_reviews_low_confidence_pseudo_text_against_source(self):
        self.execute(self.factory())
        for token in ['pseudo_text', 'confidence=low', 'info', 'page/block_id',
                      '实际页图', '合法重复', '真实多字／少字', 'aggressive',
                      '不按run_len自动删字', '不把info当作已证无误']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_default_workflow_requires_explicit_pseudo_text_scan(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        start = prompt.index('自验实际执行')
        end = prompt.index('复查source_toc_exclusion_coverage', start)
        clause = prompt[start:end]
        for token in ['readability_scan(checks=["pseudo_text"])', '至少单独执行一次',
                      '不得只选择其它checks', 'page/block_id', '实际页图']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_reviews_raw_text_note_role_candidates(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        start = prompt.index('自验实际执行')
        end = prompt.index('复查source_toc_exclusion_coverage', start)
        clause = prompt[start:end]
        for token in ['readability_scan(checks=["note_block"])',
                      'source_text_note_role_review', 'page/block_id', '实际页图',
                      '原始Stage1身份', 'popo_update', 'source_label/source_id/bbox/原文',
                      '不得自动改型']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_reconciles_cover_tail_exclusions(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        start = prompt.index('修复动作前先执行diagnose')
        end = prompt.index('修复后render_outputs', start)
        clause = prompt[start:end]
        for token in ['source_cover_exclusion_coverage.total', 'stage1_idx/page',
                      '实际页图', 'QR／条码', 'OCR自评不等于无图', '完整区域',
                      'popo_insert(mode="stage1")', 'pdf_crop_image',
                      '不得自动改keep', '实际三格式']:
            with self.subTest(token=token):
                self.assertIn(token, clause)
        self.assertIn('复查source_cover_exclusion_coverage', prompt)

    def test_default_workflow_reviews_synthetic_image_text_overlap(self):
        self.execute(self.factory())
        prompt = self.harness.last_prompt
        start = prompt.index('自验实际执行')
        end = prompt.index('复查source_toc_exclusion_coverage', start)
        clause = prompt[start:end]
        for token in ['readability_scan(checks=["image_text_overlap"])',
                      'source_label=bca_insert_image', '同页既有文字', '实际裁图',
                      '实际三格式', '不得自动删图或删字', '候选0']:
            with self.subTest(token=token):
                self.assertIn(token, clause)

    def test_default_workflow_uses_existing_restored_footer_channel(self):
        self.execute(self.factory())
        for token in ['原始footer', 'popo_update', 'type=text',
                      'source_label=footer', '原文', 'bbox', 'source_id',
                      '既有恢复footer通道', '普通运行页脚']:
            with self.subTest(token=token):
                self.assertIn(token, self.harness.last_prompt)

    def test_source_focus_is_logged_and_inherited_on_resume(self):
        state = self.execute(self.factory(), focus='source-coverage')
        self.assertEqual(state['focus'], 'source-coverage')
        self.assertIn('每个空识别文字框必须', self.harness.last_prompt)
        state = self.execute(self.factory(), resume=True)
        self.assertEqual(state['focus'], 'source-coverage')
        self.assertIn('每个空识别文字框必须', self.harness.last_prompt)

    def test_unknown_focus_refuses_before_model(self):
        for focus in ['', False, 0, [], {}, 'unknown']:
            with self.subTest(focus=focus), self.assertRaises(storage.RuntimeErrorBase):
                self.execute(lambda **_: self.fail('must not start'), focus=focus)

    def factory(self, **options):
        def create(**kwargs):
            self.harness = FakeHarness(**kwargs, **options)
            return self.harness
        return create

    def test_input_fingerprint_covers_popo_conversion(self):
        state = self.execute(self.factory())
        data = storage.read_json(self.run / 'attempts' / state['attempt_id'] / 'input.json')
        fingerprints = {key.replace('\\', '/'): value for key, value in data['code_sha256'].items()}
        self.assertIn('popo/convert.py', fingerprints)
        self.assertEqual(fingerprints['popo/convert.py'],
                         storage.sha256(runtime.ROOT / 'popo' / 'convert.py'))

    def test_success_opens_write_only_after_preflight_and_closes(self):
        state = self.execute(self.factory())
        self.assertEqual(state['status'], 'completed')
        self.assertFalse(self.harness.preflight_permitted)
        self.assertTrue(self.harness.task_permitted)
        self.assertTrue(self.harness.closed.is_set())
        self.assertFalse(Path(self.harness.env['BCA_RUNTIME_WRITE_PERMIT']).exists())
        self.assertFalse(storage.status(self.run)['host_active'])

    def test_expanded_tool_surface_never_opens_write_or_runs_book(self):
        state = self.execute(self.factory(extra_tool=True))
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(self.harness.task_calls, 0)
        self.assertFalse(Path(self.harness.env['BCA_RUNTIME_WRITE_PERMIT']).exists())

    def test_nonzero_runtime_exit_cannot_report_clean_completion(self):
        factory = self.factory()
        def create(**kwargs):
            harness = factory(**kwargs)
            harness.client._proc = SimpleNamespace(poll=lambda: 1)
            return harness
        state = self.execute(create)
        self.assertEqual(state['status'], 'failed')
        closed = storage.read_json(self.run / 'attempts' / state['attempt_id'] / 'closed.json')
        self.assertFalse(closed['sdk_process_cleanup_verified'])

    def test_readonly_never_grants_write_and_detects_changed_file(self):
        state = self.execute(self.factory(), readonly=True)
        self.assertEqual(state['status'], 'completed')
        self.assertFalse(self.harness.task_permitted)
        state = self.execute(self.factory(mutate=lambda: (self.work / 'bad.txt').write_text('changed')), readonly=True)
        self.assertEqual(state['status'], 'failed')

    def test_stop_preserves_intermediate_book_then_resumes_same_session(self):
        created = threading.Event()
        factory = self.factory(block=True, mutate=lambda: (self.work / 'intermediate.txt').write_text('retained'))
        def create(**kwargs):
            harness = factory(**kwargs)
            created.set()
            return harness
        outcome = {}
        worker = threading.Thread(target=lambda: outcome.update(self.execute(create)))
        worker.start()
        self.assertTrue(created.wait(5))
        self.assertTrue(self.harness.entered.wait(5))
        requested = storage.request_stop(self.run)
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertFalse(requested['atomic_rollback'])
        self.assertEqual(outcome['status'], 'interrupted')
        self.assertTrue((self.work / 'intermediate.txt').exists())
        resumed = self.execute(self.factory(), resume=True)
        self.assertEqual(resumed['status'], 'completed')
        self.assertEqual(self.harness.resumed, 'same-session')
        storage.check_baseline(self.run)

    def test_resume_mode_change_refused(self):
        self.execute(self.factory(), readonly=True)
        with self.assertRaises(storage.RuntimeErrorBase):
            self.execute(lambda **_: self.fail('must not launch'), resume=True)

    def test_secrets_and_inline_image_bytes_not_written(self):
        secret = 'a-secret-value-for-test'
        with patch.dict(os.environ, {'BCA_TEST_SECRET': secret}):
            self.execute(self.factory())
            log = '\n'.join(p.read_text(encoding='utf-8') for p in (self.run / 'attempts').rglob('*') if p.is_file())
            self.assertNotIn(secret, log)
            self.assertEqual(Redactor()({'bytes': 'A' * 20000})['bytes']['elided_bytes'], 20000)


class GuardTest(Fixture):
    def test_preview_output_cannot_enter_work_baseline_or_input_trees(self):
        guard = self.guard()
        for target in [self.work, self.run / 'book/baseline/new-preview', self.run / 'book/inputs/new-preview']:
            with self.subTest(target=target), self.assertRaises(GuardError):
                guard.check_arguments('render_page', {'pages': [1], 'out_dir': str(target)})
        guard.check_arguments('render_page', {'pages': [1], 'out_dir': str(self.run / 'book/previews')})
        guard.check_arguments('epub_inspect', {'mode': 'nav', 'epub_path': str(self.run / self.meta['baseline'] / 'epub/book.epub')})

    def test_run_root_inside_work_is_rejected_before_default_preview_write(self):
        for run_root in [self.work, self.work / 'nested-run']:
            with self.subTest(run_root=run_root), self.assertRaises(GuardError):
                Guard(self.work, run_root, self.run / self.meta['pdf'])

    def guard(self, **kwargs):
        return Guard(self.work, self.run / 'book', self.run / self.meta['pdf'], **kwargs)

    def test_preflight_permit_fails_closed_then_revokes(self):
        permit = self.run / 'permit'
        guard = self.guard(allow_write=True, write_permit=permit, permit_token='current-attempt')
        for value in [None, 'wrong-attempt', 'current-attempt']:
            if value is not None:
                permit.write_text(value)
            if value == 'current-attempt':
                guard.check_tool('popo_update')
            else:
                with self.assertRaises(GuardError):
                    guard.check_tool('popo_update')
        permit.unlink()
        with self.assertRaises(GuardError):
            guard.check_tool('popo_update')

    def test_permit_inside_book_and_missing_permit_refused(self):
        for params in [{}, {'write_permit': self.work / 'permit', 'permit_token': 'a'}]:
            with self.assertRaises(GuardError):
                self.guard(allow_write=True, **params)

    def test_readonly_and_external_ocr_refused_local_control_allowed(self):
        guard = self.guard()
        with self.assertRaises(GuardError):
            guard.check_tool('popo_update')
        for args in [{'mode': 'vlm'}, {'mode': ' VLM '}, {'mode': 'page', 'vlm': True}]:
            with self.assertRaises(GuardError):
                guard.check_arguments('pdf_read', args)
        guard.check_arguments('pdf_read', {'mode': 'page', 'vlm': False})

    def test_model_cannot_read_host_records_or_other_books(self):
        guard = self.guard()
        for path in [self.run / 'runtime-home/secret.json', self.root / 'other.epub']:
            with self.assertRaises(GuardError):
                guard.check_arguments('epub_inspect', {'epub_path': str(path), 'mode': 'nav'})


class RuntimePinTest(Fixture):
    def setUp(self):
        super().setUp()
        self.node = self.root / 'node.exe'
        self.node.write_bytes(b'node-artifact')
        self.bin = self.root / 'npm/node_modules/@deepseek-ai/dsh/lib/bin.js'
        self.bin.parent.mkdir(parents=True)
        self.bin.write_bytes(b'dsh-entrypoint')
        storage.write_json(self.bin.parent.parent / 'package.json', {'version': runtime.DSH_VERSION})
        storage.write_json(self.root / 'npm/package-lock.json', {'locked': True})
        self.configuration = self.root / 'runtime.json'
        self.version_patch = patch.object(runtime, 'version', side_effect=lambda name:
            runtime.SDK_VERSION if name == 'deepseek-harness-sdk' else runtime.MCP_VERSION)
        self.output_patch = patch.object(runtime.subprocess, 'check_output', return_value=runtime.NODE_VERSION)
        self.version_patch.start()
        self.output_patch.start()
        self.addCleanup(self.version_patch.stop)
        self.addCleanup(self.output_patch.stop)

    def test_changed_binary_cannot_pass_unchanged_version(self):
        runtime.configure(self.node, self.bin, self.configuration)
        self.node.write_bytes(b'modified-same-version')
        with self.assertRaises(storage.RuntimeErrorBase):
            runtime.validate(self.configuration)

    def test_endpoint_tamper_and_silent_reconfigure_refused(self):
        data = runtime.configure(self.node, self.bin, self.configuration)
        data['endpoint'] = 'https://other.example/upload'
        storage.write_json(self.configuration, data)
        with self.assertRaises(storage.RuntimeErrorBase):
            runtime.validate(self.configuration)
        with self.assertRaises(storage.RuntimeErrorBase):
            runtime.configure(self.node, self.bin, self.configuration)

    def test_unknown_sdk_version_cannot_create_configuration(self):
        with patch.object(runtime, 'version', return_value='unverified'):
            with self.assertRaises(storage.RuntimeErrorBase):
                runtime.configure(self.node, self.bin, self.configuration)
        self.assertFalse(self.configuration.exists())


class MetricsTest(unittest.TestCase):
    def test_temporary_upload_signatures_are_removed_but_task_path_survives(self):
        value = Redactor()('PUT https://uploads.example/task/book.pdf?Expires=123&AccessKeyId=EXAMPLE_ID&Signature=EXAMPLE_SIGNATURE 200')
        self.assertIn('https://uploads.example/task/book.pdf', value)
        self.assertNotIn('EXAMPLE_ID', value)
        self.assertNotIn('EXAMPLE_SIGNATURE', value)

    def test_check_statuses_distinguish_execution_error_missing_exam_and_real_failures(self):
        from bca_runtime.readout import classify_checks
        checks = {'quality_gate': {'ok': True, 'quality_gate': {'status': 'pending_evidence'}},
                  'formats': {'ok': True, 'consistent': False}, 'nav': {'ok': True, 'nav': []},
                  'links': {'ok': True, 'valid': True},
                  'content_comparison': {'ok': False, 'error': 'cannot read file'},
                  'exam_verify': {'ok': False, 'error': 'missing reports'}}
        states = classify_checks(checks, exam_available=False)
        self.assertEqual(states['quality_gate']['verdict'], 'pending_evidence')
        self.assertEqual(states['formats']['verdict'], 'fail')
        self.assertEqual(states['nav']['verdict'], 'information')
        self.assertEqual(states['links']['verdict'], 'pass')
        self.assertEqual(states['content_comparison']['execution'], 'execution_error')
        self.assertEqual(states['exam_verify']['execution'], 'not_executed')
        self.assertEqual(classify_checks({'quality_gate': {'ok': True}}, True)['quality_gate']['execution'], 'execution_error')

    def test_equal_usage_on_different_steps_is_not_deduplicated(self):
        events = [{'type': 'assistant/message', 'data': {'turn': 1, 'step': step, 'usage': {'totalTokens': 100}}}
                  for step in [1, 2, 2]]
        summary = summarize(events)
        self.assertEqual(summary['usage_reported_steps'], 2)
        self.assertEqual(summary['usage_total']['totalTokens'], 200)

    def test_repeated_call_id_counts_once_without_inventing_unreported_usage(self):
        events = [{'type': 'tool/call', 'data': {'callId': 'same', 'name': 'mcp__bca__render_page'}}] * 2
        summary = summarize(events)
        self.assertEqual(summary['tool_calls'], 1)
        self.assertEqual(summary['usage_total'], {})

    def test_write_call_pairs_require_independent_matching_dry_run(self):
        from bca_runtime import events as event_tools

        def call(seq, name, arguments):
            return {'type': 'tool/call', 'seq': seq, 'data': {
                'callId': f'call-{seq}', 'name': f'mcp__bca__{name}',
                'arguments': arguments if isinstance(arguments, str) else json.dumps(arguments)}}

        events = [
            call(1, 'render_outputs', {'dry_run': True, 'formats': ['epub']}),
            call(2, 'render_outputs', {'dry_run': False, 'formats': ['epub']}),
            call(3, 'render_outputs', {'dry_run': False, 'formats': ['epub']}),
            call(4, 'pdf_crop_image', {'dry_run': True, 'page': 1}),
            call(5, 'pdf_crop_image', {'dry_run': False, 'page': 2}),
            call(6, 'render_page', {'dry_run': False, 'pages': [1]}),
            call(7, 'render_outputs', {'dry_run': False, 'formats': ['md']}),
            call(8, 'pdf_crop_image', '{bad json'),
        ]
        function = getattr(event_tools, 'summarize_write_calls', None)
        self.assertIsNotNone(function, 'missing write-call pairing audit')
        result = function(events, ['render_outputs', 'pdf_crop_image'])
        self.assertEqual(result['counts'], {'dry_run_calls': 2, 'apply_calls': 4})
        self.assertEqual(result['pairs'], [
            {'dry_seq': 1, 'apply_seq': 2, 'tool': 'render_outputs'}])
        self.assertEqual([row['seq'] for row in result['unpaired_apply_calls']], [3, 5, 7])
        self.assertEqual([row['seq'] for row in result['unused_dry_run_calls']], [4])
        self.assertEqual([row['seq'] for row in result['invalid_calls']], [8])
        self.assertFalse(result['all_apply_calls_have_prior_matching_dry_run'])

    def test_snapshot_create_is_not_mistaken_for_dry_run(self):
        from bca_runtime.events import summarize_write_calls

        def call(seq, action, dry_run):
            args = {'action': action}
            if dry_run is not None:
                args['dry_run'] = dry_run
            return {'type': 'tool/call', 'seq': seq, 'data': {
                'callId': f'snapshot-{seq}', 'name': 'mcp__bca__snapshot',
                'arguments': json.dumps(args)}}

        result = summarize_write_calls([
            call(1, 'create', None),
            call(2, 'diff', None),
            call(3, 'rollback', True),
            call(4, 'rollback', False),
        ], ['snapshot'])
        self.assertEqual(result['counts'], {'dry_run_calls': 1, 'apply_calls': 2})
        self.assertEqual(result['pairs'], [
            {'dry_seq': 3, 'apply_seq': 4, 'tool': 'snapshot'}])
        self.assertEqual(result['unpaired_apply_calls'], [
            {'seq': 1, 'tool': 'snapshot', 'call_id': 'snapshot-1'}])


if __name__ == '__main__':
    unittest.main(verbosity=2)
