"""跨模块剧情条件的一致性及发布保护。"""
from copy import deepcopy

import pytest

from app import db, models as m
from .test_p0_workflow import story, data


def condition(name):
    return {'variable': name, 'op': '>=', 'value': 0}


def prepare(t):
    db.session.add(m.ProjectVariable(project_id=t.pid, name='gold', label='金币'))
    group = {'mode': 'or', 'items': [condition('trust'), condition('gold')]}
    db.session.get(m.ScriptContent, t.b).branch_condition = deepcopy(group)
    db.session.get(m.BranchPath, t.path).conditions = condition('trust')
    m.Ending.query.filter_by(project_id=t.pid).one().conditions = deepcopy(group['items'])
    a = m.Achievement.query.filter_by(project_id=t.pid).one()
    a.condition = {'type': 'variable', **condition('trust')}
    db.session.commit()
    return f'/project/variables/{t.pid}/{t.vid}'


def test_rename_updates_every_condition_and_deletion_preserves_other_rules(story, client):
    t = story
    path = prepare(t)
    assert client.put(path, headers=t.h, json={'name': 'heart'}).status_code == 200
    assert db.session.get(m.SceneLock, t.sid).conditions == condition('heart')
    assert db.session.get(m.BranchPath, t.path).conditions == condition('heart')
    line = db.session.get(m.ScriptContent, t.b)
    ending = m.Ending.query.filter_by(project_id=t.pid).one()
    assert line.branch_condition == {'mode': 'or', 'items': [condition('heart'), condition('gold')]}
    assert ending.conditions == [condition('heart'), condition('gold')]
    a = m.Achievement.query.filter_by(project_id=t.pid).one()
    assert a.condition == {'type': 'variable', **condition('heart')}
    blocked = client.delete(path, headers=t.h)
    assert blocked.status_code == 409 and a.title in blocked.get_json()['message']
    assert db.session.get(m.ProjectVariable, t.vid).name == 'heart'
    assert m.ContentEffect.query.filter_by(variable_id=t.vid).count() == 1
    assert db.session.get(m.SceneLock, t.sid).conditions == condition('heart')
    a.deleted_at = db.func.now()
    db.session.commit()
    assert client.delete(path, headers=t.h).status_code == 200
    assert db.session.get(m.SceneLock, t.sid) is None
    assert db.session.get(m.BranchPath, t.path).conditions is None
    assert db.session.get(m.ScriptContent, t.b).branch_condition == {
        'mode': 'or', 'items': [condition('gold')]}
    assert m.Ending.query.filter_by(project_id=t.pid).one().conditions == [condition('gold')]
    assert not m.ContentEffect.query.filter_by(variable_id=t.vid).count()
    rows = data(client, f'dialogues/{t.sid}', t.h)
    saved = client.put(f'/project/scenes/{t.sid}/script', headers=t.h, json={'dialogues': rows})
    assert saved.status_code == 200, saved.get_json()
    assert client.post(f'/project/releases/{t.pid}', headers=t.h).status_code == 201


@pytest.mark.parametrize('where', ['line', 'scene', 'branch', 'ending', 'achievement'])
def test_orphan_references_cannot_be_published(story, client, where):
    t = story
    row, column, condition_value = {
        'line': (db.session.get(m.ScriptContent, t.b), 'branch_condition', condition('missing')),
        'scene': (db.session.get(m.SceneLock, t.sid), 'conditions', condition('missing')),
        'branch': (db.session.get(m.BranchPath, t.path), 'conditions',
                   {'mode': 'and', 'items': [condition('trust'), condition('missing')]}),
        'ending': (m.Ending.query.one(), 'conditions', [condition('missing')]),
        'achievement': (m.Achievement.query.one(), 'condition', {'type': 'variable', **condition('missing')}),
    }[where]
    setattr(row, column, condition_value)
    db.session.commit()
    check = data(client, f'publish_check/{t.pid}', t.h)
    issues = [i for i in check['issues'] if i['code'] == 'UNKNOWN_VARIABLE']
    assert not check['ready'] and len(issues) == 1
    assert issues[0]['detail']['variables'] == ['missing']
    if where == 'line':
        assert issues[0]['detail']['content_id'] == t.b
        assert issues[0]['detail']['scene_id'] == t.sid
    for path in ('publish', 'releases'):
        response = client.post(f'/project/{path}/{t.pid}', headers=t.h,
                               json={'is_public': True, 'force': True})
        assert response.status_code == 409
        assert 'missing' in response.get_json()['message']
    assert not m.ProjectRelease.query.filter_by(project_id=t.pid).count()
    assert not db.session.get(m.Project, t.pid).is_public
