import {compare} from './compare.js';
import {dashboard} from './analytics.js';
import {initDesk,resetDesk,unsaved,renderDesk,navigate} from './desk.js';
let latest,trail,challenge='';

import {decorate,entry,confirmChange} from './controls.js?v=4';
if (location.pathname.startsWith('/kontur-sdelki-mvp/')) location.replace('https://kontur-cabinet-production.up.railway.app/cabinet' + location.hash);
const $ = s => document.querySelector(s);
const names = {continue:'Можно продолжить', review:'Нужна проверка', pause:'Рекомендуется пауза', incomplete:'Недостаточно данных'};
const values = {unknown:'Не проверено',ok:'Подтверждено вручную',risk:'Есть сигнал',na:'Не применимо'};
let me, groups=[], current, pending={};
let busy=false;
function clearPrivateState(){
  current=null;pending={};latest=null;trail=null;challenge='';resetDesk();$('.extra')?.remove();$('#deals').replaceChildren();$('#deal-count').textContent='';$('#case-content').hidden=true;
  for(const id of ['current-title','revision','workspace-rules','outcome','completeness','signals','saved-decision','documents','audit-events','audit-valid','advisor','expert','model-draft'])$('#'+id).replaceChildren();
  $('#reason').value='';$('#document').value='';$('#case-list').replaceChildren(new Option('Выберите карточку',''));
}
function lockControls(){
  for(const control of document.querySelectorAll('button,input,select,textarea')){
    if(control.dataset.busyDisabled===undefined)control.dataset.busyDisabled=String(control.disabled);
    control.disabled=true;
  }
}
function unlockControls(){
  for(const control of document.querySelectorAll('[data-busy-disabled]')){control.disabled=control.dataset.busyDisabled==='true';delete control.dataset.busyDisabled;}
}
const message = text => { $('#message').textContent=text; };
const date = s => new Date(s).toLocaleString('ru-RU');
function element(tag, text, className) {const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;}
async function api(path, options={}) {
  const headers={...options.headers};
  if(me)headers['X-CSRF-Token']=me.csrf;
  if(options.body && !(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body);}
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(), path.includes('/draft?') ? 90000 : path.startsWith('/cases') ? 60000 : 15000);
  let r;
  try {
    r=await fetch('/api'+path,{...options,headers,signal:controller.signal});
  } catch {
    throw new Error('Нет ответа от сервера. Проверьте подключение и повторите попытку.');
  } finally {
    clearTimeout(timer);
  }
  if(!r.ok){
    if(r.status===401){me=null;clearPrivateState();$('#cabinet').hidden=true;$('#login-panel').hidden=false;$('#logout').hidden=true;}
    const body=await r.json().catch(()=>({}));
    throw new Error(typeof body.detail==='string'?body.detail:`Запрос не выполнен (${r.status}). Проверьте заполненные поля.`);
  }
  return options.binary?r.blob():r.json();
}
function run(fn){return async event=>{event?.preventDefault();if(busy)return;busy=true;document.body.setAttribute('aria-busy','true');message('');lockControls();try{await fn(event);}catch(e){message(e.message);}finally{busy=false;document.body.removeAttribute('aria-busy');unlockControls();}};}
async function listCases(selected=current?.id){
  const list=await api('/cases');dashboard(list,groups,names);$('#case-list').replaceChildren(new Option('Выберите карточку',''));
  for(const c of list)$('#case-list').add(new Option(c.title,c.id));
  $('#case-list').value=selected??'';
  $('#deal-count').textContent='('+list.length+')';
  const deals=$('#deals');
  deals.replaceChildren();
  if(!list.length)deals.textContent='Создайте первую карточку сделки.';
  for(const card of list){
    const row=entry(card.title,names[card.decision?.value??card.assessment.outcome]);
    const open=element('button','Открыть карточку');
    open.onclick=run(async()=>{
      ensureSaved();
      $('#case-list').value=card.id;
      await openCase(card.id);
      $('#case-content').scrollIntoView();
    });
    row.append(open);deals.append(row);
  }
}
initDesk(message);
async function enter(){
  const factor=await api('/factor');
  $('#enroll').hidden=factor.enabled;
  $('#enroll').previousElementSibling.hidden=factor.enabled;
  $('#settings h2').textContent=factor.enabled?'Второй фактор включён':'Настройки доступа';
  $('#factor').hidden=!factor.required;
  if(factor.required){
    me={csrf:factor.csrf};
    $('#login-panel').hidden=true;
    $('#factor-code').focus();
    return;
  }
  me=await api('/me');
  message('');
  $('#retry').hidden=true;
  clearPrivateState();
  const catalog=await api('/rules');groups=catalog.groups;$('#version').textContent='Правила · '+catalog.version.slice(0,12);
  $('#identity').textContent=(/^(mail|tel):/.test(me.username)?'Мой кабинет':me.username)+' · '+({admin:'Администратор',reviewer:'Специалист',analyst:'Аналитик'})[me.role];
  $('#push-settings').hidden=!(pushKey && /^(mail|tel):/.test(me.username));
  if(!$('#push-settings').hidden)refreshDevice().catch(()=>{});
  $('#login-panel').hidden=true;$('#cabinet').hidden=false;$('#logout').hidden=false;
  const sources=await api('/sources');$('#sources').replaceChildren();
  const status={connected:'Подключён',not_connected:'Не подключён',awaiting:'Ожидается согласование',unavailable:'Недоступен',manual:'Требуется ручная проверка',training:'Учебный источник'};
  for(const source of sources){
    const item=element('div',undefined,'source-card');
    item.append(element('strong',source.name),element('span',status[source.status]),element('p',source.purpose),
      element('p',source.detail),element('small','Обращение · '+(source.queried_at||'не было')+' / актуальность · '+(source.valid_at||'неизвестна')),
      element('p','Результат · '+(source.result||'нет данных')+' / ошибка · '+(source.error||'—')),element('small',source.basis));
    $('#sources').append(item);
  }
  await listCases();
}
async function openCase(id){
  const next=await api('/cases/'+id);
  $('#case-content').hidden=true;
  current=next;pending={};await extras();render();
}
function move(stage){return run(async()=>{
  ensureSaved();
  if(!await confirmChange('Изменить этап сделки?', 'Подтверждения потребуют повторной сверки. Незакрытые сигналы останутся в карточке.', 'Сменить этап'))return;
  current=await api('/cases/'+current.id,{method:'PUT',body:{revision:current.revision,stage,answers:{}}});
  await extras();render();
})}
function saveProfile(build){return run(async()=>{
  if(Object.keys(pending).length)throw new Error('Сначала сохраните отметки.');
  current=await api('/cases/'+current.id+'/profile',{method:'PUT',body:{revision:current.revision,...build()}});
  await extras();render();message('Изменения сохранены. Повторите сверку.');
})}
function render(){
  $('#case-history').open=false;$('#case-content').hidden=false;$('#current-title').textContent=current.title;$('#revision').textContent='Версия карточки '+current.revision;
  const container=$('#workspace-rules');container.replaceChildren();
  for(const group of groups){
    const rules=group.rules.filter(r=>r.stage<=current.stage);if(!rules.length)continue;
    const heading=element('h3',group.label,'group-title');heading.dataset.group=group.id;container.append(heading);
    for(const rule of rules){
      const answer=current.answers[rule.id],stale=answer && (answer.phase!==current.stage||current.assessment.stale.includes(rule.id));
      const article=element('article',undefined,'rule'+(stale?' stale':''));const body=element('div');
      const title=element('label',rule.label);title.htmlFor='check-'+rule.id;
      body.append(title,element('p','Ожидаемый источник: '+rule.source,'source'));
      if(answer)body.append(element('p',(stale?'Нужна повторная сверка. Предыдущая отметка: ':'Ручная отметка: ')+values[answer.value]+' · '+date(answer.date),'checked-at'));
      const select=element('select');select.id='check-'+rule.id;
      for(const [value,label]of Object.entries(values)){if(value!=='na'||rule.allow_na)select.add(new Option(label,value));}
      select.value=stale?'unknown':answer?.value??'unknown';
      select.onchange=()=>{pending[rule.id]=select.value;$('#resolve').hidden=!Object.keys(pending).some(k=>current.answers[k]?.value==='risk'&&pending[k]!=='risk');$('#generation').hidden=true;$('#model-draft').replaceChildren();$('#expert').replaceChildren();$('#advisor').textContent='Сохраните отметки для обновления рекомендации.';$('#pending').textContent='Несохранённых отметок: '+Object.keys(pending).length;};
      article.dataset.group=group.id;article.append(body,select);container.append(article);decorate(select,rule.label);
    }
  }
  $('#pending').textContent='Нет несохранённых изменений';

  $('#outcome').textContent=names[current.assessment.outcome];$('#completeness').textContent=`Подтверждено на этом этапе: ${current.assessment.checked} из ${current.assessment.total}`;
  $('#signals').replaceChildren();for(const rule of current.assessment.signals)$('#signals').append(element('li',rule.action));
  if(current.documentAlerts&&current.assessment.outcome==='continue'&&!current.decision){
    $('#outcome').textContent='Требуется разбор документов';
  }
  const d=current.decision;$('#saved-decision').textContent=d?`${names[d.value]} · ${d.actor} · ${date(d.date)}. ${d.reason}`:'Решение ещё не зафиксировано.';
  for(const control of $('#decision-form').elements){control.disabled=me.role==='analyst';delete control.dataset.busyDisabled;}
  $('#workspace-decision').querySelector('[value="continue"]').disabled=current.assessment.outcome!=='continue';
  $('#workspace-decision').value=current.assessment.outcome==='continue'&&!current.documentAlerts?'continue':'review';
  $('#reason').value='';
  $('#resolution').value='';$('#resolve').hidden=true;
  renderDesk(current,latest,trail,groups,names,date,move,saveProfile);
  if(current.hold)$('#saved-decision').append(' Действует ограничение специалиста. Требуется новое решение.');
  if(busy)lockControls();
}
const sections={inventory:'Распознанные документы',evidence:'Реквизиты',alerts:'Что требует внимания',actions:'План проверки'};
function expertView(info){
  $('#advisor').textContent='';
  const box=$('#expert');
  current.documentAlerts=info.alerts.length>0;
  box.replaceChildren(element('strong',info.headline),element('p',info.summary));
  for(const [key,label] of Object.entries(sections)){
    if(!info[key].length)continue;
    const block=element('details');
    block.open=key==='alerts'||key==='actions';
    block.append(element('summary',label+' · '+info[key].length));
    for(const line of info[key])block.append(element('p',line));
    box.append(block);
  }
  box.append(element('small',info.notice));
}
function showDraft(draft){
  const box=$('#model-draft');
  box.replaceChildren();
  $('#generate').hidden=Boolean(draft);
  if(draft)box.append(element('strong','Предположение · '+draft.model),element('p',draft.text),element('small',draft.notice));
}
$('#generate').onclick=run(async()=>{
  ensureSaved();
  const box=$('#model-draft');
  box.textContent='Модель готовит заключение. Это может занять около минуты.';
  try{
    await api(`/cases/${current.id}/draft?revision=${current.revision}`,{method:'POST'});
    await openCase(current.id);
  }catch(e){box.textContent=e.message;}
});
async function extras(){
  $('#generation').hidden=true;
  $('#model-draft').replaceChildren();
  $('#expert').replaceChildren();
  const [report,audit]=await Promise.all([api(`/cases/${current.id}/report`),api(`/cases/${current.id}/audit`),listCases()]);
  if(report.revision!==current.revision)throw new Error('Карточка изменилась. Нажмите «Обновить».');
  latest=report;trail=audit;
  const docs=report.documents;
  compare(report,{api,run,openCase,ensureSaved,message});
  expertView(report.expert);
  $('#generation').hidden=!report.generation_available&&!report.draft;
  showDraft(report.draft);
  $('#documents').replaceChildren();
  for(const doc of docs){const li=element('li'),b=element('button',`${doc.name} · ${Math.ceil(doc.size/1024)} КБ`);b.onclick=run(async()=>{ensureSaved();download(await api(`/cases/${current.id}/documents/${doc.id}`,{binary:true}),doc.name);await openCase(current.id);});li.append(b);$('#documents').append(li);}
  $('#audit-valid').textContent=audit.valid?'Целостность цепочки событий подтверждена.':'Нарушена целостность журнала — требуется расследование.';
  const events=$('#audit-events');
  events.replaceChildren();
  for(const event of audit.events.slice().reverse()){
    if(event.action!=='decision')continue;
    const detail=event.detail;
    events.append(element('p',names[detail.value]+' · '+detail.reason));
  }
  if (!events.childElementCount)events.textContent='Решений пока нет.';
  if(busy)lockControls();
}
function download(blob,name){const url=URL.createObjectURL(blob),a=element('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
function ensureSaved(){if(unsaved())throw new Error('Сначала сохраните изменения сведений об объекте.');if(Object.keys(pending).length)throw new Error('Сначала сохраните изменённые отметки.');}
$('#factor').onsubmit=run(async()=>{
  const code=$('#factor-code').value;$('#factor-code').value='';
  await api('/factor/verify',{method:'POST',body:{code}});await enter();
});
$('#cancel-factor').onclick=run(async()=>{await api('/logout',{method:'POST'});location.reload()});
$('#enroll').onclick=run(async()=>{
  const data=await api('/factor/enroll',{method:'POST'});
  challenge=data.challenge;$('#seed').textContent=data.secret;$('#enrollment').hidden=false;
});
$('#enrollment').onsubmit=run(async()=>{
  await api('/factor/verify',{method:'POST',body:{challenge,code:$('#enrollment input').value}});
  challenge='';$('#seed').textContent='';$('#enrollment').reset();$('#enrollment').hidden=true;$('#enroll').hidden=true;
  $('#settings h2').textContent='Второй фактор включён';
});
for(const fmt of ['pdf','docx'])$('#'+fmt).onclick=run(async()=>{
  ensureSaved();
  download(await api('/cases/'+current.id+'/export/'+fmt+'?revision='+current.revision,{binary:true}),'kontur.'+fmt);
});
$('#login-form').onsubmit=run(async()=>{me=await api('/login',{method:'POST',body:{username:$('#username').value,password:$('#password').value}});$('#password').value='';await enter();});
$('#logout').onclick=run(async()=>{await api('/logout',{method:'POST'});clearPrivateState();history.replaceState(null,'','/cabinet');location.reload();});
$('#new-case').onsubmit=run(async()=>{ensureSaved();const c=await api('/cases',{method:'POST',body:{title:$('#case-title').value}});$('#case-title').value='';await openCase(c.id);$('#case-content').scrollIntoView();});
$('#case-list').onchange=run(async()=>{try{ensureSaved()}catch(e){$('#case-list').value=current?.id||'';throw e}if($('#case-list').value)await openCase($('#case-list').value);else $('#case-content').hidden=true;});
$('#refresh').onclick=run(async()=>{if((unsaved()||Object.keys(pending).length)&&!await confirmChange('Обновить карточку?', 'Несохранённые отметки будут потеряны. Загрузить сохранённую версию?', 'Обновить'))return;if(current)await openCase(current.id);else await listCases();});
$('#save-checks').onclick=run(async()=>{if(unsaved())throw new Error('Сначала сохраните профиль.');if(!Object.keys(pending).length)return;current=await api('/cases/'+current.id,{method:'PUT',body:{revision:current.revision,stage:current.stage,answers:pending,resolution:$('#resolution').value}});pending={};await extras();render();message('Отметки сохранены на сервере.');});
$('#decision-form').onsubmit=run(async()=>{ensureSaved();if(current.documentAlerts&&$('#workspace-decision').value==='continue'&&!await confirmChange('Остались замечания к документам','Подтвердите, что сверили оригиналы и объяснили расхождения в обосновании.','Зафиксировать'))return;current=await api(`/cases/${current.id}/decision`,{method:'POST',body:{revision:current.revision,value:$('#workspace-decision').value,reason:$('#reason').value}});await extras();render();});
$('#upload-form').onsubmit=run(async()=>{ensureSaved();const data=new FormData();message('Распознаём документ и сверяем реквизиты…');data.append('file',$('#document').files[0]);await api(`/cases/${current.id}/documents`,{method:'POST',body:data});$('#document').value='';await openCase(current.id);message('Документ сохранён. Результаты в разборе сделки.');$('#files').scrollIntoView({block:'start'});});
$('#report').onclick=run(async()=>{ensureSaved();const report=await api(`/cases/${current.id}/report`);download(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}),'kontur-report.json');});
$('#report-text').onclick=run(async()=>{
  ensureSaved();const report=await api(`/cases/${current.id}/report`);
  const phases=['До подписания','До регистрации','До расчётов'];
  const lines=['КОНТУР СДЕЛКИ — ПРЕДВАРИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ',report.title,'Карточка: '+report.id,
    'Дата: '+date(report.generated_at),'Этап: '+phases[report.stage],'По ручным отметкам: '+names[report.assessment.outcome],
    'Подтверждено: '+report.assessment.checked+' из '+report.assessment.total,'Версия правил: '+report.assessment.rules_version,
    '',report.notice,'','РЕШЕНИЕ СПЕЦИАЛИСТА',report.decision?`${names[report.decision.value]} · ${report.decision.actor} · ${date(report.decision.date)}\n${report.decision.reason}`:'Не зафиксировано',
    ''];
  const profile=report.profile;
  lines.push('ОБЪЕКТ',profile.address||'Адрес не указан',profile.cadastral||'Нет кадастрового номера','Площадь, м² · '+(profile.area||'—'),'Стоимость, ₽ · '+(profile.price||'—'),'Основание · '+(profile.basis||'—'),'Критические сигналы · '+(report.assessment.signals.filter(r=>r.critical).map(r=>r.label).join(', ')||'не отмечены'));
  if(report.draft)lines.push('ЗАКЛЮЧЕНИЕ ИИ · '+report.draft.model,report.draft.text,report.draft.notice);
  lines.push('','РАЗБОР СДЕЛКИ',report.expert.headline,report.expert.summary);
  for(const [key,label] of Object.entries(sections))if(report.expert[key].length)lines.push('',label,...report.expert[key]);
  lines.push(report.expert.notice);
  lines.push('','ПРОВЕРКИ');
  for(const rule of groups.flatMap(g=>g.rules).filter(r=>r.stage<=report.stage)){
    const a=report.answers[rule.id];lines.push(rule.label+' — '+(report.assessment.missing.includes(rule.id)?'Требуется сверка':values[a?.value]),'Ожидаемый источник: '+rule.source);
    if(a)lines.push('Последняя ручная отметка: '+values[a.value]+' · '+date(a.date)+' · '+a.actor);
    if(a?.value==='risk')lines.push('Действие: '+rule.action);
  }
  lines.push('','ДОКУМЕНТЫ');for(const d of report.documents)lines.push(d.name+' | SHA-256: '+d.digest);
  lines.push('','ДОСТУПНОСТЬ ИСТОЧНИКОВ',...report.sources.map(s=>s.name+' — '+s.detail),'',
    'Целостность журнала: '+(report.audit.valid?'подтверждена':'НАРУШЕНА'),'Хеш журнала: '+report.audit.head);
  download(new Blob(['\uFEFF',lines.join('\r\n')],{type:'text/plain;charset=utf-8'}),'kontur-zaklyuchenie.txt');
});
window.addEventListener('beforeunload',event=>{if(unsaved()||Object.keys(pending).length){event.preventDefault();event.returnValue='';}});
function mode(name){
  message('');
  const emailMode=['login','register'].includes(name);
  $('#methods').hidden=$('#tabs').hidden=!emailMode||!registration;
  $('#other').hidden=emailMode||name==='verify';
  for(const id of ['login','register','verify','phone','sms','push'])$('#'+id+'-form').hidden=id!==name;
  $('#signin').setAttribute('aria-pressed',name==='login');
  $('#signup').setAttribute('aria-pressed',name!=='login');
  $('#title').textContent={login:registration?'Вход и регистрация':'Вход в кабинет',register:'Вход и регистрация',verify:'Проверьте почту',phone:'Вход по телефону',sms:'Проверьте SMS',push:'Вход по push-коду'}[name];
  $('#otp').value='';$('#password').value='';$('#new-password').value='';
}
$('#signin').onclick=()=>mode('login');
$('#signup').onclick=$('#change').onclick=()=>mode('register');
let timer;
$('#register-form').onsubmit=$('#resend').onclick=run(async()=>{

  const email=$('#email').value.trim();
  await api('/register/send',{method:'POST',body:{email}});
  mode('verify');
  $('#destination').textContent='Код для '+email+' действует 5 минут. Если аккаунт уже есть, выберите «Вход».';
  const until=Date.now()+60000;
  clearInterval(timer);
  $('#resend').disabled=true;delete $('#resend').dataset.busyDisabled;
  timer=setInterval(()=>{
    const left=Math.ceil((until-Date.now())/1000);
    $('#resend').textContent=left>0?'Повторить через '+left+' с':'Отправить ещё раз';
    if(left<=0){clearInterval(timer);$('#resend').disabled=false;delete $('#resend').dataset.busyDisabled;}
  },500);
});
$('#verify-form').onsubmit=run(async()=>{
  const email=$('#email').value.trim(),password=$('#new-password').value;

  await api('/register/confirm',{method:'POST',body:{email,password,code:$('#otp').value}});
  mode('login');$('#username').value=email;
  me=await api('/login',{method:'POST',body:{username:email,password}});
  await enter();
});
let registration=false;
const query=new URLSearchParams(location.search);
const flow=query.get('flow'), verifier=query.get('neon_auth_session_verifier');
if(location.search)history.replaceState(null,'',location.pathname);
for(const provider of ['google','apple']){
  $('#'+provider).onclick=run(async()=>{

    const result=await api('/social/start/'+provider,{method:'POST'});
    location.assign(result.url);
  });
}
$('#phone-start').onclick=()=>mode('phone');
$('#other').onclick=()=>mode('login');
let destination, channel='phone', pushKey;
function deviceState(enrolled){
  $('#device-info').textContent=enrolled?
    'Устройство привязано. Новая привязка заменит предыдущую.':
    'Привяжите личный телефон или компьютер. На iPhone откройте приложение с экрана «Домой».';
  $('#revoke-push').hidden=!enrolled;
}
async function refreshDevice(){
  deviceState(false);
  const result=await api('/push/device');
  deviceState(result.enrolled);
}
$('#enroll-push').onclick=run(async()=>{
  if(!('PushManager' in window) || !('serviceWorker' in navigator) || !('Notification' in window))
    throw new Error('Откройте приложение с домашнего экрана или используйте браузер с поддержкой уведомлений.');
  if(Notification.permission!=='granted' && await Notification.requestPermission()!=='granted')
    throw new Error('Разрешите уведомления в настройках устройства.');
  await navigator.serviceWorker.register('./sw.js');
  const worker=await navigator.serviceWorker.ready;
  const key=Uint8Array.from(atob(pushKey.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0));
  let sub;
  try{
    sub=await worker.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
  }catch{
    throw new Error('Браузер не смог подключить уведомления. Проверьте разрешения и подключение к сети.');
  }
  await api('/push/device',{method:'POST',body:sub.toJSON()});
  deviceState(true);
  message('Теперь коды будут приходить на это устройство.');
});
$('#revoke-push').onclick=run(async()=>{
  if(!await confirmChange('Отключить уведомления?', 'Для следующего входа понадобится другой способ.', 'Отключить'))return;
  await api('/push/device',{method:'DELETE'});
  deviceState(false);
  message('Уведомления отключены.');
});
$('#push-start').onclick=()=>{
  mode('push');
  if($('#username').value.includes('@'))$('#push-email').value=$('#username').value;
  $('#push-email').focus();
};
$('#phone-form').onsubmit=$('#push-form').onsubmit=run(async event=>{
  const email=event.target.id==='push-form';
  destination=email?{email:$('#push-email').value.trim()}:{phone:$('#phone').value.replace(/[^+0-9]/g,'')};
  channel=email||event.submitter?.value==='push'?'push':'phone';
  await api('/'+channel+'/send',{method:'POST',body:destination});
  $('#sms').value='';
  mode('sms');
  $('#code-hint').hidden=channel!=='push';
  $('#title').textContent=channel==='push'?'Проверьте уведомления':'Проверьте SMS';
  document.querySelector('label[for=sms]').textContent=channel==='push'?'Код с привязанного устройства':'Код из SMS';
});
$('#sms-form').onsubmit=run(async()=>{
  me=await api('/'+channel+'/confirm',{method:'POST',body:{...destination,code:$('#sms').value}});
  $('#sms').value='';
  await enter();
});
mode('login');

$('#login-panel').inert=true;
try{
  const features=await api('/features');
  registration=features.registration;
  pushKey=features.pushKey;
  $('#request-push').hidden=!pushKey;
  $('#push-start').hidden=!pushKey;
  const missing=[];
  for(const [id,key,label] of [['phone-start','phone','Телефон'],['google','google','Google'],['apple','apple','Apple']]){
    $('#'+id).disabled=!features.providers?.[key];
    if($('#'+id).disabled)missing.push(label);
  }
  $('#availability').textContent=missing.length?'Пока недоступно · '+missing.join(', '):'';
  mode(registration&&location.hash==='#register'?'register':'login');

  if(query.has('error') || (flow&&!verifier))throw new Error('Вход отменён. Выберите способ входа ещё раз.');
  if(flow&&verifier)me=await api('/social/finish',{method:'POST',body:{flow,verifier}});
  await enter();
}catch(e){
  const guest=e.message==='Войдите в кабинет.';
  message(guest ? '' : e.message);
  $('#retry').hidden=guest;
}
finally{$('#login-panel').inert=false;}
