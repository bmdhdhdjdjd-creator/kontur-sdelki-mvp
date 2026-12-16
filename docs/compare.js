const labels=['Кадастровый номер','Адрес','Площадь, м²','Продавец','Покупатель','Доля','Дата документа','Номер документа','Цена, ₽','Условия расчётов'];
function el(tag,text,cls){
  const e=document.createElement(tag);
  if(text!=null)e.textContent=text;
  if(cls)e.className=cls;
  return e;
}
function labeled(name,control){
  const label=el('label',name);
  label.append(control);
  return label;
}
function field(type,max){
  const input=el('input');
  input.type=type;
  input.required=true;
  if(type==='number'){input.min=1;input.max=max;input.value=1;}
  else input.maxLength=max;
  return input;
}
function display(f){
  const score=f.confidence==null?'':' · OCR строки '+f.confidence+'/100';
  return 'стр. '+f.page+(f.line?', строка '+f.line:'')+' · '+f.method+score;
}
function values(doc,label){
  return doc.analysis.fields.filter(f=>f.label===label);
}
function signature(fields){
  return JSON.stringify([...new Set(fields.map(f=>f.value.toLowerCase()))].sort());
}
export function compare(report,{api,run,openCase,ensureSaved,message}){
  const root=document.querySelector('#compare');
  const docs=report.documents;
  root.replaceChildren();
  if(!docs.length)return;
  root.append(el('h3',docs.length>1?'Сравнение документов':'Сверка реквизитов'));
  root.append(el('p','Тип определён предположительно. Балл OCR отражает качество чтения строки. Совпадение не подтверждает подлинность, расхождение может быть ошибкой распознавания. Для скачивания выберите файл в списке выше.'));
  const columns=el('div',null,'cmp-pair'), results=el('div');
  root.append(columns,results);
  const selectors=docs.slice(0,2).map((_,i)=>{
    const select=el('select');
    docs.forEach((doc,j)=>select.add(new Option((j+1)+'. '+doc.name,j)));
    select.selectedIndex=i;
    select.onchange=()=>{
      if(selectors[1-i]?.value===select.value)selectors[1-i].value=select.dataset.previous;
      draw();
    };
    return select;
  });
  function panel(doc,i){
    const card=el('section'),info=doc.analysis;
    card.append(labeled('Документ '+(i+1),selectors[i]),el('strong',info.kind));
    if(info.warnings.length)card.append(el('p',info.warnings.join(' ')));
    if(!info.pages)return card;
    const edit=el('details'),form=el('form'),choose=el('select');
    info.fields.forEach((f,n)=>choose.add(new Option(f.label+' · '+f.value,n)));
    for(const name of labels)choose.add(new Option('Добавить · '+name,name));
    const page=field('number',info.pages),value=field('text',240),reason=field('text',300);
    reason.minLength=5;
    const note=el('small');
    choose.onchange=()=>{
      const f=info.fields[choose.value];
      page.value=f?.page||1;
      value.value=f?.value||'';
      reason.value='';
      note.textContent=f?display(f):'Укажите страницу оригинала.';
    };
    choose.onchange();
    const submit=el('button','Сохранить исправление');
    form.append(labeled('Реквизит',choose),note,labeled('Страница',page),labeled('Значение',value),labeled('Основание исправления',reason),
      el('small','Потребуется повторная сверка отметок и решения.'),submit);
    form.onsubmit=run(async()=>{
      ensureSaved();
      const f=info.fields[choose.value];
      await api('/cases/'+report.id+'/documents/'+doc.id+'/corrections',{method:'POST',body:{
        revision:report.revision,label:f?.label||choose.value,index:f?Number(choose.value):null,
        page:Number(page.value),value:value.value,reason:reason.value
      }});
      await openCase(report.id);
      message('Исправление сохранено. Проверьте отметки повторно.');
    });
    edit.append(el('summary','Исправить реквизиты'),form);
    card.append(edit);
    if(info.history?.length){
      const history=el('details');
      history.append(el('summary','История исправлений · '+info.history.length));
      for(const item of info.history){
        history.append(el('p',item.label+' · '+(item.before?.value||'—')+' → '+item.value+' · стр. '+item.page+' · '+item.reason),
          el('small',new Date(item.at).toLocaleString('ru-RU')+' · версия '+item.revision));
      }
      card.append(history);
    }
    return card;
  }
  function draw(){
    const pair=selectors.map(s=>{s.dataset.previous=s.value;return docs[s.value];});
    columns.replaceChildren(...pair.map(panel));
    results.replaceChildren();
    if(pair.length===2&&pair[0].digest===pair[1].digest){
      results.append(el('p','Это копии одного файла. Выберите независимые документы.'));
      return;
    }
    for(const label of labels){
      const row=el('div',null,'cmp-row'), fields=pair.map(doc=>values(doc,label));
      const heading=el('div');
      heading.append(el('strong',label));
      row.append(heading);
      fields.forEach((list,i)=>{
        const box=el('div');
        box.append(el('small','Документ '+(i+1)));
        if(!list.length)box.append(el('span',pair[i].analysis.pages?'Не найдено':'Не распознано'));
        for(const f of list)box.append(el('span',f.value),el('small',display(f)));
        row.append(box);
      });
      if(pair.length===2&&fields.every(f=>f.length)){
        const equal=signature(fields[0])===signature(fields[1]);
        heading.append(el('small',equal?'Совпадает':'Различается',equal?'same':'diff'));
      }
      results.append(row);
    }
  }
  draw();
}
