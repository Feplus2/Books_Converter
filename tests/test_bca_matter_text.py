"""Explicit, source-bound matter text display; stale/ambiguous evidence never rescues noise."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from bca import BcaContext,call_tool
from PIL import Image
import stage3_epub as s3


class MatterTextTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.work=self.root/'book'
        (self.work/'mineru').mkdir(parents=True)
        self.raw=[{'page_idx':0,'type':'header','text':r'Price \$23.00','bbox':[100,100,600,200]},
                  {'page_idx':0,'type':'aside_text','text':'Library stamp','bbox':[700,100,900,600]},
                  {'page_idx':1,'type':'text','text':'Body','bbox':[100,100,800,700]}]
        self.blocks=[{'id':1,'page':1,'type':'text','content':'Price $23.00','bbox':[.1,.1,.6,.2],'source_id':'book:0','source_label':'header'},
                     {'id':2,'page':1,'type':'text','content':'Library stamp','bbox':[.7,.1,.9,.6],'source_id':'book:1','source_label':'aside_text'}]
        self.structure={'engine':'hybrid','popo_blocks_file':'popo_blocks.json',
                        'front_matter':[{'page_start':1,'page_end':1,'keep':True}],
                        'body':[{'page_start':2,'page_end':2}], 'back_matter':[], 'noise_ranges':[]}
        self.save()
        self.run=self.root/'run'
        self.run.mkdir()
        Image.new('RGB',(300,400),'white').save(self.run/'page.png')
        self.evidence={'kind':'page_image','path':'page.png','sha256':hashlib.sha256((self.run/'page.png').read_bytes()).hexdigest(),'page':1,'note':'Read source price and stamp.'}
        self.ctx=BcaContext(self.work,self.run)

    def save(self):
        for path,data in [(self.work/'structure.json',self.structure),(self.work/'popo_blocks.json',self.blocks),
                          (self.work/'mineru/book_content_list.json',self.raw)]:
            path.write_text(json.dumps(data),encoding='utf-8')

    def update(self,**extra):
        self.ctx.invalidate()
        return call_tool('popo_update',{'op':'matter_text','ids':[1],'reason':'source-backed display',
                         'page_evidence':self.evidence,**extra},self.ctx)

    def rendered(self,merge=False):
        blocks=json.loads((self.work/'popo_blocks.json').read_text())
        pages=s3._classify_blocks_by_page(copy.deepcopy(self.raw))
        s3._prefer_popo_page_content(pages,blocks,self.structure,str(self.work))
        return s3._render_pages_html(1,1,pages,'',set(),merge=merge)

    def test_reviewed_header_precedes_body_and_aside_keeps_order(self):
        from bs4 import BeautifulSoup
        preamble='This is a sufficiently long printed description that ends here.'
        self.raw[0]['text']=r'U.S.A. \$23.00'+'\n'+r'Canada \$28.95'
        self.blocks[0]['content']='U.S.A. $23.00\nCanada $28.95'
        self.raw[1]['text']='Boston Public Library\nBoston, MA 02118'
        self.blocks[1]['content']=self.raw[1]['text']
        self.raw.insert(0,{'page_idx':0,'type':'text','text':preamble,'bbox':[100,700,600,800]})
        self.blocks[0]['source_id']='book:1'
        self.blocks[1]['source_id']='book:2'
        self.save()
        self.assertTrue(self.update(dry_run=False)['ok'])
        self.assertTrue(self.update(ids=[2],dry_run=False)['ok'])
        soup=BeautifulSoup(self.rendered(merge=True),'html.parser')
        self.assertEqual([p.get_text() for p in soup.find_all('p')],
                         [self.blocks[0]['content'],preamble,self.blocks[1]['content']])

    def test_reviewed_header_above_body_precedes_body_text(self):
        from bs4 import BeautifulSoup
        self.raw.insert(0, {'page_idx': 0, 'type': 'text', 'text': 'Printed introduction',
                            'bbox': [100, 700, 600, 800]})
        self.blocks[0]['source_id'] = 'book:1'
        self.blocks[1]['source_id'] = 'book:2'
        self.save()
        self.assertTrue(self.update(dry_run=False)['ok'])
        soup = BeautifulSoup(self.rendered(), 'html.parser')
        self.assertEqual([p.get_text() for p in soup.find_all('p')],
                         ['Price $23.00', 'Printed introduction'])

    def test_reviewed_header_below_body_keeps_raw_order(self):
        from bs4 import BeautifulSoup
        self.raw.insert(0, {'page_idx': 0, 'type': 'text', 'text': 'Printed introduction',
                            'bbox': [100, 100, 600, 500]})
        self.raw[1]['bbox'] = [100, 600, 600, 800]
        self.blocks[0].update(source_id='book:1', bbox=[.1, .6, .6, .8])
        self.blocks[1]['source_id'] = 'book:2'
        self.save()
        self.assertTrue(self.update(dry_run=False)['ok'])
        soup = BeautifulSoup(self.rendered(), 'html.parser')
        self.assertEqual([p.get_text() for p in soup.find_all('p')],
                         ['Printed introduction', 'Price $23.00'])

    def test_dryrun_no_write_apply_only_selected_text_and_revoke(self):
        before=(self.work/'popo_blocks.json').read_bytes()
        self.assertNotIn('Price',self.rendered())
        dry=self.update()
        self.assertTrue(dry['ok'],dry)
        self.assertFalse(dry['written'])
        self.assertEqual((self.work/'popo_blocks.json').read_bytes(),before)
        self.assertFalse((self.work/'_bca_evidence').exists())
        actual=self.update(dry_run=False)
        self.assertTrue(actual['written'],actual)
        blocks=json.loads((self.work/'popo_blocks.json').read_text())
        self.assertEqual({k:v for k,v in blocks[0].items() if k!='matter_text'},self.blocks[0])
        self.assertEqual(blocks[1],self.blocks[1])
        self.assertEqual(self.rendered().count('Price $23.00'),1)
        self.assertNotIn('Library stamp',self.rendered())
        self.assertTrue(self.update(ids=[2],dry_run=False)['ok'])
        self.assertEqual(self.rendered().count('Library stamp'),1)
        self.assertTrue(self.update(enabled=False,dry_run=False)['written'])
        self.assertNotIn('Price',self.rendered())

    def test_missing_wrong_page_hash_and_ambiguous_sources_refused(self):
        for evidence in [None,dict(self.evidence,page=2),dict(self.evidence,sha256='0'*64)]:
            self.assertFalse(self.update(page_evidence=evidence)['ok'])
        self.raw.append(copy.deepcopy(self.raw[0]))
        self.save()
        self.assertFalse(self.update()['ok'])

    def test_body_noise_keep_false_source_mismatch_and_duplicate_popo_refused(self):
        original=copy.deepcopy((self.blocks,self.raw,self.structure))
        for mutation in ['body','noise','noise_pages','not_kept','content','bbox','duplicate','source_id']:
            self.blocks,self.raw,self.structure=copy.deepcopy(original)
            if mutation=='body':self.structure['front_matter']=[]
            if mutation=='noise':self.structure['noise_ranges']=[{'page_start':1,'page_end':1}]
            if mutation=='noise_pages':self.structure['noise_ranges']=[{'type':'blank_page','pages':[1]}]
            if mutation=='not_kept':self.structure['front_matter'][0]['keep']=False
            if mutation=='content':self.blocks[0]['content']='Guessed new words'
            if mutation=='bbox':self.blocks[0]['bbox']=[.1,.1,.601,.2]
            if mutation=='duplicate':self.blocks.append(dict(self.blocks[0],id=3))
            if mutation=='source_id':self.blocks[0]['source_id']='book:99'
            self.save()
            with self.subTest(mutation=mutation):self.assertFalse(self.update()['ok'])

    def test_stale_raw_content_scope_evidence_and_popo_marker_no_action(self):
        self.assertTrue(self.update(dry_run=False)['ok'])
        saved=copy.deepcopy((self.blocks,self.raw,self.structure))
        marked=json.loads((self.work/'popo_blocks.json').read_text())
        for mutation in ['raw','content','scope','asset','record']:
            self.blocks,self.raw,self.structure=copy.deepcopy(saved)
            self.blocks=copy.deepcopy(marked)
            evidence_path=self.work/marked[0]['matter_text']['evidence']['path']
            evidence_path.write_bytes((self.run/'page.png').read_bytes())
            if mutation=='raw':self.raw[0]['text']='changed source'
            if mutation=='content':self.blocks[0]['content']='changed Popo'
            if mutation=='scope':self.structure['front_matter'][0]['keep']=False
            if mutation=='record':self.blocks[0]['matter_text']['page']=2
            self.save()
            if mutation=='asset':
                next((self.work/'_bca_evidence').rglob('*.png')).write_bytes(b'changed')
            with self.subTest(mutation=mutation):self.assertNotIn('Price',self.rendered())

    def test_cross_mode_and_multi_block_request_refused(self):
        self.assertFalse(self.update(ids=[1,2])['ok'])
        self.assertFalse(self.update(edits=[{'id':1,'set':{'content':'new'}}])['ok'])
        self.assertFalse(call_tool('popo_update',{'reason':'test','edits':[{'id':1,'set':{'matter_text':{}}}]},self.ctx)['ok'])

    def test_render_does_not_leave_display_override_in_cached_stage1(self):
        self.structure['body'][0].update(title='Body',level=1)
        self.save()
        self.assertTrue(self.update(dry_run=False)['ok'])
        before=copy.deepcopy(self.ctx.discover_stage1()['content_list'])
        result=call_tool('render_outputs',{'formats':['epub'],'export_lang':'orig','dry_run':False},self.ctx)
        self.assertTrue(result['ok'],result)
        self.assertEqual(self.ctx.discover_stage1()['content_list'],before)


    def test_restored_footer_uses_existing_text_channel(self):
        self.raw[0].update(type='footer', text='定价：29.80元')
        self.blocks[0].update(type='footer', content='定价：29.80元', source_label='footer')
        self.save()
        self.assertNotIn('定价：29.80元', self.rendered())
        params = {'edits': [{'id': 1, 'set': {'type': 'text'}}],
                  'reason': '原页已证真实出版定价，保留footer来源身份与原位置',
                  'dry_run': True}
        dry = call_tool('popo_update', params, self.ctx)
        self.assertTrue(dry['ok'], dry)
        self.assertFalse(dry['written'])
        applied = call_tool('popo_update', dict(params, dry_run=False), self.ctx)
        self.assertTrue(applied['written'], applied)
        self.assertEqual(self.rendered().count('定价：29.80元'), 1)
        self.assertEqual(self.raw[0]['type'], 'footer')
        self.assertEqual(self.blocks[0]['source_label'], 'footer')

    def test_unrestored_original_footer_remains_hidden(self):
        self.raw[0].update(type='footer', text='定价：29.80元')
        self.blocks[0].update(type='footer', content='定价：29.80元', source_label='footer')
        self.save()
        self.assertNotIn('定价：29.80元', self.rendered())


if __name__=='__main__':unittest.main(verbosity=2)
