'use strict';
const $ = id => document.getElementById(id);
const elem = (tag, text='', css='') => {
  const e = document.createElement(tag);
  e.textContent=text; e.className=css; return e;
};
let page=0,searching=false,queryVersion=0,ticket='',candidates=[],selection=new Set();
const typeNames={architecture:'模型结构图',pipeline:'流程图',framework:'方法框架图'};
const controls=$('query').elements;
function selectMode(){
  const mode=controls.mode.value, textMode=mode==='text', doc=mode==='document';
  $('text').disabled=$('text').hidden=!textMode;
  $('drop').hidden=$('file').disabled=textMode;
  $('file').value='';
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
function renderCards(rows){
  $('cards').replaceChildren();
  if(!rows.length)$('cards').append(elem('p','没有匹配结果，请补充模型名或放宽筛选条件。'));
  rows.forEach(row=>{
    const card=elem('article'), pic=elem('img'), meta=elem('div','','meta'), actions=elem('div','','actions');
    pic.src='/thumb/'+row.id;pic.alt=row.title;pic.loading='lazy';
    const link=elem('a','原论文 ↗'), choose=elem('button','选用');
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
  const serial=++queryVersion;
  searching=isSearch; page=requestedPage;
  selection.clear();candidates=[];ticket='';$('pick').hidden=true;$('progress').textContent='';
  $('cards').replaceChildren();$('pages').hidden=true;
  const filters={venue:$('venue').value,pattern:controls.pattern.value};
  $('message').textContent=isSearch?'正在本机解析资料…':'';
  $('submit').disabled=true;
  try{
    const form=new FormData($('query'));
    for(const [k,v] of Object.entries(filters))form.set(k,v);
    const data=isSearch?await get('/search',{method:'POST',body:form}):
      await get('/browse?'+new URLSearchParams({...filters,page}));
    if(serial!==queryVersion)return;
    ticket=data.ticket||'';candidates=data.rows;
    $('heading').textContent=(isSearch?'候选':'浏览')+typeNames[filters.pattern]+' · '+(isSearch?data.rows.length:data.count);
    $('message').replaceChildren();
    if(isSearch){describe(data.graph);$('pick').hidden=!data.rows.length;}
    $('pages').hidden=isSearch||!data.count;
    $('page').textContent=(page+1)+' / '+Math.ceil((data.count||0)/12);
    $('prev').disabled=!page;$('next').disabled=(page+1)*12>=data.count;
    renderCards(data.rows);syncPick();
  }catch(e){
    if(serial===queryVersion){$('message').textContent=e.message;$('heading').textContent='检索未完成';$('cards').replaceChildren();$('pages').hidden=true;}
  }finally{if(serial===queryVersion)$('submit').disabled=false;}
}
$('query').onsubmit=e=>{e.preventDefault();load(true);};
$('query').onreset=()=>setTimeout(()=>{$('venue').value='';selectMode();load();});
$('venue').onchange=()=>load(searching);
for(const radio of controls.pattern)radio.onchange=()=>load(searching);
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
    selectMode();++queryVersion;searching=false;$('submit').disabled=false;
    $('message').textContent='文件类型或大小不符，请选择 '+$('fileHint').textContent;
    $('cards').replaceChildren();$('heading').textContent='请选择有效文件';$('pages').hidden=true;
    return;
  }
  $('fileName').textContent=f.name;load();
};
$('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('dragging');};
$('drop').ondragleave=()=>$('drop').classList.remove('dragging');
$('drop').ondrop=e=>{
  e.preventDefault();$('drop').ondragleave();
  if(e.dataTransfer.files.length===1){$('file').files=e.dataTransfer.files;$('file').onchange();}
};
$('example').onclick=()=>{
  controls.mode.value='text';selectMode();$('venue').value='';
  $('text').value='# Swin Transformer 医学图像分割 U-Net\nclass SwinUNet(nn.Module):\n    def forward(self, x):\n        a = self.encoder(x)\n        b = self.attention(a)\n        return self.decoder(b, a)';
  load(true);
};
function describe(g){
  const host=$('message');
  host.append(elem('strong',g.reader+(g.semantic?' · 中英文语义匹配':'')+(g.illustrations?' · 识别到 '+g.illustrations+' 个插图区域':'')));
  for(const [name,text] of [['任务',g.task],['创新点',g.innovation],['方法',g.method]]){
    if(text)host.append(elem('p',name+'　'+text));
  }
  if(g.evidence)host.append(elem('p','原文摘录　'+g.evidence));
  if(g.reader.startsWith('Qwen'))host.append(elem('small','本地模型归纳可能有误，请结合原文核对。'));
  if(g.nodes.length){
    const more=elem('details');
    more.append(elem('summary','识别到 '+g.nodes.length+' 个模块 · 查看作用和依赖'));
    for(const n of g.nodes)more.append(elem('p',n+'　'+(g.functions[n]||'功能待核对')));
    if(g.edges.length)more.append(elem('p',g.edges.map(e=>e.join(' → ')).join('　/　')));
    more.append(elem('small',g.note));host.append(more);
  }else host.append(elem('p','未确认模块名称，可浏览候选图。生成前请补充模型定义或方法段。'));
}
function zoom(id){$('big').src='/image/'+id;$('zoom').showModal();}
$('close').onclick=()=>$('zoom').close();
function syncPick(){
  $('picked').textContent='已选 '+selection.size+' / '+candidates.length;
  $('all').textContent=selection.size===candidates.length?'取消全选':'全选';
  $('generate').disabled=!selection.size;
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
async function generate(overrides){
  const serial=queryVersion;
  $('generate').disabled=true;$('progress').textContent='正在识别参考图中的模块并排版，首次识别可能需要一些时间…';
  const ids=[...selection];
  try{
    const plan=await get('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticket,ids,overrides})});
    if(serial!==queryVersion)return;
    draw(plan);$('progress').textContent='';
  }catch(e){if(serial===queryVersion)$($('preview').hidden?'progress':'unused').textContent=e.message;}
  finally{syncPick();}
};
function svgNode(tag,attrs){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
  return node;
}
function draw(plan){
  const svg=svgNode('svg',{viewBox:'0 0 960 540',role:'img','aria-label':'单页 PPT 预览'});
  const marker=svgNode('marker',{id:'arrow',viewBox:'0 0 10 10',refX:10,refY:5,markerWidth:5,markerHeight:5,orient:'auto'});
  marker.append(svgNode('path',{d:'M0,0 L10,5 L0,10 z',fill:'#405668'}));svg.append(marker);
  for(const line of plan.lines)svg.append(svgNode('polyline',{points:line.map(p=>p.join(',')).join(' '),fill:'none',stroke:'#405668','stroke-width':1.8,'marker-end':'url(#arrow)'}));
  $('origins').replaceChildren();
  const chosen=Object.fromEntries(plan.nodes.map(n=>[n.name,n.key+'#'+n.box]));
  for(const m of plan.nodes){
    svg.append(svgNode('rect',{x:m.x,y:m.y,width:m.w,height:m.h,rx:m.rounded?Math.min(m.w,m.h)/6:0,fill:'#'+m.fill,stroke:'#'+m.stroke,'stroke-width':1.35}));
    const text=svgNode('text',{x:m.cx,y:m.cy,'dominant-baseline':'central','text-anchor':'middle','font-size':m.font,'font-weight':700,fill:'#'+m.ink});
    text.textContent=m.name;svg.append(text);
    const row=candidates.find(c=>c.id===m.key);
    const box=elem('div','','origin'),pic=elem('canvas'),photo=new Image(),desc=elem('div');
    const [x,y,r,b]=m.bounds;pic.width=r-x;pic.height=b-y;pic.onclick=()=>zoom(m.key);
    photo.onload=()=>pic.getContext('2d').drawImage(photo,x,y,r-x,b-y,0,0,r-x,b-y);
    photo.src='/image/'+m.key;
    const a=elem('a',row.title+' ↗');a.href=row.paper;a.target='_blank';a.rel='noopener noreferrer';
    desc.append(elem('strong',m.label+' → '+m.name),a);
    const change=elem('select');
    change.setAttribute('aria-label','更换 '+m.name+' 的参考模块');
    for(const opt of plan.options){
      const option=elem('option','图 '+([...selection].indexOf(opt.key)+1)+' · '+opt.label+' (#'+opt.box+')');
      option.value=opt.id;option.selected=opt.id===chosen[m.name];change.append(option);
    }
    change.onchange=async()=>{
      const next={...chosen};
      const swap=Object.keys(next).find(k=>next[k]===change.value);
      if(swap)next[swap]=next[m.name];
      next[m.name]=change.value;change.disabled=true;
      await generate(next);change.value=chosen[m.name];change.disabled=false;
    };
    desc.append(change);
    if(m.weak)desc.append(elem('small','名称相似度低，请核对'));
    box.append(pic,desc);$('origins').append(box);
  }
  $('unused').textContent=plan.unused.length?'本次未采用的参考图　'+plan.unused.join('、'):'';
  $('sheet').replaceChildren(svg);
  $('download').href='/pptx/'+ticket+'/'+plan.version;
  $('searchView').hidden=true;$('preview').hidden=false;window.scrollTo(0,0);
}
$('back').onclick=()=>{$('preview').hidden=true;$('searchView').hidden=false;$('heading').scrollIntoView();};
selectMode();
load();
