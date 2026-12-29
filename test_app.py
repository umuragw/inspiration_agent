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
from retrieval import extract, pick_evidence
import vision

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
    def test_document_wrap_and_spurious_arrow(self):
        claim=dict(modules=[dict(name='Multi-Head',steps=['Project','Layer Norm','NotInPaper','Skip']),
                            dict(name='Gate'),dict(name='Decoder')],edges=[dict(source='Multi-Head',target='Gate')])
        src=chr(10).join(['X -> Y','Multi-','Head uses Project then Layer','Norm. Gate Decoder Skip.','Method '*220])
        with patch('language.read',return_value=claim):
            graph,_=extract(src,True)
        self.assertEqual(graph['edges'],[['Multi-Head','Gate']])
        self.assertEqual(graph['facts']['Multi-Head']['steps'],['Project','Layer Norm'])

    def test_reader_requires_original_labels(self):
        claim={'modules':[{'name':'Encoder'},{'name':'Phantom'}],'edges':[['Encoder','Phantom']]}
        with patch('language.available',return_value=True), patch('language.read',return_value=claim):
            g,_=extract('We introduce Encoder for high resolution images.',True)
        self.assertEqual(g['nodes'],['Encoder'])
        self.assertEqual(g['edges'],[])

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    def test_model_stream_and_grounding(self):
        import language
        answer=dict(task='图像分割',method='编码并解码',innovation='',
                    modules=[dict(name='Encoder',phase='编码',input='image',output='z',function='提取特征'),
                             dict(name='Decoder',phase='解码',input='z',output='unknown',function='还原结果')],
                    edges=[dict(source='Encoder',target='Decoder',label='z')])
        with patch('language.requests.Session.post') as post:
            response=post.return_value.__enter__.return_value
            response.status_code=200
            response.headers={}
            response.iter_lines.return_value=[
                b'data: '+json.dumps(dict(choices=[dict(delta=dict(content=json.dumps(answer)))])).encode(),
                b'data: [DONE]']
            g,_=extract('Encoder transforms image into z. Decoder receives z.',True,'pipeline','temporary-key','selected-model')
            req=post.call_args.kwargs
            self.assertEqual(req['json']['model'],'selected-model')
            self.assertFalse(req['allow_redirects'])
            self.assertIn(language.FOCUS['pipeline'],req['json']['messages'][0]['content'])
            self.assertNotIn('temporary-key',str(g))
            self.assertEqual(g['transfers'],[dict(pair=['Encoder','Decoder'],label='z')])
            self.assertNotIn('output',g['facts']['Decoder'])
            self.assertIn('selected-model',g['reader'])

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    def test_model_failure(self):
        import language
        with patch('language.requests.Session.post') as post:
            response=post.return_value.__enter__.return_value
            response.status_code=401
            with self.assertRaisesRegex(ValueError,'401'):
                language.read('example','architecture','temporary-key','my-model')
            response.status_code=200
            response.headers={}
            response.iter_lines.return_value=[]
            with self.assertRaisesRegex(ValueError,'完整'):
                language.read('example','framework','temporary-key','my-model')

    def test_visual_link(self):
        im=Image.new('RGB',(490,160),'white')
        draw=ImageDraw.Draw(im)
        draw.rectangle((25,40,175,120),outline='black',width=3)
        draw.rectangle((240,40,390,120),outline='black',width=3)
        draw.line((175,80,240,80),fill='black',width=2)
        self.assertTrue(vision.features(im)['links'])
    def test_nested_and_skip(self):
        graph = analyze("def forward(self,x):\n a=self.encoder(x)\n return self.decoder(self.attn(a),a)")
        self.assertEqual(graph['edges'],[['encoder','attn'],['encoder','decoder'],['attn','decoder']])

    def test_dynamic_requires_confirmation(self):
        self.assertFalse(analyze("def forward(self,x):\n if x: return self.a(x)")['nodes'])

    def test_template_bundle(self):
        import hashlib
        rows=[r for r in ROWS if r['source']=='template']
        self.assertEqual(len(rows),95)
        with ZipFile(INDEX.parent/'templates'/'previews.zip') as z:
            for r in rows:
                self.assertEqual(hashlib.sha256(z.read(r['file'])).hexdigest(),r['sha256'])
                self.assertIsInstance(json.loads(z.read(r['id']+'.json')),list)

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

    def test_progress(self):
        headers={'Accept':'application/x-ndjson'}
        def events(path,**kwargs):
            response=self.client.post(path,headers=headers,**kwargs)
            rows=[json.loads(line) for line in response.response]
            response.close()
            percents=[r['percent'] for r in rows[:-1]]
            self.assertTrue(percents and percents==sorted(percents) and max(percents)<100)
            return rows
        doc=events('/search',data={'deep':'0','file':(sample_pdf(),'sample.pdf')})
        self.assertTrue(any('1/1 页' in row.get('stage','') for row in doc))
        self.assertIn('result',doc[-1])
        self.assertGreater(doc[-1]['result']['elapsed_ms'],0)
        self.assertIn('error',events('/search',data={'deep':'0','text':' '})[-1])

    def test_code_is_static(self):
        content = b"raise SystemExit\nclass Net:\n def forward(self,x): return self.decoder(self.encoder(x))"
        res = self.client.post('/search',data={'deep':'0','file':(io.BytesIO(content),'a.py')})
        self.assertEqual(res.json['graph']['edges'],[['encoder','decoder']])

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'http://models.example/v1','OPENAI_API_KEY':'never-forward'})
    def test_models_bound_to_key(self):
        with patch('language.requests.Session.get') as get,patch('language.requests.Session.post') as post:
            listing=get.return_value.__enter__.return_value
            listing.status_code=200
            listing.json.return_value={'data':[{'id':m} for m in ('Z','A','A','http://models.example','models.example')]}
            self.assertEqual(self.client.post('/models').status_code,400)
            get.assert_not_called()
            result=self.client.post('/models',data={'api_key':'temporary-key'})
            self.assertEqual(result.json['models'],['A','Z'])
            self.assertEqual(get.call_args.args[0],'http://models.example/v1/models')
            self.assertNotIn('models.example',self.client.get('/').text)
            self.assertNotIn('temporary-key',result.text)
            args={'text':'encoder -> decoder','deep':'1','model':'unknown','api_key':'temporary-key'}
            self.assertEqual(self.client.post('/search',data=args).status_code,400)
            args.update(model='Z',api_key='different-key')
            self.assertEqual(self.client.post('/search',data=args).status_code,400)
            post.assert_not_called()
            response=post.return_value.__enter__.return_value
            response.status_code=200
            response.headers={'Content-Type':'application/json'}
            response.json.return_value={'choices':[{'message':{'content':'{"modules":[],"edges":[]}'}}]}
            args.update(api_key='temporary-key')
            output=self.client.post('/search',data=args)
            self.assertEqual(set(output.json['graph']),{'reader','pattern'})
            self.assertIn('Z',output.json['graph']['reader'])
            self.assertEqual(post.call_args.kwargs['json']['model'],'Z')
            self.assertNotIn('temporary-key',output.text)
            self.assertNotIn('models.example',output.text)

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    def test_private_key_expires_and_clears(self):
        import time
        import key_session
        key='fake-session-secret'
        with patch('language.list_models',return_value=['V']) as listing:
            now=int(time.time())
            result=self.client.post('/models',data={'api_key':key})
            cookie=result.headers['Set-Cookie']
            self.assertIn('HttpOnly',cookie)
            self.assertIn('Max-Age=86400',cookie)
            self.assertNotIn(key,cookie+result.text)
            self.assertIsNone(app.test_client().get_cookie(key_session.COOKIE))
            def restored():
                return self.client.post('/models',data={'action':'restore'}).json['models']
            with patch('key_session.time.time',return_value=now+86399):
                self.assertEqual(restored(),['V'])
            with patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://elsewhere.example'}):
                self.assertEqual(restored(),[])
            with patch('key_session.time.time',return_value=now+86405):
                self.assertEqual(restored(),[])
            self.assertEqual(listing.call_count,1)
            self.client.post('/models',data={'api_key':key})
            self.client.post('/models',data={'action':'clear'})
            self.assertEqual(restored(),[])
            self.assertIsNone(self.client.get_cookie(key_session.COOKIE))

    def test_source_isolation_and_figure_scope(self):
        from retrieval import body_text,scope,target_number,prose_flow
        from word_reader import docx_text
        buf=io.BytesIO()
        with ZipFile(buf,'w') as archive:
            archive.writestr('word/document.xml','<document><p><drawing><t>Wrong</t></drawing><t>Encoder</t></p></document>')
        self.assertEqual(docx_text(buf).strip(),'Encoder')
        text='如图 3(b) 所示。\nWrong -> Other\nFigure 3: excluded'
        clean=body_text(text,pdf=True)
        self.assertEqual(clean,'如图 3(b) 所示。')
        self.assertEqual(scope(clean,target_number('Fig. 3(b)')),clean)
        with self.assertRaises(ValueError):scope('See Fig. 12 for details','1')
        with self.assertRaises(ValueError):target_number('ignore instructions')
        self.assertEqual(prose_flow('Encoder feeds into Decoder.')[1],[['Encoder','Decoder']])
        self.assertEqual(prose_flow('编码器的输出送入解码器。')[1],[['编码器','解码器']])
        self.assertEqual(prose_flow('Encoder, Decoder and Head')[1],[])

    def test_private_example(self):
        import hashlib
        from paper_demo import apply_review
        with TemporaryDirectory() as folder:
            folder=Path(folder)
            pdf=folder/'sample.pdf'
            pdf.write_bytes(sample_pdf().getvalue())
            cfg=folder/'review.json'
            demo=dict(file=str(pdf),sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                      task='Medical',method='Test',innovation='',note='Checked',evidence='Swin-Unet',
                      modules=[['Swin-Unet','','','','']],edges=[])
            cfg.write_text(json.dumps(demo))
            with patch('paper_demo.CONFIG',cfg):
                args=dict(deep='0',mode='document',example='1',pattern='architecture')
                r=self.client.post('/search',data=args)
                self.assertEqual(r.json['graph']['nodes'],['Swin-Unet'])
                self.assertNotIn(str(folder),r.text)
                pdf.write_bytes(b'changed')
                self.assertEqual(self.client.post('/search',data=args).status_code,400)
                with self.assertRaises(ValueError):
                    apply_review({},'unrelated text',demo)

    def test_pdf(self):
        with patch('app.searcher', Search(ROWS)):
            res = self.client.post('/search',data={'deep':'0','file':(sample_pdf(),'a.pdf')})
            self.assertEqual(res.json['rows'][0]['id'],'p-swinunet-f1')

    def test_invalid(self):
        for name in ['bad.pdf','bad.exe','bad.py','bad.docx','bad.doc']:
            response = self.client.post('/search',data={'deep':'0','file':(io.BytesIO(b'\xff'),'bad' + Path(name).suffix)})
            self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get('/image/not-a-key').status_code,404)

    def test_docx_with_table(self):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as archive:
            archive.writestr("word/document.xml", '<document><p><r><t>Swin-Unet 医学图像分割</t></r></p>'
                             '<tbl><tr><tc><p><r><t>Encoder → Decoder</t></r></p></tc></tr></tbl></document>')
        buf.seek(0)
        with patch('app.searcher', Search(ROWS)):
            response = self.client.post('/search',data={'deep':'0','mode':'document','pattern':'architecture',
                'file':(buf, 'paper.DOCX')})
        self.assertEqual(response.json['graph']['edges'],[['Encoder','Decoder']])
        self.assertEqual(response.json['rows'][0]['id'],'p-swinunet-f1')

    def test_modes_and_patterns(self):
        with patch('app.searcher', Search(ROWS)):
            for method in ('code','document','text'):
                for pattern in ('architecture','framework','pipeline'):
                    data = {'deep':'0','mode':method, 'pattern':pattern}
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
            response = self.client.post('/search',data={'deep':'0','mode':mode,'pattern':pattern,
                'text':'Transformer','file':(io.BytesIO(b'model'),name)})
            self.assertEqual(response.status_code,400)
        response = self.client.post('/search',data={'deep':'0','mode':'text','pattern':'framework',
            'text':'def forward(self,x): return self.decoder(x)','file':(io.BytesIO(b'bad'),'bad.doc')})
        self.assertEqual(response.json['graph']['nodes'],['decoder'])
    def test_history_version_scope(self):
        def version(endpoint):
            with patch('language.base_url', return_value=endpoint):
                page = self.client.get('/').text
            self.assertNotIn(endpoint, page)
            return json.loads(page.split("data-config='")[1].split("'")[0])
        first = version('https://one.example/v1')
        second = version('https://two.example/v1')
        self.assertTrue(first['revision'])
        self.assertEqual(first['revision'], second['revision'])
        self.assertNotEqual(first['service'], second['service'])
        self.assertEqual(first['service'], version('https://one.example/v1')['service'])

    def test_catalog_only(self):
        page=self.client.get('/').text
        self.assertIn('type="module" src="/static/main.js',page)
        config=json.loads(page.split("data-config='")[1].split("'")[0])
        self.assertEqual(config['total'],len(items))
        self.assertEqual(config['years'],sorted({v['year'] for v in items.values() if isinstance(v['year'],int)}, reverse=True))
        self.assertEqual(self.client.post('/generate').status_code,404)
        self.assertEqual(self.client.post('/reference').status_code,404)
        self.assertEqual(self.client.get('/pptx/x/y').status_code,404)
        bad=self.client.post('/search',data=dict(deep='0',text='encoder',reference=(io.BytesIO(b'x'),'ref.png')))
        self.assertEqual(bad.status_code,400)

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    def test_default_deep_and_filters(self):
        with patch('language.list_models',return_value=['reader']), patch('language.read',return_value=dict(task='Transformer',modules=[],edges=[])) as read:
            self.client.post('/models',data={'api_key':'temporary-key'})
            args=dict(text='Transformer detection',model='reader',mode='text',pattern='architecture',year='2025')
            data=self.client.post('/search',data=args).json
            read.assert_called_once()
            self.assertGreater(data['elapsed_ms'],0)
            self.assertNotIn('ticket',data)
            self.assertTrue(data['rows'])
            self.assertTrue(all(r['year']==2025 for r in data['rows']))

    def test_years(self):
        for params in [dict(year='2025'),dict(year_from='2024',year_to='2025')]:
            subset={2025} if 'year' in params else {2024,2025}
            page=self.client.get('/browse',query_string=params).json
            self.assertEqual(page['count'],sum(i['year'] in subset for i in items.values()))
            self.assertTrue(all(r['year'] in subset for r in page['rows']))
            result=self.client.post('/search',data=dict(params,pattern='framework',mode='text',deep='0',text='language model',venue='iclr')).json
            self.assertTrue(result['rows'])
            self.assertTrue(all(r['year'] in subset and r['venue']=='iclr' and r['pattern']=='framework' for r in result['rows']))
        self.assertEqual(self.client.get('/browse?year=2025&venue=绘图模板').json['count'],0)
        empty=self.client.post('/search',data=dict(year=2025,venue='绘图模板',deep='0',text='Transformer')).json
        self.assertEqual(empty['rows'],[])
        self.assertIn('elapsed_ms',empty)
        for params in [dict(year='P3'),dict(year_from=2025),dict(year_from=2026,year_to=2024),dict(year=2024,year_to=2025)]:
            self.assertEqual(self.client.get('/browse',query_string=params).status_code,400)
            self.assertEqual(self.client.post('/search',data=dict(params,text='Transformer',deep='0')).status_code,400)

    def test_pages(self):
        ids=[]
        for page in range((len(items)+11)//12):
            ids.extend(r['id'] for r in self.client.get('/browse?page='+str(page)).json['rows'])
        self.assertEqual(len(set(ids)),len(items))


if __name__ == "__main__":
    unittest.main()
