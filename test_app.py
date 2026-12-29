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
from pptx import Presentation
from slides import choose, place, powerpoint, expand
from retrieval import extract, pick_evidence
import vision

ROWS = json.loads(INDEX.read_bytes())


def source_sample():
    from source_art import extract
    img=Image.new('RGB',(160,80),'white')
    draw=ImageDraw.Draw(img)
    draw.rounded_rectangle((10,10,149,69),10,fill='#CCEEFF',outline='#2244AA',width=3)
    draw.text((45,30),'Encoder',fill='black')
    return extract(img,[10,10,150,70],[(43,28,107,48,'Encoder')])


ART=source_sample()['art']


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

    def test_recovery_requires_ordered_verbatim_excerpt(self):
        from slide_brief import recovered_steps
        graph=dict(nodes=['Block'],facts={'Block':dict(excerpt='Block performs Conv then ReLU.')})
        def run(*names):return recovered_steps(graph,dict(details=[dict(node=0,steps=list(names))]))
        self.assertEqual(run('Conv','ReLU'),{'Block':['Conv','ReLU']})
        self.assertFalse(run('ReLU','Conv'))
        self.assertFalse(run('Conv','Invented'))

    def test_ellipse_diamond_from_raster(self):
        from reference import measure
        img=Image.new('RGB',(500,250),'white');d=ImageDraw.Draw(img)
        d.ellipse((20,40,180,160),'#fbcfa6','#443322',3)
        d.polygon([(230,100),(350,30),(470,100),(350,170)],fill='#defadc',outline='#442255',width=3)
        parts=measure(img,'one',[(80,90,120,110,'A'),(325,90,375,110,'B')])
        self.assertEqual({p['geometry'] for p in parts},{'diamond','ellipse'})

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

    def test_layouts_do_not_invent_edges(self):
        for pattern in ('architecture','framework','pipeline'):
            for count in (1,4,9,24):
                parts=[dict(art=ART,key='src',box=i,ink='223344',name='Layer'+str(i),aspect=2,rounded=False,fill='FFFFFF',stroke='223344') for i in range(count)]
                for connected in (False,True):
                    edges=[[a['name'],b['name']] for a,b in zip(parts,parts[1:])] if connected else []
                    plan=place(parts,edges,{'pattern':pattern})
                    self.assertEqual(len(plan['lines']),len(edges))
                    self.assertEqual(len(parts),count)
                    for p in parts:
                        self.assertTrue(0<=p['x']<p['x']+p['w']<=960 and 0<=p['y']<p['y']+p['h']<=540)
                        self.assertIn(p['name'],[m.get('text') for m in p['marks']])

    def test_late_method(self):
        txt='Table 1. Baseline measurements. '*400 + ' We propose a new attention module with a decoder.'
        self.assertIn('We propose',pick_evidence(txt))

    def test_cutout_and_editable_text(self):
        from base64 import b64decode
        from slides import validate_sources
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        original=source_sample()
        cutout=Image.open(io.BytesIO(b64decode(original['art'])))
        self.assertEqual(cutout.getpixel((0,0))[3],0)
        self.assertEqual(cutout.crop((35,18,94,38)).getcolors(),[(59*20,(204,238,255,255))])
        self.assertIn((34,68,170,255),[color for _,color in cutout.getcolors()])
        p=dict(original,key='ref',box=0,label='Encoder',name='解码')
        for pattern in ('architecture','framework','pipeline'):
            plan=place([p],[],{'pattern':pattern})
            validate_sources(plan,{'ref#0':original|dict(label='Encoder')})
            deck=Presentation(powerpoint(plan,{'ref':dict(title='A',paper='B')}))
            group=next(g for g in deck.slides[0].shapes if hasattr(g,'shapes'))
            self.assertEqual(len(group.shapes),2)
            self.assertEqual(group.shapes[0].shape_type,MSO_SHAPE_TYPE.PICTURE)
            self.assertEqual(group.shapes[0].image.blob,b64decode(ART))
            self.assertEqual(group.shapes[1].text,'解码')
            p['marks'][0]['art']='altered'
            with self.assertRaises(ValueError):
                validate_sources(plan,{'ref#0':original|dict(label='Encoder')})

    def test_reject_unseparated_or_complex_art(self):
        from source_art import extract
        img=Image.new('RGB',(160,80),'white')
        draw=ImageDraw.Draw(img)
        draw.text((45,30),'Encoder',fill='black')
        words=[(43,28,107,48,'Encoder')]
        self.assertIsNone(extract(img,[10,10,150,70],words))
        draw.rectangle((10,10,149,69),outline='blue',width=2)
        draw.line((20,60,134,50),fill='red',width=3)
        self.assertIsNone(extract(img,[10,10,150,70],words))

    def test_missing_source(self):
        with self.assertRaises(ValueError):
            choose({'nodes':['Real'],'functions':{}},[])

    def test_ppt(self):
        parts=[dict(art=ART,key='id',box=i,bounds=[1,2,30,45],label=n,fill='CCEEFF',
                    stroke='222222',rounded=False,aspect=2,ink='223344') for i,n in enumerate(['Encoder','Decoder'])]
        graph={'nodes':['encoder','decoder'],'functions':{},'edges':[['encoder','decoder']]}
        plan=place(choose(graph,parts),graph['edges'])
        prs=Presentation(powerpoint(plan,{'id':{'title':'Paper','paper':'https://example.org'}}))
        self.assertEqual(len(prs.slides),1)
        groups=[g for g in prs.slides[0].shapes if hasattr(g,'shapes')]
        self.assertEqual([s.text for g in groups for s in g.shapes if s.has_text_frame and s.text],graph['nodes'])
        self.assertIn('Paper',prs.slides[0].notes_slide.notes_text_frame.text)

    def test_hierarchy_and_source_coverage(self):
        code = """class UNet:
 def __init__(self):
    self.encoder = nn.Sequential(nn.Conv2d(3,32,3), nn.ReLU(), nn.ReLU())
 def forward(self,x):
    a = self.encoder(x)
    b = self.attention(a)
    return self.decoder(b,a)"""
        g,_ = extract(code,False)
        parts = [dict(art=ART,key='src',box=i,bounds=[1,2,30,45],label=n,fill='CCEEFF',
                      stroke='222222',rounded=True,aspect=2,ink='223344')
                 for i,n in enumerate(['encoder','attention','decoder','Conv2d','ReLU','ReLU'])]
        picked = choose(g,parts)
        expand(g,picked,parts[:3])
        self.assertEqual(len(picked[0]['layers']),3)
        expand(g,picked,parts)
        plan = place(picked,g['edges'],g)
        self.assertEqual(plan['layout'],'folded')
        self.assertEqual(plan['skips'],[1])
        self.assertEqual([s['name'] for s in picked[0]['layers']],['Conv2d','ReLU','ReLU'])
        all_parts = [r for p in picked for r in [p,*p.get('layers',[])]]
        self.assertEqual(len(all_parts),6)
        self.assertTrue(all(p['box'] in range(6) for p in all_parts))
        deck = Presentation(powerpoint(plan,{'src':{'title':'Paper','paper':'https://example.org'}}))
        self.assertEqual(len(deck.slides),1)
        self.assertEqual(deck.slides[0].notes_slide.notes_text_frame.text.count('Paper'),6)
        self.assertTrue(any(hasattr(s,'shapes') for s in deck.slides[0].shapes))

    def test_route_geometry(self):
        for n in [4,7,12,24]:
            names = [str(i) for i in range(n)]
            nodes = [dict(art=ART,key='src',box=i,ink='223344',name=x,aspect=2,rounded=False,fill='FFFFFF',stroke='223344') for i,x in enumerate(names)]
            edges = [[str(i),str(i+1)] for i in range(n-1)]+[['0',str(n-1)]]
            if n == 4:
                edges = [['0','1'],['0','2'],['1','3'],['2','3']]
            plan=place(nodes,edges)
            self.assertEqual(len(plan['lines']),len(edges))
            for path in plan['lines']:
                for (x,y),(u,v) in zip(path,path[1:]):
                    self.assertTrue(0<=x<=960 and 0<=y<=540 and (x==u or y==v))
                    for p in nodes:
                        self.assertFalse(min(x,u)<p['x']+p['w']-.01 and max(x,u)>p['x']+.01
                                         and min(y,v)<p['y']+p['h']-.01 and max(y,v)>p['y']+.01)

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

    @unittest.skipUnless('tpl-ml-23' in items,'requires restored drawing templates')
    def test_unannotated_paper_single_reference(self):
        from app import remember
        self.client=app.test_client()
        row=items['tpl-ml-23']
        edges=[['Stem','Bridge'],['Bridge','Head'],['Stem','Head']]
        facts={n:dict(phase=n,steps=['Conv','Activation','Normalization']) for n in ['Stem','Bridge']}
        for kind in ('architecture','framework','pipeline'):
            graph=dict(pattern=kind,nodes=['Stem','Bridge','Head'],edges=edges,functions={},
                       brief=dict(direction='auto'),facts=facts)
            ticket=remember(graph,[row])
            plain=dict(scene=dict(slots=[dict(id=str(i),region=0,rect=[10+i*240,100,115,50]) for i in range(3)]))
            with patch('slide_brief.refine',return_value=plain):
                plan=self.client.post('/generate',json=dict(ticket=ticket,ids=[row['id']])).json
            self.assertEqual(plan['edges'],edges)
            self.assertEqual(len(plan['lines']),3)
            self.assertEqual(sum(len(n['layers']) for n in plan['nodes']),6)
            self.assertEqual(plan['pattern'],kind)
            if kind!='pipeline':self.assertEqual(plan['layout'],'stacks-'+kind)
            for n in plan['nodes']:
                for m in n['marks']:
                    if 'source' in m:self.assertTrue(m['source'].startswith(row['id']+'#'))
            doc=self.client.get('/pptx/'+ticket+'/'+plan['version'])
            self.assertEqual(len(Presentation(io.BytesIO(doc.data)).slides),1)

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
        doc=events('/search',data={'file':(sample_pdf(),'sample.pdf')})
        self.assertTrue(any('1/1 页' in row.get('stage','') for row in doc))
        self.assertIn('result',doc[-1])
        self.assertIn('error',events('/generate',json={'ids':[]})[-1])
        self.assertIn('error',events('/search',data={'text':' '})[-1])
        if items:
            result=events('/search',data={'text':'encoder -> decoder'})[-1]['result']
            parts=[dict(art=ART,key=result['rows'][0]['id'],box=i,bounds=[0,0,10,10],label=n,
                        fill='FFFFFF',stroke='222222',rounded=True,aspect=2,ink='223344')
                   for i,n in enumerate(['encoder','decoder'])]
            with patch('slides.regions',return_value=parts):
                build=events('/generate',json={'ticket':result['ticket'],'ids':[parts[0]['key']]})
            self.assertGreaterEqual(len(build),6)
            self.assertEqual(len(build[-1]['result']['nodes']),2)

    def test_code_is_static(self):
        content = b"raise SystemExit\nclass Net:\n def forward(self,x): return self.decoder(self.encoder(x))"
        res = self.client.post('/search',data={'file':(io.BytesIO(content),'a.py')})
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

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    @unittest.skipUnless(items,'requires library')
    def test_private_two_pass_single_source(self):
        row=next(iter(items.values()))
        part=dict(source_sample(),key=row['id'],box=7,label='Encoder')
        analysis=dict(task='Encoder',method='PRIVATE_METHOD',slide_prompt='PRIVATE_DRAFT',
                      focus=['Decoder'],modules=[],edges=[])
        second=dict(prompt='PRIVATE_FINAL',direction='vertical',focus=[1],
                    assignments=[dict(node=0,region=0,width=85),dict(node=1,region=42)])
        from app import remember
        with patch('language.list_models',return_value=['V']),patch('language.read',return_value=analysis), \
             patch('language.refine',return_value=second) as refine,patch('slides.regions',return_value=[part]):
            self.client.post('/models',data={'api_key':'fake-session-secret'})
            for pattern in ('architecture','framework','pipeline'):
                graph,_=extract('Encoder -> Attention -> Decoder',True,pattern,'fake-session-secret','V')
                import app as server
                with app.test_request_context('/'):
                    auth=(server.check_client('fake-session-secret'),'V')
                ticket=remember(graph,[row],auth)
                args=dict(ticket=ticket,ids=[row['id']])
                result=self.client.post('/generate',json=args)
                self.assertEqual(result.status_code,200,result.text[:150])
                self.assertNotIn('PRIVATE_',result.text)
                plan=result.json
                self.assertEqual(plan['edges'],graph['edges'])
                self.assertEqual([p['repeat'] for p in plan['nodes']],[0,1,2])
                self.assertEqual(len({p['marks'][0]['art'] for p in plan['nodes']}),3)
                self.assertEqual(plan['nodes'][0]['scale'],.85)
                self.assertTrue(plan['nodes'][1]['marks'][1]['bold'])
                self.assertEqual(refine.call_args.args[0]['draft']['prompt'],'PRIVATE_DRAFT')
                self.assertEqual(refine.call_args.args[0]['regions'][0]['fill'],part['fill'])
                self.assertTrue(refine.call_args.args[3][0].startswith('data:image/jpeg;base64,'))
                edited=self.client.post('/generate',json=dict(args,edits={'2':{'source':row['id']+'#7','tone':'cool'}})).json
                self.assertEqual(edited['edges'],graph['edges'])
                deck=self.client.get('/pptx/'+ticket+'/'+edited['version'])
                slide=Presentation(io.BytesIO(deck.data)).slides[0]
                self.assertNotIn('PRIVATE_',slide.notes_slide.notes_text_frame.text)
                self.assertEqual(len([s for s in slide.shapes if hasattr(s,'shapes')]),3)
            self.assertEqual(refine.call_count,3)

    def test_deep_is_explicit(self):
        with patch.dict('os.environ',{'OPENAI_API_KEY':''}),patch('language.requests.Session.post') as post:
            res=self.client.post('/search',data={'text':'Encoder','deep':'1'})
            self.assertEqual(res.status_code,400)
            res=self.client.post('/search',data={'text':'Encoder','deep':'1','api_key':'key'},
                                 headers={'Origin':'https://unrelated.example'})
            self.assertEqual(res.status_code,400)
            self.client.post('/search',data={'text':'Encoder','api_key':'fake'})
            post.assert_not_called()

    @unittest.skipUnless(items, "requires a restored library")
    def test_type_bound_to_ticket(self):
        layouts=set()
        for pattern in ['architecture','framework','pipeline']:
            r=self.client.post('/search',data={'text':'Transformer Encoder -> Attention -> Decoder',
                                               'pattern':pattern,'mode':'text'}).json
            key=r['rows'][0]['id']
            parts=[dict(art=ART,key=key,box=i,bounds=[0,0,30,45],label=n,fill='CCEEFF',
                        stroke='222222',rounded=True,aspect=2,ink='223344') for i,n in enumerate(r['graph']['nodes'])]
            with patch('slides.regions',return_value=parts):
                plan=self.client.post('/generate',json={'ticket':r['ticket'],'ids':[key],'pattern':'bogus'}).json
            self.assertEqual(plan['pattern'],pattern)
            layouts.add(plan['layout'])
            with patch('slides.regions',return_value=parts):
                doc=self.client.get('/pptx/'+r['ticket']+'/'+plan['version'])
            self.assertIn(pattern+'.pptx',doc.headers['Content-Disposition'])
            deck=Presentation(io.BytesIO(doc.data))
            self.assertEqual(len(deck.slides),1)
            self.assertEqual(len([s for s in deck.slides[0].shapes if hasattr(s,'shapes')]),3)
        self.assertEqual(len(layouts),3)

    def test_one_reference_per_request(self):
        from app import remember
        graph=dict(pattern='architecture',nodes=['Encoder','Decoder'],edges=[['Encoder','Decoder']],functions={})
        ticket=remember(graph,[dict(id='A'),dict(id='B')])
        with patch('slide_brief.refine',side_effect=AssertionError('must reject before model call')):
            for ids in ([],['A','A'],['A','B'],['foreign'],'A',[{}],None):
                self.assertEqual(self.client.post('/generate',json=dict(ticket=ticket,ids=ids)).status_code,400)
        for path in ('/reference','/search'):
            response=self.client.post(path,data=dict(ticket=ticket,text='A -> B',reference=[self.reference_image(),self.reference_image()]))
            self.assertEqual(response.status_code,400)
        self.assertNotIn('id="all"',self.client.get('/').text)

    def test_measured_layout_and_versioned_export(self):
        from app import remember
        from reference import measure
        img=Image.new('RGB',(900,420),'white')
        draw=ImageDraw.Draw(img)
        for x,y,color in [(35,110,'#CCEEDD'),(350,170,'#CFD7FF'),(655,115,'#F8D5B4')]:
            draw.rectangle((x,y,x+190,y+90),outline='black',width=3,fill=color)
        parts=measure(img,'upload-A',[])
        graph=dict(pattern='architecture',nodes=['A','B','C'],edges=[['A','B'],['B','C']],functions={})
        ticket=remember(graph,[dict(id='upload-A')],uploaded=parts)
        args=dict(ticket=ticket,ids=['upload-A'])
        plan=self.client.post('/generate',json=args).json
        self.assertEqual(plan['layout'],'anchors-architecture')
        self.assertEqual(plan['reference'],'upload-A')
        self.assertGreater(plan['nodes'][1]['marks'][0]['y'],plan['nodes'][0]['marks'][0]['y'])
        self.assertEqual(plan['edges'],graph['edges'])
        for edit in [{'0':{'source':'B#0'}},{'9':{}}]:
            self.assertEqual(self.client.post('/generate',json=dict(args,edits=edit)).status_code,400)
        path='/pptx/'+ticket+'/'+plan['version']
        deck=self.client.get(path).data
        self.assertEqual(deck,self.client.get(path).data)
        self.assertEqual(len(Presentation(io.BytesIO(deck)).slides),1)
        self.client.post('/generate',json=dict(args,edits={'0':dict(display='Input')}))
        self.assertEqual(self.client.get(path).status_code,404)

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
                args=dict(mode='document',example='1',pattern='architecture')
                r=self.client.post('/search',data=args)
                self.assertEqual(r.json['graph']['nodes'],['Swin-Unet'])
                self.assertNotIn(str(folder),r.text)
                pdf.write_bytes(b'changed')
                self.assertEqual(self.client.post('/search',data=args).status_code,400)
                with self.assertRaises(ValueError):
                    apply_review({},'unrelated text',demo)

    def test_pdf(self):
        with patch('app.searcher', Search(ROWS)):
            res = self.client.post('/search',data={'file':(sample_pdf(),'a.pdf')})
            self.assertEqual(res.json['rows'][0]['id'],'p-swinunet-f1')

    def test_invalid(self):
        self.assertEqual(self.client.post('/generate',json={'ticket':'invalid','ids':['a']}).status_code,400)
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
    @staticmethod
    def reference_image():
        image=Image.new('RGB',(600,200),'white')
        ImageDraw.Draw(image).rectangle((200,65,400,135),'#EECCDD','black',3)
        data=io.BytesIO()
        image.save(data,'PNG')
        data.seek(0)
        return data,'reference.png'

    @patch('ocr.engine')
    def test_native_reference_reuse(self,engine):
        engine.return_value.return_value=([],None)
        for pattern in ('architecture','framework','pipeline'):
            args=dict(mode='text',text='Encoder -> Fusion -> Decoder',pattern=pattern,reference=self.reference_image())
            with patch('app.retrieve',side_effect=AssertionError('unexpected gallery lookup')):
                result=self.client.post('/search',data=args).json
            self.assertTrue(result['direct'])
            key=result['rows'][0]['id']
            self.assertNotIn(key,items)
            body=dict(ticket=result['ticket'],ids=[key])
            plan=self.client.post('/generate',json=body).json
            self.assertEqual(plan['layout'],'reference-'+pattern)
            self.assertEqual(len(plan['nodes']),3)
            self.assertEqual(len(plan['options']),1)
            self.assertTrue(all(n['marks'][0]['fill']=='EECCDD' for n in plan['nodes']))
            ref=plan['options'][0]['id']
            edit={'0':dict(source=ref,display='Feature input',tone='cool',shape='round')}
            updated=self.client.post('/generate',json=dict(body,edits=edit)).json
            self.assertEqual(updated['edges'],plan['edges'])
            self.assertGreater(updated['nodes'][0]['marks'][0]['r'],0)
            self.assertNotEqual(updated['nodes'][0]['marks'][0]['fill'],'EECCDD')
            doc=self.client.get('/pptx/'+result['ticket']+'/'+updated['version'])
            self.assertEqual(len(Presentation(io.BytesIO(doc.data)).slides),1)
            with ZipFile(io.BytesIO(doc.data)) as z:
                xml=z.read('ppt/slides/slide1.xml')
                self.assertIn(b'Feature input',xml)
                self.assertIn(b'roundRect',xml)
                self.assertNotIn(b'<p:pic>',xml)

    @patch('ocr.engine')
    def test_replace_reference_is_isolated(self,engine):
        engine.return_value.return_value=([],None)
        first=self.client.post('/search',data=dict(text='Encoder -> Decoder',pattern='architecture')).json
        with patch('language.read',side_effect=AssertionError('second analysis')):
            second=self.client.post('/reference',data=dict(ticket=first['ticket'],reference=self.reference_image())).json
        for a,b in [(first,second),(second,first)]:
            body=dict(ticket=a['ticket'],ids=[b['rows'][0]['id']])
            self.assertEqual(self.client.post('/generate',json=body).status_code,400)
        plan=self.client.post('/generate',json=dict(ticket=second['ticket'],ids=[second['rows'][0]['id']])).json
        self.assertEqual(plan['edges'],first['graph']['edges'])

    def test_scene_constraints(self):
        import scene, slides, reference
        with patch('ocr.engine') as engine:
            engine.return_value.return_value=([],None)
            parts=reference.uploaded(self.reference_image()[0],'ref')
        graph=dict(nodes=['A','B'],functions={},edges=[['A','B']],pattern='architecture')
        nodes=choose(graph,parts)
        options={slides.source_id(p):p for p in parts}
        def edit(ns):slides.customize(ns,options,{})
        left=dict(id='0',region=0,rect=[50,140,140,60],label='forged')
        right=dict(id='1',region=0,rect=[400,140,140,60])
        def layout(*slots):
            return scene.attempt(nodes,graph,parts,dict(slots=slots,height=430,paths=[[[0,0],[1,1]]]),edit)
        plan=layout(right,left)
        self.assertEqual(plan['nodes'][0]['marks'][0]['x'],50)
        self.assertEqual(plan['nodes'][0]['display'],'A')
        self.assertEqual(plan['lines'][0][0][0],190)
        self.assertEqual(plan['edges'],graph['edges'])
        slides.validate_sources(plan,options)
        for bad in (dict(region=9),dict(rect=left['rect']),dict(id='0'),dict(bold='false'),dict(rect=[700,410,20,30])):
            self.assertIsNone(layout(left,dict(right,**bad)))
        plan['foreground']=[dict(kind='image',asset='icon',art='bogus')]
        with self.assertRaises(ValueError):slides.validate_sources(plan,options)

    @patch('ocr.engine')
    def test_branch_details_survive_incomplete_scene(self,engine):
        from app import remember
        import reference
        engine.return_value.return_value=([],None)
        key='upload-test'
        parts=reference.uploaded(self.reference_image()[0],key)
        facts={'A':dict(steps=['Conv','SiLU'],phase='Encode'),
               'B':dict(steps=['Pool','Merge'],phase='Refine')}
        simple=dict(scene=dict(slots=[dict(id=str(i),region=0,rect=[40+i*400,150,180,100]) for i in range(2)]))
        for pattern in ('framework','pipeline'):
            graph=dict(pattern=pattern,nodes=['A','B'],edges=[['A','B']],functions={},facts=facts)
            ticket=remember(graph,[dict(id=key)],uploaded=parts)
            args=dict(ids=[key],ticket=ticket)
            with patch('slide_brief.refine',return_value=simple) as design:
                plan=self.client.post('/generate',json=args).json
                self.assertEqual([len(p['layers']) for p in design.call_args.args[4]],[2,2])
                self.assertEqual(plan['pattern'],pattern)
                self.assertEqual(plan['edges'],graph['edges'])
                self.assertEqual([len(p['layers']) for p in plan['nodes']],[2,2])
                if pattern=='pipeline':self.assertEqual(plan['layout'],'execution-stages')
                edited=self.client.post('/generate',json=dict(args,edits={'0.1':{'display':'Activation'}})).json
                doc=self.client.get('/pptx/'+ticket+'/'+edited['version'])
                self.assertEqual(len(Presentation(io.BytesIO(doc.data)).slides),1)
                with ZipFile(io.BytesIO(doc.data)) as z:
                    self.assertIn(b'Activation',z.read('ppt/slides/slide1.xml'))

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    @patch('language.requests.Session.post')
    def test_visual_stream_variants(self,post):
        import language
        response=post.return_value.__enter__.return_value
        response.status_code=200
        response.headers={}
        def run():return language.refine({'figures':[{}]},'test-key','V',['data:image/jpeg;base64,TEST'])
        expected={'assignments':[{'node':0,'region':0}]}
        body=json.dumps(expected)
        def chunk(text):return b'data: '+json.dumps(dict(choices=[dict(delta=dict(content=text))])).encode()
        response.iter_lines.return_value=[chunk(body[:6]),chunk(body[6:])]
        self.assertEqual(run(),expected)
        response.iter_lines.return_value=[chunk(body[:-1])]
        with self.assertRaisesRegex(language.ModelError,'JSON'):run()
        response.iter_lines.return_value=[b'data: {"choices":[{"finish_reason":"length"}]}']
        with self.assertRaisesRegex(language.ModelError,'截断'):run()
        response.headers={'Content-Type':'application/json'}
        response.json.return_value=dict(choices=[dict(message=dict(content=[dict(type='text',text=body)]))])
        self.assertEqual(run(),expected)

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    @patch('language.requests.Session.post')
    def test_visual_error_privacy(self,post):
        import language,slide_brief,threading
        response=post.return_value.__enter__.return_value
        graph=dict(nodes=['A'],edges=[],functions={},brief={},pattern='architecture')
        state=dict(auth=('h','V'),graph=graph,mutex=threading.Lock(),designs={})
        p=dict(source_sample(),key='k',box=0,label='A')
        args=(state,['k'],[p],lambda:('h','test-private-key'),[],lambda k:'data:image/jpeg;base64,TEST')
        for status,body,expected in [(400,'does not support image','不支持'),(429,'quota','HTTP 429'),
                                     (504,'timeout','HTTP 504'),(200,'invalid_image','图片参数')]:
            response.status_code=status
            response.headers={'Content-Type':'application/json'}
            response.json.return_value={'error':{'message':body+' test-private-key models.example PRIVATE_PAPER'}}
            with self.assertRaisesRegex(ValueError,expected) as error:slide_brief.refine(*args)
            self.assertNotRegex(str(error.exception),'test-private-key|models.example|PRIVATE_PAPER')
            self.assertIn('1 张参考图',str(error.exception))
        post.side_effect=language.requests.ConnectionError('Read timed out: PRIVATE_PAPER')
        with self.assertRaisesRegex(ValueError,'180 秒') as error:slide_brief.refine(*args)
        self.assertNotIn('PRIVATE_PAPER',str(error.exception))
        self.assertFalse(state['designs'])

    def test_required_reference(self):
        import slide_brief, threading
        graph=dict(nodes=['A'],edges=[],functions={},brief={},pattern='architecture')
        state=dict(auth=('h','V'),graph=graph,mutex=threading.Lock(),designs={})
        p=dict(source_sample(),key='k',box=0,label='A')
        def request_image(key):
            self.assertEqual(key,'k')
            return 'data:image/jpeg;base64,TEST'
        with patch('language.refine',side_effect=[ValueError(),dict(assignments=[dict(node=0,region=0)])]) as refine:
            args=(state,['k'],[p],lambda:('h','fake'),[],request_image)
            with self.assertRaisesRegex(ValueError,'视觉排版失败'):
                slide_brief.refine(*args)
            self.assertFalse(state['designs'])
            slide_brief.refine(*args)
            slide_brief.refine(*args)
            self.assertEqual(refine.call_count,2)
            for call in refine.call_args_list:
                self.assertEqual(call.args[3],[request_image('k')])

    @patch.dict('os.environ',{'IA_MODEL_BASE_URL':'https://models.example'})
    @patch('ocr.engine')
    def test_upload_cannot_disable_vision(self,engine):
        engine.return_value.return_value=([],None)
        self.assertNotIn('visionRef',self.client.get('/').text)
        with patch('language.list_models',return_value=['V']),patch('language.read',return_value=dict(modules=[],edges=[])),patch('language.ask') as ask:
            self.client.post('/models',data={'api_key':'fake-session-secret'})
            r=self.client.post('/search',data=dict(deep='1',model='V',mode='text',pattern='architecture',
                text='Encoder -> Decoder',reference=self.reference_image())).json
            args=dict(ticket=r['ticket'],ids=[r['rows'][0]['id']],vision=False)
            ask.side_effect=ValueError('unsupported')
            failure=self.client.post('/generate',json=args)
            self.assertEqual(failure.status_code,400)
            self.assertIn('视觉排版失败',failure.json['error'])
            ask.side_effect=None
            ask.return_value=dict(prompt='ok',assignments=[dict(node=0,region=0)])
            self.assertEqual(self.client.post('/generate',json=args).status_code,200)
            for call in ask.call_args_list:
                content=call.args[0]
                self.assertEqual([entry['type'] for entry in content],['text','image_url'])
                self.assertTrue(content[1]['image_url']['url'].startswith('data:image/jpeg;base64,'))

    def test_review_by_bytes(self):
        import paper_demo,hashlib
        from werkzeug.datastructures import FileStorage
        with TemporaryDirectory() as folder:
            path=Path(folder)/'settings.json'
            path.write_text(json.dumps(dict(sha256=hashlib.sha256(b'same').hexdigest())))
            with patch.object(paper_demo,'CONFIG',path):
                for value in (b'same',b'other'):
                    file=FileStorage(stream=io.BytesIO(value),filename='same.pdf')
                    self.assertEqual(bool(paper_demo.match_upload(file)),value==b'same')
                    self.assertEqual(file.stream.tell(),0)

    def test_invalid_reference(self):
        for raw in [io.BytesIO(b'<svg/>'),io.BytesIO()]:
            if not raw.getvalue():
                Image.new('RGB',(600,400),'white').save(raw,'PNG')
                raw.seek(0)
            result=self.client.post('/search',data=dict(text='Encoder -> Decoder',reference=(raw,'bad.png')))
            self.assertEqual(result.status_code,400)
            self.assertIn('参考图',result.json['error'])

    def test_pages(self):
        ids=[]
        for page in range((len(items)+11)//12):
            ids.extend(r['id'] for r in self.client.get('/browse?page='+str(page)).json['rows'])
        self.assertEqual(len(set(ids)),len(items))


if __name__ == "__main__":
    unittest.main()
