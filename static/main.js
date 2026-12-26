'use strict';
const $ = id => document.getElementById(id);
const elem = (tag, text='', css='') => {
  const e = document.createElement(tag);
  e.textContent=text; e.className=css; return e;
};
let page=0,searching=false,queryVersion=0,ticket='',candidates=[],selection=new Set();
const typeNames={architecture:'模型结构图',pipeline:'流程图',framework:'方法框架图'};
const controls=$('query').elements;
let modelRequest=0, expiry=0, expiryTimer;
function resetModels(){
  ++modelRequest;
  $('modelStatus').textContent='';
  $('model').replaceChildren(new Option('请选择解析模型',''));
  $('model').disabled=true;
  $('fetchModels').disabled=!$('deep').checked||(!expiry&&!$('apiKey').value.trim());
  $('forgetKey').hidden=!expiry;
  $('apiKey').placeholder=expiry?'已保存 · 输入新密钥可替换':'API Key';
  $('apiKey').required=$('deep').checked&&!expiry;
}
function syncAnalysis(){
  const enabled=$('deep').checked;
  $('credentials').hidden=$('apiKey').disabled=!enabled;
  $('model').required=enabled;
  $('apiKey').value='';
  resetModels();
  if(enabled)requestModels('restore');
}
$('deep').onchange=()=>{if(paperDemo)selectMode();syncAnalysis();load();};
$('apiKey').oninput=resetModels;
$('fetchModels').onclick=()=>requestModels('fetch');
$('forgetKey').onclick=()=>requestModels('clear');
$('model').onchange=()=>sessionStorage.setItem('ia_model',$('model').value);
async function requestModels(action){
  const current=++modelRequest;
  const key=action==='fetch'?$('apiKey').value.trim():'';
  $('fetchModels').disabled=$('model').disabled=true;
  $('modelStatus').textContent=action==='clear'?'正在清除…':'正在读取模型列表…';
  try{
    const response=await fetch('/models',{method:'POST',body:new URLSearchParams({action,api_key:key})});
    const data=await response.json();
    if(current!==modelRequest)return;
    if(!response.ok)throw Error(data.error||'读取失败');
    $('apiKey').value='';
    clearTimeout(expiryTimer);
    expiry=Number(response.headers.get('X-Key-Expires'))*1000;
    resetModels();
    if(!expiry){
      sessionStorage.removeItem('ia_model');
      if(action==='clear')$('modelStatus').textContent='已清除本机密钥。';
      return;
    }
    expiryTimer=setTimeout(()=>{expiry=0;resetModels();$('modelStatus').textContent='密钥已过期，请重新填写。';},Math.max(0,expiry-Date.now()));
    $('model').append(...data.models.map(id=>new Option(id,id)));
    const last=sessionStorage.getItem('ia_model');
    if(!key&&data.models.includes(last))$('model').value=last;
    $('model').disabled=false;
    $('modelStatus').textContent='密钥有效至 '+new Date(expiry).toLocaleString('zh-CN')+' · 可选模型 '+data.models.length+' 个';
  }catch(e){
    if(current===modelRequest){
      $('modelStatus').textContent=e.message;
      $('forgetKey').hidden=false;
      $('fetchModels').disabled=false;
    }
  }
}
let paperDemo=false, referenceFile=null, previewUrl='', direct=false, previous=null;
function selectReference(file){
  if(file && (!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>24*1024*1024)){
    $('message').textContent='请使用 24 MB 以内的 PNG、JPEG 或 WebP 图片。';return false;
  }
  if(previewUrl)URL.revokeObjectURL(previewUrl);
  referenceFile=file;previewUrl=file?URL.createObjectURL(file):'';
  $('refThumb').hidden=$('clearRef').hidden=!file;
  if(file)$('refThumb').src=previewUrl;else $('refThumb').removeAttribute('src');
  $('refName').textContent=file?file.name:'上传参考图（可选）';
  $('submit').textContent=file?'按参考图生成 PPT　→':'检索参考图　→';
  $('refFile').value='';
  return true;
}
function changeReference(file){if(file && selectReference(file))load();}
$('refFile').onchange=e=>changeReference(e.target.files[0]);
$('clearRef').onclick=()=>{selectReference(null);load();};
$('refDrop').ondragover=e=>e.preventDefault();
$('refDrop').ondrop=e=>{e.preventDefault();changeReference(e.dataTransfer.files[0]);};
document.addEventListener('paste',e=>{
  if($('searchView').hidden||building)return;
  const file=e.clipboardData.files[0];
  if(file?.type.startsWith('image/')){e.preventDefault();changeReference(file);}
});
function directMode(data){
  direct=true;ticket=data.ticket;candidates=data.rows;selection=new Set([data.rows[0].id]);
  $('pick').hidden=false;$('all').hidden=$('switchRef').hidden=true;
  $('cards').replaceChildren();$('message').replaceChildren();$('heading').textContent='已上传参考图';
  $('generate').textContent='按参考图生成';syncPick();
}
$('refAfter').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';if(!file || building)return;
  const serial=queryVersion,form=new FormData();form.set('ticket',ticket);form.set('reference',file);
  building=true;syncPick();$('progress').textContent='';
  try{
    const data=await tracked('/reference',{method:'POST',body:form},$('buildMeter'),'解析参考图',serial);
    if(serial!==queryVersion || !selectReference(file))return;
    previous={ticket,candidates,selection,heading:$('heading').textContent};
    directMode(data);building=false;await generate({});
  }catch(err){if(serial===queryVersion)$('progress').textContent=err.message;}
  finally{if(serial===queryVersion){building=false;syncPick();}}
};
function sourceURL(id){return id.startsWith('upload-')?previewUrl:'/image/'+id;}
function selectMode(){
  paperDemo=false;
  const mode=controls.mode.value, textMode=mode==='text', doc=mode==='document';
  $('text').disabled=$('text').hidden=!textMode;
  $('drop').hidden=$('file').disabled=textMode;
  $('file').value='';$('file').required=!textMode;
  $('file').accept=doc?'.doc,.docx,.pdf':'.py,.txt,.md,.tex,.yaml,.yml,.json,.cpp,.h,.cu,.js,.ts';
  $('fileHint').textContent=(doc?'Word（DOC、DOCX）或 PDF':'PY、CPP、JS、YAML、JSON、TXT 等')+' · 最大 24 MB';
  $('fileName').textContent=doc?'选择文档或拖放到这里':'选择代码文件或拖放到这里';
}
async function get(url,opts){
  const response=await fetch(url,opts);
  const data=await response.json().catch(()=>({error:'请求失败，请检查服务或素材库。'}));
  if(!response.ok)throw Error(data.error||'请求失败');
  return data;
}
let building=false;
async function tracked(url,opts,host,title,serial){
  const summary=elem('div','','summary'),stage=elem('span'),number=elem('strong');
  const bar=elem('progress');
  stage.setAttribute('role','status');
  bar.setAttribute('aria-label',title);bar.max=100;
  summary.append(elem('strong',title),stage,number);
  host.replaceChildren(summary,bar);host.hidden=false;
  const update=(value,text)=>{
    bar.value=value;number.textContent=value+'%';stage.textContent=text;
  };
  update(2,'正在提交');
  host.scrollIntoView({block:'nearest'});
  try{
    const response=await fetch(url,{...opts,headers:{...opts.headers,Accept:'application/x-ndjson'}});
    if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'请求失败，请检查文件或服务。');
    const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending='';
    for(;;){
      const {value,done}=await reader.read();
      if(done)throw Error('处理连接中断，请重试。');
      if(serial!==queryVersion){await reader.cancel();return;}
      const lines=(pending+value).split('\n');
      pending=lines.pop();
      for(const line of lines){
        if(!line.trim())continue;
        const data=JSON.parse(line);
        if(data.error)throw Error(data.error);
        if(data.result){
          update(100,title+'完成');
          await new Promise(resolve=>setTimeout(resolve,320));
          return data.result;
        }
        update(data.percent,data.stage);
      }
    }
  }finally{
    if(host.contains(bar))host.hidden=true;
  }
}
function renderCards(rows){
  $('cards').replaceChildren();
  if(!rows.length)$('cards').append(elem('p','没有匹配结果，请补充模型名或放宽筛选条件。'));
  rows.forEach(row=>{
    const card=elem('article'), pic=elem('img'), meta=elem('div','','meta'), actions=elem('div','','actions');
    pic.src='/thumb/'+row.id;pic.alt=row.title;pic.loading='lazy';
    const link=elem('a',row.source==='template'?'模板来源 ↗':'原论文 ↗'), choose=elem('button','选用');
    link.href=row.paper;link.target='_blank';link.rel='noopener noreferrer';
    pic.onclick=()=>zoom(row.id);
    choose.hidden=!searching;choose.dataset.id=row.id;
    choose.onclick=()=>{
      if(selection.has(row.id))selection.delete(row.id);else selection.add(row.id);
      syncPick();
    };
    meta.append(elem('b',row.venue.toUpperCase()+' '+row.year),elem('span',typeNames[row.pattern]));
    actions.append(link,elem('span','','grow'),choose);
    card.append(pic,meta,elem('h3',row.title));
    if(row.reasons)card.append(elem('p',row.reasons.join(' · ')));
    card.append(actions);$('cards').append(card);
  });
}
async function load(isSearch=false, requestedPage=0){
  if(isSearch && $('deep').checked && ($('model').disabled || !$('model').value)){
    $('modelStatus').textContent='请填写专用密钥，获取模型后选择解析模型。';
    $('credentials').scrollIntoView({block:'nearest'});return;
  }
  const serial=++queryVersion;
  building=false;direct=false;previous=null;$('all').hidden=$('switchRef').hidden=false;
  $('parseMeter').hidden=$('buildMeter').hidden=true;
  searching=isSearch; page=requestedPage;
  selection.clear();candidates=[];ticket='';$('pick').hidden=true;$('progress').textContent='';
  $('cards').replaceChildren();$('pages').hidden=true;
  const filters={venue:$('venue').value,pattern:controls.pattern.value};
  $('message').textContent='';
  $('submit').disabled=true;
  try{
    const form=new FormData($('query'));
    if(paperDemo){form.delete('file');form.set('example','1');}
    form.delete('api_key');
    if(referenceFile)form.set('reference',referenceFile);
    for(const [k,v] of Object.entries(filters))form.set(k,v);
    const data=isSearch?await tracked('/search',{method:'POST',body:form},$('parseMeter'),'解析资料',serial):
      await get('/browse?'+new URLSearchParams({...filters,page}));
    if(serial!==queryVersion)return;
    if(data.direct){directMode(data);await generate({});return;}
    ticket=data.ticket||'';candidates=data.rows;
    $('heading').textContent=(isSearch?'候选':'浏览')+typeNames[filters.pattern]+' · '+(isSearch?data.rows.length:data.count);
    $('message').replaceChildren();
    if(isSearch){$('generate').textContent='生成'+typeNames[data.graph.pattern]+'　→';if(!$('deep').checked)describe(data.graph);$('pick').hidden=!data.rows.length;}
    $('pages').hidden=isSearch||!data.count;
    $('page').textContent=(page+1)+' / '+Math.ceil((data.count||0)/12);
    $('prev').disabled=!page;$('next').disabled=(page+1)*12>=data.count;
    renderCards(data.rows);syncPick();
  }catch(e){
    if(serial===queryVersion){$('message').textContent=e.message;$('heading').textContent='检索未完成';$('cards').replaceChildren();$('pages').hidden=true;}
  }finally{if(serial===queryVersion)$('submit').disabled=false;}
}
$('query').onsubmit=e=>{e.preventDefault();load(true);};
$('query').onreset=()=>setTimeout(()=>{selectReference(null);$('venue').value='';syncAnalysis();selectMode();load();});
// A filter change must never silently trigger another paid request.
function filterChanged(){load(!referenceFile&&searching&&!$('deep').checked);}
$('venue').onchange=filterChanged;
for(const radio of controls.pattern)radio.onchange=filterChanged;
for(const radio of controls.mode)radio.onchange=()=>{
  selectMode();load();
  if(controls.mode.value==='text')$('text').focus();
};
$('prev').onclick=()=>{load(false,page-1);$('heading').scrollIntoView();};
$('next').onclick=()=>{load(false,page+1);$('heading').scrollIntoView();};
$('file').onchange=()=>{
  const f=$('file').files[0];
  if(!f){selectMode();load();return;}
  if(!$('file').accept.split(',').some(ext=>f.name.toLowerCase().endsWith(ext))||f.size>24*1024*1024){
    selectMode();++queryVersion;searching=false;$('pick').hidden=$('parseMeter').hidden=true;$('submit').disabled=false;
    $('message').textContent='文件类型或大小不符，请选择 '+$('fileHint').textContent;
    $('cards').replaceChildren();$('heading').textContent='请选择有效文件';$('pages').hidden=true;
    return;
  }
  paperDemo=false;$('file').required=true;$('fileName').textContent=f.name;load();
};
$('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('dragging');};
$('drop').ondragleave=()=>$('drop').classList.remove('dragging');
$('drop').ondrop=e=>{
  e.preventDefault();$('drop').ondragleave();
  if(e.dataTransfer.files.length===1){$('file').files=e.dataTransfer.files;$('file').onchange();}
};
$('example').onclick=()=>{
  const paper=$('example').dataset.paper;
  if(paper){
    $('deep').checked=false;syncAnalysis();
    controls.mode.value='document';selectMode();$('venue').value='';
    paperDemo=true;$('file').required=false;
    $('fileName').textContent=paper+'.pdf · 本机示例';
    $('fileHint').textContent='使用已核对的示例标注 · 点击可换成其他文档';
    load(true);return;
  }
  controls.mode.value='text';selectMode();$('venue').value='';
  $('text').value='# Swin Transformer 医学图像分割 U-Net\nclass SwinUNet(nn.Module):\n    def __init__(self):\n        super().__init__()\n        self.encoder = nn.Sequential(PatchPartition(4), LinearEmbedding(96), SwinBlock(96))\n        self.down = PatchMerging(96, 192)\n        self.attention = nn.Sequential(SwinBlock(192), SwinBlock(192))\n        self.up = PatchExpanding(192, 96)\n        self.decoder = nn.Sequential(SwinBlock(192), LinearProjection(192, 2))\n\n    def forward(self, x):\n        skip = self.encoder(x)\n        low = self.down(skip)\n        context = self.attention(low)\n        high = self.up(context)\n        return self.decoder(torch.cat([high, skip], dim=-1))';
  load(true);
};
function describe(g){
  const host=$('message');
  host.append(elem('strong',g.reader+(g.semantic?' · 中英文语义匹配':'')+(g.illustrations?' · 识别到 '+g.illustrations+' 个插图区域':'')));
  if(paperDemo)host.append(elem('p',g.note));
  for(const [name,text] of [['任务',g.task],['创新点',g.innovation],['方法',g.method]]){
    if(text)host.append(elem('p',name+'　'+text));
  }
  if(g.evidence)host.append(elem('p','原文摘录　'+g.evidence));
  if(g.nodes.length){
    const more=elem('details');
    more.append(elem('summary','识别到 '+g.nodes.length+' 个模块 · 查看作用和依赖'));
    for(const n of g.nodes)more.append(elem('p',n+'　'+(g.functions[n]||'功能待核对')));
    if(g.edges.length)more.append(elem('p',g.edges.map(e=>e.join(' → ')).join('　/　')));
    more.append(elem('small',g.note));host.append(more);
  }else host.append(elem('p','未确认模块名称，可浏览候选图。生成前请补充模型定义或方法段。'));
}
function zoom(id){$('big').src=sourceURL(id);$('zoom').showModal();}
$('close').onclick=()=>$('zoom').close();
function syncPick(){
  $('picked').textContent='已选 '+selection.size+' / '+candidates.length;
  $('all').textContent=selection.size===candidates.length?'取消全选':'全选';
  $('generate').disabled=building||!selection.size;
  $('refAfter').disabled=$('all').disabled=$('back').disabled=building;
  $('download').setAttribute('aria-disabled',String(building));
  for(const el of document.querySelectorAll('article button,.origin select,.origin input,.origin button'))el.disabled=building;
  for(const b of document.querySelectorAll('article button')){
    const on=selection.has(b.dataset.id);
    b.setAttribute('aria-pressed',on);b.closest('article').classList.toggle('chosen',on);
    b.textContent=on?'✓ 已选用':'选用';
  }
}
$('all').onclick=()=>{
  selection=new Set(selection.size===candidates.length?[]:candidates.map(c=>c.id));syncPick();
};
$('generate').onclick=()=>generate({});
async function generate(edits){
  const serial=queryVersion;
  if(building)return;
  building=true;syncPick();
  $('progress').textContent='';
  const ids=[...selection];
  const meter=$('preview').hidden?$('buildMeter'):$('previewMeter');
  try{
    const plan=await tracked('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticket,ids,edits})},meter,'生成'+typeNames[controls.pattern.value],serial);
    if(serial===queryVersion)draw(plan);
  }catch(e){
    if(serial===queryVersion){
      const status=$($('preview').hidden?'progress':'unused');
      status.textContent=e.message;status.scrollIntoView({block:'nearest'});
    }
  }finally{if(serial===queryVersion){building=false;syncPick();}}
};
function svgNode(tag,attrs){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
  return node;
}
function compare(plan,parts){
  const picker=$('compareSelect'), ids=[...selection], current=picker.value;
  const labels=new Map(candidates.map(r=>[r.id,r.title]));
  picker.replaceChildren(...ids.map((key,i)=>new Option('图 '+(i+1)+' · '+labels.get(key),key)));
  picker.hidden=ids.length===1;
  if(ids.includes(current))picker.value=current;
  function show(){
    const id=picker.value, used=parts.filter(p=>p.key===id).length;
    $('compareImage').style.aspectRatio='960 / '+(plan.height||540);
    $('compareImage').src=sourceURL(id);
    $('compareCaption').textContent=labels.get(id)+' · 采用 '+used+' 处模块';
  }
  picker.onchange=show;show();
  $('compareImage').onclick=$('zoomRef').onclick=()=>zoom(picker.value);
  $('compareStats').textContent=plan.nodes.length+' 个主模块 · '+(parts.length-plan.nodes.length)+' 个子层 · '+plan.edges.length+' 条模块连接';
  const toggle=$('toggleCompare');
  function setFull(full){
    $('comparison').classList.toggle('full',full);
    toggle.textContent=full?'对照参考图':'只看生成结果';
    toggle.setAttribute('aria-expanded',String(!full));
  }
  if($('preview').hidden)setFull(false);
  toggle.onclick=()=>setFull(!$('comparison').classList.contains('full'));
}
function draw(plan){
  $('back').textContent=direct&&!previous?'← 返回资料':'← 返回候选';
  $('previewTitle').textContent=typeNames[plan.pattern]+' · 单页预览';
  const svg=svgNode('svg',{viewBox:'0 0 960 '+(plan.height||540),role:'img','aria-label':'单页 PPT 预览'});
  function arrow(points,color='405668',width=1.8,dash=false){
    const key='arrow'+color;
    if(!svg.querySelector('#'+key)){
      const marker=svgNode('marker',{id:key,viewBox:'0 0 10 10',refX:10,refY:5,markerWidth:5,markerHeight:5,orient:'auto'});
      marker.append(svgNode('path',{d:'M0,0 L10,5 L0,10 z',fill:'#'+color}));svg.append(marker);
    }
    svg.append(svgNode('polyline',{points:points.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#'+color,'stroke-width':width,'stroke-dasharray':dash?'6 4':'none','marker-end':'url(#'+key+')'}));
  }
  function write(t){
    const text=svgNode('text',{x:t.x,y:t.y,'dominant-baseline':'central','text-anchor':'middle','font-size':t.font,'font-weight':t.bold?700:400,fill:'#'+t.ink});
    if(/[\u0300-\u036f\u2070-\u209f]/u.test(t.text)){
      text.setAttribute('font-family','Cambria Math, Segoe UI Symbol, Microsoft YaHei, sans-serif');
    }
    if(t.italic)text.setAttribute('font-style','italic');
    if(t.family)text.setAttribute('font-family',t.family+', SimSun, serif');
    if(t.rotation)text.setAttribute('transform','rotate('+t.rotation+' '+t.x+' '+t.y+')');
    text.textContent=t.text;svg.append(text);
  }
  function paint(m){
    if(m.kind==='text')return write(m);
    if(m.kind==='line'){
      if(m.arrow)return arrow([m.a,m.b],m.color,m.weight,m.dash);
      svg.append(svgNode('line',{x1:m.a[0],y1:m.a[1],x2:m.b[0],y2:m.b[1],stroke:'#'+m.color,'stroke-width':m.weight,'stroke-dasharray':m.dash?'6 4':'none'}));
      return;
    }
    if(m.kind==='native'||m.kind==='frame'){
      const {x,y,w,h}=m, type=m.geometry, d=Math.min(w,h)*.2;
      const props={'data-source':m.source,fill:m.fill?'#'+m.fill:'none',stroke:m.stroke?'#'+m.stroke:'none',
        'stroke-width':m.weight,'stroke-dasharray':m.dash?'6 4':'none'};
      const paths={
        diamond:[[w/2,0],[w,h/2],[w/2,h],[0,h/2]],
        hexagon:[[d,0],[w-d,0],[w,h/2],[w-d,h],[d,h],[0,h/2]],
        parallelogram:[[d,0],[w,0],[w-d,h],[0,h]],trapezoid:[[d,0],[w-d,0],[w,h],[0,h]],
        cube:[[d,0],[w,0],[w,h-d],[w-d,h],[0,h],[0,d]]
      };
      if(type==='ellipse')svg.append(svgNode('ellipse',{...props,cx:x+w/2,cy:y+h/2,rx:w/2,ry:h/2}));
      else if(type==='can'){
        svg.append(svgNode('path',{...props,d:'M'+x+' '+(y+d/2)+'a'+w/2+' '+d/2+' 0 0 1 '+w+' 0v'+(h-d)+'a'+w/2+' '+d/2+' 0 0 1 '+(-w)+' 0Z'}));
        svg.append(svgNode('ellipse',{...props,cx:x+w/2,cy:y+d/2,rx:w/2,ry:d/2}));
      }else if(paths[type]){
        svg.append(svgNode('polygon',{...props,points:paths[type].map(([a,b])=>[x+a,y+b].join(',')).join(' ')}));
        if(type==='cube')svg.append(svgNode('path',{...props,fill:'none',d:'M'+x+' '+(y+d)+'h'+(w-d)+'l'+d+' '+(-d)+'M'+(x+w-d)+' '+(y+d)+'v'+(h-d)}));
      }else svg.append(svgNode('rect',{...props,x,y,width:w,height:h,rx:m.r}));
      return;
    }
    if(!['module','image'].includes(m.kind)||!m.art)throw new Error('候选模块图像缺失，请重新生成。');
    svg.append(svgNode('image',{'data-source':m.source,href:'data:image/png;base64,'+m.art,
      x:m.x,y:m.y,width:m.w,height:m.h,preserveAspectRatio:'none'}));
  }
  plan.background.forEach(paint);
  plan.lines.forEach((line,i)=>{
    const style=plan.styles?.[i]||{};
    arrow(line,style.color||plan.lineInk||(plan.skips.includes(i)?'216D68':'405668'),style.weight||plan.weight,style.dash??(!!plan.lineInk&&plan.skips.includes(i)));
  });
  plan.annotations.forEach(write);
  $('origins').replaceChildren();
  const parts=plan.nodes.flatMap(n=>[n,...(n.layers||[])]);
  const chosen=Object.fromEntries(parts.map(n=>[n.slot,{
    source:n.key+'#'+n.box,display:n.display,shape:n.shape,tone:n.tone,width:Math.round(n.scale*100)
  }]));
  for(const n of plan.nodes)n.marks.forEach(paint);
  (plan.foreground||[]).forEach(paint);
  for(const m of parts){
    const row=candidates.find(c=>c.id===m.key);
    const box=elem('div','','origin'),pic=elem('canvas'),photo=new Image(),desc=elem('div');
    const [x,y,r,b]=m.bounds;pic.width=r-x;pic.height=b-y;pic.onclick=()=>zoom(m.key);
    photo.onload=()=>pic.getContext('2d').drawImage(photo,x,y,r-x,b-y,0,0,r-x,b-y);
    photo.src=sourceURL(m.key);
    const a=elem('a',row.title+' ↗');a.href=row.paper||previewUrl;a.target='_blank';a.rel='noopener noreferrer';
    desc.append(elem('strong',(m.slot.includes('.')?'子模块 · ':'')+m.label+' → '+m.display),a);
    const change=elem('select');
    change.setAttribute('aria-label','更换 '+m.name+' 的参考模块');
    for(const opt of plan.options){
      const option=elem('option','图 '+([...selection].indexOf(opt.key)+1)+' · '+opt.label+' (#'+opt.box+')');
      option.value=opt.id;option.selected=opt.id===chosen[m.slot].source;change.append(option);
    }
    const name=elem('input'), shape=elem('select'), width=elem('select'), apply=elem('button','应用');
    name.type='text';name.maxLength=64;name.value=m.display;
    name.setAttribute('aria-label',m.name+' 展示名称');
    shape.setAttribute('aria-label',m.name+' 形状');
    width.setAttribute('aria-label',m.name+' 宽度');
    for(const [value,caption] of [['original','保留原图'],['square','直角'],['round','圆角']]){
      shape.add(new Option(caption,value));
    }
    for(const size of [85,100,105])width.add(new Option('宽 '+size+'%',size));
    shape.value=m.shape;width.value=chosen[m.slot].width;
    const tone=elem('select');
    tone.setAttribute('aria-label',m.name+' 颜色');
    for(const [value,caption] of [['auto','自动配色'],['keep','原色'],['cool','偏冷'],['warm','偏暖'],['light','浅色']])tone.add(new Option(caption,value));
    tone.value=m.tone;
    const edit=elem('div','','moduleEdit');
    edit.append(name,shape,width,tone,apply);desc.append(change,edit);
    const save=async()=>{
      const next=structuredClone(chosen);
      next[m.slot]={source:change.value,tone:tone.value,display:name.value,shape:shape.value,width:Number(width.value)};
      await generate(next);
      change.value=chosen[m.slot].source;
    };
    change.onchange=apply.onclick=save;
    name.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)save();};
    if(m.repeat)desc.append(elem('small','同一来源 · 第 '+(m.repeat+1)+' 次使用'));
    if(m.weak)desc.append(elem('small','名称相似度低，请核对'));
    box.append(pic,desc);$('origins').append(box);
  }
  $('unused').textContent=[plan.notice,plan.unused.length?'本次未采用的参考图　'+plan.unused.join('、'):''].filter(Boolean).join('　');
  $('sheet').replaceChildren(svg);compare(plan,parts);
  $('download').href='/pptx/'+ticket+'/'+plan.version;
  $('searchView').hidden=true;$('preview').hidden=false;window.scrollTo(0,0);
}
$('back').onclick=()=>{
  $('preview').hidden=true;$('searchView').hidden=false;
  if(previous){
    ({ticket,candidates,selection}=previous);$('heading').textContent=previous.heading;
    selectReference(null);direct=false;previous=null;$('all').hidden=$('switchRef').hidden=false;
    $('generate').textContent='生成'+typeNames[controls.pattern.value]+'　→';renderCards(candidates);syncPick();
  }
  (direct?$('query'):$('heading')).scrollIntoView();
};
syncAnalysis();selectMode();
load();
