'use strict';
const $ = id => document.getElementById(id);
let state;
const show = value => $('message').textContent = value;
const json = value => JSON.stringify(value, null, 2);
const maybe = (form, fn) => $(form).onsubmit = event => {
    event.preventDefault();
    run(fn);
};
async function call(path, body) {
    const res = await fetch('/api/admin/' + path, body === undefined ? {} : {
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    const value = await res.json();
    if (!res.ok) throw Error(value.detail || 'Ошибка запроса');
    return value;
}
function option(text, value) {
    return new Option(text, value);
}
function modelTemplate(provider) {
    return {model:'',name:'',developer:'',description:'',provider,api_id:'',enabled:false,fallback:false,
        images:false,files:false,reasoning:false,stream:true,context:null,max_output:1024,
        tier:'unknown',basis:'',daily:null,monthly:null,rpm:null,tpm:null,in_price:0,out_price:0};
}
function fillProvider() {
    const p = state.providers.find(x=>x.id===$('provider').value);
    $('catalog').replaceChildren(option('Обнаруженные API ID',''));
    $('confirm').checked=false;
    $('destination').textContent=p?.base || 'Сначала сохраните HTTPS Base URL.';
    $('pid').value=p?.id || '';
    $('provider-config').value=json(p ? {name:p.name,base:p.base,adapter:p.adapter,list_path:p.list_path,verify_path:p.verify_path,auth:p.auth,enabled:!!p.enabled}
        : {name:'',base:'',adapter:'chat',list_path:'models',verify_path:'',auth:'bearer',enabled:false});
    $('route').replaceChildren(option('Добавить маршрут',''), ...state.models.filter(m=>m.provider===p?.id).map(m=>option(m.api_id,m.id)));
    $('model-config').value=json(modelTemplate(p?.id || ''));
    $('keys').replaceChildren();
    for (const k of state.keys.filter(k=>k.provider===p?.id)) {
        const row=document.createElement('div');
        row.textContent='ID '+k.id+' · ••••'+k.suffix+' · '+k.state+' ';
        const button=(label,fn)=>{
            const b=document.createElement('button');
            b.textContent=label;
            b.onclick=()=>run(fn);
            row.append(b);
        };
        button('Каталог', ()=>loadCatalog(k.id));
        button('Проверить',async()=>apply({op:'check_key',id:k.id}));
        if (!p.list_path) button('Подтвердить вручную',async()=>{
            if (confirm('Вы независимо подтвердили работоспособность ключа, доступ модели и условия тарифа?')) {
                await apply({op:'confirm_manual',id:k.id,attested:true});
            }
        });
        button('Удалить',async()=>{if(confirm('Удалить ключ?')) await apply({op:'delete_key',id:k.id});});
        $('keys').append(row);
    }
}
async function refresh() {
    let current=$('provider').value;
    state=await call('state');
    const selected=new URLSearchParams(location.search).get('provider');
    $('provider').replaceChildren(...state.providers.map(p=>option(p.name,p.id)));
    if (state.providers.some(p=>p.id===(current||selected))) $('provider').value=current||selected;
    fillProvider();
    const s=state.settings;
    $('settings').value=json({maintenance:s.maintenance==='1',paid_budget:Number(s.paid_budget||0),
        user_daily:Number(s.user_daily??50),user_monthly:Number(s.user_monthly??1000),user_rpm:Number(s.user_rpm??8),global_daily:Number(s.global_daily??1000),
        global_monthly:Number(s.global_monthly??10000),global_tpm:Number(s.global_tpm??2000000),user_tpm:Number(s.user_tpm??650000)});
}
async function loadCatalog(id) {
    const ids=await call('catalog/'+id);
    $('catalog').replaceChildren(option('Обнаруженные API ID',''),...ids.map(id=>option(id,id)));
}
$('use-catalog').onclick=()=>{
    const id=$('catalog').value;
    if(!id)return;
    $('route').value='';
    const config=modelTemplate($('provider').value);
    config.api_id=id;config.name=id;
    $('model-config').value=json(config);
    $('model-config').focus();
};
$('load-users').onclick=()=>run(async()=>{
    const rows=await call('users');
    $('users').textContent=rows.map(x=>x.id+' · запросов '+x.requests+(x.blocked*1000>Date.now()?' · заблокирован':'')).join('\n');
});
async function apply(body) {
    const response=await call('change',body);
    await refresh();
    if(response.key_id)await loadCatalog(response.key_id).catch(()=>{});
    show(response.result || 'Сохранено');
}
async function run(fn) {
    try {await fn();} catch (e) {show(e.message);}
}
$('provider').onchange=$('load').onclick=fillProvider;
$('new').onclick=()=>{$('provider').selectedIndex=-1;fillProvider();$('pid').focus();};
$('route').onchange=()=>{
    const r=state.models.find(m=>String(m.id)===$('route').value);
    const config=modelTemplate($('provider').value);
    if (r) for (const k of Object.keys(config)) config[k]=typeof config[k]==='boolean' ? !!r[k]:r[k];
    $('model-config').value=json(config);
};
maybe('provider-form',()=>apply({op:'provider',id:$('pid').value,config:JSON.parse($('provider-config').value)}));
maybe('route-form',()=>apply({op:'route',config:JSON.parse($('model-config').value)}));
maybe('settings-form',()=>apply({op:'settings',config:JSON.parse($('settings').value)}));
maybe('user-form',()=>apply({op:'user',config:JSON.parse($('user-config').value)}));
maybe('key-form',async()=>{
    const key=$('key').value;
    const headersText=$('headers').value;
    $('key').value='';$('headers').value='';
    const headers=headersText.trim()?JSON.parse(headersText):{};
    const provider=$('provider').value;
    await apply({op:'key',provider,key,headers,confirmed_base:state.providers.find(p=>p.id===provider)?.base,
        id:$('replace').value ? Number($('replace').value) : null});
    $('replace').value='';
});
run(async()=>{
    const token=new URLSearchParams(location.hash.slice(1)).get('ticket');
    if (token) {
        history.replaceState(null,'',location.pathname+location.search);
        await call('session',{ticket:token});
    }
    await refresh();
});
