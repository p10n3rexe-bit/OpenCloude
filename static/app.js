'use strict';
const $=id=>document.getElementById(id), uid=()=>globalThis.crypto?.randomUUID?.()||Date.now().toString(36)+Math.random().toString(36).slice(2);
const blank=()=>({chats:[],projects:[],active:null,project:null,model:'',effort:'medium'});
let state=blank(), attachments=[], task=null, recognition=null, voiceMode=false, speaking=null, toastTimer;
let available=[], authenticated=false, profile, maintenance=false, revision=0;
let saving=false, queued=false, conflict=false, refreshing=false;
const model = ()=>available.find(m=>m.id===state.model);
async function api(path, method='GET', body, signal){
    const response=await fetch('/api/'+path,{method,signal,...(body===undefined?{}:{
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    })});
    if(!response.ok){
        const info=await response.json().catch(()=>({}));
        const error=Error(info.detail||'Сервис временно недоступен');
        error.status=response.status;
        throw error;
    }
    return path==='chat'?response:response.json();
}
function notify(t){$('toast').textContent=t;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').textContent='',2600)}
async function persist(){
    if(!authenticated||conflict)return;
    queued=true;
    if(saving)return;
    saving=true;
    try{
        while(queued&&!conflict){
            queued=false;
            const result=await api('history','PUT',{state,revision});
            revision=result.revision;
        }
    }catch(e){
        if(e.status===409)conflict=true;
        notify(e.message||'Не удалось сохранить историю');
    }finally{saving=false}
}
function el(tag,txt,cls){const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n}
function button(txt,fn,cls){const b=el('button',txt,cls);b.type='button';b.onclick=fn;return b}
const modelSelect=$('model');
function renderModels(){
    modelSelect.replaceChildren();
    const groups=new Map();
    for(const m of available){
        if(!groups.has(m.developer)){
            const group=el('optgroup');group.label=m.developer;groups.set(m.developer,group);modelSelect.append(group);
        }
        const o=el('option',m.name);o.value=m.id;o.title=m.description;groups.get(m.developer).append(o);
    }
    if(!available.length)modelSelect.add(new Option('Нет доступных моделей',''));
    if(!model())state.model=available[0]?.id||'';
    modelSelect.value=state.model;
    $('effort').value=state.effort;
    modeUI();
}
modelSelect.onchange=()=>{state.model=modelSelect.value;attachments=[];renderChips();modeUI();persist()};
$('effort').onchange=()=>{state.effort=$('effort').value;persist()};
function chat(){return state.chats.find(c=>c.id===state.active)}
function sidebar(open){$('side').classList.toggle('open',open);$('overlay').classList.toggle('on',open)}
$('menu').onclick=()=>sidebar(true);$('overlay').onclick=()=>sidebar(false);
function cancelSpeech(){if(window.speechSynthesis)window.speechSynthesis.cancel();if(speaking)speaking.classList.remove('selected');speaking=null}
function stopRecognition(){if(recognition){const r=recognition;recognition=null;try{r.abort()}catch{}}$('mic').textContent='🎙'}
function clearDraft(){stopRecognition();voiceMode=false;$('voice').classList.remove('selected');$('input').value='';attachments=[];renderChips();resize()}
function switchChat(id){stop();cancelSpeech();clearDraft();state.active=id;sidebar(false);persist();render()}
function newChat(){switchChat(null)}
$('new').onclick=newChat;$('all').onclick=()=>{state.project=null;newChat()};
function removeChat(id){if(!confirm('Удалить этот чат?'))return;if(state.active===id){stop();clearDraft();state.active=null}state.chats=state.chats.filter(c=>c.id!==id);persist();render()}
function renderHistory(){const h=$('history');h.replaceChildren();const list=state.chats.filter(c=>!state.project||c.project===state.project).slice().sort((a,b)=>b.updated-a.updated);if(!list.length)h.append(el('div','Пока нет переписок','empty'));for(const c of list){const row=el('div',undefined,'item'+(c.id===state.active?' active':''));row.append(button(c.title,()=>switchChat(c.id)),button('×',()=>removeChat(c.id)));row.lastChild.setAttribute('aria-label','Удалить чат '+c.title);row.firstChild.ondblclick=()=>rename(c);row.firstChild.oncontextmenu=e=>{e.preventDefault();rename(c)};h.append(row)}$('projectLabel').textContent=state.projects.find(p=>p.id===state.project)?.name||'Все чаты';syncBack()}
function render(){renderHistory();$('title').textContent=chat()?.title||'Новый чат';const m=$('messages');m.replaceChildren();const c=chat();if(!c?.messages.length){const w=el('div',undefined,'welcome');const logo=document.querySelector('.side .logo').cloneNode(true);w.append(logo,el('h1','Помозгуем?'),el('p',available.length?'Выберите модель и начните разговор.':availability()));m.append(w)}else for(const msg of c.messages)m.append(renderMessage(msg,c));scrollBottom()}
function rename(c){
    const title=prompt('Название чата',c.title)?.trim();
    if(title){c.title=title.slice(0,100);persist();render()}
}
function edit(c,msg){
    if(task||chat()!==c)return;
    const text=prompt('Редактировать сообщение',msg.text);
    if(text===null||(!text.trim()&&!msg.files?.length))return;
    msg.text=text.trim();
    c.messages.splice(c.messages.indexOf(msg)+1);
    persist();render();
    if(model())reply(c);
}
function format(node,text){
    if(!window.marked||!window.DOMPurify)return;
    const parsed=marked.parse(text,{gfm:true});
    node.replaceChildren(DOMPurify.sanitize(parsed,{RETURN_DOM_FRAGMENT:true,ALLOWED_TAGS:[
        'p','br','hr','strong','em','del','blockquote','ul','ol','li','pre','code',
        'h1','h2','h3','h4','h5','h6','table','thead','tbody','tr','th','td','a'
    ],ALLOWED_ATTR:['href','class','start']}));
    for(const element of node.querySelectorAll('[class]')){
        if(!element.matches('pre code')||!/^language-[a-z0-9+#-]+$/i.test(element.className))element.removeAttribute('class');
    }
    for(const a of node.querySelectorAll('a')){
        if(!/^(https?:\/\/|mailto:)/i.test(a.getAttribute('href')||''))a.removeAttribute('href');
        a.target='_blank';a.rel='noopener noreferrer';
    }
    if(window.hljs&&text.length<80000)for(const code of node.querySelectorAll('pre code')){
        if(code.className.startsWith('language-'))hljs.highlightElement(code);
    }
    if(window.renderMathInElement&&text.length<80000)renderMathInElement(node,{
        trust:false,throwOnError:false,maxExpand:100,maxSize:20,delimiters:[
            {left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}
        ]
    });
}
function scrollBottom(){const c=$('content');c.scrollTop=c.scrollHeight}
function renderMessage(msg,c){const n=el('article',undefined,'msg '+msg.role);n.dataset.id=msg.id;if(msg.role==='assistant'){n.append(el('div',(msg.modelName||msg.model||'')+(msg.pending?' · генерация':'')+(msg.error?' · ошибка':''),'meta'));const text=el('div',msg.text||'Ожидание ответа…',msg.error?'error':'');text.classList.add('body');n.append(text);if(!msg.pending&&!msg.error&&msg.text)format(text,msg.text);if(!msg.pending){const a=el('div',undefined,'actions');a.append(button('Копировать',()=>copy(msg.text)),button('Поделиться',()=>share(msg.text)),button('Озвучить',e=>speak(msg.text,e.currentTarget)),button('👍',()=>rate(c,msg,1),msg.rating===1?'selected':''),button('👎',()=>rate(c,msg,-1),msg.rating===-1?'selected':''),button('Повторить',()=>retry(c,msg)));n.append(a)}}else{n.append(el('div',msg.text));for(const f of msg.files||[])n.append(el('div','📎 '+f.name,'meta'));const a=el('div',undefined,'actions');a.append(button('Редактировать',()=>edit(c,msg)));n.append(a)}return n}
function updateMessage(msg){const node=[...$('messages').children].find(n=>n.dataset.id===msg.id);if(node&&node.querySelector('.body'))node.querySelector('.body').textContent=msg.text||'Ожидание ответа…';scrollBottom()}
async function copy(t){try{if(!navigator.clipboard)throw Error();await navigator.clipboard.writeText(t);notify('Скопировано')}catch{notify('Не удалось скопировать. Выделите текст вручную.')}}
async function share(t){if(navigator.share){try{await navigator.share({text:t})}catch(e){if(e.name!=='AbortError')notify('Не удалось поделиться')}return}await copy(t)}
function speak(text,b){if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){notify('Озвучивание недоступно');return}const was=b&&speaking===b;cancelSpeech();if(was)return;const voice=speechSynthesis.getVoices().find(v=>v.localService&&v.lang.startsWith('ru'));if(!voice){notify('Локальный голос недоступен');return}const u=new SpeechSynthesisUtterance(text);u.voice=voice;u.lang='ru-RU';speaking=b||null;b?.classList.add('selected');u.onend=u.onerror=()=>{b?.classList.remove('selected');if(speaking===b)speaking=null};speechSynthesis.speak(u)}
function rate(c,m,v){m.rating=m.rating===v?0:v;persist();if(chat()===c)render()}
function resize(){const t=$('input');t.style.height='auto';t.style.height=Math.min(t.scrollHeight,180)+'px'}
$('input').oninput=resize;$('input').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!matchMedia('(pointer:coarse)').matches){e.preventDefault();send()}};
function renderChips(){const chips=$('chips');chips.replaceChildren();for(const f of attachments){const n=el('span',undefined,'chip');n.append(el('span',f.name),button('×',()=>{attachments=attachments.filter(x=>x!==f);renderChips()}));chips.append(n)}}
$('attach').onclick=()=>$('attachDialog').showModal();$('closeAttach').onclick=()=>$('attachDialog').close();
document.querySelectorAll('[data-file]').forEach(b=>b.onclick=()=>{const k=b.dataset.file;$('attachDialog').close();const f=k==='camera'?$('camera'):$('file');if(k!=='camera')f.accept=k==='image'?'image/png,image/jpeg,image/webp,image/gif':'.txt,.md,.csv,.json,.xml,.html,.css,.js,.py,.log,text/*';f.click()});
function readData(f){return new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(r.result);r.onerror=no;r.readAsDataURL(f)})}
for(const input of [$('file'),$('camera')])input.onchange=async()=>{const selected=[...input.files];input.value='';const active=state.active, draft=attachments;for(const f of selected){if(attachments.length>=3){notify('Максимум 3 файла');break}if(f.size>2*1024*1024){notify('Файл слишком большой: '+f.name);continue}try{let item;if(/^image\/(png|jpeg|webp|gif)$/.test(f.type))item={name:f.name,type:'image',data:await readData(f)};else if(f.type.startsWith('text/')||/\.(txt|md|csv|json|xml|html|css|js|py|log)$/i.test(f.name))item={name:f.name,type:'text',data:await f.text()};else{notify('Формат не поддерживается: '+f.name);continue}if(state.active!==active||attachments!==draft)break;attachments.push(item);renderChips()}catch{notify('Не удалось прочитать файл')}}};
function settings(){
    $('connection').textContent=availability();
    $('profile').textContent=profile?.name||'';
    $('settingsDialog').showModal();
    syncBack();
}
$('settings').onclick=()=>{sidebar(false);settings()};
$('config').onclick=settings;
$('title').ondblclick=()=>{if(chat())rename(chat())};
$('saveConfig').onclick=()=>$('settingsDialog').close();
$('clearHistory').onclick=()=>{
    if(!authenticated||!confirm('Удалить всю историю диалогов?'))return;
    stop();state.chats=[];state.active=null;clearDraft();persist();render();$('settingsDialog').close();
};
function availability(){
    if(maintenance)return 'Идут технические работы.';
    if(!authenticated)return 'Чтобы пользоваться моделями и сохранять историю диалогов, откройте OpenClaude через Telegram.';
    return available.length?'Запросы отправляются через сервер OpenClaude.':'Модели временно недоступны.';
}
function modeUI(){
    $('mode').textContent=available.length?'API':'—';
    $('hint').textContent=availability();
    modelSelect.disabled=!available.length;
    $('effort').disabled=!model()?.reasoning;
    $('attach').disabled=!model()?.images&&!model()?.files;
    $('send').disabled=!!task||!model();
    for(const b of document.querySelectorAll('[data-file]'))b.disabled=b.dataset.file==='text'?!model()?.files:!model()?.images;
}
function setBusy(v){$('stop').hidden=!v;$('send').disabled=v||!model();$('status').textContent=v?'Генерация ответа…':''}
function stop(){if(task){task.controller.abort();$('status').textContent='Остановка…'}}
function payloadMessage(m){const files=m.files||[];const text=m.text||'';if(!files.length)return {role:m.role,content:text};const parts=[{type:'text',text:text||'Прилагаю файлы.'}];for(const f of files){if(f.type==='text')parts.push({type:'document',text:'Файл '+f.name+':\n'+f.data});else if(f.type==='image')parts.push({type:'image_url',image_url:{url:f.data}})}return {role:m.role,content:parts}}
async function generate(c,m){
    const controller=new AbortController(), job={controller,msg:m};
    task=job;setBusy(true);m.pending=true;m.error=false;m.text='';render();
    try{
        const history=c.messages.slice(0,c.messages.indexOf(m)).filter(x=>!x.error&&!x.pending&&!x.stopped).map(payloadMessage);
        const res=await api('chat','POST',{model:m.model,messages:history,effort:m.effort},controller.signal);
        const reader=res.body.getReader(),decoder=new TextDecoder();
        let buffer='',finished=false;
        try{
            for(;;){
                const {done,value}=await reader.read();
                buffer+=decoder.decode(value,{stream:!done});
                const lines=buffer.split(/\n/);
                buffer=lines.pop()||'';
                for(const line of lines){
                    if(!line.startsWith('data:'))continue;
                    const data=JSON.parse(line.slice(5));
                    if(data.error)throw Error(data.error);
                    if(data.done)finished=true;
                    if(typeof data.delta==='string'){m.text+=data.delta;if(chat()===c)updateMessage(m)}
                }
                if(done)break;
            }
        }finally{await reader.cancel().catch(()=>{})}
        if(!finished)throw Error('Соединение прервано');
    }catch(e){
        if(controller.signal.aborted){if(!m.text)m.text='Генерация остановлена.';m.stopped=true}
        else{m.error=true;m.text+=(m.text?'\n\n':'')+(e.message||'Не удалось получить ответ');void refreshModels()}
    }finally{
        m.pending=false;c.updated=Date.now();persist();
        if(task===job){task=null;setBusy(false);if(voiceMode&&!m.error&&!m.stopped)speak(m.text)}
        if(chat()===c)render();
    }
}
function reply(c){
    const chosen=model();
    if(!chosen){notify(availability());return}
    const m={id:uid(),role:'assistant',model:chosen.id,modelName:chosen.name,effort:chosen.reasoning?state.effort:null,text:'',pending:true};
    c.messages.push(m);persist();generate(c,m);
}
function send(){
    if(task||!model()){if(!model())notify(availability());return}
    stopRecognition();
    const text=$('input').value.trim();
    if(!text&&!attachments.length)return;
    let c=chat();
    if(!c){
        c={id:uid(),title:(text||attachments[0].name).slice(0,70),project:state.project,updated:Date.now(),messages:[]};
        state.chats.push(c);state.active=c.id;
    }
    c.messages.push({id:uid(),role:'user',text,files:attachments});
    attachments=[];$('input').value='';renderChips();resize();reply(c);
}
function retry(c,m){
    if(task||m.pending||chat()!==c)return;
    const chosen=available.find(x=>x.id===m.model);
    if(!chosen){notify('Эта модель временно недоступна.');return}
    m.stopped=false;m.rating=0;generate(c,m);
}
$('send').onclick=send;$('stop').onclick=stop;
function dictate(auto=false){const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR||!('processLocally' in SR.prototype)){notify('Локальное распознавание речи недоступно');return}if(recognition){stopRecognition();return}cancelSpeech();const r=new SR();recognition=r;r.processLocally=true;r.lang='ru-RU';r.interimResults=false;r.onresult=e=>{if(recognition!==r)return;$('input').value+=($('input').value?' ':'')+e.results[0][0].transcript;resize();if(auto)send()};r.onerror=e=>{if(recognition===r)notify('Диктовка: '+e.error)};r.onend=()=>{if(recognition===r){recognition=null;$('mic').textContent='🎙'}};try{r.start();$('mic').textContent='■'}catch{recognition=null;notify('Не удалось запустить микрофон')}}
$('mic').onclick=()=>dictate();$('voice').onclick=()=>{if(task){notify('Дождитесь окончания генерации');return}if(voiceMode){voiceMode=false;stopRecognition();cancelSpeech();$('voice').classList.remove('selected');return}if(!(window.SpeechRecognition||window.webkitSpeechRecognition)){notify('Голосовой режим недоступен в этом браузере');return}voiceMode=true;$('voice').classList.add('selected');dictate(true)};
function projectList(){const l=$('projectList');l.replaceChildren();if(!state.projects.length)l.append(el('div','Проектов пока нет','empty'));for(const p of state.projects){const row=el('div',undefined,'projectrow');row.append(button(p.name,()=>{state.project=p.id;$('projectDialog').close();newChat()}),button('×',()=>{if(!confirm('Удалить проект? Чаты останутся в истории.'))return;state.projects=state.projects.filter(x=>x.id!==p.id);for(const c of state.chats)if(c.project===p.id)c.project=null;if(state.project===p.id)state.project=null;persist();projectList();renderHistory()}));l.append(row)}}
$('projects').onclick=()=>{projectList();$('projectDialog').showModal()};$('closeProject').onclick=()=>$('projectDialog').close();$('createProject').onclick=()=>{const name=$('projectName').value.trim();if(!name){notify('Введите название проекта');return}const p={id:uid(),name};state.projects.push(p);state.project=p.id;$('projectName').value='';$('projectDialog').close();newChat()};
const telegram=window.Telegram?.WebApp;
function syncBack(){
    if(!telegram?.BackButton)return;
    if(document.querySelector('dialog[open]')||$('side').classList.contains('open')||state.active)telegram.BackButton.show();
    else telegram.BackButton.hide();
}
function inset(){
    const safe=telegram?.safeAreaInset||{},content=telegram?.contentSafeAreaInset||{};
    for(const edge of ['top','right','bottom','left'])document.documentElement.style.setProperty('--oc-'+edge,
        Math.max(Number(safe[edge])||0,Number(content[edge])||0)+'px');
}
async function refreshModels(){
    if(!authenticated||refreshing)return;
    refreshing=true;
    try{
        const [next,info]=await Promise.all([api('models'),api('settings')]);
        const update=JSON.stringify(next)!==JSON.stringify(available)||info.maintenance!==maintenance;
        available=next;maintenance=info.maintenance;profile=info.profile;
        if(update){renderModels();if(!task&&!chat()?.messages.length)render()}
    }catch(e){
        if(e.status===401||e.status===403){authenticated=false;available=[];renderModels();render();notify(e.message)}
    }finally{refreshing=false}
}
async function init(){
    telegram?.ready();telegram?.expand();
    telegram?.onEvent('safeAreaChanged',inset);telegram?.onEvent('contentSafeAreaChanged',inset);
    telegram?.onEvent('viewportChanged',resize);
    telegram?.BackButton?.onClick(()=>{
        const dialog=document.querySelector('dialog[open]');
        if(dialog)dialog.close();
        else if($('side').classList.contains('open'))sidebar(false);
        else newChat();
        syncBack();
    });
    new MutationObserver(syncBack).observe($('side'),{attributes:true,attributeFilter:['class']});
    const dialogEvents=new MutationObserver(syncBack);
    for(const dialog of document.querySelectorAll('dialog'))dialogEvents.observe(dialog,{attributes:true,attributeFilter:['open']});
    $('fullscreen').hidden=!telegram?.isVersionAtLeast?.('8.0');
    $('fullscreen').onclick=()=>{try{if(telegram.isFullscreen)telegram.exitFullscreen();else telegram.requestFullscreen()}catch{notify('Полный экран недоступен')}};
    inset();renderModels();render();resize();
    try{
        if(telegram?.initData)await api('auth','POST',{initData:telegram.initData});
        else return;
        const result=await api('history');
        authenticated=true;revision=result.revision;
        if(result.state)state={...blank(),...result.state};
        for(const c of state.chats)for(const m of c.messages)if(m.pending){
            m.pending=false;m.stopped=true;m.text=m.text||'Генерация была прервана.';
        }
        await refreshModels();renderModels();render();
        window.setInterval(refreshModels,15000);
        document.addEventListener('visibilitychange',()=>{if(!document.hidden)void refreshModels()});
    }catch(e){notify(e.message)}
}
void init();
