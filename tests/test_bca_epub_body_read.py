"""Actual EPUB body reading: metadata separation, pagination and no writes."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bca import BcaContext, call_tool


class BodyReadTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name) / 'book'
        self.work.mkdir()
        (self.work / 'structure.json').write_text('{}')
        (self.work / 'popo_blocks.json').write_text('[]')
        (self.work / 'epub').mkdir()
        self.epub = self.work / 'epub/book.epub'
        self.ctx = BcaContext(self.work, Path(self.temp.name) / 'run')

    def build(self, body, title='Same title', extra=None):
        with zipfile.ZipFile(self.epub, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('EPUB/chapter.xhtml', '<html><head><title>' + title + '</title></head><body>' + body + '</body></html>')
            for name, value in (extra or {}).items():
                archive.writestr(name, value)

    def read(self, **kwargs):
        return call_tool('epub_inspect', dict(mode='read', file='EPUB/chapter.xhtml', **kwargs), self.ctx)

    def test_head_title_is_separate_from_unique_body_heading(self):
        self.build('<h1>Same title</h1><p>First paragraph.</p>')
        result = self.read()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['head_title'], 'Same title')
        self.assertEqual([(b['tag'], b['text']) for b in result['body_blocks']], [('h1', 'Same title'), ('p', 'First paragraph.')])

    def test_actual_repeated_body_headings_remain_two(self):
        self.build('<h1>Same title</h1><h2>Same title</h2>')
        result = self.read()
        self.assertTrue(result['ok'], result)
        self.assertEqual([b['text'] for b in result['body_blocks']], ['Same title', 'Same title'])

    def test_namespaced_body_and_svg_title_do_not_add_false_heading(self):
        with zipfile.ZipFile(self.epub, 'w') as archive:
            archive.writestr('EPUB/chapter.xhtml', '<x:html><x:head><x:title>Meta</x:title></x:head>'
                             '<x:body><x:h1>Visible</x:h1><svg><title>Accessible label</title><text>Diagram</text></svg></x:body></x:html>')
        result = self.read()
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['head_title'], 'Meta')
        self.assertEqual([b['text'] for b in result['body_blocks']], ['Visible', 'Diagram'])

    def test_nested_paragraphs_and_direct_container_text_keep_order_once(self):
        self.build('<div>Lead <em>inline</em><blockquote><p>Quote one</p><p>Quote two</p></blockquote>'
                   '<ul><li>List lead<p>List paragraph</p></li></ul><p>Tail</p></div>')
        result = self.read()
        self.assertTrue(result['ok'], result)
        self.assertEqual([b['text'] for b in result['body_blocks']], ['Lead inline', 'Quote one', 'Quote two', 'List lead', 'List paragraph', 'Tail'])

    def test_scripts_annotations_and_hidden_not_counted_css_scope_explicit(self):
        self.build('<script>Fake title</script><style>.x{}</style><template>template</template>'
                   '<p hidden="hidden">Hidden title</p><p>Visible <math>x<annotation>LATEX COPY</annotation></math></p>')
        result = self.read()
        self.assertTrue(result['ok'], result)
        self.assertEqual([b['text'] for b in result['body_blocks']], ['Visible x'])
        self.assertIn('CSS', result['scope'])

    def test_image_reference_hash_external_no_fetch_and_no_duplicate(self):
        data = b'original-image-bytes'
        self.build('<p><img src="images/photo.jpg"/>Caption</p><img src="https://outside.invalid/photo.jpg"/>',
                   extra={'EPUB/images/photo.jpg': data})
        with patch('urllib.request.urlopen', side_effect=AssertionError('must not access network')):
            result = self.read()
        self.assertTrue(result['ok'], result)
        images = [i for b in result['body_blocks'] for i in b['images']]
        self.assertEqual(len(images), 2)
        self.assertEqual(images[0]['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(images[0]['member'], 'EPUB/images/photo.jpg')
        self.assertEqual(images[1]['status'], 'external_not_fetched')

    def test_pagination_and_long_paragraph_can_be_read_without_lost_tail(self):
        text = 'A' * 10001
        self.build('<p>' + text + '</p><p>Tail</p>')
        offset = 0
        pieces = []
        seen = []
        while offset is not None:
            result = self.read(offset=offset, limit=1)
            self.assertTrue(result['ok'], result)
            pieces += [b['text'] for b in result['body_blocks'] if b['block_index'] == 0]
            seen += [b['text'] for b in result['body_blocks'] if b['block_index'] == 1]
            offset = result['next_offset']
        self.assertEqual(''.join(pieces), text)
        self.assertEqual(seen, ['Tail'])

    def test_invalid_members_bounds_and_cross_mode_arguments_refused(self):
        self.build('<p>Text</p>')
        cases = [{'mode': 'read', 'file': name} for name in ['../secret.xhtml', '/absolute.xhtml', 'EPUB\\chapter.xhtml', 'EPUB/missing.xhtml']]
        cases += [dict(mode='read', file='EPUB/chapter.xhtml', **params) for params in
                  [{'offset': -1}, {'offset': True}, {'limit': 0}, {'limit': 201}, {'query': 'x'}]]
        cases += [{'mode': 'nav', 'file': 'EPUB/chapter.xhtml'}, {'mode': 'locate', 'query': 'x', 'offset': 0}]
        for params in cases:
            with self.subTest(params=params):
                self.assertFalse(call_tool('epub_inspect', params, self.ctx)['ok'])

    def test_no_body_and_duplicate_members_refused(self):
        with zipfile.ZipFile(self.epub, 'w') as archive:
            archive.writestr('EPUB/chapter.xhtml', '<html><head><title>Head only</title></head></html>')
        self.assertFalse(self.read()['ok'])
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.epub, 'w') as archive:
                archive.writestr('EPUB/chapter.xhtml', '<html><body><p>First</p></body></html>')
                archive.writestr('EPUB/chapter.xhtml', '<html><body><p>Second</p></body></html>')
        self.assertFalse(self.read()['ok'])

    def test_oversize_html_refused_and_image_size_reported_without_loading(self):
        self.build('<p>Longer than cap</p><img src="images/large.jpg"/>', extra={'EPUB/images/large.jpg': b'A' * 101})
        with patch('bca.epub_body_read.MAX_XHTML_BYTES', 10):
            self.assertFalse(self.read()['ok'])
        with patch('bca.epub_body_read.MAX_IMAGE_BYTES', 100):
            result = self.read()
        self.assertTrue(result['ok'], result)
        images = [i for b in result['body_blocks'] for i in b['images']]
        self.assertEqual(images[0]['status'], 'asset_too_large')
        self.assertNotIn('sha256', images[0])

    def test_read_is_byte_for_byte_readonly(self):
        self.build('<h1>Title</h1><p>Body.</p>')
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.work.rglob('*') if p.is_file()}
        self.assertTrue(self.read()['ok'])
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.work.rglob('*') if p.is_file()}
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main(verbosity=2)
