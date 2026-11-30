"""Read the actual bounded text and referenced raster asset; never arbitrary files."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bca import BcaContext, call_tool
from PIL import Image


class ArtifactReadTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.work=self.root/'work'
        self.work.mkdir()
        for kind in ['md','tex','epub']:(self.work/kind).mkdir()
        (self.work/'structure.json').write_text('{}')
        (self.work/'popo_blocks.json').write_text('[]')
        self.ctx=BcaContext(self.work,self.root/'run')
        stream=io.BytesIO()
        Image.new('RGB',(180,120),'red').save(stream,format='PNG')
        self.raw=stream.getvalue()
        for kind in ['md','tex']:
            (self.work/kind/'images').mkdir()
            (self.work/kind/'images/a.png').write_bytes(self.raw)
        (self.work/'md/book.md').write_text('# Title\n![cover](images/a.png)\n'+'x'*19000+'TAIL\n',encoding='utf-8')
        (self.work/'tex/book.tex').write_text(r'\includegraphics[width=\linewidth]{images/a.png}'+'\n',encoding='utf-8')
        self.epub()

    def epub(self,src='images/a.png',data=None,duplicate=False):
        with zipfile.ZipFile(self.work/'epub/book.epub','w') as z:
            z.writestr('EPUB/ch.xhtml',f'<html><body><img src="{src}"/></body></html>')
            z.writestr('EPUB/images/a.png',self.raw if data is None else data)
            if duplicate:z.writestr('EPUB/images/a.png',self.raw)

    def read(self,**extra):
        return call_tool('check_format_consistency',{'mode':'read','read_format':'md',**extra},self.ctx)

    def image(self,**extra):
        return call_tool('render_page',{'mode':'artifact','artifact_format':'md','src':'images/a.png',**extra},self.ctx)

    def test_pagination_reconstructs_long_line_tail_and_reports_real_reference(self):
        before=(self.work/'md/book.md').read_bytes()
        offset=0
        reconstructed=''
        refs=[]
        while True:
            result=self.read(offset=offset,limit=200)
            self.assertTrue(result['ok'],result)
            self.assertLessEqual(sum(len(x['text']) for x in result['lines']),16000)
            reconstructed+=''.join(x['text'] for x in result['lines'])
            refs+=result['image_refs']
            if result['next_offset'] is None:break
            self.assertGreater(result['next_offset'],offset)
            offset=result['next_offset']
        self.assertEqual(reconstructed,before.decode('utf-8'))
        self.assertIn('TAIL',reconstructed)
        self.assertEqual(refs[0]['src'],'images/a.png')
        self.assertEqual(result['sha256'],hashlib.sha256(before).hexdigest())
        self.assertEqual((self.work/'md/book.md').read_bytes(),before)

    def test_tex_static_reference_and_no_pdf_image_preview(self):
        result=self.image(artifact_format='tex')
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['asset']['sha256'],hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(result['asset']['width'],180)
        self.assertEqual(result['images'][0]['mode'],'artifact')
        self.assertTrue(Path(result['images'][0]['path']).is_file())
        self.assertEqual((self.work/'tex/images/a.png').read_bytes(),self.raw)

    def test_epub_exact_reference_and_asset_hash(self):
        result=self.image(artifact_format='epub',file='EPUB/ch.xhtml')
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['asset']['member'],'EPUB/images/a.png')
        self.assertEqual(result['asset']['sha256'],hashlib.sha256(self.raw).hexdigest())
        self.assertFalse(self.image(artifact_format='epub',file='EPUB/no.xhtml')['ok'])

    def test_unreferenced_external_traversal_and_nonimage_refused(self):
        for src in ['images/unused.png','../structure.json','https://example.com/a.png','C:/private.png']:
            with self.subTest(src=src):self.assertFalse(self.image(src=src)['ok'])
        self.epub(src='../../../outside.png')
        self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml',src='../../../outside.png')['ok'])
        self.epub(data=b'not an image')
        self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml')['ok'])

    def test_duplicate_zip_member_refused(self):
        self.epub(duplicate=True)
        self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml')['ok'])

    def test_main_file_ambiguity_bad_utf8_and_read_limits_refused(self):
        for params in [{'read_format':'epub'},{'limit':201},{'offset':-1},{'offset':True},{'limit':0}]:
            self.assertFalse(self.read(**params)['ok'])
        path=self.work/'md/second.md'
        path.write_text('second')
        self.assertFalse(self.read()['ok'])
        path.unlink()
        (self.work/'md/book.md').write_bytes(b'\xff')
        self.assertFalse(self.read()['ok'])

    def test_protected_preview_destination_refused_without_writes(self):
        for destination in [self.work,self.work/'baseline',self.root/'outside',self.ctx.run_dir/'baseline']:
            with self.subTest(destination=str(destination)):
                self.assertFalse(self.image(out_dir=str(destination))['ok'])
                self.assertFalse((destination/'artifact.png').exists())

    def test_cross_mode_arguments_refused_default_check_compatible(self):
        self.assertFalse(call_tool('check_format_consistency',{'read_format':'md'},self.ctx)['ok'])
        self.assertFalse(call_tool('render_page',{'pages':[1],'artifact_format':'md','src':'images/a.png'},self.ctx)['ok'])
        self.assertFalse(self.image(pages=[1])['ok'])
        result=call_tool('check_format_consistency',{},self.ctx)
        self.assertTrue(result['ok'],result)
        self.assertIn('consistent',result)

    def test_output_caps_reject_large_text_and_archive_member(self):
        from bca import artifact_read as module
        from unittest.mock import patch
        with patch.object(module,'MAX_TEXT_BYTES',10):self.assertFalse(self.read()['ok'])
        with patch.object(module,'MAX_XHTML_BYTES',10):
            self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml')['ok'])
        with patch.object(module,'MAX_IMAGE_BYTES',10):self.assertFalse(self.image()['ok'])
        with patch.object(module,'MAX_IMAGE_PIXELS',10):self.assertFalse(self.image()['ok'])

    def test_comments_and_unknown_tex_syntax_are_not_claimed_as_observed_images(self):
        path=self.work/'tex/book.tex'
        path.write_text('% '+r'\includegraphics{images/a.png}'+'\n'+r'\includegraphics{\dynamic{image}}',encoding='utf-8')
        result=self.read(read_format='tex')
        self.assertTrue(result['ok'],result)
        self.assertEqual([r['status'] for r in result['image_refs']],['unsupported_static_syntax'])
        self.assertFalse(self.image(artifact_format='tex')['ok'])
        (self.work/'md/book.md').write_text('```md\n![example](images/a.png)\n```\n',encoding='utf-8')
        self.assertEqual(self.read()['image_refs'],[])
        self.assertFalse(self.image()['ok'])

    def test_zip_symlink_entries_member_count_and_absolute_encoded_refs_refused(self):
        from bca import artifact_read as module
        from unittest.mock import patch
        import stat
        with zipfile.ZipFile(self.work/'epub/book.epub','w') as z:
            z.writestr('EPUB/ch.xhtml','<img src="images/a.png"/>')
            info=zipfile.ZipInfo('EPUB/images/a.png')
            info.create_system=3
            info.external_attr=(stat.S_IFLNK|0o777)<<16
            z.writestr(info,b'../../private.png')
        self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml')['ok'])
        self.epub()
        with patch.object(module,'MAX_ZIP_MEMBERS',1):
            self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml')['ok'])
        for reference in ['%2fsecret.png','%2e%2e/%2e%2e/private.png','//host/share.png']:
            self.epub(src=reference)
            self.assertFalse(self.image(artifact_format='epub',file='EPUB/ch.xhtml',src=reference)['ok'])

    def test_artifact_preview_fits_the_existing_mcp_transport_budget(self):
        import random
        noisy=Image.frombytes('RGB',(800,1200),random.Random(2026).randbytes(800*1200*3))
        stream=io.BytesIO()
        noisy.save(stream,format='PNG')
        raw=stream.getvalue()
        (self.work/'md/images/a.png').write_bytes(raw)
        result=self.image()
        self.assertTrue(result['ok'],result)
        preview=Path(result['images'][0]['path'])
        self.assertLessEqual(preview.stat().st_size,240_000)
        self.assertEqual(result['asset']['sha256'],hashlib.sha256(raw).hexdigest())
        self.assertLess(result['images'][0]['height'],1200)


if __name__=='__main__':unittest.main(verbosity=2)
