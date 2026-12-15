import {openDraft} from './draft-store.js';
import {listings,showAdvice} from './advisor.js';
import {decorate,entry,confirmChange} from './controls.js?v=4';
import {assess, labels, outcomes, decisionError} from './engine.js';

const $ = selector => document.querySelector(selector);
const response = await fetch(new URL('./rules.json', import.meta.url)).catch(() => null);
if (!response?.ok) {
  $('#result-title').textContent = 'Правила не загрузились';
  $('#result-help').textContent = 'Обновите страницу и попробуйте ещё раз.';
  throw new Error('Rules unavailable');
}
const groups = await response.json();
const rules = groups.flatMap(group => group.rules);
const storageKey = 'kontur-demo-v1';
const phases = [
  ['До подписания', 'Сверьте объект, продавца, документы и договорённости.'],
  ['До регистрации', 'Повторите сверку и проверьте ограничения регистрационных действий.'],
  ['До расчётов', 'Подтвердите получателя денег и условия их перечисления.']
];
const decisions = {continue: 'Продолжить', review: 'Назначить проверку', pause: 'Поставить на паузу'};
const initial = () => ({answers: {}, stage: 0, journal: [], decisions: {}});
const now = () => new Date().toISOString();
const format = value => new Intl.DateTimeFormat('ru-RU',{dateStyle:'short',timeStyle:'short'}).format(new Date(value));
const addItem = (list, value) => {
  const item = document.createElement('li');
  item.textContent = value;
  list.append(item);
};

