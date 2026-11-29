
const $=s=>document.querySelector(s);
const S='fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"';
const I={
 menu:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M3 6h18M3 12h12M3 18h7"/></svg>`,
 ghost:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M4.5 21V11a7.5 7.5 0 0 1 15 0v10l-2.5-2-2.5 2-2.5-2-2.5 2-2.5-2z"/><circle cx="9.5" cy="12" r=".6" fill="currentColor"/><circle cx="14.5" cy="12" r=".6" fill="currentColor"/></svg>`,
 plus:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M12 4v16M4 12h16"/></svg>`,
 mic:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M9 21h6"/></svg>`,
 wave:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M4 11.5v1M8 9v6M12 5v14M16 9v6M20 11.5v1"/></svg>`,
 up:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5"/></svg>`,
 chats:s=>`<svg width="${s}" height="${s}" viewBox="140 85 420 420" fill="none" stroke="currentColor" stroke-width="28" stroke-linecap="round" stroke-linejoin="round"><path d="M431 226A115 115 0 1 0 240 348L204 383L293 383"/><path d="M485 413L508 437L440 436A78 78 0 1 1 485 413Z"/></svg>`,
 proj:s=>`<svg width="${s}" height="${s}" viewBox="142 112 420 420" fill="none" stroke="currentColor" stroke-width="28" stroke-linecap="round" stroke-linejoin="round"><path d="M285 170H425M242 233H465"/><path d="M240 297H465Q490 297 488 322L470 440Q466 475 435 475H270Q238 475 232 440L217 322Q214 297 240 297Z"/></svg>`,
 code:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="m8 7-5 5 5 5M16 7l5 5-5 5M14 4l-4 16"/></svg>`,
 art:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><rect x="3.5" y="7" width="12" height="13" rx="3"/><path d="M8 7V6a3 3 0 0 1 3-3h6a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-1.5"/></svg>`,
 bub:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M12 4a8 7 0 0 0-8 7c0 2 1 3.800 2.500 5L5.500 20 10 18.200c.6.100 1.300.200 2 .200a8 7 0 0 0 0-14.400z" transform="scale(.9) translate(1.3 1)"/></svg>`,
 x:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="M5 5l14 14M19 5 5 19"/></svg>`,
 chev:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="m9 5 7 7-7 7"/></svg>`,
 down:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" ${S}><path d="m5 9 7 7 7-7"/></svg>`,
 ck:s=>`<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="#6ea4f0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m4 12.500 5 5L20 6.500"/></svg>`
};
const SZ={menu:28,ghost:30,plus:28,mic:26,wave:28,x:30,chev:22,chats:30,proj:30,code:28,art:28,bub:24,down:34};
function icons(r=document){r.querySelectorAll('[data-i]').forEach(e=>{const n=e.dataset.i;e.innerHTML=I[n](+e.dataset.s||SZ[n]||24)})}
icons();
// starburst
(function(){let h='';const n=12;for(let i=0;i<n;i++){const a=i*360/n+8,l=i%2?44:54;h+=`<line x1="9" y1="0" x2="${l}" y2="0" transform="rotate(${a})" stroke="#d97757" stroke-width="5.500" stroke-linecap="round"/>`}$('#burst').innerHTML=h})();
// масштаб интерфейса: 80%
const Z=.8,ph=$('#phone');
function fit(){const w=Math.min(innerWidth,412),h=Math.min(innerHeight,892);ph.style.zoom=Z;ph.style.width=(w/Z)+'px';ph.style.height=(h/Z)+'px'}
fit();addEventListener('resize',fit);
// clock
function tick(){const d=new Date();$('#clk').textContent=String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')}tick();setInterval(tick,20000);
// state
const app=$('#app'),main=$('#main'),comp=$('#comp'),ta=$('#ta'),kb=$('#kb');
const coarse=matchMedia('(pointer:coarse)').matches;
let kbOn=false,shift=false,model='',eff=1;
const EFF=['Низкий','Средний','Высокий'];
const files=[];function setAct(){const has=ta.value.trim().length>0||files.length>0;const h=has?I.up(26):I.wave(28);$('#act1').innerHTML=I.wave(28);$('#act2').innerHTML=h;$('#act2').classList.toggle('send',has)}
setAct();
function openComp(){comp.classList.add('open');if(!coarse){kb.classList.add('on');kbOn=true}ta.focus({preventScroll:true})}
function closeComp(){ta.blur();kb.classList.remove('on');kbOn=false;if(!ta.value.trim())comp.classList.remove('open')}
$('#ph').onclick=openComp;$('#act1').onclick=openVoice;
$('#stage').onclick=()=>{if(comp.classList.contains('open'))closeComp()};
ta.addEventListener('input',()=>{ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight,130)+'px';setAct()});
ta.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!coarse){e.preventDefault();send()}});
$('#act2').onclick=()=>{if(job){job.abort();return}if(ta.value.trim()||files.length)send();else openVoice()};
const ESC=s=>s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const IC=p=>`<svg width="26" height="26" viewBox="0 0 24 24" ${S}>${p}</svg>`;
function answerNode(a){a.innerHTML=`<button class="think"><svg width="24" height="24" viewBox="0 0 24 24" ${S}><circle cx="12" cy="12" r="8.5" stroke-dasharray="2 3"/><path d="M12 7.5V12l3 2"/></svg><span>Ответ модели</span><svg width="18" height="18" viewBox="0 0 24 24" ${S}><path d="m9 5 7 7-7 7"/></svg></button><div class="tdet">Генерация ответа</div><div class="body"><span class="dot"></span></div><div class="acts"><button class="cp" aria-label="Копировать">${IC('<rect x="8" y="8" width="12" height="12" rx="3"/><path d="M16 8V7a3 3 0 0 0-3-3H7a3 3 0 0 0-3 3v6a3 3 0 0 0 3 3h1"/>')}</button><button aria-label="Поделиться">${IC('<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"/>')}</button><button aria-label="Озвучить">${IC('<path d="M8 5.5v13l11-6.5z"/>')}</button><button aria-label="Нравится">${IC('<path d="M7 11v9H4v-9zM7 11l4-7a2 2 0 0 1 2 2v3h5.5a2 2 0 0 1 2 2.3l-1 6A2 2 0 0 1 17.5 20H7"/>')}</button><button class="flip" aria-label="Не нравится">${IC('<path d="M7 11v9H4v-9zM7 11l4-7a2 2 0 0 1 2 2v3h5.5a2 2 0 0 1 2 2.3l-1 6A2 2 0 0 1 17.5 20H7"/>')}</button><button class="rt" aria-label="Повторить">${IC('<path d="M20 12a8 8 0 1 1-2.5-5.8M20 4v4.5h-4.5"/>')}</button></div>`;
}
function openSheet(){$('#sheet').classList.remove('tall');drawOpts();$('#scrim').classList.add('on');$('#sheet').classList.add('on')}
function closeSheet(){$('#scrim').classList.remove('on');$('#sheet').classList.remove('on');$('#plus').classList.remove('on')}
$('#more').onclick=()=>{$('#sheet').classList.add('tall');drawOpts2();$('#opts2').scrollTop=0};
$('#bk').onclick=()=>{$('#sheet').classList.remove('tall');drawOpts()};
$('#mp').onclick=openSheet;$('#sx').onclick=closeSheet;$('#scrim').onclick=closeSheet;
$('#eff').onclick=()=>{if(!selected()?.reasoning)return;eff=(eff+1)%3;$('#effv').textContent=EFF[eff];$('#meff').textContent=EFF[eff];$('#rec').style.display=eff===1?'':'none';state.effort=efforts[eff];save()};
// fake keyboard (desktop preview only)
let mode='ru';
const KB={ru:['йцукенгшщзх','фывапролджэ','ячсмитьбю'],en:['qwertyuiop','asdfghjkl','zxcvbnm'],sym:['1234567890','@#₽_&-+()/','*:;!?…%=«']};
function renderKb(){const L=KB[mode],sym=mode==='sym',U=c=>shift?c.toUpperCase():c;
 let h=`<div class="tb"><span class="m" style="background:none" data-k="__t:Приложения клавиатуры">▦</span><span data-k="__paste">▤</span><span data-k="__t:Перевод недоступен">文</span><span data-k="__t:Настройки клавиатуры">⚙</span><span class="m" data-k="__mic" data-i="mic" data-s="24"></span></div>`;
 h+=`<div class="kr">${[...L[0]].map((c,i)=>`<div class="k" data-k="${c}">${U(c)}${sym?'':`<sup>${(i+1)%10}</sup>`}</div>`).join('')}</div>`;
 h+=`<div class="kr">${[...L[1]].map(c=>`<div class="k" data-k="${c}">${U(c)}</div>`).join('')}</div>`;
 h+=`<div class="kr">${sym?'<div class="k w" data-k="=">=</div>':`<div class="k w${shift?' on':''}" data-k="__shift">⇧</div>`}${[...L[2]].map(c=>`<div class="k" data-k="${c}">${U(c)}</div>`).join('')}<div class="k w" data-k="__bs">⌫</div></div>`;
 h+=`<div class="kr" style="margin-bottom:0"><div class="k fn" data-k="__n">${sym?'АБВ':'?123'}</div><div class="k fn" data-k=",">☺ ,</div><div class="k fn" data-k="__g">◍</div><div class="k sp2" data-k=" ">${mode==='en'?'English':'Русский'}</div><div class="k fn" data-k=".">.</div><div class="k go" data-k="__go">↵</div></div>`;
 h+=`<div class="dn" id="dn">${I.down(34)}</div>`;
 kb.innerHTML=h;icons(kb)}
