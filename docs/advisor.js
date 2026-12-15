// Curated examples contain only public listing attributes. No seller names or contacts.
export const listings={
  mortgage:{
    title:'Проходчиков, 10к2 · 40 м²', price:'13,8 млн ₽',
    url:'https://realty.yandex.ru/offer/7512934104641176065/', source:'Яндекс Недвижимость',
    fact:'В описании продавец сообщил о залоге квартиры у банка.',
    check:'Запросите свежую выписку ЕГРН и письменную схему расчётов банка. Сопоставьте сроки снятия залога и перечисления денег.',
    flags:['burden']
  },
  fraction:{
    title:'Переулок Маяковского, 2 · ½ доли', price:'12 млн ₽',
    url:'https://move.ru/objects_print/pdf/prodaetsya_2-komnatnaya_kvartira_ploschadyu_409_kvm_moskva_per_mayakovskogo_2_9289538024/',source:'Move.ru',
    fact:'Предлагается половина права на квартиру площадью 40,9 м². В объявлении упоминаются два владельца и четыре зарегистрированных лица.',
    check:'Уточните предмет покупки, состав собственников и права проживания. Передайте документы о долях и порядке пользования юристу.',
    flags:['share','occupancy']
  },
  gift:{
    title:'Широкая, 13к1 · 33 м²',price:'13,8 млн ₽',
    url:'https://realty.yandex.ru/offer/7209995037761094546/',source:'Яндекс Недвижимость',
    fact:'В объявлении указаны один взрослый собственник, дарение и свободная продажа. Подтверждающих документов нет.',
    check:'Сопоставьте договор дарения, запись ЕГРН и данные продавца. Уточните историю переходов права. Само дарение не отмечено как нарушение.',
    flags:[]
  }
};

// Local nearest-neighbour classifier. Labels describe review workflows, not fraud probabilities.
const examples=[
  ['ownership','title basis'],['ownership','share occupancy'],['ownership','history basis share'],['ownership','share minors consent'],
  ['identity','authority contact'],['identity','identity matching'],['identity','coercion contact'],['identity','authority consent matching'],
  ['bank','burden'],['bank','burden registration'],['bank','burden method release'],
  ['disputes','dispute enforcement'],['disputes','bankruptcy dispute'],['disputes','enforcement bankruptcy registration'],
  ['payment','recipient lastchange'],['payment','price deposit'],['payment','method release'],['payment','deposit recipient method'],
  ['property','cadastre'],['property','cadastre title'],['property','cadastre matching']
].map(([topic,features])=>[topic,features.split(' ')]);
const workflows={
  ownership:'Сверьте цепочку переходов права и состав собственников. Уточните, кто может сохранить право пользования жильём.',
  identity:'Сверьте личность подписанта и его полномочия. Свяжитесь с собственником через независимый канал.',
  bank:'Сопоставьте обременения в ЕГРН с условиями банка и проектом договора.',
  disputes:'Запросите материалы споров и сведения об ограничениях. Передайте их юристу для оценки последствий.',
  payment:'Сопоставьте получателя, реквизиты, условия возврата аванса и порядок выдачи денег.',
  property:'Сверьте адрес, кадастровый номер и характеристики объекта в документах.'
};
export function recommend(result){
  const ids=new Set(result.signals.map(s=>s.id));
  const nearest=examples.map(([topic,features])=>({
    topic, score:features.filter(f=>ids.has(f)).length/Math.sqrt(features.length*Math.max(1,ids.size))
  })).filter(x=>x.score>0).sort((a,b)=>b.score-a.score).slice(0,3);
  const votes={};
  for(const {topic,score} of nearest)votes[topic]=(votes[topic]||0)+score*score;
  const winner=Object.keys(votes).sort((a,b)=>votes[b]-votes[a])[0];
  const type=result.outcome??result.type;
  const route=workflows[winner]||'';
  const critical=result.signals.find(s=>s.critical);
  const next=result.missing.slice(0,3).map(r=>r.label).filter(Boolean);
  const decision={pause:'Приостановить рассмотрение',review:'Назначить проверку юриста',
    incomplete:'Запросить документы',continue:'Передать специалисту для окончательной сверки'}[type];
  const reason=[critical?.action,route,next.length?'Не проверены следующие сведения — '+next.join(', ').toLowerCase()+'.':'',
    type==='continue'?'По введённым отметкам сигналов нет. Подлинность документов и реестровые данные автоматически не проверялись.':''];
  return {decision,reason:[...new Set(reason.filter(Boolean))].join(' '),topic:winner};
}
export function showAdvice(result, rules){
  const box=document.querySelector('#advisor');
  const missing=result.missing.map(r=>typeof r==='string'?rules.find(x=>x.id===r):r).filter(Boolean);
  const advice=recommend({...result,missing});
  box.replaceChildren();
  for(const [tag,text] of [['strong',advice.decision],['p',advice.reason],['small',advice.topic?
    'Маршрут подобран по сходству с учебными примерами. Итог по правилам проверяет специалист.':
    'Предварительная рекомендация по правилам. Решение принимает специалист.']]){
    const el=document.createElement(tag);el.textContent=text;box.append(el);
  }
}