const samples=document.createElement('optgroup');
samples.label='По открытым объявлениям';
for(const [id,listing] of Object.entries(listings))samples.append(new Option(listing.title,id));
$('#scenario').append(samples);
let activeGroup = groups[0].id;
let state = initial();
let draft;
function unavailable(){
  $('.demo-note').textContent='Не удалось открыть или сохранить данные в этом браузере. Новые отметки доступны только до перезагрузки.';
}
try {
  draft=await openDraft(storageKey);
  const previous=draft.stored;
  if (previous && phases[previous.stage] && previous.answers && previous.decisions && Array.isArray(previous.journal)) {
    state = previous;
  }
} catch {
  unavailable();
}
state.number ??= 1;
state.archive ??= [];
if (state.listing)$('#scenario').value=state.listing;
const code = card => 'КС-' + String(card.number).padStart(3,'0');
function persist() {
  draft?.save(state).catch(unavailable);
}
function log(text, stage = state.stage) {
  state.journal.unshift({date: now(), stage, text});
  state.journal = state.journal.slice(0, 100);
  persist();
}
function selectValue(rule, value) {
  if (value === 'unknown') delete state.answers[rule.id];
  else state.answers[rule.id] = {value, date: now(), phase: state.stage};
  const affected = Object.keys(state.decisions).filter(stage => Number(stage) >= rule.stage);
  for (const stage of affected) delete state.decisions[stage];
  log(rule.label + ' — ' + labels[value] + (affected.length ? '. Решение требует обновления.' : ''));
  renderSummary();
}
function renderStage() {
  for (const button of document.querySelectorAll('[data-stage]')) {
    button.setAttribute('aria-pressed', Number(button.dataset.stage) === state.stage);
  }
  $('#stage-help').textContent = phases[state.stage][1];
  $('#total-count').textContent = rules.length + ' правила';
}
function renderGroups() {
  const container = $('#groups');
  if (!container.children.length) {
    for (const group of groups) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = group.label;
      button.dataset.group = group.id;
      button.onclick = () => { activeGroup = group.id; renderGroups(); renderRules(); };
      container.append(button);
    }
  }
  for (const button of container.children) {
    button.setAttribute('aria-pressed', button.dataset.group === activeGroup);
  }
}
function renderRules() {
  const container = $('#rules');
  container.replaceChildren();
  const group = groups.find(item => item.id === activeGroup);
  for (const rule of group.rules.filter(rule => rule.stage <= state.stage)) {
    const fragment = $('#rule-template').content.cloneNode(true);
    fragment.querySelector('h3').textContent = rule.label;
    fragment.querySelector('.source').textContent = rule.source;
    const select = fragment.querySelector('select');
    select.id = 'rule-' + rule.id;
    const label = fragment.querySelector('label');
    label.htmlFor = select.id;
    label.textContent = rule.label;
    const date = fragment.querySelector('.checked-at');
    for (const [key, text] of Object.entries(labels)) {
      if (key !== 'na' || rule.allow_na) select.add(new Option(text, key));
    }
    const refresh = () => {
      const answer = state.answers[rule.id];
      select.value = answer?.phase !== state.stage || (answer?.value === 'na' && !rule.allow_na) ? 'unknown' : answer?.value ?? 'unknown';
      select.dataset.value = select.value;
      date.textContent = answer ? (answer.phase !== state.stage ? 'Требуется повторная сверка. Предыдущая отметка: ' + labels[answer.value] + ' · ' : 'Отметка от ') + format(answer.date) : '';
    };
    refresh();
    select.onchange = () => { selectValue(rule, select.value); refresh(); };
    container.append(fragment);
    decorate(select,rule.label);
  }
}
function renderSummary() {
  const result = assess(rules, state.answers, state.stage);
  showAdvice(result,rules);
  $('#status').dataset.type = result.type;
  $('#result-title').textContent = outcomes[result.type][0];
  $('#result-help').textContent = outcomes[result.type][1];
  $('#progress').max = result.eligible.length;
  $('#progress').value = result.checked;
  $('#progress-label').textContent = result.checked + ' из ' + result.eligible.length;
  const list = $('#findings');
  list.replaceChildren();
  for (const rule of result.signals) addItem(list, rule.action);
  if (result.missing.length) addItem(list, 'Осталось проверить: ' + result.missing.length);
  const decision = state.decisions[state.stage];
  $('#decision').value = decision?.value ?? '';
  $('#decision-reason').value = decision?.reason ?? '';
  $('#decision').querySelector('[value="continue"]').disabled = result.type !== 'continue';
  $('#decision-state').textContent = decision ? decisions[decision.value] + ' · ' + format(decision.date) : '';
  $('#save').disabled = !$('#decision').value;
  $('#deal-title').textContent='Демонстрация · '+code(state);
  const journal=$('#journal-list');
  journal.replaceChildren();
  const cards=state.journal.length?[state,...state.archive]:state.archive;
  $('#journal-count').textContent='('+cards.length+')';
  $('#erase-history').hidden=!state.archive.length;
  if(!cards.length)journal.textContent='Здесь появятся карточки после первой отметки.';
  for(const card of cards){
    const outcome=assess(rules,card.answers,card.stage);
    const decision=card.decisions[card.stage];
    journal.append(entry(code(card)+' · '+(card.title||'Своя проверка'),
      decision?decisions[decision.value]:outcomes[outcome.type][0]));
  }
}
$('#erase-history').onclick=async()=>{
  if(!await confirmChange('Очистить архив?', 'Удалятся сохранённые в этом браузере карточки. Текущая проверка останется.', 'Очистить архив'))return;
  state.archive=[];persist();renderSummary();
};
document.querySelectorAll('a[href="#journal"]').forEach(link=>link.onclick=()=>{$('#journal').open=true;});
function render() {
  const listing=listings[state.listing];
  const note=$('#example-note');
  note.hidden=!listing;
  if(listing){
    const heading=document.createElement('strong');
    heading.textContent=listing.title+' · '+listing.price;
    const facts=document.createElement('p');
    facts.textContent=listing.fact+' '+listing.check;
    const link=document.createElement('a');
    link.href=listing.url;link.target='_blank';link.rel='noreferrer';
    link.textContent=listing.source+' ↗';
    note.replaceChildren(heading,facts,link,' · Учебный разбор. Доступность и цена могут измениться.');
  }
  renderStage();
  renderGroups();
  renderRules();
  renderSummary();
}
function loadScenario(id) {
  const {archive, ...previous}=state;
  const reviewed=previous.journal.length>0;
  state={...initial(),number:previous.number+Number(reviewed),
    archive:reviewed?[previous,...archive].slice(0,50):archive,
    title:id==='blank'?'Своя проверка':$('#scenario').selectedOptions[0].text};
  activeGroup = id === 'representative' ? 'owner' : id === 'payment' ? 'payment' : 'property';
  state.stage = id === 'payment' ? 2 : 0;
  if (Object.hasOwn(listings,id)) {
    state.listing=id;
    for(const key of listings[id].flags)state.answers[key]={value:'risk',phase:0,date:now()};
    log('Загружено объявление');
  } else if (id !== 'blank') {
    const date = now();
    for (const rule of rules.filter(rule => rule.stage <= state.stage)) {
      state.answers[rule.id] = {value: ['authority','minors','enforcement','lastchange'].includes(rule.id) ? 'na' : 'ok', date, phase: state.stage};
    }
    if (id === 'representative') state.answers.authority.value = 'risk';
    if (id === 'payment') {
      state.answers.recipient.value = 'risk';
      state.answers.lastchange.value = 'risk';
    }
    log('Загружены учебные отметки — ' + $('#scenario').selectedOptions[0].text);
  } else {
    persist();
  }
  render();
}
for (const button of document.querySelectorAll('[data-stage]')) {
  button.onclick = () => {
    const nextStage = Number(button.dataset.stage);
    if (nextStage !== state.stage) {
      for (const answer of Object.values(state.answers)) answer.phase = -1;
      state.decisions = {};
    }
    if (state.stage===nextStage) return;
    state.stage = nextStage;
    log('Переход на этап «'+phases[nextStage][0]+'»');
    render();
  };
}
$('#load').onclick = async () => {
  if (state.journal.length && !await confirmChange('Открыть другую карточку?', 'Текущая проверка сохранится в журнале сделок.', 'Открыть')) return;
  loadScenario($('#scenario').value);
};
$('#clear').onclick = () => {
  $('#scenario').value = 'blank';
  loadScenario('blank');
};
$('#decision').onchange = () => { $('#save').disabled = !$('#decision').value; };
$('#save').onclick = () => {
  const value = $('#decision').value;
  if (!Object.hasOwn(decisions, value)) return;
  const {type} = assess(rules, state.answers, state.stage);
  const reason = $('#decision-reason').value.trim();
  const error = decisionError(value, type, reason);
  if (error) { $('#decision-state').textContent = error; return; }
  state.decisions[state.stage] = {value, reason, outcome: type, date: now()};
  log('Решение специалиста — ' + decisions[value] + '. Обоснование: ' + reason + '. Заключение на момент решения: ' + outcomes[type][0]);
  renderSummary();
};
$('#export').onclick = () => {
  const result = assess(rules, state.answers, state.stage);
  const decision = state.decisions[state.stage];
  const lines = [
    'КОНТУР СДЕЛКИ · УЧЕБНОЕ ЗАКЛЮЧЕНИЕ '+code(state),
    'Этап: ' + phases[state.stage][0],
    'Сформировано: ' + format(now()),
    ...(state.listing?[state.title,listings[state.listing].url,listings[state.listing].fact,listings[state.listing].check]:[]),
    'Результат: ' + outcomes[result.type][0],
    'Проверки с отметками: ' + result.checked + ' из ' + result.eligible.length,
    'Решение специалиста: ' + (decision ? decisions[decision.value] + ' (' + format(decision.date) + ')' : 'не зафиксировано'),
    'Обоснование: ' + (decision?.reason ?? 'не указано'),
    '', 'ПРОВЕРКИ', ...result.eligible.map(rule => {
      const answer = state.answers[rule.id];
      return rule.label + ' — ' + labels[result.missing.includes(rule) ? 'unknown' : answer.value] +
        ' | Ожидаемый источник: ' + rule.source +
        (answer ? ' | Отметка от ' + format(answer.date) : '') +
        (answer?.value === 'risk' ? ' | Следующий шаг: ' + rule.action : '');
    })
  ];
  const url = URL.createObjectURL(new Blob(['\uFEFF', lines.join('\r\n')], {type:'text/plain;charset=utf-8'}));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'kontur-zaklyuchenie.txt';
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
};
const exampleId=new URLSearchParams(location.search).get('example');
if(Object.hasOwn(listings,exampleId)){
  $('#scenario').value=exampleId;
  history.replaceState(null,'',location.pathname+location.hash);
  if(!state.journal.length)loadScenario(exampleId);
  else {
    render();
    if(state.listing!==exampleId)$('#load').textContent='Открыть выбранный пример';
  }
} else render();
