'use strict';
const $ = id => document.getElementById(id);
const elem = (tag, text='', css='') => {
  const e = document.createElement(tag);
  e.textContent=text; e.className=css; return e;
};
const canvas=$('canvas'), ctx=canvas.getContext('2d'), base=elem('canvas');
const baseCtx=base.getContext('2d',{willReadFrequently:true});
const emptyGraph=()=>({nodes:[],edges:[],note:'返回检索页，填写模块路径或上传代码后即可重组。'});
let page=0, searching=false, graph=emptyGraph(), queryVersion=0, editorVersion=0;
let current, img, fields=[], crops=new Map(), mode='edit', target, drag, active=-1, historyStack=[];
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
    const link=elem('a','原论文 ↗'), choose=elem('button','使用这张图 →');
    link.href=row.paper;link.target='_blank';link.rel='noopener noreferrer';
    choose.onclick=pic.onclick=()=>openEditor(row);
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
  const filters={venue:$('venue').value,pattern:controls.pattern.value};
  $('message').textContent=isSearch?'正在本机解析资料…':'';
  $('submit').disabled=true;
  try{
    const form=new FormData($('query'));
    for(const [k,v] of Object.entries(filters))form.set(k,v);
    const data=isSearch?await get('/search',{method:'POST',body:form}):
      await get('/browse?'+new URLSearchParams({...filters,page}));
    if(serial!==queryVersion)return;
    graph=data.graph||emptyGraph();
    $('heading').textContent=(isSearch?'候选':'浏览')+typeNames[filters.pattern]+' · '+(isSearch?data.rows.length:data.count);
    $('message').textContent=isSearch?[graph.note,graph.edges.map(e=>e.join(' → ')).join('　/　')].filter(Boolean).join('\n'):'';
    $('pages').hidden=isSearch||!data.count;
    $('page').textContent=(page+1)+' / '+Math.ceil((data.count||0)/12);
    $('prev').disabled=!page;$('next').disabled=(page+1)*12>=data.count;
    renderCards(data.rows);
  }catch(e){
    if(serial===queryVersion){$('message').textContent=e.message;$('heading').textContent='检索未完成';$('cards').replaceChildren();$('pages').hidden=true;}
  }finally{if(serial===queryVersion)$('submit').disabled=false;}
}
$('query').onsubmit=e=>{e.preventDefault();load(true);};
$('query').onreset=()=>setTimeout(()=>{$('venue').value='';$('routes').open=false;selectMode();load();});
$('venue').onchange=()=>load(searching);
for(const radio of controls.pattern)radio.onchange=()=>load(searching);
for(const radio of controls.mode)radio.onchange=()=>{
  selectMode();$('flow').value='';load();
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
  controls.mode.value='text';selectMode();$('flow').value='';$('venue').value='';
  $('text').value='# Swin Transformer 医学图像分割 U-Net\nclass SwinUNet(nn.Module):\n    def forward(self, x):\n        a = self.encoder(x)\n        b = self.attention(a)\n        return self.decoder(b, a)';
  load(true);
};
function remember(){
  historyStack.push(structuredClone({fields,crops}));
  if(historyStack.length>40)historyStack.shift();
  $('undo').disabled=false;
}
function setMode(next){
  mode=next;drag=null;active=-1;
  for(const [key,id] of [['edit','editMode'],['crop','cropMode'],['compose','compose']])
    $(id).classList.toggle('active',mode===key);
  $('hint').textContent=mode==='crop'?'拖动框选原图中的完整模块，对应 '+target+'。请避开外部连线。':
    mode==='edit'?'点击文字修改。漏识别时拖框选中文字区域，再输入替换内容。':
    '预览只使用框选的原图内容和已解析的连线。请核对每个模块的名称。';
  redraw();
}
function renderFields(){
  $('fields').replaceChildren();
  fields.forEach((field,i)=>{
    const label=elem('label',field.original||'手动选区'), input=elem('input');
    input.type='text';input.value=field.text;input.maxLength=120;
    input.onfocus=()=>{active=i;remember();redraw();};
    input.oninput=()=>{field.text=input.value;redraw();};
    label.append(input);$('fields').append(label);
  });
  $('mapping').replaceChildren();
  for(const n of graph.nodes){
    const b=elem('button',(crops.has(n)?'✓ ':'')+n);
    b.onclick=()=>{target=n;setMode('crop');};
    $('mapping').append(b);
  }
  $('undo').disabled=historyStack.length===0;
}
async function openEditor(row){
  const serial=++editorVersion;
  const photo=new Image();photo.src='/image/'+row.id;
  $('message').textContent='正在打开原图…';
  try{
    await photo.decode();
    if(serial!==editorVersion)return;
    current=row;img=photo;target=graph.nodes[0];fields=[];crops=new Map();historyStack=[];
    $('searchView').hidden=true;$('editor').hidden=false;window.scrollTo(0,0);
    $('paperTitle').textContent=row.title;$('cite').href=row.paper;
    $('wires').textContent=graph.edges.map(e=>e.join(' → ')).join('\n')||graph.nodes.join('、');
    $('notice').textContent=graph.note;
    $('cropMode').disabled=$('compose').disabled=!graph.nodes.length;
    $('suggest').disabled=true;
    base.width=img.naturalWidth;base.height=img.naturalHeight;
    renderFields();setMode('edit');
    $('hint').textContent='正在本机识别图中文字…';
    const rows=await get('/labels/'+row.id);
    if(serial!==editorVersion)return;
    fields=rows.map(([x,y,r,b,text])=>({x,y,w:r-x,h:b-y,original:text,text})).concat(fields);
    $('suggest').disabled=!graph.nodes.length;
    renderFields();setMode('edit');
  }catch(e){
    if(serial===editorVersion)$($('editor').hidden?'message':'hint').textContent='加载失败，可尝试手动框选。'+e.message;
  }
}
$('back').onclick=()=>{
  ++editorVersion;$('searchView').hidden=false;$('editor').hidden=true;$('message').textContent=searching?graph.note:'';
  $('heading').scrollIntoView();
};
$('suggest').onclick=async()=>{
  const serial=editorVersion;
  try{
    const m=await get('/suggest/'+current.id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(graph)});
    if(serial!==editorVersion)return;
    remember();
    for(const [i,name] of Object.entries(m))if(fields[i])fields[i].text=name;
    renderFields();redraw();
    $('hint').textContent='按名称匹配到 '+Object.keys(m).length+' 处，请检查替换结果。其余文字可手动修改。';
  }catch(e){$('hint').textContent=e.message;}
};
$('resetText').onclick=()=>{remember();fields.forEach(f=>f.text=f.original);renderFields();redraw();};
$('undo').onclick=()=>{
  const prior=historyStack.pop();if(!prior)return;
  fields=prior.fields;crops=prior.crops;renderFields();setMode('edit');
};
$('editMode').onclick=()=>setMode('edit');
$('cropMode').onclick=()=>{target=graph.nodes.find(n=>!crops.has(n))||graph.nodes[0];setMode('crop');};
$('compose').onclick=()=>{
  const missing=graph.nodes.filter(n=>!crops.has(n));
  if(missing.length){target=missing[0];setMode('crop');$('hint').textContent='还需从原图框选 '+missing.join('、')+'。请先框选 '+target;return;}
  setMode('compose');
};
$('boxes').onchange=()=>redraw();