if(!coarse){renderKb();
 kb.addEventListener('mousedown',e=>e.preventDefault());
 kb.addEventListener('click',e=>{if(e.target.closest('#dn')){closeComp();return}const k=e.target.closest('[data-k]');if(!k)return;const v=k.dataset.k;
  if(v==='__shift'){shift=!shift;renderKb();return}
  if(v==='__n'){mode=mode==='sym'?'ru':'sym';renderKb();return}
  if(v==='__g'){mode=mode==='en'?'ru':'en';renderKb();return}
  if(v==='__mic'){dictate();return}
  if(v==='__paste'){navigator.clipboard.readText().then(t=>{ta.value+=t;ta.dispatchEvent(new Event('input'))}).catch(()=>toast('Буфер обмена недоступен'));return}
  if(v.startsWith('__t:')){toast(v.slice(4));return}
  if(v==='__go'){send();return}
  if(v==='__bs')ta.value=ta.value.slice(0,-1);
  else if(!v.startsWith('__')){ta.value+=shift?v.toUpperCase():v;if(shift){shift=false;renderKb()}}
  ta.dispatchEvent(new Event('input'));ta.focus()});
}
// toast, вложения, голос, страницы
const tEl=$('#toast');let tt;function toast(m){tEl.textContent=m;tEl.classList.add('on');clearTimeout(tt);tt=setTimeout(()=>tEl.classList.remove('on'),1800)}
function chips(){const c=$('#chips');c.innerHTML=files.map((f,i)=>`<div class="chip"><b>${ESC(f.name)}</b><i data-x="${i}">×</i></div>`).join('');c.classList.toggle('has',files.length>0);setAct()}
$('#chips').onclick=e=>{const x=e.target.dataset.x;if(x!=null){files.splice(+x,1);chips()}};
const plus=$('#plus');
function openPlus(){$('#scrim').classList.add('on');plus.classList.add('on')}
document.querySelectorAll('.plus').forEach(b=>b.onclick=openPlus);
$('#px').onclick=closeSheet;
plus.querySelectorAll('[data-a]').forEach(b=>b.onclick=()=>{const a=b.dataset.a,i=a==='cam'?$('#fc'):$('#fi');closeSheet();if(a!=='cam')i.accept=a==='img'?'image/*':'';i.click()});
let rec=null;
function dictate(){const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR||!('processLocally' in SR.prototype)){toast('Локальная диктовка недоступна');return}
 if(rec){rec.stop();return}
 openComp();rec=new SR();rec.processLocally=true;rec.lang='ru-RU';
 rec.onresult=e=>{ta.value+=(ta.value?' ':'')+e.results[0][0].transcript;ta.dispatchEvent(new Event('input'))};
 rec.onend=()=>{rec=null;document.querySelectorAll('.mic').forEach(b=>b.classList.remove('on'))};
 rec.onerror=()=>toast('Нет доступа к микрофону');
 document.querySelectorAll('.mic').forEach(b=>b.classList.add('on'));try{rec.start()}catch(e){rec=null}}
