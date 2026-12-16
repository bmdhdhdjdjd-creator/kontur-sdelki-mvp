"""Server-owned checks, encrypted property details and historical snapshots."""
import json
from datetime import date as Date, datetime, timezone
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Column, String, Table, Text

from .main import MAX_AGE_HOURS, RULES, Screening, evaluate
from .storage import metadata

profiles = Table('case_profiles', metadata, Column('case_id',String(36),primary_key=True),
                 Column('payload', Text, nullable=False))
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Property(StrictModel):
    address: Label = ''
    cadastral: Label = ''
    area: Label = ''
    price: Label = ''
    seller: Label = ''
    buyer: Label = ''
    representative: Label = ''
    recipient: Label = ''
    basis: Label = ''
    source: Label = ''
    comparables: Label = ''


class Milestone(StrictModel):
    date: Date
    kind: Required
    source: Required
    details: Label = ''
    document_id: Label = ''


class ProfileUpdate(StrictModel):
    revision: int = Field(strict=True, ge=0)
    profile: Property
    timeline: list[Milestone] = Field(max_length=200)


def fresh(answer, stage, instant):
    try:
        elapsed = (instant - datetime.fromisoformat(answer['date'])).total_seconds()
        return answer['phase'] == stage and 0 <= elapsed < MAX_AGE_HOURS * 3600
    except (TypeError, ValueError, KeyError):
        return False


def assessment_for(row, version):
    answers = json.loads(row['answers'])
    stage = row['stage']
    instant = datetime.now(timezone.utc)
    stale = [k for k, answer in answers.items() if RULES[k]['stage'] <= stage
             and answer['value'] != 'unknown' and not fresh(answer,stage,instant)]
    values = {k: a['value'] for k, a in answers.items() if RULES[k]['stage'] <= stage and k not in stale}
    result = evaluate(Screening(stage=stage, answers=values))
    # A stale or later-stage risk remains active, including on legacy cards.
    signals = [r for k,r in RULES.items() if answers.get(k,{}).get('value') == 'risk']
    signals.sort(key=lambda r:not r['critical'])
    if signals:
        result['outcome'] = 'pause' if signals[0]['critical'] else 'review'
    result.update(signals=signals, stale=stale, rules_version=version, source_mode='manual')
    return result


def snapshot(card):
    stage, a = card['stage'], card['assessment']
    rules = [r for r in RULES.values() if r['stage'] <= stage]
    critical = sum(r['critical'] for r in a['signals'])
    status = ('critical' if critical else 'review' if a['signals'] else 'stale' if a['stale']
              else 'complete' if not a['missing'] else 'progress' if a['checked'] else 'idle')
    if status=='complete' and card['decision'] and card['decision']['value']!='continue':
        status='review'
    return dict(stage=stage, status=status, checked=a['checked'], total=a['total'],
                mandatory=sum(not r.get('allow_na') for r in rules), critical=critical,
                tasks=len(set(a['missing']) | {r['id'] for r in a['signals']}),
                date=max((x['date'] for x in card['answers'].values() if x['phase']==stage), default=None),
                decision=card['decision'], revision=card['revision'], outcome=a['outcome'],
                signals=[r['id'] for r in a['signals']])


def stage_history(card, entries):
    history = []
    hold = False
    stages = []
    for stage in range(3):
        rules = [r for r in RULES.values() if r['stage'] <= stage]
        stages.append(dict(stage=stage, status='idle', checked=0, total=len(rules),
                           mandatory=sum(not r.get('allow_na') for r in rules),
                           critical=0,tasks=len(rules),date=None,decision=None))
    for event in entries:
        if event.get('action')=='decision':
            hold = event['detail']['value'] != 'continue'
        snap = event.get('snapshot')
        if snap:
            stages[snap['stage']] = snap
            history.append({**snap, 'date':event['at'], 'action':event['action']})
        elif event.get('action')=='decision':
            d=event['detail']
            history.append(dict(stage=d['stage'], decision=d, revision=event['revision'],date=event['at'],
                                action='decision',outcome=d['assessment']['outcome'],
                                signals=[r['id'] for r in d['assessment']['signals']]))
    stages[card['stage']]=snapshot(card)
    if hold and stages[card['stage']]['status']=='complete':
        stages[card['stage']]['status']='review'
        stages[card['stage']]['tasks']+=1
    return dict(history=history,stages=stages,hold=hold)


def validate_change(row, body, result, decision):
    answers = json.loads(row['answers'])
    if body.stage != row['stage']:
        if abs(body.stage-row['stage']) != 1 or body.answers:
            raise HTTPException(422,'Смените этап отдельно от сохранения отметок. Выберите соседний этап.')
        if body.stage > row['stage'] and (result['outcome']!='continue' or
                (decision and decision['value']!='continue')):
            raise HTTPException(422,'Завершите сверку и устраните сигналы и запреты специалиста.')
        if any(r['stage'] > body.stage for r in result['signals']):
            raise HTTPException(422,'Сначала разберите сигнал текущего этапа.')
        for answer in answers.values():
            answer['phase'] = -1
    for key,value in body.answers.items():
        if answers.get(key,{}).get('value')=='risk' and value!='risk':
            if value=='unknown' or len(body.resolution.strip()) < 10:
                raise HTTPException(422,'Сигнал нельзя снять без результата сверки и обоснования от 10 символов.')
    return answers
