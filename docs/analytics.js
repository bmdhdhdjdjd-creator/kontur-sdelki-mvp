const phases=['До подписания','До регистрации','До расчётов'];
const icons=[
  'M3 5h7l2 3h9v12H3zM3 10h18',
  'M5 3h9l5 5v13H5ZM14 3v5h5M9 12h6m-6 4h4',
  'M12 3 2 20h20ZM12 9v4m0 3v.2',
  'M21 12a9 9 0 1 1-9-9M12 7v5l4 2M16 3l4 4m-4 0 4-4',
  'M19 13v8H4V3h11M9 11l3 3 9-9'
];
function node(tag,text){
  const el=document.createElement(tag);
  if(text!==undefined)el.textContent=text;
  return el;
}
function metric(label,value,index){
  const tile=node('div'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('aria-hidden','true');
  const path=document.createElementNS(svg.namespaceURI,'path');
  path.setAttribute('d',icons[index]);
  svg.append(path);
  tile.append(node('span',label),node('strong',value),svg);
  return tile;
}
function bars(title,rows){
  const chart=node('section');
  chart.append(node('h3',title));
  const max=rows.reduce((n,[,v])=>Math.max(n,v),0);
  if(!max)chart.append(node('p','Нет данных за выбранный период.'));
  else for(const [label,value] of rows){
    const line=node('div'),bar=node('progress');
    bar.max=max;
    bar.value=value;
    bar.setAttribute('aria-hidden','true');
    line.append(node('span',label),node('b',value),bar);
    chart.append(line);
  }
  return chart;
}

const calendar=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Moscow',year:'numeric',month:'2-digit',day:'2-digit'});
const day=iso=>calendar.format(new Date(iso));
const completed=c=>Boolean(c.decision)&&!c.assessment.missing.length&&!c.assessment.stale.length;
const signals=c=>c.assessment.signals;
const count=(items,condition)=>items.filter(condition).length;
const sum=(items,value)=>items.reduce((n,item)=>n+value(item),0);

export function dashboard(list,groups,names){
  const metrics=document.querySelector('#metrics');
  metrics.replaceChildren(
    metric('Всего сделок',list.length,0),
    metric('Документы к сверке',sum(list,c=>c.pending_documents),1),
    metric('Сигналы',sum(list,c=>signals(c).length),2),
    metric('Не завершены',count(list,c=>!completed(c)),3),
    metric('Заключения ИИ',sum(list,c=>c.draft_count||0),4)
  );
  const filters=document.querySelector('#filters'),stats=document.querySelector('#stats');
  const previous=Object.fromEntries(Array.from(filters.querySelectorAll('input,select'),e=>[e.name,e.value]));
  filters.replaceChildren();
  function field(name,title,options){
    const label=node('label',title);
    const input=node(options?'select':'input');
    input.name=name;
    if(options){
      input.append(new Option('Все',''));
      for(const [key,value] of options)input.append(new Option(value,key));
    }else input.type='date';
    input.value=previous[name]||'';
    input.addEventListener('change',render);
    label.append(input);
    filters.append(label);
    return input;
  }
  const start=field('from','Созданы с'),end=field('to','По дату');
  const stage=field('stage','Этап',Object.entries(phases));
  const category=field('group','Категория сигнала',groups.map(g=>[g.id,g.label]));
  const outcome=field('outcome','Предварительный результат',Object.entries(names));
  const clear=node('button','Сбросить фильтры');
  clear.type='button';
  clear.onclick=()=>{for(const el of [start,end,stage,category,outcome])el.value='';render()};
  filters.append(clear);
  stats.setAttribute('aria-live','polite');
  function render(){
    if(start.value&&end.value&&end.value<start.value){
      stats.replaceChildren(node('p','Начало периода должно быть не позднее окончания.'));
      return;
    }
    const ids=new Set(groups.find(g=>g.id===category.value)?.rules.map(r=>r.id));
    const selected=list.filter(c=>
      (!start.value||day(c.created_at)>=start.value)&&(!end.value||day(c.created_at)<=end.value)&&
      (!stage.value||String(c.stage)===stage.value)&&
      (!category.value||signals(c).some(s=>ids.has(s.id)))&&
      (!outcome.value||c.assessment.outcome===outcome.value));
    const done=selected.filter(completed);
    const minutes=done.length?sum(done,c=>Date.parse(c.decision.date)-Date.parse(c.created_at))/60000/done.length:null;
    const summary=node('dl');
    for(const [label,v] of [
      ['Сделок в выборке',selected.length],
      ['Начаты проверки',count(selected,c=>c.assessment.checked>0||signals(c).length)],
      ['Завершён этап',done.length],
      ['Есть сигналы',count(selected,c=>signals(c).length)],
      ['Есть критические',count(selected,c=>signals(c).some(r=>r.critical))],
      ['Не хватает данных',count(selected,c=>c.assessment.missing.length)],
      ['До решения в среднем',minutes===null?'—':minutes<1?'< 1 мин':Math.round(minutes).toLocaleString('ru-RU')+' мин']
    ]){
      const item=node('div');
      item.append(node('dt',label),node('dd',v));
      summary.append(item);
    }
    const freq=new Map(),months=new Map();
    for(const c of selected){
      const key=day(c.created_at).slice(0,7);
      months.set(key,(months.get(key)||0)+1);
      for(const r of signals(c))freq.set(r.label,(freq.get(r.label)||0)+1);
    }
    const charts=node('div');
    charts.className='stat-charts';
    charts.append(
      bars('Частые сигналы',[...freq].sort((a,b)=>b[1]-a[1]).slice(0,5)),
      bars('Сигналы по текущему этапу',phases.map((p,i)=>[p,sum(selected,c=>c.stage===i?signals(c).length:0)])),
      bars('Новые карточки по месяцам',[...months].sort().slice(-12)),
      bars('Предварительные результаты',Object.entries(names).map(([k,v])=>[v,count(selected,c=>c.assessment.outcome===k)]))
    );
    stats.replaceChildren(summary,charts,
      node('p','Вверху — все доступные сделки. Фильтры отбирают карточки по дате создания (Москва) и текущему состоянию. Учитываются все сигналы в выбранных сделках. Динамика охватывает до 12 месяцев с данными.'),
      node('p','Завершённым считаем этап с полным набором актуальных отметок и решением специалиста. Время считаем от создания карточки до этого решения. Документы к сверке — файлы в карточках без актуальной отметки о соответствии.'),
      node('p','Сигналы по правилам требуют проверки. Подтверждённые инциденты и случаи мошенничества не учитываются. Данные характеризуют только доступные карточки, не рынок Москвы.'));
  }
  render();
}