document.querySelectorAll('.mic').forEach(b=>b.onclick=dictate);
function openVoice(){dictate()}
$('#vx').onclick=()=>$('#voice').classList.remove('on');
$('#vm').onclick=()=>{const t=$('#vt');t.textContent=t.textContent==='Слушаю…'?'Микрофон выключен':'Слушаю…'};

const efforts=['low','medium','high'];
const telegram=window.Telegram?.WebApp;
let state={chats:[],projects:[],active:null,project:null,model:'',effort:'medium'};
let revision=0, signed=false, loading=false, saving=false, queued=false, conflict=false, job=null;
let catalogue=[], unavailable='Откройте приложение через Telegram';
const selected=()=>catalogue.find(m=>m.id===model);
const current=()=>state.chats.find(c=>c.id===state.active);
const uid=()=>crypto.randomUUID();

async function api(path,method='GET',payload,signal){
    const response=await fetch('/api/'+path,{method,signal,...(payload===undefined?{}:{
        headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)
    })});
    if(!response.ok){
        const error=Error((await response.json().catch(()=>({}))).detail||'Сервис временно недоступен');
        error.status=response.status;
        throw error;
    }
    return path==='chat'?response:response.json();
}
async function save(){
    if(!signed||conflict)return;
    queued=true;
    if(saving)return;
    saving=true;
    try{
        while(queued){
            queued=false;
            revision=(await api('history','PUT',{state,revision})).revision;
        }
    }catch(e){conflict=e.status===409;toast(e.message)}
    finally{saving=false}
}
function make(tag,text,cls){
    const e=document.createElement(tag);
    if(text!==undefined)e.textContent=text;
    if(cls)e.className=cls;
    return e;
}
function showModel(){
    $('#mname').textContent=selected()?.name||'Нет доступных моделей';
    $('#eff').disabled=!selected()?.reasoning;
    $('#meff').hidden=!selected()?.reasoning;
    $('#effv').textContent=$('#meff').textContent=EFF[eff];
}
function modelChoice(m){
    const b=make('button',undefined,'opt o2');
    b.append(make('div',m.name,'n'),make('div',m.description,'d'));
    if(model===m.id){
        const tick=make('span',undefined,'ck');tick.innerHTML=I.ck(28);b.append(tick);
    }
    b.onclick=()=>{model=state.model=m.id;showModel();closeSheet();save()};
    return b;
}
function drawOpts(){
    $('#opts').replaceChildren(...(catalogue.length?catalogue.slice(0,4).map(modelChoice):[make('div',unavailable,'empty')]));
}
function drawOpts2(){
    const list=$('#opts2');list.replaceChildren();
    for(const name of new Set(catalogue.map(m=>m.developer))){
        const group=make('div',undefined,'grp');
        group.append(...catalogue.filter(m=>m.developer===name).map(modelChoice));
        list.append(make('div',name,'gh'),group);
    }
    if(!catalogue.length)list.append(make('div',unavailable,'empty'));
}
async function refresh(){
    if(!signed||loading)return;
    loading=true;
    try{
        const [list,config]=await Promise.all([api('models'),api('settings')]);
        catalogue=list;
        unavailable=config.maintenance?'Идут технические работы':'Модели временно недоступны';
        if(!selected())model=catalogue[0]?.id||'';
        showModel();
        if($('#sheet').classList.contains('on')){drawOpts();drawOpts2()}
    }catch(e){if([401,403].includes(e.status)){signed=false;catalogue=[];unavailable=e.message;showModel()}}
    finally{loading=false}
}