function paintText(f){
  if(f.text===f.original)return;
  const {x,y,w,h}=f;
  // Median of pixels around the selected text avoids sampling a single dark glyph.
  const data=baseCtx.getImageData(x,y,w,h).data, rgb=[[],[],[]];
  for(let i=0;i<w*h;i++){
    if(i<w||i>=w*(h-1)||i%w===0||i%w===w-1)
      for(let k=0;k<3;k++)rgb[k].push(data[i*4+k]);
  }
  const bg=rgb.map(a=>a.sort((a,b)=>a-b)[Math.floor(a.length/2)]);
  baseCtx.fillStyle='rgb('+bg.join(',')+')';baseCtx.fillRect(x,y,w,h);
  baseCtx.fillStyle=bg.reduce((a,b)=>a+b,0)<360?'white':'#151a20';
  baseCtx.textAlign='center';baseCtx.textBaseline='middle';
  baseCtx.font=Math.max(5,h*.85)+'px Arial, "Microsoft YaHei", sans-serif';
  baseCtx.fillText(f.text,x+w/2,y+h*.54,w);
}
function redraw(){
  if(!img)return;
  baseCtx.fillStyle='white';baseCtx.fillRect(0,0,base.width,base.height);
  baseCtx.drawImage(img,0,0);fields.forEach(paintText);
  if(mode==='compose'){compose();return;}
  canvas.width=base.width;canvas.height=base.height;ctx.drawImage(base,0,0);
  const scale=canvas.width/(canvas.clientWidth||800);
  function outline(f,color,width){
    ctx.strokeStyle=color;ctx.lineWidth=width*scale;
    ctx.strokeRect(f.x,f.y,f.w,f.h);
  }
  if(mode==='edit')fields.forEach((f,i)=>{
    if(i===active)outline(f,'#ea7921',2);
    else if($('boxes').checked)outline(f,'#09896398',1);
  });
  if(mode==='crop')for(const f of crops.values())outline(f,'#175fbc',2);
  if(drag)outline(drag,'#dc681f',2);
}
function point(e){
  const r=canvas.getBoundingClientRect();
  return [Math.min(canvas.width,Math.max(0,Math.round((e.clientX-r.left)*canvas.width/r.width))),
    Math.min(canvas.height,Math.max(0,Math.round((e.clientY-r.top)*canvas.height/r.height)))];
}
canvas.onpointerdown=e=>{
  if(mode==='compose')return;
  const [x,y]=point(e);drag={x,y,w:0,h:0};canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove=e=>{
  if(!drag)return;
  const [x,y]=point(e);drag.w=x-drag.x;drag.h=y-drag.y;redraw();
};
canvas.onpointercancel=()=>{drag=null;redraw();};
canvas.onpointerup=e=>{
  if(!drag)return;
  const [x,y]=point(e);
  const rect={x:Math.min(x,drag.x),y:Math.min(y,drag.y),w:Math.abs(x-drag.x),h:Math.abs(y-drag.y)};
  drag=null;
  if(rect.w<5||rect.h<5){
    if(mode==='edit')active=fields.findIndex(f=>x>=f.x&&x<=f.x+f.w&&y>=f.y&&y<=f.y+f.h);
  }else if(mode==='crop'){
    remember();crops.set(target,rect);
    const inside=fields.filter(f=>f.x+f.w/2>=rect.x&&f.y+f.h/2>=rect.y&&
      f.x+f.w/2<=rect.x+rect.w&&f.y+f.h/2<=rect.y+rect.h);
    if(inside.length===1&&inside[0].text===inside[0].original&&$('autoLabel').checked)
      inside[0].text=target;
    target=graph.nodes.find(n=>!crops.has(n));
    renderFields();
    if(target)setMode('crop');
    else{setMode('edit');$('hint').textContent='框选完成，点击「按路径重组」查看结果。';}
    return;
  }else{
    remember();active=fields.length;fields.push({...rect,original:'',text:''});renderFields();
  }
  redraw();
  if(active>=0&&mode==='edit'){
    const input=$('fields').querySelectorAll('input')[active];
    input.scrollIntoView({block:'nearest'});input.focus();input.select();
  }
};
function compose(){
  // Layer nodes by their longest upstream path. Skip edges use separate lanes.
  const nodes=graph.nodes, edges=graph.edges;
  const depth=new Map(),inbound=new Map(nodes.map(n=>[n,edges.filter(e=>e[1]===n).map(e=>e[0])]));
  for(let i=0;i<nodes.length;i++){
    for(const n of nodes){
      const before=inbound.get(n);
      if(before.every(p=>depth.has(p)))depth.set(n,Math.max(0,...before.map(p=>depth.get(p)+1)));
    }
  }
  if(depth.size!==nodes.length){
    setMode('edit');$('hint').textContent='路径包含环，无法分层，请检查节点名称并展开循环。';return;
  }
  const levels=Array.from({length:Math.max(...depth.values())+1},(_,i)=>nodes.filter(n=>depth.get(n)===i));
  const skips=edges.filter(([a,b])=>depth.get(b)-depth.get(a)>1);
  const top=50+skips.length*24;
  let width=levels.length*380, height=top+Math.max(...levels.map(l=>l.length))*265+25;
  const scale=Math.min(1,12000/width,12000/height,Math.sqrt(24000000/(width*height)));
  canvas.width=Math.ceil(width*scale);canvas.height=Math.ceil(height*scale);
  ctx.scale(scale,scale);ctx.fillStyle='white';ctx.fillRect(0,0,width,height);
  const positions=new Map();
  levels.forEach((level,i)=>level.forEach((name,j)=>{
    const r=crops.get(name), s=Math.min(280/r.w,226/r.h);
    const w=r.w*s,h=r.h*s;
    const x=190+380*i,y=top+(height-top-25)/2+(j-(level.length-1)/2)*265;
    ctx.drawImage(base,r.x,r.y,r.w,r.h,x-w/2,y-h/2,w,h);
    positions.set(name,{x,y,w,h});
  }));
  ctx.strokeStyle=ctx.fillStyle='#243c3a';ctx.lineWidth=2.5;
  edges.forEach(edge=>{
    const [a,b]=edge,A=positions.get(a),B=positions.get(b);
    const x=A.x+A.w/2+4,y=A.y,u=B.x-B.w/2-5,v=B.y;
    ctx.beginPath();ctx.moveTo(x,y);
    const index=skips.indexOf(edge);
    if(index>=0){
      const lane=20+index*24,l=A.x+163,r=B.x-163;
      ctx.lineTo(l,y);ctx.lineTo(l,lane);ctx.lineTo(r,lane);ctx.lineTo(r,v);
    }else ctx.bezierCurveTo((x+u)/2,y,(x+u)/2,v,u-14,v);
    ctx.lineTo(u,v);ctx.stroke();
    ctx.beginPath();ctx.moveTo(u,v);ctx.lineTo(u-12,v-6);ctx.lineTo(u-12,v+6);ctx.fill();
  });
}
selectMode();
load();
