"""Real local MCP processes and real PDF page images; no model or network."""
import asyncio
import base64
import hashlib
import io
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bca_runtime.storage import read_json, write_json
try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    HAS_MCP = True
except ImportError:
    HAS_MCP = False


@unittest.skipUnless(HAS_MCP, 'requires optional requirements-bca-runtime.txt environment')
class TransportTest(unittest.TestCase):
    def setUp(self):
        import fitz
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.book = self.root / 'book'
        self.book.mkdir()
        self.work = self.book / 'work'
        self.work.mkdir()
        self.pdf = self.book / 'original.pdf'
        doc = fitz.open()
        doc.new_page().insert_text((50, 50), 'REAL PAGE FOR BCA TRANSPORT')
        doc.save(self.pdf)
        doc.close()
        write_json(self.work / 'structure.json', {'metadata': {'title': 'Test', 'publisher': 'Original'},
                                                 'tree': [], 'front_matter': [], 'back_matter': []})
        write_json(self.work / 'popo_blocks.json', [])
        self.permit = self.root / 'host.permit'
        (self.work / 'epub').mkdir()
        with zipfile.ZipFile(self.work / 'epub/test.epub', 'w') as archive:
            archive.writestr('EPUB/chapter.xhtml', '<html><head><title>Single title</title></head><body><h1>Single title</h1><p>Real body</p></body></html>')

    def test_actual_artifact_text_and_image_on_real_mcp_wire(self):
        from PIL import Image
        (self.work/'md/images').mkdir(parents=True)
        data=io.BytesIO()
        Image.new('RGB',(160,120),'green').save(data,format='PNG')
        (self.work/'md/images/a.png').write_bytes(data.getvalue())
        raw='![actual](images/a.png)\n'+'x'*19000+'TAIL\n'
        (self.work/'md/book.md').write_text(raw,encoding='utf-8')
        async def run():
            async with self.session(False) as session:
                result=self.payload(await session.call_tool('check_format_consistency',{'mode':'read','read_format':'md'}))
                self.assertTrue(result['ok'],result)
                cursor=result['next_offset']
                tail=self.payload(await session.call_tool('check_format_consistency',{'mode':'read','read_format':'md','offset':cursor}))
                self.assertIn('TAIL',''.join(line['text'] for line in tail['lines']))
                image=await session.call_tool('render_page',{'mode':'artifact','artifact_format':'md','src':'images/a.png'})
                payload=self.payload(image)
                self.assertTrue(payload['ok'],payload)
                self.assertEqual(payload['asset']['sha256'],hashlib.sha256(data.getvalue()).hexdigest())
                blocks=[block for block in image.content if block.type=='image']
                self.assertEqual(len(blocks),1)
                self.assertTrue(base64.b64decode(blocks[0].data).startswith(b'\x89PNG'))
                self.assertEqual((self.work/'md/book.md').read_text(encoding='utf-8'),raw)
        asyncio.run(run())

    @asynccontextmanager
    async def session(self, write):
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8='1', PYTHONIOENCODING='utf-8',
                   BCA_RUNTIME_WORK_ROOT=str(self.work), BCA_RUNTIME_RUN_ROOT=str(self.book),
                   BCA_RUNTIME_PDF=str(self.pdf), BCA_RUNTIME_ALLOW_WRITE='true' if write else 'false',
                   BCA_RUNTIME_WRITE_PERMIT=str(self.permit), BCA_RUNTIME_PERMIT_TOKEN='this-attempt',
                   BCA_RUNTIME_TOOL_ALLOWLIST='*')
        params = StdioServerParameters(command=sys.executable, args=['-m', 'bca_runtime.adapter.server'],
                                      env=env, cwd=str(ROOT))
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                yield session

    @staticmethod
    def payload(result):
        texts = [block.text for block in result.content if block.type == 'text']
        return json.loads(texts[-1])

    def test_real_wire_preflight_gate_write_revoke_and_page_image(self):
        async def run():
            async with self.session(True) as session:
                tools = await session.list_tools()
                self.assertEqual(len(tools.tools), 30)
                body = self.payload(await session.call_tool('epub_inspect', {'mode': 'read', 'file': 'EPUB/chapter.xhtml'}))
                self.assertTrue(body['ok'])
                self.assertEqual(body['head_title'], 'Single title')
                self.assertEqual([b['tag'] for b in body['body_blocks']], ['h1', 'p'])
                before_paths = sorted(p.relative_to(self.book).as_posix() for p in self.book.rglob('*'))
                for target in [self.work, self.book / 'baseline/preview', self.book / 'inputs/preview']:
                    denied = self.payload(await session.call_tool('render_page', {'pages': [1], 'out_dir': str(target)}))
                    self.assertEqual(denied['guard'], 'path_out_of_bounds')
                self.assertEqual(before_paths, sorted(p.relative_to(self.book).as_posix() for p in self.book.rglob('*')))
                params = {'updates': [{'path': 'metadata.publisher', 'value': 'Changed'}],
                          'reason': 'transport fixture', 'dry_run': False}
                original = (self.work / 'structure.json').read_bytes()
                denied = self.payload(await session.call_tool('structure_set', params))
                self.assertEqual(denied['guard'], 'write_permit_denied')
                self.assertEqual((self.work / 'structure.json').read_bytes(), original)
                self.permit.write_text('this-attempt')
                preview = self.payload(await session.call_tool('structure_set', dict(params, dry_run=True)))
                self.assertTrue(preview['ok'])
                self.assertEqual((self.work / 'structure.json').read_bytes(), original)
                changed = self.payload(await session.call_tool('structure_set', params))
                self.assertTrue(changed['written'])
                self.assertEqual(read_json(self.work / 'structure.json')['metadata']['publisher'], 'Changed')
                self.permit.unlink()
                denied = self.payload(await session.call_tool('structure_set', params))
                self.assertEqual(denied['guard'], 'write_permit_denied')
                image = await session.call_tool('render_page', {'pages': [1], 'dpi': 80})
                blocks = [block for block in image.content if block.type == 'image']
                self.assertEqual(len(blocks), 1)
                self.assertTrue(base64.b64decode(blocks[0].data).startswith(b'\x89PNG\r\n\x1a\n'))
                for arguments in [{'mode': 'vlm', 'pages': [1]}, {'mode': 'page', 'pages': [1], 'vlm': True}]:
                    result = self.payload(await session.call_tool('pdf_read', arguments))
                    self.assertEqual(result['guard'], 'external_ocr_denied')
                local = self.payload(await session.call_tool('pdf_read', {'mode': 'page', 'pages': [1], 'vlm': False}))
                self.assertTrue(local['ok'])
        asyncio.run(asyncio.wait_for(run(), timeout=45))

    def test_readonly_wire_refuses_host_path_and_write(self):
        async def run():
            async with self.session(False) as session:
                original = (self.work / 'structure.json').read_bytes()
                result = self.payload(await session.call_tool('structure_set', {
                    'updates': [{'path': 'metadata.publisher', 'value': 'Changed'}], 'reason': 'denied', 'dry_run': False}))
                self.assertEqual(result['guard'], 'write_denied')
                result = self.payload(await session.call_tool('epub_inspect', {
                    'mode': 'nav', 'epub_path': str(self.root / 'host-private.epub')}))
                self.assertEqual(result['guard'], 'path_out_of_bounds')
                self.assertEqual((self.work / 'structure.json').read_bytes(), original)
        asyncio.run(asyncio.wait_for(run(), timeout=45))


if __name__ == '__main__':
    unittest.main(verbosity=2)
