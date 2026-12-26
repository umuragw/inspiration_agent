import io
import json
import unittest
from zipfile import ZipFile
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from analysis_model import analyze, Search
from app import app, items
from library_tools import INDEX, fingerprint, similar

ROWS = json.loads(INDEX.read_bytes())


def sample_pdf():
    out = io.BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=400)
    font = DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                            NameObject("/Subtype"):NameObject("/Type1"),
                            NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 310 Td (Swin-Unet medical segmentation) Tj ET")
    page[NameObject("/Contents")] = stream
    writer.write(out)
    out.seek(0)
    return out


class ModelTests(unittest.TestCase):
    def test_nested_and_skip(self):
        graph = analyze("def forward(self,x):\n a=self.encoder(x)\n return self.decoder(self.attn(a),a)")
        self.assertEqual(graph['edges'],[['encoder','attn'],['encoder','decoder'],['attn','decoder']])

    def test_dynamic_requires_confirmation(self):
        self.assertFalse(analyze("def forward(self,x):\n if x: return self.a(x)")['nodes'])

    def test_path_override(self):
        self.assertEqual(analyze("def forward(self,x): return self.a(x)", "B -> C\nA → C")['edges'],
                         [['B','C'],['A','C']])
        with self.assertRaises(ValueError):
            analyze("", "A -> B\nbroken")

    def test_catalog(self):
        for key in ['file','id','sha256']:
            self.assertEqual(len(set(r[key] for r in ROWS)),len(ROWS))
        self.assertTrue(all(r['paper'].startswith('https://') and Path(r['file']).name == r['file'] for r in ROWS))

    def test_matches(self):
        search = Search(ROWS)
        for query, expected in [('Swin Transformer 医学图像分割 U-Net','p-swinunet-f1'),
                                ('图神经网络 GCN','p-gcn-f1'),('时间序列预测 PatchTST','p-patchtst-f1')]:
            hits = search.search(query,analyze(query))
            self.assertEqual(hits[0]['id'],expected)
            self.assertTrue(hits[0]['reasons'])
        self.assertEqual(search.search('zxzzzqwedfb',analyze('')),[])

    def test_similar(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            im = Image.new("RGB",(500,220),"white")
            draw = ImageDraw.Draw(im)
            draw.rectangle((40,40,171,110), fill="blue")
            draw.ellipse((270,20,416,195),fill="red")
            im.save(path/"a.png")
            im.save(path/"b.jpg",quality=95)
            self.assertTrue(similar(fingerprint(path/"a.png"),fingerprint(path/"b.jpg")))


class WebTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_code_is_static(self):
        content = b"raise SystemExit\nclass Net:\n def forward(self,x): return self.decoder(self.encoder(x))"
        res = self.client.post('/search',data={'file':(io.BytesIO(content),'a.py')})
        self.assertEqual(res.json['graph']['edges'],[['encoder','decoder']])

    def test_pdf(self):
        with patch('app.searcher', Search(ROWS)):
            res = self.client.post('/search',data={'file':(sample_pdf(),'a.pdf')})
            self.assertEqual(res.json['rows'][0]['id'],'p-swinunet-f1')

    def test_invalid(self):
        for name in ['bad.pdf','bad.exe','bad.py','bad.docx','bad.doc']:
            response = self.client.post('/search',data={'file':(io.BytesIO(b'\xff'),'bad' + Path(name).suffix)})
            self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get('/image/not-a-key').status_code,404)

    def test_docx_with_table(self):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr("word/document.xml", '<document><p><r><t>Swin-Unet 医学图像分割</t></r></p>'
                             '<tbl><tr><tc><p><r><t>Encoder → Decoder</t></r></p></tc></tr></tbl></document>')
        buf.seek(0)
        with patch('app.searcher', Search(ROWS)):
            response = self.client.post('/search',data={'mode':'document','pattern':'architecture',
                'file':(buf, 'paper.DOCX')})
        self.assertEqual(response.json['graph']['edges'],[['Encoder','Decoder']])
        self.assertEqual(response.json['rows'][0]['id'],'p-swinunet-f1')

    def test_modes_and_patterns(self):
        with patch('app.searcher', Search(ROWS)):
            for method in ('code','document','text'):
                for pattern in ('architecture','framework','pipeline'):
                    data = {'mode':method, 'pattern':pattern}
                    if method == 'code':
                        data['file'] = (io.BytesIO(b'class Transformer: pass'), 'model.py')
                    elif method == 'document':
                        data['file'] = (sample_pdf(), 'a.pdf')
                    else:
                        data['text'] = 'Transformer'
                    with self.subTest(mode=method, pattern=pattern):
                        response = self.client.post('/search',data=data)
                        self.assertEqual(response.status_code,200)
                        self.assertEqual({r['pattern'] for r in response.json['rows']},{pattern})
                        self.assertTrue(all(r['reasons'] for r in response.json['rows']))

    def test_wrong_mode_or_pattern(self):
        for mode, name, pattern in [('code','a.pdf','pipeline'),('document','a.py','architecture'),
                                    ('text','a.py','other'),('bad','a.py','pipeline')]:
            response = self.client.post('/search',data={'mode':mode,'pattern':pattern,
                'text':'Transformer','file':(io.BytesIO(b'model'),name)})
            self.assertEqual(response.status_code,400)
        response = self.client.post('/search',data={'mode':'text','pattern':'framework',
            'text':'def forward(self,x): return self.decoder(x)','file':(io.BytesIO(b'bad'),'bad.doc')})
        self.assertEqual(response.json['graph']['nodes'],['decoder'])

    @unittest.skipUnless(items, "requires a restored library")
    def test_pages(self):
        ids=[]
        for page in range((len(items)+11)//12):
            ids.extend(r['id'] for r in self.client.get('/browse?page='+str(page)).json['rows'])
        self.assertEqual(len(set(ids)),len(items))


if __name__ == "__main__":
    unittest.main()
