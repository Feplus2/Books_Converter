"""Explicit heading attachment safety, tool transactions and shared output tests."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from heading_attachments import block_sha256, resolve_heading_attachments


def block(i, content, kind='text', level=-1, y=.1):
    return dict(id=i, source_id=f'book:{i}', page=1, type=kind, content=content,
                level=level, bbox=[.2, y, .8, y+.05], contd=-1, image=-1)


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.w = Path(self.tmp.name)
        self.blocks = [block(1, 'PART I'), block(2, 'A Real Title', 'title', 1, .3),
                       block(3, 'Normal body ends.', y=.5)]
        self.image = self.w/'heading_evidence'/('a'*64+'.png')
        self.image.parent.mkdir()
        self.image.write_bytes(b'recorded source page')
        digest = hashlib.sha256(self.image.read_bytes()).hexdigest()
        self.image = self.image.rename(self.image.with_name(digest+'.png'))
        self.claim = dict(version=1, source_id='book:1', target_source_id='book:2',
                          source_sha256=block_sha256(self.blocks[0]),
                          target_sha256=block_sha256(self.blocks[1]), page=1,
                          layout='single_column_horizontal', note='Read source page: one heading.',
                          evidence=dict(kind='page_image', path=self.image.relative_to(self.w).as_posix(),
                                        sha256=digest, page=1))

    def resolve(self, blocks=None, claims=None, **kw):
        return resolve_heading_attachments(
            self.blocks if blocks is None else blocks,
            [self.claim] if claims is None else claims, 1, 2, [], str(self.w), **kw)

    def test_pair_and_reversed_array_resolve_without_mutation(self):
        before = copy.deepcopy(self.blocks)
        for blocks in [self.blocks, [self.blocks[1], self.blocks[0], self.blocks[2]]]:
            result = self.resolve(blocks)
            self.assertFalse(result['pending'])
            self.assertEqual(result['source_ids'], {1})
            self.assertEqual(result['by_target'][2]['id'], 1)
        self.assertEqual(self.blocks, before)

    def test_missing_or_empty_declaration_is_noop(self):
        for claims in [None, []]:
            self.assertEqual(self.resolve(claims=[] if claims is None else claims)['by_target'], {})

    def test_rejects_bad_claims_and_preserves_original_blocks(self):
        variants = [dict(source_id='missing'), dict(target_source_id='book:1'),
                    dict(source_sha256='0'*64), dict(target_sha256='0'*64),
                    dict(page=True), dict(page=2), dict(layout='vertical'),
                    dict(note=''), dict(version=True), dict(unexpected=True)]
        for fields in variants:
            with self.subTest(fields=fields):
                claim = dict(self.claim, **fields)
                result = self.resolve(claims=[claim])
                self.assertTrue(result['pending'])
                self.assertFalse(result['by_target'])

    def test_rejects_nonadjacent_crosspage_outside_body_and_section(self):
        cases = []
        cases.append([self.blocks[0], block(9, 'Independent content.'), *self.blocks[1:]])
        for idx, changes in [(1, {'page':2}), (0, {'page':0}),
                             (1, {'level':2}), (0, {'bbox':[.2,.4,.8,.5]}),
                             (0, {'bbox':[0,float('nan'),1,.2]}),
                             (0, {'bbox':[True,.1,.8,.2]})]:
            bs = copy.deepcopy(self.blocks); bs[idx].update(changes)
            if changes.get('level') == 2:
                bs.append(dict(block(4, 'Independent chapter', 'title', 1), page=2))
            cases.append(bs)
        for bs in cases:
            claim = dict(self.claim, source_sha256=block_sha256(bs[0]),
                         target_sha256=block_sha256(next(b for b in bs if b['id']==2)))
            self.assertTrue(self.resolve(bs, [claim])['pending'])

    def test_rejects_duplicate_identity_and_group_conflicts(self):
        self.assertTrue(self.resolve(self.blocks + [dict(self.blocks[0])])['pending'])
        self.assertTrue(self.resolve(claims=[self.claim, self.claim])['pending'])

    def test_rejects_source_contd_style_asset_binding_and_anchor(self):
        for change in [dict(contd=3), dict(style='epigraph'), dict(asset='img.png'),
                       dict(image=2), dict(_anchored=True), dict(type='image')]:
            with self.subTest(change=change):
                bs = copy.deepcopy(self.blocks); bs[0].update(change)
                claim = dict(self.claim, source_sha256=block_sha256(bs[0]))
                self.assertTrue(self.resolve(bs, [claim])['pending'])
        bs = copy.deepcopy(self.blocks); bs[2]['contd'] = 1
        self.assertTrue(self.resolve(bs)['pending'])
        bindings = {'bindings':[{'marker_block_id':1,'note_block_id':3}]}
        self.assertTrue(self.resolve(footnote_bindings=bindings)['pending'])

    def test_evidence_path_hash_page_and_missing_fail_closed(self):
        for evidence in [dict(self.claim['evidence'], path='../outside.png'),
                         dict(self.claim['evidence'], sha256='0'*64),
                         dict(self.claim['evidence'], page=2)]:
            self.assertTrue(self.resolve(claims=[dict(self.claim,evidence=evidence)])['pending'])
        self.image.unlink()
        self.assertTrue(self.resolve()['pending'])

    def test_unreadable_or_malformed_binding_file_is_not_no_binding(self):
        p=self.w/'footnote_bindings.json'
        for raw in ['{bad JSON', '[]', '{"bindings":["not a binding"]}']:
            p.write_text(raw,encoding='utf8')
            self.assertTrue(self.resolve()['pending'])
        p.write_text('{"bindings":[{"marker_block_id":1,"note_block_id":3}]}',encoding='utf8')
        self.assertTrue(self.resolve()['pending'])

    def make_context(self, blocks=None):
        from bca.context import BcaContext
        bs = self.blocks if blocks is None else blocks
        structure = dict(engine='hybrid', popo_blocks_file='popo_blocks.json', metadata={'title':'Book','language':'en'},
                         front_matter=[], back_matter=[], noise_ranges=[], toc_entries=[])
        (self.w/'structure.json').write_text(json.dumps(structure), encoding='utf8')
        (self.w/'popo_blocks.json').write_text(json.dumps(bs), encoding='utf8')
        cache = self.w/'mineru'; cache.mkdir(exist_ok=True)
        cl = [{'type':'text','page_idx':b['page']-1,'text':b['content']} for b in bs]
        (cache/'book_content_list.json').write_text(json.dumps(cl), encoding='utf8')
        (cache/'book.md').write_text('Source.', encoding='utf8')
        ctx = BcaContext(self.w, self.w/'run')
        artifact = ctx.run_dir/'page.png'; artifact.write_bytes(self.image.read_bytes())
        claim = copy.deepcopy(self.claim)
        claim['evidence']['path'] = str(artifact)
        return ctx, claim, cl

    def test_tool_dry_run_apply_rollback_and_hash_read_surface(self):
        from bca.registry import call_tool
        ctx, claim, _ = self.make_context()
        self.image.unlink()  # Exercise creation/removal of a new sealed artifact.
        before = (self.w/'structure.json').read_bytes()
        params = dict(updates=[{'path':'heading_attachments','value':[claim]}], reason='Source page reviewed')
        listed = call_tool('popo_list', {'ids':[1]}, ctx)
        self.assertEqual(listed['blocks'][0]['block_sha256'], claim['source_sha256'])
        dry = call_tool('structure_set', params, ctx)
        self.assertTrue(dry['ok'], dry)
        self.assertFalse(self.image.exists())
        self.assertFalse(ctx.backup_root.exists())
        self.assertEqual((self.w/'structure.json').read_bytes(), before)
        applied = call_tool('structure_set', dict(params,dry_run=False), ctx)
        self.assertTrue(applied['ok'], applied)
        self.assertTrue(self.image.exists())
        self.assertFalse(self.resolve(claims=ctx.structure['heading_attachments'])['pending'])
        rolled = call_tool('snapshot', {'action':'rollback','snapshot':applied['backup'],'dry_run':False}, ctx)
        self.assertTrue(rolled['ok'], rolled)
        self.assertEqual((self.w/'structure.json').read_bytes(), before)
        self.assertFalse(self.image.exists())

    def test_tool_invalid_batch_has_no_book_or_snapshot_writes(self):
        from bca.registry import call_tool
        ctx, claim, _ = self.make_context()
        before = (self.w/'structure.json').read_bytes()
        result = call_tool('structure_set', dict(updates=[
            {'path':'metadata.title','value':'Changed'},
            {'path':'heading_attachments','value':[claim, claim]}], reason='Invalid duplicate',dry_run=False), ctx)
        self.assertFalse(result['ok'])
        self.assertFalse(ctx.backup_root.exists())
        self.assertEqual((self.w/'structure.json').read_bytes(), before)

    def test_tool_write_failure_restores_exact_bytes_and_new_asset(self):
        from unittest.mock import patch
        from bca.registry import call_tool
        from bca.context import write_json_atomic
        ctx, claim, _ = self.make_context(); self.image.unlink()
        before = (self.w/'structure.json').read_bytes()
        def fail_after_replace(path, value):
            write_json_atomic(path, value)
            raise OSError('injected after replace')
        with patch('bca.structure_tools.write_json_atomic', side_effect=fail_after_replace):
            result = call_tool('structure_set', dict(updates=[{'path':'heading_attachments','value':[claim]}],
                               reason='Fault injection',dry_run=False), ctx)
        self.assertFalse(result['ok'], result)
        self.assertEqual((self.w/'structure.json').read_bytes(), before)
        self.assertFalse(self.image.exists())

    def test_external_change_after_read_cannot_reuse_cached_hash(self):
        from bca.registry import call_tool
        ctx, claim, _ = self.make_context()
        _ = ctx.popo_blocks
        bs=copy.deepcopy(self.blocks); bs[0]['content']='New source label'
        (self.w/'popo_blocks.json').write_text(json.dumps(bs),encoding='utf8')
        result=call_tool('structure_set',dict(updates=[{'path':'heading_attachments','value':[claim]}],
                         reason='Stale receipt',dry_run=False),ctx)
        self.assertFalse(result['ok'],result)
        self.assertFalse(ctx.backup_root.exists())

    def test_audit_failure_rolls_back_book_assets_and_partial_log(self):
        from unittest.mock import patch
        from bca.registry import call_tool
        ctx,claim,_=self.make_context();self.image.unlink()
        before=(self.w/'structure.json').read_bytes()
        ctx.action_log_path.write_bytes(b'{"older":"action"}\n')
        audit_before=ctx.action_log_path.read_bytes()
        def failed_audit(*args,**kwargs):
            with ctx.action_log_path.open('ab') as f:f.write(b'partial new action')
            raise OSError('injected audit failure')
        with patch.object(ctx,'record_action',side_effect=failed_audit):
            result=call_tool('structure_set',dict(updates=[{'path':'heading_attachments','value':[claim]}],
                             reason='Audit fault test',dry_run=False),ctx)
        self.assertFalse(result['ok'],result)
        self.assertEqual((self.w/'structure.json').read_bytes(),before)
        self.assertFalse(self.image.exists())
        self.assertEqual(ctx.action_log_path.read_bytes(),audit_before)

    def test_source_toc_anchor_and_no_declaration_caps_remain_untouched(self):
        result=resolve_heading_attachments(self.blocks,[self.claim],1,2,
                 [{'text':'PART I','page':1,'level':1}],str(self.w))
        self.assertTrue(result['pending'])
        from stage3_epub import _render_popo_body
        bs=[block(1,'ORDINARY EMPHASIZED PROSE'),block(2,'Real Chapter','title',1,.3)]
        baseline=_render_popo_body(bs,[],1,2,False,'Book')
        self.assertEqual(baseline,_render_popo_body(bs,[],1,2,False,'Book',heading_attachments=[]))

    def test_real_epub_md_tex_and_owner_share_one_lead(self):
        import zipfile
        from bs4 import BeautifulSoup
        from bca.registry import call_tool
        from bca.scan_tools import _continuation_render_state
        from stage3_epub import _render_popo_body, generate_epub
        from stage3_export import render_unit_md, render_unit_tex, build_units
        for reverse in [False, True]:
            bs = [self.blocks[1],self.blocks[0],self.blocks[2]] if reverse else self.blocks
            ctx, claim, cl = self.make_context(bs)
            result = call_tool('structure_set',dict(updates=[{'path':'heading_attachments','value':[claim]}],
                               reason='Source page reviewed',dry_run=False),ctx)
            self.assertTrue(result['ok'], result)
            units = _render_popo_body(bs,cl,1,1,False,'Book',workdir=str(self.w),
                                     heading_attachments=ctx.structure['heading_attachments'])
            self.assertEqual(len(units),1)
            self.assertEqual(units[0]['title'],'A Real Title')
            self.assertFalse(units[0]['subs'])
            for output in [render_unit_md(units[0]),render_unit_tex(units[0])]:
                self.assertEqual(output.count('PART I'),1)
                self.assertLess(output.index('PART I'),output.index('A Real Title'))
                self.assertLess(output.index('A Real Title'),output.index('Normal body'))
            self.assertTrue(render_unit_tex(units[0]).startswith('\\chapter*{'))
            self.assertNotIn('PART I',render_unit_tex(units[0]).split('\\addcontentsline')[1])
            self.assertEqual(build_units(self.w)[0]['heading_lead']['block_id'],1)
            epub = generate_epub('Book',{'content_list':cl,'images_dir':''},ctx.structure,self.w)
            with zipfile.ZipFile(epub) as z:
                members = [n for n in z.namelist() if 'chapter_' in n and n.endswith('.xhtml')]
                self.assertEqual(len(members),1)
                soup=BeautifulSoup(z.read(members[0]),'html.parser')
                body_text = soup.find('body').get_text()
                self.assertLess(body_text.index('PART I'),body_text.index('A Real Title'))
                nav=z.read('EPUB/nav.xhtml').decode()
                self.assertNotIn('PART I',nav)
            state = _continuation_render_state(bs,ctx)
            self.assertTrue(state['available'],state)
            self.assertEqual(state['owners'][1],state['owners'][2])
            self.assertEqual(state['transitions'][1],'heading_lead')
            self.assertNotEqual(state['owners'][1],state['owners'][3])

    def test_stale_relation_keeps_original_render_and_cannot_pass_gate(self):
        from stage3_epub import _render_popo_body
        from bca.registry import call_tool
        from bca.diagnose_tools import _heading_attachment_gate
        ctx, claim, cl = self.make_context()
        call_tool('structure_set',dict(updates=[{'path':'heading_attachments','value':[claim]}],
                  reason='Source page reviewed',dry_run=False),ctx)
        bs=copy.deepcopy(self.blocks); bs[0]['content']='Changed label'
        (self.w/'popo_blocks.json').write_text(json.dumps(bs),encoding='utf8'); ctx.invalidate()
        pending=[]
        actual=_render_popo_body(bs,cl,1,1,False,'Book',workdir=str(self.w),
                                heading_attachments=ctx.structure['heading_attachments'],heading_diagnostics=pending)
        original=_render_popo_body(bs,cl,1,1,False,'Book',workdir=str(self.w))
        self.assertEqual(actual,original)
        self.assertTrue(pending)
        issues,_=_heading_attachment_gate(ctx,{})
        self.assertEqual(issues[0]['status'],'pending_evidence')
        result=call_tool('diagnose',{'include_global':False},ctx)
        self.assertIn('heading_attachment_invalid',[f['check'] for f in result['findings']])

    def test_translated_lead_and_part_tex_display_do_not_change_nav_title(self):
        from stage3_epub import _render_popo_body
        from stage3_export import render_unit_tex
        units=_render_popo_body(self.blocks,[],1,2,False,'Book',workdir=str(self.w),
                               heading_attachments=[self.claim],translations={'book:1':'PREMIERE PARTIE'})
        self.assertEqual(units[0]['heading_lead']['text'],'PREMIERE PARTIE')
        self.assertEqual(units[0]['title'],'A Real Title')
        unit=dict(units[0],kind='divider')
        tex=render_unit_tex(unit)
        self.assertTrue(tex.startswith('\\part*{'))
        self.assertLess(tex.index('PREMIERE PARTIE'),tex.index('A Real Title'))
        self.assertNotIn('PREMIERE PARTIE',tex.split('\\addcontentsline')[1])

    def test_heading_lead_uses_newline_instead_of_paragraph_macro(self):
        from stage3_export import render_unit_tex
        unit = {"kind": "chapter", "title": "A Real Title",
                "heading_lead": {"html": "PART I"}, "parts": ["<p>Body.</p>"], "subs": []}
        tex = render_unit_tex(unit)
        self.assertIn(r"\normalfont\normalsize PART I\newline", tex)
        self.assertNotIn(r"PART I\par", tex)
        self.assertIn(r"\addcontentsline{toc}{chapter}{A Real Title}", tex)
        self.assertNotIn("PART I", tex.split(r"\addcontentsline")[1])

    def test_structure_audit_understands_attached_source_without_rewriting_provenance(self):
        from bca.registry import call_tool
        bs=copy.deepcopy(self.blocks)
        bs[0].update(type='title',level=2,source_label='header')
        source_hash=block_sha256(bs[0])
        bs=[bs[1],bs[0],bs[2]]  # Legacy title node also owns subsequent prose.
        ctx,claim,_=self.make_context(bs)
        claim['source_sha256']=source_hash
        result=call_tool('structure_set',dict(updates=[{'path':'heading_attachments','value':[claim]}],
                         reason='One source heading reviewed',dry_run=False),ctx)
        self.assertTrue(result['ok'],result)
        rebuilt=call_tool('structure_rebuild',{'dry_run':False},ctx)
        self.assertTrue(rebuilt['ok'],rebuilt)
        rendered=call_tool('render_outputs',{'formats':['epub','md','tex'],'dry_run':False},ctx)
        self.assertTrue(rendered['written'],rendered)
        audit=call_tool('structure_popo_nav_audit',{},ctx)
        self.assertFalse([f for f in audit['findings'] if 'PART I' in f['summary']
                          or 'Page 1 - header' in f['summary']],audit)
        self.assertEqual(audit['heading_attachments']['active_sources'],[1])
        self.assertEqual(json.loads((self.w/'popo_blocks.json').read_text(encoding='utf8')),bs)
        formats=call_tool('check_format_consistency',{'include_cover':False,'include_footnotes':False,'min_block_chars':1},ctx)
        for data in formats['formats'].values():
            self.assertEqual(data['missing_titles_total'],0,formats)
            self.assertEqual(data['blocks_checked'],3)
        # Removing the physical lead must still fail text coverage.
        import zipfile
        from bs4 import BeautifulSoup
        epub=next((self.w/'epub').glob('*.epub'))
        with zipfile.ZipFile(epub) as z: entries={n:z.read(n) for n in z.namelist()}
        for name,raw in list(entries.items()):
            if 'chapter_' in name and name.endswith('.xhtml'):
                soup=BeautifulSoup(raw,'html.parser');soup.select_one('.heading-lead').decompose()
                entries[name]=str(soup).encode('utf8')
        edited=epub.with_suffix('.edited')
        with zipfile.ZipFile(edited,'w') as z:
            for name,raw in entries.items():z.writestr(name,raw)
        edited.replace(epub)
        missing=call_tool('check_format_consistency',{'formats':['epub'],'include_cover':False,'include_footnotes':False,'min_block_chars':1},ctx)
        self.assertIn(1,[x['id'] for x in missing['formats']['epub']['missing_blocks']])
        bs[1]['content']='PART I EDITED'
        (self.w/'popo_blocks.json').write_text(json.dumps(bs),encoding='utf8');ctx.invalidate()
        invalid=call_tool('structure_popo_nav_audit',{},ctx)
        self.assertTrue(invalid['heading_attachments']['pending'])
        self.assertFalse(invalid['heading_attachments']['active_sources'])


if __name__ == '__main__':
    unittest.main()
