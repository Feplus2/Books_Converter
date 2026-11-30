"""Explicit notes matter preserves unbound source order; ordinary footnotes stay unchanged."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage3_epub as s3
from stage3_export import build_units, render_unit_md, render_unit_tex


def pages():
    return {2: [{'type':'title','text':'Introduction','text_level':1},
                {'type':'page_footnote','text':'1. First source note.'},
                {'type':'page_footnote','text':'100. Three-digit source note.'},
                {'type':'title','text':'Chapter 1','text_level':1},
                {'type':'text','text':'1. Ordinary text note.'}],
            3: [{'type':'page_footnote','text':'2. Last source note.'}]}


class EndnoteOrderTest(unittest.TestCase):
    def test_actual_epub_only_explicit_notes_uses_source_order(self):
        for matter_type in ['notes', 'appendix', None, 'Notes']:
            with self.subTest(matter_type=matter_type), tempfile.TemporaryDirectory() as td:
                source = [{'page_idx':p-1, **b} for p, items in pages().items() for b in items]
                structure = {'metadata':{'title':'Order'}, 'front_matter':[], 'body':[],
                             'back_matter':[{'type':matter_type,'label':'Annotations','page_start':2,'page_end':3}],
                             'noise_ranges':[]}
                output = s3.generate_epub('Order', {'content_list':source,'images_dir':''}, structure, td, stem='order')
                with zipfile.ZipFile(output) as epub:
                    text = epub.read('EPUB/back_00.xhtml').decode('utf-8')
                if matter_type == 'notes':
                    self.assertLess(text.index('First source note'), text.index('Chapter 1'))
                    self.assertIn('100. Three-digit source note.', text)
                    self.assertNotIn('※',text)
                else:
                    self.assertLess(text.index('Chapter 1'), text.index('First source note'))
                    self.assertIn('<sup>100.</sup> Three-digit source note.', text)
                    self.assertNotIn('※',text)

    def test_order_plain_numbering_translations_and_no_mutation(self):
        source = pages()
        source[2][1]['_popo_id'] = 11
        source[2][1]['source_id'] = 'test:11'
        before = copy.deepcopy(source)
        text = s3._render_pages_html(2,3,source,'',set(),merge=False,
                                    translations={'test:11':'1. Translated note.'}, preserve_notes_order=True)
        self.assertLess(text.index('Translated note'), text.index('Chapter 1'))
        self.assertLess(text.index('Ordinary text note'), text.index('Last source note'))
        self.assertNotIn('※',text)
        self.assertIn('100. Three-digit source note.',text)
        self.assertEqual(source,before)

    def test_default_path_remains_byte_identical(self):
        source = pages()
        old = s3._render_pages_html(2,3,source,'',set(),merge=False)
        explicit = s3._render_pages_html(2,3,source,'',set(),merge=False,preserve_notes_order=False)
        self.assertEqual(old,explicit)
        self.assertIn('<aside class="footnotes"><hr/>',old)

    def test_noise_and_empty_notes_do_not_reappear(self):
        source = pages()
        source[2].insert(1,{'type':'page_footnote','text':'   '})
        text = s3._render_pages_html(2,3,source,'',{3},merge=False,preserve_notes_order=True)
        self.assertNotIn('Last source note',text)
        self.assertNotIn('※',text)
        self.assertEqual(text.count('class="footnote"'),2)

    def test_bound_note_consumed_once_unbound_remains_in_place(self):
        blocks = [{'id':1,'page':2,'type':'text','content':'Claim $^{1}$.'},
                  {'id':2,'page':2,'type':'page_footnote','content':'1. Bound note.'},
                  {'id':3,'page':2,'type':'page_footnote','content':'2. Unbound note.'}]
        with tempfile.TemporaryDirectory() as td:
            Path(td,'footnote_bindings.json').write_text(json.dumps({'version':1,'bindings':[
                {'marker_block_id':1,'note_block_id':2,'marker':'1','page':2,'confidence':'high',
                 'evidence':{'kind':'same_page','detail':'test'}}]}),encoding='utf-8')
            state = s3._prepare_footnote_bindings(s3.load_footnote_bindings(td),blocks)
        source = {2:[{'type':b['type'],'text':b['content'],'_popo_id':b['id']} for b in blocks]}
        source[2].append({'type':'title','text':'Following chapter'})
        text = s3._render_pages_html(2,2,source,'',set(),merge=False,binding_state=state,preserve_notes_order=True)
        self.assertLess(text.index('Unbound note'),text.index('Following chapter'))
        self.assertEqual(text.count('Bound note.'),1)
        self.assertEqual(text.count('Unbound note.'),1)
        self.assertIn('epub:type="noteref"',text)
        self.assertIn('href="#fnref_',text)


    def test_explicit_notes_unit_emits_orphans_at_source_position(self):
        unit = {
            'kind':'chapter', 'title':'NOTES', 'title_display':'NOTES', 'subs':[],
            'notes_in_place':True,
            'parts':[
                '<h3>Introduction</h3><aside class="footnotes"><hr/>'
                '<p class="footnote">1. Intro note.</p></aside>',
                '<h3>Chapter 1</h3><aside class="footnotes"><hr/>'
                '<p class="footnote">1. Chapter note.</p></aside>',
            ],
        }
        md = render_unit_md(unit, lang='en')
        tex = render_unit_tex(unit, lang='en')
        self.assertLess(md.index('NOTES'), md.index('Intro note'))
        self.assertLess(tex.index('NOTES'), tex.index('Intro note'))
        self.assertLess(md.index('Intro note'), md.index('Chapter 1'))
        self.assertLess(tex.index('Intro note'), tex.index('Chapter 1'))
        self.assertNotIn('**Notes**', md)
        self.assertNotIn('\\paragraph{Notes}', tex)
        self.assertEqual(md.count('Intro note.'), 1)
        self.assertEqual(tex.count('Intro note.'), 1)

    def test_orphan_fallback_is_unchanged_without_in_place_marker(self):
        unit = {
            'kind':'chapter', 'title':'NOTES', 'title_display':'NOTES', 'subs':[],
            'parts':[
                '<h3>Introduction</h3><aside class="footnotes"><hr/>'
                '<p class="footnote">1. Intro note.</p></aside>',
                '<h3>Chapter 1</h3><aside class="footnotes"><hr/>'
                '<p class="footnote">1. Chapter note.</p></aside>',
            ],
        }
        md = render_unit_md(unit, lang='en')
        tex = render_unit_tex(unit, lang='en')
        self.assertGreater(md.index('Intro note'), md.index('Chapter 1'))
        self.assertGreater(tex.index('Intro note'), tex.index('Chapter 1'))
        self.assertIn('**Notes**', md)
        self.assertIn('\\paragraph{Notes}', tex)

    def test_build_units_requires_explicit_notes_or_chapter_end_evidence(self):
        for matter_type, heading_level, expected in [('notes', 2, True), ('appendix', 3, False)]:
            with self.subTest(matter_type=matter_type), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                blocks = [
                    {'id':1,'page':2,'type':'title','content':'Introduction','level':heading_level,'contd':-1},
                    {'id':2,'page':2,'type':'page_footnote','content':'1. Intro note.','level':-1,'contd':-1},
                    {'id':3,'page':2,'type':'title','content':'Chapter 1','level':heading_level,'contd':-1},
                    {'id':4,'page':3,'type':'page_footnote','content':'2. Last note.','level':-1,'contd':-1},
                ]
                (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
                structure = {
                    'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                    'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                    'back_matter':[{'type':matter_type,'label':'Annotations',
                                    'page_start':2,'page_end':3,'keep':True}],
                    'noise_ranges':[],
                }
                (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
                (root/'paddleocr').mkdir()
                source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
                (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
                units = build_units(root)
                self.assertEqual(len(units), 1)
                self.assertEqual(units[0].get('notes_in_place', False), expected)
                if expected:
                    md = render_unit_md(units[0], lang='en')
                    self.assertLess(md.index('Intro note'), md.index('Last note'))
                    self.assertNotIn('**Notes**', md)

    def test_explicit_notes_preserves_each_section_heading_in_md_and_tex(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            blocks = [
                {'id':1,'page':2,'type':'title','content':'Introduction','level':1,'contd':-1},
                {'id':2,'page':2,'type':'text','content':'17. Intro note.','level':-1,'contd':-1},
                {'id':3,'page':2,'type':'title','content':'Chapter 1','level':1,'contd':-1},
                {'id':4,'page':3,'type':'text','content':'1. Chapter note.','level':-1,'contd':-1},
                {'id':5,'page':4,'type':'title','content':'Concluding Thoughts','level':1,'contd':-1},
                {'id':6,'page':4,'type':'text','content':'1. Final note.','level':-1,'contd':-1},
            ]
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                'back_matter':[{'type':'notes','label':'NOTES',
                                'page_start':2,'page_end':4,'keep':True}],
                'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
            (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
            units = build_units(root)
            self.assertEqual(len(units), 1)
            md = render_unit_md(units[0], lang='en')
            tex = render_unit_tex(units[0], lang='en')
            for text in (md, tex):
                for token in ('Introduction', 'Chapter 1', 'Concluding Thoughts'):
                    self.assertIn(token, text)
                positions = [text.index(token) for token in (
                    'NOTES', 'Introduction', 'Intro note', 'Chapter 1',
                    'Chapter note', 'Concluding Thoughts', 'Final note')]
                self.assertEqual(positions, sorted(positions))
            self.assertIn('### Introduction', md)
            self.assertIn('### Chapter 1', md)
            self.assertIn('### Concluding Thoughts', md)

    def test_explicit_notes_preserve_source_numbering_without_placeholder(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            blocks = [
                {'id':1,'page':2,'type':'title','content':'Introduction','level':1,'contd':-1},
                {'id':2,'page':2,'type':'page_footnote','content':'17. Intro note.','level':-1,'contd':-1},
                {'id':3,'page':2,'type':'title','content':'Chapter 1','level':1,'contd':-1},
                {'id':4,'page':3,'type':'page_footnote','content':'181. Chapter note.','level':-1,'contd':-1},
            ]
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                'back_matter':[{'type':'notes','label':'NOTES',
                                'page_start':2,'page_end':3,'keep':True}],
                'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
            (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
            units = build_units(root)
            md = render_unit_md(units[0], lang='en')
            tex = render_unit_tex(units[0], lang='en')
            for text in (md, tex):
                self.assertNotIn('※', text)
                self.assertLess(text.index('17. Intro note.'), text.index('181. Chapter note.'))
            self.assertIn('### Introduction', md)
            self.assertIn('### Chapter 1', md)

    def test_explicit_notes_preserves_continuation_text(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            blocks = [
                {'id':1,'page':2,'type':'title','content':'Introduction','level':1,'contd':-1},
                {'id':2,'page':2,'type':'page_footnote','content':'17. Note begins','level':-1,'contd':3},
                {'id':3,'page':3,'type':'text','content':'and continues.','level':-1,'contd':-1},
                {'id':4,'page':4,'type':'title','content':'Chapter 1','level':1,'contd':-1},
            ]
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                'back_matter':[{'type':'notes','label':'NOTES',
                                'page_start':2,'page_end':4,'keep':True}],
                'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
            (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
            units = build_units(root)
            md = render_unit_md(units[0], lang='en')
            tex = render_unit_tex(units[0], lang='en')
            for text in (md, tex):
                self.assertIn('and continues.', text)
                self.assertNotIn('※', text)

    def test_explicit_notes_raw_pages_joins_verified_contd_once(self):
        for raw_type in ('page_footnote', 'ref_text'):
            with self.subTest(raw_type=raw_type):
                raw = {
                    223: [{'type': raw_type, '_idx': 1140,
                           'text': '83. Officials have gone through executive training programs and'}],
                    224: [{'type': 'text', '_idx': 1143,
                           'text': 'postgraduate programs in managerial economics.'}],
                }
                popo = [
                    {'id': 568, 'page': 223, 'type': 'page_footnote', 'source_id': 'book:1140',
                     'content': raw[223][0]['text'], 'contd': 569, 'level': -1},
                    {'id': 569, 'page': 224, 'type': 'text', 'source_id': 'book:1143',
                     'content': raw[224][0]['text'], 'contd': -1, 'level': -1},
                ]
                before = copy.deepcopy(raw)
                html = s3._render_pages_html(
                    223, 224, raw, '', set(), merge=False,
                    preserve_notes_order=True, popo_blocks=popo)
                self.assertIn('programs and postgraduate programs', html)
                self.assertEqual(html.count('postgraduate programs'), 1)
                if raw_type == 'page_footnote':
                    self.assertEqual(html.count('class="footnote"'), 1)
                else:
                    self.assertEqual(html.count('<p>'), 1)
                self.assertEqual(raw, before)

    def test_raw_pages_contd_requires_explicit_notes_and_matching_identity(self):
        raw = {
            223: [{'type': 'page_footnote', '_idx': 1140,
                   'text': '83. Officials have gone through executive training programs and'}],
            224: [{'type': 'text', '_idx': 1143,
                   'text': 'postgraduate programs in managerial economics.'}],
        }
        popo = [
            {'id': 568, 'page': 223, 'type': 'page_footnote', 'source_id': 'book:1140',
             'content': raw[223][0]['text'], 'contd': 569, 'level': -1},
            {'id': 569, 'page': 224, 'type': 'text', 'source_id': 'book:1143',
             'content': raw[224][0]['text'], 'contd': -1, 'level': -1},
        ]
        ordinary = s3._render_pages_html(
            223, 224, raw, '', set(), merge=False,
            preserve_notes_order=False, popo_blocks=popo)
        self.assertIn('programs and</p>', ordinary)
        self.assertIn('<p>postgraduate programs', ordinary)
        mismatched = copy.deepcopy(raw)
        mismatched[224][0]['_idx'] = 9999
        ambiguous = s3._render_pages_html(
            223, 224, mismatched, '', set(), merge=False,
            preserve_notes_order=True, popo_blocks=popo)
        self.assertIn('programs and</p>', ambiguous)
        self.assertIn('<p>postgraduate programs', ambiguous)

    def test_raw_pages_contd_does_not_consume_deferred_target(self):
        raw = {
            223: [{'type': 'page_footnote', '_idx': 1140,
                   'text': '83. Officials have gone through executive training programs and'}],
            224: [{'type': 'text', '_idx': 1143,
                   'text': 'postgraduate programs in managerial economics.'}],
        }
        before = copy.deepcopy(raw)
        popo = [
            {'id': 568, 'page': 223, 'type': 'page_footnote', 'source_id': 'book:1140',
             'content': raw[223][0]['text'], 'contd': 569, 'level': -1},
            {'id': 569, 'page': 224, 'type': 'text', 'source_id': 'book:1143',
             'content': raw[224][0]['text'], 'contd': -1, 'level': -1},
        ]
        actual = s3._merge_verified_raw_note_continuations(raw, popo, {569})
        self.assertEqual(actual, before)

    def test_raw_pages_joins_numbered_text_note_once(self):
        raw = {
            239: [{'type': 'text', '_idx': 1352,
                   'text': '68. The second-tier universities offer more opportunities to students from poorer'}],
            240: [{'type': 'text', '_idx': 1355,
                   'text': 'backgrounds because they do not require high scores on the national university examinations.'}],
        }
        before = copy.deepcopy(raw)
        popo = [
            {'id': 743, 'page': 239, 'type': 'text', 'source_id': 'book:1352',
             'content': raw[239][0]['text'], 'contd': 744, 'level': -1},
            {'id': 744, 'page': 240, 'type': 'text', 'source_id': 'book:1355',
             'content': raw[240][0]['text'], 'contd': -1, 'level': -1},
        ]
        html = s3._render_pages_html(
            239, 240, raw, '', set(), merge=False,
            preserve_notes_order=True, popo_blocks=popo)
        self.assertIn('poorer backgrounds because', html)
        self.assertEqual(html.count('backgrounds because'), 1)
        self.assertNotIn('<p>backgrounds because', html)
        self.assertEqual(raw, before)
        self.assertEqual(s3._footnote_contd_continuations(popo), {})

    def test_raw_pages_joins_uppercase_continuation_after_article(self):
        raw = {
            294: [{'type': 'text', '_idx': 1949,
                   'text': '80. The view that the CCP is really “Communist” may be more prevalent in the'}],
            295: [{'type': 'text', '_idx': 1952,
                   'text': 'United States, where politicians routinely use the word Communist.'}],
        }
        before = copy.deepcopy(raw)
        popo = [
            {'id': 1196, 'page': 294, 'type': 'text', 'source_id': 'book:1949',
             'content': raw[294][0]['text'], 'contd': 1197, 'level': -1},
            {'id': 1197, 'page': 295, 'type': 'text', 'source_id': 'book:1952',
             'content': raw[295][0]['text'], 'contd': -1, 'level': -1},
        ]
        html = s3._render_pages_html(
            294, 295, raw, '', set(), merge=False,
            preserve_notes_order=True, popo_blocks=popo)
        self.assertIn('in the United States', html)
        self.assertEqual(html.count('United States'), 1)
        self.assertNotIn('<p>United States', html)
        self.assertEqual(raw, before)
        incomplete = copy.deepcopy(raw)
        incomplete[294][0]['text'] = '80. This note is incomplete'
        incomplete[295][0]['text'] = 'Second, this is a new body paragraph.'
        popo[0]['content'] = incomplete[294][0]['text']
        popo[1]['content'] = incomplete[295][0]['text']
        self.assertEqual(s3._merge_verified_raw_note_continuations(incomplete, popo), incomplete)

    def test_raw_pages_text_note_keeps_unnumbered_and_deferred_separate(self):
        raw = {
            239: [{'type': 'text', '_idx': 1352,
                   'text': '68. The second-tier universities offer more opportunities to students from poorer'}],
            240: [{'type': 'text', '_idx': 1355,
                   'text': 'backgrounds because they do not require high scores on the national university examinations.'}],
        }
        before = copy.deepcopy(raw)
        for content, deferred in [
                ('This is ordinary prose rather than a numbered note', None),
                (raw[239][0]['text'], {744})]:
            with self.subTest(deferred=deferred):
                popo = [
                    {'id': 743, 'page': 239, 'type': 'text', 'source_id': 'book:1352',
                     'content': content, 'contd': 744, 'level': -1},
                    {'id': 744, 'page': 240, 'type': 'text', 'source_id': 'book:1355',
                     'content': raw[240][0]['text'], 'contd': -1, 'level': -1},
                ]
                actual = s3._merge_verified_raw_note_continuations(raw, popo, deferred)
                self.assertEqual(actual, before)

    def test_raw_notes_suppresses_only_title_suffix_already_merged(self):
        raw = {216: [
            {'type': 'title', '_idx': 1038,
             'text': 'CHAPTER 1 Is Democracy the Least Bad Political System?', 'text_level': 2},
            {'type': 'text', '_idx': 1039,
             'text': 'Is Democracy the Least Bad Political System?'},
        ]}
        popo = [{'id': 483, 'page': 216, 'type': 'title', 'source_id': 'book:1038',
                 'content': raw[216][0]['text'], 'level': 2}]
        html = s3._render_pages_html(
            216, 216, raw, '', set(), merge=False,
            preserve_notes_order=True, popo_blocks=popo)
        self.assertEqual(html.count('Is Democracy the Least Bad Political System?'), 1)
        self.assertIn('<h3>CHAPTER 1 Is Democracy the Least Bad Political System?</h3>', html)
        self.assertNotIn('<p>Is Democracy the Least Bad Political System?</p>', html)

    def test_raw_notes_keeps_independent_or_non_notes_text(self):
        raw = {216: [
            {'type': 'title', '_idx': 1038,
             'text': 'CHAPTER 1 Is Democracy the Least Bad Political System?', 'text_level': 2},
            {'type': 'text', '_idx': 1039,
             'text': 'Is Democracy the Least Bad Political System?'},
        ]}
        title = 'Is Democracy the Least Bad Political System?'
        for independent_source, different_text, non_notes in [
                (True, False, False), (False, True, False), (False, False, True)]:
            with self.subTest(independent_source=independent_source,
                              different_text=different_text, non_notes=non_notes):
                popo = [{'id': 483, 'page': 216, 'type': 'title', 'source_id': 'book:1038',
                         'content': raw[216][0]['text'], 'level': 2}]
                if independent_source:
                    popo.append({'id': 484, 'page': 216, 'type': 'text', 'source_id': 'book:1039',
                                 'content': title, 'level': -1})
                if different_text:
                    raw[216][1]['text'] = 'This is an independent paragraph.'
                html = s3._render_pages_html(
                    216, 216, raw, '', set(), merge=False,
                    preserve_notes_order=not non_notes, popo_blocks=popo)
                self.assertIn(raw[216][1]['text'], html)

    def test_non_notes_keeps_orphan_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            blocks = [
                {'id':1,'page':2,'type':'title','content':'Introduction','level':1,'contd':-1},
                {'id':2,'page':2,'type':'page_footnote','content':'17. Intro note.','level':-1,'contd':-1},
            ]
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                'back_matter':[{'type':'appendix','label':'Appendix',
                                'page_start':2,'page_end':2,'keep':True}],
                'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
            (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
            units = build_units(root)
            md = render_unit_md(units[0], lang='en')
            tex = render_unit_tex(units[0], lang='en')
            self.assertIn('**Notes**', md)
            self.assertIn('\\paragraph{Notes}', tex)

    def test_chapter_end_note_stays_before_next_chapter_title_in_epub(self):
        for scoped in (True, False):
            with self.subTest(scoped=scoped):
                blocks = [
                    {'id': 1, 'page': 2, 'type': 'title', 'content': 'Introduction', 'level': 1, 'contd': -1},
                    {'id': 2, 'page': 2, 'type': 'page_footnote', 'content': '17. Introduction note.', 'level': -1, 'contd': -1},
                    {'id': 3, 'page': 2, 'type': 'title', 'content': 'Chapter 1', 'level': 1, 'contd': -1},
                    {'id': 4, 'page': 2, 'type': 'page_footnote', 'content': '1. Chapter note.', 'level': -1, 'contd': -1},
                ]
                units = s3._render_popo_body(
                    blocks, [], 2, 2, False, 'Order',
                    note_section_scopes={2: 'chapter_end', 4: 'chapter_end'} if scoped else None)
                html = '\n'.join(piece for unit in units for piece in ([unit['title']] + unit['parts']))
                self.assertEqual(html.count('Introduction note.'), 1)
                self.assertEqual(html.count('Chapter note.'), 1)
                if scoped:
                    self.assertLess(html.index('Introduction note.'), html.index('Chapter 1'))
                else:
                    self.assertGreater(html.index('Introduction note.'), html.index('Chapter 1'))

    def test_ref_text_note_keeps_footnote_type_through_raw_merge(self):
        pages = {
            223: [{'_idx': '1140', 'type': 'ref_text',
                   'text': '83. Since 1992, officials have gone through training programs and'}],
            224: [{'_idx': '1141', 'type': 'text',
                   'text': 'postgraduate programs in public administration.'}],
        }
        popo = [
            {'id': 568, 'type': 'page_footnote', 'page': 223, 'contd': 569,
             'source_id': 'book:1140', 'source_label': 'ref_text',
             'content': '83. Since 1992, officials have gone through training programs and'},
            {'id': 569, 'type': 'text', 'page': 224, 'contd': -1,
             'source_id': 'book:1141', 'source_label': 'text',
             'content': 'postgraduate programs in public administration.'},
        ]
        structure = {'back_matter': [{'type': 'notes', 'page_start': 223, 'page_end': 224}]}
        s3._prefer_popo_page_types(pages, popo, structure)
        self.assertEqual(pages[223][0]['type'], 'page_footnote')
        html = s3._render_pages_html(223, 224, pages, '', set(), merge=False,
                                     preserve_notes_order=True, popo_blocks=popo)
        self.assertIn('<p class="footnote">83. Since 1992, officials have gone through '
                      'training programs and postgraduate programs in public administration.</p>', html)
        other = {223: [{'type': 'ref_text', 'text': 'Unrelated reference.'}]}
        self.assertEqual(s3._prefer_popo_page_types(
            other, [{'id': 1, 'type': 'text', 'content': 'Unrelated reference.', 'page': 223}],
            structure), 0)
        self.assertEqual(other[223][0]['type'], 'ref_text')

    def test_merged_continuation_is_not_emitted_twice_in_explicit_notes(self):
        for continuation_present in (False, True):
            with self.subTest(continuation_present=continuation_present):
                source = {222: [
                    {'type': 'page_footnote', '_idx': '1110',
                     'text': '58. Political Meritocracy and Direct Democracy: A Hybrid Experiment.'},
                    {'type': 'text', '_idx': '1113',
                     'text': 'Democracy: A Hybrid Experiment.'},
                ]}
                popo = [{'id': 542, 'type': 'page_footnote', 'page': 221,
                         'source_id': 'book:1110',
                         'content': '58. Political Meritocracy and Direct Democracy: A Hybrid Experiment.'}]
                if continuation_present:
                    popo.append({'id': 543, 'type': 'text', 'page': 222,
                                 'source_id': 'book:1113', 'content': 'Democracy: A Hybrid Experiment.'})
                text = s3._render_pages_html(
                    222, 222, source, '', set(), merge=False,
                    preserve_notes_order=True, popo_blocks=popo)
                self.assertEqual(text.count('Democracy: A Hybrid Experiment.'),
                                 1 if not continuation_present else 2)
                self.assertIn('58. Political Meritocracy', text)
                if not continuation_present:
                    source[222][1]['type'] = 'page_footnote'
                    aligned = s3._render_pages_html(
                        222, 222, source, '', set(), merge=False,
                        preserve_notes_order=True, popo_blocks=popo)
                    self.assertEqual(aligned.count('Democracy: A Hybrid Experiment.'), 1)
                    popo[0]['type'] = 'text'
                    text_note = s3._render_pages_html(
                        222, 222, source, '', set(), merge=False,
                        preserve_notes_order=True, popo_blocks=popo)
                    self.assertEqual(text_note.count('Democracy: A Hybrid Experiment.'), 1)
                    source[222][1]['text'] = 'Unrelated tail.'
                    other = s3._render_pages_html(
                        222, 222, source, '', set(), merge=False,
                        preserve_notes_order=True)
                    self.assertIn('Unrelated tail.', other)

    def test_body_chapter_end_notes_emit_in_place_without_back_matter(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            blocks = [
                {'id':1,'page':2,'type':'title','content':'Chapter 1 notes','level':1,'contd':-1},
                {'id':2,'page':2,'type':'page_footnote','content':'1. Intro note.','level':-1,'contd':-1},
                {'id':3,'page':4,'type':'title','content':'Chapter 2','level':1,'contd':-1},
                {'id':4,'page':4,'type':'text','content':'Body text.','level':-1,'contd':-1},
            ]
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'en'}, 'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json', 'front_matter':[], 'body':[],
                'back_matter':[], 'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            source = [{'page_idx':b['page']-1,'type':b['type'],'text':b['content']} for b in blocks]
            (root/'paddleocr'/'order_content_list.json').write_text(json.dumps(source),encoding='utf-8')
            units = build_units(root)
            self.assertGreater(len(units), 1)
            self.assertTrue(units[0].get('notes_in_place'))
            md = render_unit_md(units[0], lang='en')
            self.assertIn('Intro note.', md)
            self.assertNotIn('**Notes**', md)

    def test_parenthesized_numbered_notes_keep_cross_page_boundary(self):
        first = ('(4) 航海借贷, 流行于中世纪的海上商业, 是“一种防范海上险情的保险方法, '
                 '而无违反禁止高利贷条例之处……当某些危险的海上冒险活动将要开始时, '
                 '为着属于某某人或资产者的货物可以得到……一定数目的金钱。如果船只失踪了, '
                 '则借贷人不得强要还款; 如果船只安全抵港, 则借款人要付相当多的佣金, '
                 '有时可达百分之五十。”亨利·赛依 (Henri Sée)《现代资本主义》第189页, ——英译者注')
        second = ('(5) 一种介于合伙和有限责任公司之间的公司形式。至少一名参与者负有无限责任，'
                  '而其他人则按照其投资额分担有限责任。——英译者注')
        blocks = [
            {'id':364,'page':151,'type':'text','content':first,'source_label':'text',
             'source_id':'weber:626','contd':-1,'level':-1,
             'bbox':[0.169,0.742,0.870,0.874]},
            {'id':365,'page':152,'type':'text','content':second,'source_label':'text',
             'source_id':'weber:628','contd':-1,'level':-1,
             'bbox':[0.117,0.152,0.821,0.216]},
        ]
        source = [
            {'page_idx':block['page']-1,'type':'text','text':block['content'],
             'bbox':[round(value*1000) for value in block['bbox']]}
            for block in blocks
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/'popo_blocks.json').write_text(json.dumps(blocks),encoding='utf-8')
            structure = {
                'metadata':{'title':'Order','language':'zh'},'engine':'paddleocr',
                'popo_blocks_file':'popo_blocks.json','front_matter':[],'body':[],
                'back_matter':[{'type':'notes','label':'注释',
                                'page_start':151,'page_end':152,'keep':True}],
                'noise_ranges':[],
            }
            (root/'structure.json').write_text(json.dumps(structure),encoding='utf-8')
            (root/'paddleocr').mkdir()
            (root/'paddleocr'/'order_content_list.json').write_text(
                json.dumps(source),encoding='utf-8')
            unit = build_units(root)[0]
            html = '\n'.join(unit['parts'])
            md = render_unit_md(unit,lang='zh')
            tex = render_unit_tex(unit,lang='zh')
            self.assertRegex(html,r'英译者注</p>\s*<p>（5）')
            for text in (md,tex):
                self.assertNotIn('英译者注（5）',text)
                self.assertEqual(text.count('（4）'),1)
                self.assertEqual(text.count('（5）'),1)
                self.assertIn('一种介于合伙和有限责任公司之间的公司形式',text)
        legacy = s3._render_popo_body(
            copy.deepcopy(blocks),source,151,152,True,'注释',preserve_notes_order=False)
        legacy_html = '\n'.join(part for unit in legacy for part in unit['parts'])
        self.assertIn('英译者注（5）',legacy_html)
        self.assertEqual(legacy_html.count('<p>'),1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
