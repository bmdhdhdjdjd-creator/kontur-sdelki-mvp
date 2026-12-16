export const labels = {
  unknown: 'Не проверено', ok: 'Подтверждено', risk: 'Есть сигнал', na: 'Не применимо'
};

export const outcomes = {
  incomplete: ['Недостаточно данных', 'Завершите применимые проверки текущего этапа.'],
  continue: ['Можно продолжить', 'По заполненным проверкам этого этапа сигналы не выявлены.'],
  review: ['Нужна проверка юриста', 'Разберите выявленные обстоятельства до следующего шага.'],
  pause: ['Рекомендуется пауза', 'Перед продолжением разберите критичные сигналы со специалистом.']
};

export function decisionError(value, outcome, reason) {
  if (!['continue','review','pause'].includes(value)) return 'Выберите решение.';
  if ((reason ?? '').trim().length < 10) return 'Укажите обоснование решения — не менее 10 символов.';
  if (value === 'continue' && outcome !== 'continue') return 'Устраните сигналы и завершите повторную сверку перед продолжением.';
  return '';
}

export function fresh(answer, stage, now = Date.now()) {
  if (answer?.phase !== stage) return false;
  if (!answer.date) return false;
  const elapsed = now - Date.parse(answer.date);
  return elapsed >= 0 && elapsed < 86400000;
}

export function assess(rules, answers, stage) {
  const eligible = rules.filter(rule => rule.stage <= stage);
  const signals = rules.filter(rule => answers[rule.id]?.value === 'risk')
    .sort((a, b) => Number(b.critical) - Number(a.critical));
  const missing = eligible.filter(rule => {
    const answer = answers[rule.id];
    if (!fresh(answer,stage)) return true;
    const value = answer?.value;
    return value !== 'ok' && value !== 'risk' && !(value === 'na' && rule.allow_na);
  });
  const type = signals.some(rule => rule.critical) ? 'pause'
    : signals.length ? 'review'
    : missing.length ? 'incomplete' : 'continue';
  return {type, eligible, missing, signals, checked: eligible.length - missing.length};
}