function showPage(title,rows,empty){
    $('#pgt').textContent=title;
    $('#pgl').replaceChildren(...(rows.length?rows:[make('div',empty,'empty')]));
    $('#pg').classList.add('on');app.classList.remove('side-open');
}
function action(label,fn,cls='opt o2'){
    const b=make('button',label,cls);b.onclick=fn;return b;
}
function openChat(id){
    job?.abort();state.active=id;files.splice(0);ta.value='';chips();closeComp();
    $('#pg').classList.remove('on');app.classList.remove('side-open');
    render();save();
}
function listChats(){
    const rows=[];
    for(const c of state.chats.filter(c=>!state.project||state.project===c.project).slice().reverse()){
        rows.push(action(c.title,()=>openChat(c.id)),
            action('Переименовать',()=>{const name=prompt('Название чата',c.title)?.trim();if(name){c.title=name.slice(0,100);render();save();listChats()}}),
            action('Удалить',()=>{if(confirm('Удалить чат?')){state.chats=state.chats.filter(x=>x.id!==c.id);if(state.active===c.id)openChat(null);render();save();listChats()}}));
    }
    showPage('Чаты',rows,'Чатов пока нет.');
}
function listProjects(){
    const rows=[action('Все чаты',()=>{state.project=null;listChats();save()}),
        action('Создать проект',()=>{const name=prompt('Название проекта')?.trim();if(name){state.projects.push({id:uid(),name:name.slice(0,100)});save();listProjects()}})];
    for(const p of state.projects)rows.push(action(p.name,()=>{state.project=p.id;listChats();save()}));
    showPage('Проекты',rows,'Проектов пока нет.');
}
$('#side .nav:nth-of-type(1)').onclick=listChats;
$('#side .nav:nth-of-type(2)').onclick=listProjects;
$('#pgb').onclick=()=>$('#pg').classList.remove('on');
$('#menu').onclick=()=>app.classList.add('side-open');
main.addEventListener('click',()=>app.classList.remove('side-open'),true);
$('#newchat').onclick=()=>openChat(null);
function render(){
    const messages=$('#msgs'), c=current();
    messages.replaceChildren();
    main.classList.toggle('chat',!!c?.messages.length);
    for(const m of c?.messages||[]){
        if(m.role==='assistant'){appendAnswer(messages,c,m);continue}
        const b=action([m.text,...(m.files||[]).map(f=>'📎 '+f.name)].filter(Boolean).join('\n'),()=>{
            if(job)return;
            const t=prompt('Редактировать сообщение',m.text);
            if(t===null||(!t.trim()&&!m.files?.length))return;
            m.text=t.trim();c.messages.splice(c.messages.indexOf(m)+1);save();render();
            if(selected())respond(c);
        },'bub');
        messages.append(b);
    }
    messages.scrollTop=messages.scrollHeight;
    $('#recent').replaceChildren(...state.chats.slice(-6).reverse().map(c=>action(c.title,()=>openChat(c.id),'rec')));
    syncBack();
}
function format(node,text){
    node.replaceChildren(DOMPurify.sanitize(marked.parse(text,{gfm:true}),{
        RETURN_DOM_FRAGMENT:true,ALLOWED_TAGS:['p','br','strong','em','del','blockquote','ul','ol','li','pre','code','hr',
            'h1','h2','h3','h4','h5','h6','table','thead','tbody','tr','th','td','a'],ALLOWED_ATTR:['href','class']
    }));
    for(const el of node.querySelectorAll('[class]')){
        if(!el.matches('pre code')||!/^language-[a-z0-9+#-]+$/i.test(el.className))el.removeAttribute('class');
    }
    for(const a of node.querySelectorAll('a')){
        if(!/^(https?:\/\/|mailto:)/i.test(a.getAttribute('href')||''))a.removeAttribute('href');
        a.target='_blank';a.rel='noopener noreferrer';
    }
    for(const e of node.querySelectorAll('p,li'))e.classList.add('on');
    if(text.length<80000){
        for(const code of node.querySelectorAll('pre code[class]'))window.hljs?.highlightElement(code);
        window.renderMathInElement?.(node,{trust:false,throwOnError:false,maxExpand:100,maxSize:20,
            delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}]});
    }
}
function appendAnswer(root,c,m){
    const a=make('div',undefined,'ans');
    a.dataset.msg=m.id;answerNode(a);root.append(a);
    const body=a.querySelector('.body'), status=a.querySelector('.think span');
    status.textContent=m.pending?'Генерация ответа':m.modelName||m.model||'Ответ';
    a.querySelector('.think').onclick=()=>{if(m.pending)job?.abort()};
    if(m.text)format(body,m.text);
    else if(!m.pending)body.replaceChildren();
    a.querySelector('.acts').classList.toggle('on',!m.pending);
    const btn=label=>a.querySelector('[aria-label="'+label+'"]');
    btn('Копировать').onclick=async()=>{try{await navigator.clipboard.writeText(m.text);toast('Скопировано')}catch{toast('Копирование недоступно')}};
    btn('Поделиться').onclick=()=>{if(navigator.share)navigator.share({text:m.text}).catch(()=>{});else btn('Копировать').click()};
    btn('Озвучить').onclick=()=>{
        const speech=window.speechSynthesis;
        if(speech?.speaking){speech.cancel();return}
        const voice=speech?.getVoices().find(v=>v.localService&&v.lang.startsWith('ru'));
        if(!voice){toast('Локальное озвучивание недоступно');return}
        const u=new SpeechSynthesisUtterance(m.text);u.voice=voice;speech.speak(u);
    };
    for(const [label,value] of [['Нравится',1],['Не нравится',-1]]){
        btn(label).classList.toggle('on',m.rating===value);
        btn(label).onclick=()=>{m.rating=m.rating===value?0:value;save();render()};
    }
    btn('Повторить').onclick=()=>{if(!job)respond(c,m)};
}
function outgoing(m){
    if(!m.files?.length)return {role:m.role,content:m.text};
    return {role:m.role,content:[{type:'text',text:m.text},...m.files.map(f=>f.type==='image'
        ?{type:'image_url',image_url:{url:f.data}}:{type:'document',text:'Файл '+f.name+':\n'+f.data})]};
}
async function respond(c,prior){
    const chosen=prior?catalogue.find(x=>x.id===prior.model):selected();
    if(!chosen){toast('Модель временно недоступна');return}
    const m=prior||{id:uid(),role:'assistant',model:chosen.id,modelName:chosen.name,effort:efforts[eff],text:''};
    if(!prior)c.messages.push(m);
    Object.assign(m,{pending:true,stopped:false,error:false,text:''});
    const controller=new AbortController();job=controller;render();save();
    try{
        const messages=c.messages.slice(0,c.messages.indexOf(m)).filter(x=>!x.pending&&!x.error&&!x.stopped).map(outgoing);
        const response=await api('chat','POST',{model:chosen.id,messages,effort:chosen.reasoning?(m.effort||'medium'):null},controller.signal);
        const reader=response.body.getReader(),decoder=new TextDecoder();
        let buffer='',doneEvent=false;
        try{
            for(;;){
                const {done,value}=await reader.read();
                buffer+=decoder.decode(value,{stream:!done});
                const lines=buffer.split('\n');buffer=lines.pop();
                for(const line of lines){
                    if(!line.startsWith('data:'))continue;
                    const info=JSON.parse(line.slice(5));
                    if(info.error)throw Error(info.error);
                    if(info.done)doneEvent=true;
                    if(typeof info.delta==='string'){
                        m.text+=info.delta;
                        const n=[...$('#msgs').children].find(el=>el.dataset.msg===m.id)?.querySelector('.body');
                        if(n){n.textContent=m.text;n.style.whiteSpace='pre-wrap';$('#msgs').scrollTop=$('#msgs').scrollHeight}
                    }
                }
                if(done)break;
            }
        }finally{await reader.cancel().catch(()=>{})}
        if(!doneEvent)throw Error('Соединение прервано');
    }catch(e){
        m.stopped=controller.signal.aborted;m.error=!m.stopped;
        m.text+=(m.text?'\n\n':'')+(m.stopped?'Генерация остановлена.':e.message);
        if(m.error)void refresh();
    }finally{
        m.pending=false;c.updated=Date.now();job=null;save();render();
    }
}
function send(){
    if(job)return;
    if(!signed||!selected()){toast(unavailable);return}
    const text=ta.value.trim();
    if(!text&&!files.length)return;
    let c=current();
    if(!c){
        c={id:uid(),title:(text||files[0].name).slice(0,70),project:state.project,updated:Date.now(),messages:[]};
        state.chats.push(c);state.active=c.id;
    }
    c.messages.push({id:uid(),role:'user',text,files:files.splice(0)});
    ta.value='';ta.style.height='auto';chips();respond(c);
}
for(const input of [$('#fi'),$('#fc')])input.onchange=async()=>{
    const found=[...input.files],chat=state.active;input.value='';
    for(const file of found){
        const m=selected(),image=/^image\/(png|jpeg|webp|gif)$/.test(file.type);
        if(files.length>=3||file.size>2*1024*1024){toast('До 3 файлов, не более 2 МБ каждый');break}
        if(image?!m?.images:(!m?.files||!(/^(text\/|application\/json)/.test(file.type)||/\.(txt|md|csv|log)$/i.test(file.name)))){
            toast('Формат недоступен для этой модели');continue;
        }
        try{
            const content=image?await new Promise((resolve,reject)=>{
                const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file);
            }):await file.text();
            if(state.active!==chat)return;
            files.push({name:file.name,type:image?'image':'text',data:content});
        }catch{toast('Не удалось прочитать файл')}
    }
    if(files.length){openComp();chips()}
};
function syncBack(){
    if(!telegram?.BackButton)return;
    if(current()||document.querySelector('.pg.on,.scrim.on,.side-open'))telegram.BackButton.show();
    else telegram.BackButton.hide();
}
async function start(){
    telegram?.ready();telegram?.expand();
    telegram?.BackButton?.onClick(()=>{
        if($('#scrim').classList.contains('on'))closeSheet();
        else if($('#pg').classList.contains('on'))$('#pg').classList.remove('on');
        else if(app.classList.contains('side-open'))app.classList.remove('side-open');
        else openChat(null);
    });
    const observer=new MutationObserver(syncBack);
    for(const e of [$('#scrim'),$('#pg'),app])observer.observe(e,{attributes:true,attributeFilter:['class']});
    showModel();
    if(!telegram?.initData)return;
    try{
        await api('auth','POST',{initData:telegram.initData});
        const saved=await api('history');revision=saved.revision;
        if(saved.state)state={...state,...saved.state};
        for(const c of state.chats)for(const m of c.messages)if(m.pending){m.pending=false;m.stopped=true;m.text||='Генерация была прервана.'}
        model=state.model;eff=Math.max(0,efforts.indexOf(state.effort));signed=true;
        await refresh();render();
        setInterval(refresh,15000);
        document.addEventListener('visibilitychange',()=>{if(!document.hidden)void refresh()});
    }catch(e){unavailable=e.message;toast(e.message)}
}
void start();
