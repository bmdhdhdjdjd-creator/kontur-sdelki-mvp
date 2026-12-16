const $=s=>document.querySelector(s);
const make=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node};
function button(text,fn){const b=make('button',text);b.type='button';b.onclick=fn;return b}
const phases=['До подписания','До регистрации','До расчётов'];
const statuses={idle:'Не начат',progress:'В процессе',review:'Нужна проверка',stale:'Повторная сверка',critical:'Критический риск',complete:'Проверка завершена'};
const panes={overview:'Обзор',profile:'Квартира',owner:'Продавец',files:'Документы',legal:'Юридические риски',payment:'Расчёты',all:'Все проверки',why:'Сигналы и задачи',report:'Заключение',timeline:'История квартиры',audit:'История действий'};
const fields={address:'Адрес объекта',cadastral:'Кадастровый номер',area:'Площадь, м²',price:'Стоимость, ₽',basis:'Основание права',seller:'Продавец',buyer:'Покупатель',representative:'Представитель',recipient:'Получатель средств',comparables:'Цены аналогов, ₽ через запятую',source:'Источник подтверждения связей'};
const kinds=['Возникновение права','Переход права','Продажа','Наследование','Дарение','Изменение собственников','Обременение','Снятие обременения','Судебный спор','Текущая сделка'];
const roleTabs={seller:'owner',buyer:'profile',representative:'owner',recipient:'payment'};
const labels={case_created:'Карточка создана',created:'Карточка создана',profile_updated:'Сведения изменены',checks_updated:'Сохранена сверка',stage_changed:'Изменён этап',decision:'Решение специалиста',document_downloaded:'Скачан документ',document_uploaded:'Загружен документ',document_corrected:'Исправлено распознавание'};
const nav=[['home','Главная','M3 10 12 3 21 10V21H3Z M9 21V14H15V21'],['list','Мои сделки','M3 4H10L12 7H21V20H3Z'],['new','Новая проверка','M12 4V20M4 12H20'],['files','Документы','M5 3H14L19 8V21H5Z M14 3V8H19M9 12H15M9 16H15'],['timeline','История объектов','M3 12A9 9 0 1 0 5 6M3 3V8H8M12 7V12L15 15'],['why','Риски','M12 3L22 21H2ZM12 10V14M12 17V18'],['tasks','Задачи','M3 5L5 7L9 3M12 5H21M3 13L5 15L9 11M12 13H21M12 20H21'],['report','Заключения','M5 3H19V21H5ZM8 12L11 15L16 9'],['analytics','Аналитика','M4 19V12M12 19V4M20 19V9'],['sources','Источники','M3 4H21V11H3ZM3 14H21V21H3ZM6 7H8M6 17H8'],['audit','Журнал действий','M4 5H20M4 12H20M4 19H20'],['settings','Настройки','M3 7H8M13 7H21M3 17H14M19 17H21M8 4H13V10H8ZM14 14H19V20H14Z'],['help','Поддержка','M3 13V11A9 9 0 1 1 21 11V18H16V12H21M3 12H8V18H3Z']];
let selected='overview', active, dirty=false;
export const unsaved=()=>dirty;
export function resetDesk(){
  active=null;dirty=false;selected='overview';
  for(const id of ['metrics','stats','filters','compare','overview','profile','timeline','why','stage-info','seed','mobile-status'])$('#'+id).replaceChildren();
  $('#enrollment').reset();$('#enrollment').hidden=true;
  $('#resolution').value='';$('#rail-toggle').setAttribute('aria-expanded','false');$('.stage-bar').querySelectorAll('button').forEach((b,i)=>b.textContent=phases[i]);
  for(const selector of ['#analytics','#settings'])$(selector).hidden=true;
}
function jump(el){el.scrollIntoView({block:'start'})}
export function navigate(key){
  const filter=['owner','legal','payment'].includes(key);
  selected=key;
  $('#case-tabs').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.key===key));
  for(const n of $('#panes').children){
    n.hidden=!(n.id===key||n.classList.contains(key)||key==='report'&&n.matches('.review,.advisor')||n.matches('.checks')&&(filter||key==='all'||key==='profile'));
  }
  for(const el of document.querySelectorAll('#workspace-rules [data-group]'))el.hidden=key!=='all'&&el.dataset.group!==(key==='profile'?'property':key);
  if(key==='audit')$('.audit').open=true;
}
export function initDesk(message){
  const mini=button('',()=>navigate('report'));mini.id='mobile-status';$('#case-tabs').before(mini);
  $('#panes').append($('#files'),$('.advisor'),$('.review'),$('.audit'));
  for(const [key,name] of Object.entries(panes)){
    const b=button(name,()=>{message('');navigate(key)});b.dataset.key=key;$('#case-tabs').append(b);
  }
  const toggle=button('☰  Разделы кабинета',()=>toggle.setAttribute('aria-expanded',toggle.getAttribute('aria-expanded')!=='true'));
  toggle.id='rail-toggle';toggle.setAttribute('aria-controls','rail');toggle.setAttribute('aria-expanded','false');
  $('#rail').before(toggle);
  $('#rail').addEventListener('click',()=>toggle.setAttribute('aria-expanded','false'));
  for(const [key,name,d] of nav){
    const b=key==='help'?make('a',name):button(name,()=>{
      $('#settings').hidden=key!=='settings';$('#analytics').hidden=key!=='analytics';
      message('');if(key==='home')return jump($('#cabinet'));
      if(key==='list'){$('#case-history').open=true;return jump($('#case-history'))}
      if(key==='new'){$('#case-title').focus();return jump($('.case-controls'))}
      if(key==='sources'){$('.sources').open=true;return jump($('.sources'))}
      if(key==='settings'||key==='analytics')return jump($('#'+key));
      if($('#case-content').hidden){message('Выберите сделку или создайте карточку.');$('#case-list').focus();return}
      navigate(key==='tasks'?'why':key);jump($('#case-tabs'));
      if(key==='tasks')jump($('#task-list'));
    });
    if(key==='help'){b.href='https://t.me/KonturSdelkiHelpBot?start=site';b.target='_blank';b.rel='noopener noreferrer'}
    const icon=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS(icon.namespaceURI,'path');
    icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');path.setAttribute('d',d);icon.append(path);b.prepend(icon);$('#rail').append(b);
  }
}
function preview(c,i,move,names,date){
  const s=c.stages[i],info=$('#stage-info');
  for(const b of document.querySelectorAll('[data-phase]')){
    const j=+b.dataset.phase,item=c.stages[j];
    b.setAttribute('aria-pressed',i===j);
    b.replaceChildren(make('strong',(j+1)+' · '+phases[j]),make('small',statuses[item.status]+' · '+item.checked+'/'+item.total+(j===c.stage?' · текущий':'')));
    b.onclick=()=>preview(c,j,move,names,date);
  }
  info.replaceChildren(make('b',i===c.stage?'Текущий этап':'Просмотр · '+phases[i]),make('span',
    'Обязательных '+s.mandatory+' · Критических '+s.critical+' · Задач '+s.tasks+' · '+(s.date?date(s.date):'Нет сверок')+' · '+(names[s.decision?.value]||'Без решения')));
  if(i!==c.stage){
    info.append(make('small','Ниже открыта текущая карточка. Просмотр статистики этапа не меняет отметки.'));
    if(Math.abs(i-c.stage)===1)info.append(button('Перейти на этап «'+phases[i]+'»',move(i)));
    else info.append(make('small','Переход возможен только на соседний этап.'));
    info.append(button('К текущему этапу',()=>preview(c,c.stage,move,names,date)));
  }
}
function makeProfile(c,save,docs){
  const form=make('form'),timeline=$('#timeline'),profile=$('#profile');
  profile.replaceChildren(make('h2','Объект и участники'),make('p','Только вымышленные сведения. Сохранение изменений потребует повторной сверки.'),form);
  form.className='field-grid';
  for(const [key,label] of Object.entries(fields)){
    const wrap=make('label',label),input=make('input');
    input.name=key;input.maxLength=300;input.value=c.profile[key]||'';input.autocomplete='off';
    if(['area','price'].includes(key))input.pattern='[0-9]+([.,][0-9]{1,2})?';
    wrap.append(input);form.append(wrap);
  }
  form.append(make('button','Сохранить сведения','primary'));
  form.oninput=()=>{dirty=true;for(const control of add.elements)control.disabled=true};
  form.onsubmit=save(()=>({profile:Object.fromEntries(Array.from(form.elements).filter(e=>e.name).map(e=>[e.name,e.value])),timeline:c.timeline}));
  const events=make('div','', 'event-list'),add=make('form'),kind=make('select'),link=make('select');
  timeline.replaceChildren(make('h2','История квартиры'),events,make('h3','Подтверждённое событие'),add);
  add.className='field-grid';
  if(!c.timeline.length)events.append(make('p','Подтверждённые события не добавлены.'));
  for(const t of [...c.timeline].sort((a,b)=>a.date.localeCompare(b.date))){
    const row=make('details');row.append(make('summary',t.date+' · '+t.kind),make('p',t.source+' · '+t.details));
    const doc=docs.find(v=>v.id===t.document_id);
    if(doc)row.append(button(doc.name,()=>navigate('files')));
    events.append(row);
  }
  for(const k of kinds)kind.add(new Option(k,k));
  link.add(new Option('Без привязки',''));for(const doc of docs)link.add(new Option(doc.name,doc.id));
  for(const [key,label,node] of [['kind','Событие',kind],['date','Дата',make('input')],['source','Источник',make('input')],['details','Пояснение',make('input')],['document_id','Документ',link]]){
    const el=make('label',label);node.name=key;node.required=['source','date'].includes(key);
    if(key==='date')node.type='date';else if(node.tagName==='INPUT')node.maxLength=300;
    el.append(node);add.append(el);
  }
  add.append(make('button','Добавить событие','primary'));add.oninput=()=>{dirty=true;for(const control of form.elements)control.disabled=true};
  add.onsubmit=save(()=>({profile:c.profile,timeline:[...c.timeline,Object.fromEntries(Array.from(add.elements).filter(e=>e.name).map(e=>[e.name,e.value]))]}));
}
export function renderDesk(c,report,audit,groups,names,date,move,save){
  if(active!==c.id)selected='overview';
  active=c.id;dirty=false;
  const a=c.assessment,p=c.profile,overview=$('#overview'),why=$('#why');
  $('#revision').textContent='№ '+c.id+' · версия '+c.revision;
  preview(c,c.stage,move,names,date);
  makeProfile(c,save,report.documents);
  overview.replaceChildren(make('h2',p.address||'Адрес не заполнен'),make('p',[p.cadastral||'Нет кадастрового номера',p.area&&p.area+' м²',p.price&&p.price+' ₽'].filter(Boolean).join(' · ')),
    button('Сведения об объекте',()=>navigate('profile')),button('Начать сверку',()=>navigate('all')));
  const graph=make('div',null,'links');
  overview.append(make('h3','Подтверждённые связи'),graph);
  graph.append(button('Квартира',()=>navigate('profile')));
  if(p.source){
    for(const [k,key] of Object.entries(roleTabs))if(p[k])graph.append(button(fields[k]+' · '+p[k][0]+'…',()=>navigate(key)));
    overview.append(make('p','Основание · '+p.source));
  }else overview.append(make('p','Укажите подтверждающий источник для отображения участников.'));
  for(const event of c.timeline){
    graph.append(button(event.kind+' · '+event.date,()=>navigate('timeline')));
    const doc=report.documents.find(v=>v.id===event.document_id);if(doc)graph.append(button(doc.name,()=>navigate('files')));
  }
  overview.append(make('h3','Сопоставление цен'),make('p',report.expert.market||'Для сравнения укажите цену и хотя бы три сопоставимые цены в карточке квартиры.'));
  const rules=groups.flatMap(g=>g.rules);
  why.replaceChildren(make('h2','Почему вынесено такое заключение?'),make('p',names[a.outcome]+' · ручная сверка'));
  for(const r of a.signals){
    const answer=c.answers[r.id];
    why.append(make('h3',r.label+(r.critical?' · критический сигнал':' · сигнал')),
      make('p','Отметка специалиста · '+date(answer.date)+(a.stale.includes(r.id)?' · требует обновления':'')+' · '+(r.critical?'пауза':'дополнительная проверка')),
      make('p','Для сверки · '+r.source),make('p',r.action));
  }
  if(!a.signals.length)why.append(make('p','Нет отмеченных сигналов. Это не подтверждает безопасность сделки.'));
  for(const alert of report.expert.alerts)why.append(make('p','Предположение по документам · '+alert));
  const tasks=make('div');tasks.id='task-list';why.append(make('h3','Что ещё проверить'),tasks);
  for(const id of new Set([...a.signals.map(r=>r.id),...a.missing])){
    const r=rules.find(x=>x.id===id);if(!r)continue;
    tasks.append(button(r.label+' · '+r.source,()=>{navigate('all');jump($('#check-'+id).closest('article'))}));
  }
  if(!tasks.childElementCount)tasks.textContent='Незакрытых пунктов нет.';
  $('#mobile-status').textContent=phases[c.stage]+' · '+$('#outcome').textContent+' · '+a.checked+'/'+a.total;
  const result=$('.result');result.dataset.status=c.documentAlerts&&a.outcome==='continue'&&!c.decision?'review':a.outcome;
  result.querySelector('.extra')?.remove();
  const extra=make('div',null,'extra'),meter=make('progress');meter.max=a.total;meter.value=a.checked;meter.setAttribute('aria-label','Полнота ручной проверки');
  extra.append(meter,make('p','Сигналов '+a.signals.length+' · критических '+a.signals.filter(r=>r.critical).length),make('p','Повторная сверка · '+a.stale.length+' пунктов'),make('small','Ручные отметки действуют 24 часа. Реестры не подключены.'),button('Почему такой результат?',()=>navigate('why')),button('Заключение и экспорт',()=>navigate('report')));
  result.append(extra);
  $('#signals').hidden=true;
  const log=$('#audit-events');log.replaceChildren();
  for(const entry of report.draft_history||[]){
    const item=make('details');
    item.append(make('summary',date(entry.created_at)+' · Предположение ИИ · версия '+entry.revision),make('p',entry.text),make('small',entry.notice));
    log.append(item);
  }
  for(const event of [...audit.events].reverse()){
    const item=make('details'),d=event.detail;
    item.append(make('summary',date(event.at)+' · '+(labels[event.action]||event.action)),make('p','Версия '+event.revision+' · '+(names[event.snapshot?.outcome]||'Без новой оценки')));
    if(d.resolution||d.reason)item.append(make('p',d.resolution||d.reason));
    if(d.answers)for(const [k,v] of Object.entries(d.answers))item.append(make('p',(rules.find(r=>r.id===k)?.label||k)+' · '+({ok:'Подтверждено',risk:'Сигнал',unknown:'Не проверено',na:'Не применимо'})[v]));
    if(event.snapshot?.signals?.length)item.append(make('p','Сигналы · '+event.snapshot.signals.join(', ')));
    log.append(item);
  }
  navigate(selected);
}
