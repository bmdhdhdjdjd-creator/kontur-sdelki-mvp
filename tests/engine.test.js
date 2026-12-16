import test from 'node:test';
import assert from 'node:assert/strict';
import {assess, decisionError} from '../docs/engine.js';

const rules = [{id:'title',stage:0,critical:true}, {id:'registration',stage:1,critical:false}];
test('previous-stage confirmations require a fresh check', () => {
  const result = assess(rules, {title:{value:'ok',date:new Date().toISOString(),phase:0},registration:{value:'ok',date:new Date().toISOString(),phase:1}}, 1);
  assert.equal(result.type, 'incomplete');
  assert.equal(result.checked, 1);
});
test('previous-stage risks remain visible until checked again', () => {
  const result = assess(rules, {title:{value:'risk',phase:0},registration:{value:'ok',date:new Date().toISOString(),phase:1}}, 1);
  assert.equal(result.type, 'pause');
  assert.equal(result.missing.length, 1);
});
test('current-stage confirmations allow continuation', () => {
  assert.equal(assess(rules, {title:{value:'ok',date:new Date().toISOString(),phase:1},registration:{value:'ok',date:new Date().toISOString(),phase:1}}, 1).type, 'continue');
});
test('continuation is blocked for critical signals even with justification',()=>{
  assert.ok(decisionError('continue','pause','Полномочия проверены юристом'));
});
test('all specialist decisions need a meaningful reason',()=>{
  assert.ok(decisionError('pause','pause','  '));
  assert.equal(decisionError('pause','pause','Запрошены документы о полномочиях'), '');
});

test('expired checks cannot give clearance, risks from later stages stay visible',()=>{
  const answers={title:{value:'ok',phase:0,date:new Date(Date.now()-86400000).toISOString()}};
  assert.equal(assess(rules,answers,0).type,'incomplete');
  answers.registration={value:'risk',phase:1};
  assert.equal(assess(rules,answers,0).type,'review');
});
