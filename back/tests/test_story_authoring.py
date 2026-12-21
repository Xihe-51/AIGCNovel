"""续写输入、上下文长度、生成缓存。替换推理及缓存传输，保留真实 HTTP、编排与记录写入。"""
from types import SimpleNamespace

import pytest

from app import db
from app.ai import memory, story, services
from app.models import AIGeneration, Character, ProjectTerm, Scene, ScriptContent


@pytest.fixture
def writing(app, client, monkeypatch, make_user, make_project, bearer):
    owner = make_user()
    p = make_project(owner.user_id)
    s = Scene(project_id=p.project_id, title='雨后的桥', order_num=1)
    db.session.add(s)
    db.session.flush()
    for i, line in enumerate(['数据库中的旧句子', '现在要改写的第二句', '尾声才揭晓的身世'], 1):
        db.session.add(ScriptContent(project_id=p.project_id, scene_id=s.scene_id,
                                      content_text=line, content_type='描述', order_num=i))
    db.session.commit()
    pid, sid, uid = p.project_id, s.scene_id, owner.user_id
    calls, store = [], {}

    def fake_text(**params):
        calls.append(params)
        return f'雨声{len(calls)}', 'ollama'

    for mod in (story, services):
        monkeypatch.setattr(mod, 'generate_text_via_backend', fake_text)
        monkeypatch.setattr(mod, 'cache_get', store.get)
        monkeypatch.setattr(mod, 'cache_set', lambda key, value, ttl: store.update({key: value}))
    for key, flag in [('MEMORY_ENABLED', False), ('CACHE_ENABLED', True), ('RAG_ENABLED', False)]:
        monkeypatch.setitem(app.config, key, flag)
    headers = bearer(uid)

    def send(**changes):
        params = dict(project_id=pid, scene_id=sid, user_input='写下一句')
        params.update(changes)
        return client.post('/ai/continue_story', json=params, headers=headers)

    return SimpleNamespace(send=send, calls=calls, uid=uid, pid=pid, sid=sid)


def test_only_editor_prefix_including_unsaved_text(writing):
    w = writing
    res = w.send(history=[dict(content_text='桥上有朵花。', content_type='对话', character_name='阿芷')])
    assert res.status_code == 200, res.get_json()
    prompt = w.calls[0]['prompt']
    assert '雨后的桥' in prompt and '阿芷：桥上有朵花。' in prompt
    assert '尾声' not in prompt and '第二句' not in prompt and '数据库' not in prompt
    assert res.get_json()['data']['memory']['recent_count'] == 1
    assert AIGeneration.query.one().prompt_text == prompt


def test_opening_is_not_append_and_invalid_history_is_rejected(writing):
    assert writing.send(history=[]).status_code == 200
    assert '尾声' not in writing.calls[0]['prompt']
    assert writing.send(history={}).status_code == 400
    assert writing.send(scene_id=123456).status_code == 400
    assert writing.send().status_code == 200
    assert '尾声' in writing.calls[1]['prompt']


def test_continuation_cache_tracks_options_and_refresh(writing):
    w = writing
    run = lambda **kwargs: w.send(history=[], **kwargs).get_json()['data']
    first = run()
    assert run()['cached'] and len(w.calls) == 1
    assert run(refresh=True)['generated_text'] != first['generated_text']
    assert run()['generated_text'] == '雨声2'
    assert run(length=90)['generated_text'] == '雨声3'
    assert run(temperature=0.2)['generated_text'] == '雨声4'
    assert run(model='alternative')['generated_text'] == '雨声5'
    assert run(forbidden_words='雨声')['generated_text'] == '[已过滤]6'
    assert len(w.calls) == AIGeneration.query.count() == 6


def test_generation_failure_does_not_record_an_empty_answer(writing, monkeypatch):
    monkeypatch.setattr(story, 'generate_text_via_backend', lambda **kw: ('  ', 'ollama'))
    assert writing.send(history=[]).status_code == 500
    assert AIGeneration.query.count() == 0


def test_long_history_keeps_tail_without_summary_model(writing, app, monkeypatch):
    monkeypatch.setitem(app.config, 'MEMORY_MAX_TOKENS', 100)
    history = [dict(content_text='前情' + str(i) + '。' * 5) for i in range(1500)]
    history.append(dict(content_type='选择', content_text='要拆开吗？'))
    assert writing.send(history=history).status_code == 200
    prompt = writing.calls[0]['prompt']
    assert '尾声' not in prompt and '【选择】要拆开吗？' in prompt
    assert '前情1499' in prompt and '前情100。' not in prompt
    assert prompt.count('前情1499') == 1 and len(prompt) < 500
    summary, recent = memory.compress_history(['长' * 10000 + '末尾'])
    assert not summary and len(recent) == 1 and recent[0].content.endswith('末尾')
    assert memory._estimate_tokens(recent[0].content) <= 100


def test_stateful_keeps_session_and_avoids_draft_ending(writing, monkeypatch):
    session = SimpleNamespace(moving_summary_buffer='春天的约定', chat_memory=SimpleNamespace(
        messages=[SimpleNamespace(content='还记得那朵花吗')]))
    monkeypatch.setattr(memory, 'get_memory', lambda sid: session)
    monkeypatch.setattr(memory, 'memory_state', lambda sid: {'message_count': 1})
    monkeypatch.setattr(memory, 'remember_turn', lambda *args: {'message_count': 3})
    assert writing.send(stateful=True).status_code == 200
    prompt = writing.calls[0]['prompt']
    assert prompt.count('春天的约定') == 1 and '那朵花' in prompt and '尾声' not in prompt


def test_text_filter_is_part_of_cache_key(writing):
    def run(words):
        ok, result = services.generate_and_save_text(model='m', prompt='下雨', length=50,
                                                     forbidden_words=words, user_id=writing.uid)
        assert ok
        return result['generated_text']
    assert run([]) == '雨声1'
    assert run('雨声') == '[已过滤]2'
    assert run(['雨声']) == '[已过滤]2'


def test_async_submission_preserves_empty_prefix_and_regenerate(writing, app, monkeypatch):
    import sys
    from app.ai import views
    submitted = []

    def delay(**kwargs):
        submitted.append(kwargs)
        return SimpleNamespace(id='story-task')

    monkeypatch.setitem(app.config, 'ASYNC_ENABLED', True)
    monkeypatch.setattr(views, '_broker_reachable', lambda: True)
    tasks = SimpleNamespace(TASK_MAP={'story': SimpleNamespace(delay=delay)})
    monkeypatch.setitem(sys.modules, 'app.ai.tasks', tasks)
    editor = dict(scene_description='', include_terms=True, constraints=['入场条件：信任 ≥ 3'])
    assert writing.send(history=[], refresh=True, editor_context=editor).status_code == 202
    assert writing.send().status_code == 202
    assert submitted[0]['history'] == [] and submitted[0]['refresh'] is True
    assert submitted[0]['editor_context'] == editor
    assert submitted[1]['history'] is None and submitted[1]['refresh'] is False
    assert not writing.calls


def test_long_session_summary_and_recent_lines_share_budget(writing, app, monkeypatch):
    monkeypatch.setitem(app.config, 'MEMORY_MAX_TOKENS', 120)
    history = [SimpleNamespace(content='很久以前' + '。' * 120)] * 500
    history.append(SimpleNamespace(content='最后一句台词'))
    session = SimpleNamespace(moving_summary_buffer='远处' * 300 + '昨日约定',
                              chat_memory=SimpleNamespace(messages=history))
    monkeypatch.setattr(memory, 'get_memory', lambda sid: session)
    monkeypatch.setattr(memory, 'memory_state', lambda sid: {})
    monkeypatch.setattr(memory, 'remember_turn', lambda *args: {})
    assert writing.send(stateful=True).status_code == 200
    prompt = writing.calls[0]['prompt']
    assert '最后一句台词' in prompt and '昨日约定' in prompt
    assert '很久以前' not in prompt and len(prompt) < 500


def test_text_generation_requires_visible_content(writing, monkeypatch):
    monkeypatch.setattr(services, 'generate_text_via_backend',
                        lambda **kw: ('  <think>草稿</think>   ', 'ollama'))
    ok, error = services.generate_and_save_text(model='m', prompt='下雨', length=50,
                                                forbidden_words=[], user_id=writing.uid)
    assert not ok and '正文' in error['message']
    assert not AIGeneration.query.count()


def test_editor_context_uses_draft_and_only_its_own_project(writing, make_user, make_project):
    w = writing
    other = make_project(make_user('bob').user_id)
    stranger = Character(project_id=other.project_id, name='外部角色', description='外部秘密')
    speaker = Character(project_id=w.pid, name='阿芷', description='怕水', settings={'关系': '小舟的姐姐'})
    partner = Character(project_id=w.pid, name='小舟', description='爱折纸船')
    scene = db.session.get(Scene, w.sid)
    scene.description = '已删除的秘密'
    db.session.add_all([
        stranger, speaker, partner,
        ProjectTerm(project_id=w.pid, standard='风栖渡', variants='旧码头；风栖度、东港', note='黄昏停航'),
        ProjectTerm(project_id=w.pid, standard='灯塔', note='沿岸最高处'),
        ProjectTerm(project_id=w.pid, standard='尾声', note='结局才知道'),
        ProjectTerm(project_id=other.project_id, standard='东港', note='其他作品的世界观'),
    ])
    db.session.commit()
    context = dict(scene_title='暮色', scene_description='灯塔已熄灭', include_terms=True,
                   character_ids=[speaker.character_id, stranger.character_id, partner.character_id,
                                  speaker.character_id],
                   constraints=['入场条件：信任 ≥ 3', '本句生效后：信任 +2'])
    result = w.send(history=[{'content_text': '去东港吗？'}], editor_context=context).get_json()['data']
    assert [h['name'] for h in result['persona_hits']] == ['阿芷', '小舟']
    assert all(h['source'] == 'editor' and h['score'] is None for h in result['persona_hits'])
    assert result['references'] == dict(terms=['风栖渡', '灯塔'], constraints=context['constraints'])
    prompt = w.calls[0]['prompt']
    assert prompt.count('怕水') == 1 and '小舟的姐姐' in prompt and '爱折纸船' in prompt
    assert all(s in prompt for s in ['暮色', '灯塔已熄灭', '黄昏停航', '风栖渡', '东港', '信任 +2', '信任 ≥ 3'])
    assert not any(s in prompt for s in ['雨后的桥', '已删除的秘密', '外部', '其他作品', '尾声', '结局才'])
    assert db.session.get(Scene, w.sid).description == '已删除的秘密'

    minimal = dict(scene_description='', include_terms=False, character_ids=[], constraints=[])
    reply = w.send(history=[], editor_context=minimal, use_rag=False).get_json()['data']
    assert reply['persona_hits'] == [] and reply['references'] == dict(terms=[], constraints=[])
    assert '雨后的桥' in w.calls[-1]['prompt']
    assert all(t not in w.calls[-1]['prompt'] for t in ['已删除的秘密', '尾声', '怕水', '黄昏停航', '信任'])


def test_editor_refreshes_cached_metadata_and_ignores_stale_index(writing, app, monkeypatch):
    w = writing
    speaker = Character(project_id=w.pid, name='阿芷', description='喜欢看雨')
    term = ProjectTerm(project_id=w.pid, standard='河堤', note='满是青苔')
    db.session.add_all([speaker, term])
    db.session.commit()
    cid = speaker.character_id
    monkeypatch.setitem(app.config, 'RAG_ENABLED', True)
    monkeypatch.setattr(story.rag, 'search', lambda *args, **kw: [
        dict(character_id=cid, name='旧名字', text='过期设定', score=0.9),
        dict(character_id=123456, name='已删除', text='不应出现', score=0.8)])

    def generate(ids):
        return w.send(history=[], user_input='去河堤散步', editor_context={
            'character_ids': ids, 'include_terms': True}).get_json()['data']

    direct = generate([cid])
    assert direct['persona_hits'] == [dict(name='阿芷', character_id=cid, source='editor', score=None)]
    assert '喜欢看雨' in w.calls[0]['prompt'] and '过期设定' not in w.calls[0]['prompt']
    hit = generate([])
    assert hit['cached'] and hit['persona_hits'][0]['source'] == 'rag'
    assert hit['persona_hits'][0]['score'] == 0.9 and hit['references']['terms'] == ['河堤']
    speaker.description = '只在晴天出门'
    db.session.commit()
    assert generate([cid])['generated_text'] == '雨声2'
    assert '只在晴天出门' in w.calls[-1]['prompt']
    term.note = '刚刚翻修'
    db.session.commit()
    assert generate([cid])['generated_text'] == '雨声3'
    assert '刚刚翻修' in w.calls[-1]['prompt']
    db.session.delete(speaker)
    db.session.commit()
    assert not generate([cid])['persona_hits']


def test_editor_context_is_bounded_and_keeps_nearest_terms(writing):
    w = writing
    names = ['地名' + str(i) for i in range(9)]
    for name in names:
        db.session.add(ProjectTerm(project_id=w.pid, standard=name, note='长' * 250))
    ch = Character(project_id=w.pid, name='阿芷', description='慢' * 5000, settings={'关系': '兄妹'})
    db.session.add(ch)
    db.session.commit()
    result = w.send(history=[dict(content_text='、'.join(names))], user_input='先到地名2',
                    editor_context=dict(character_ids=[ch.character_id], include_terms=True))
    assert result.get_json()['data']['references']['terms'] == ['地名2', '地名8', '地名7', '地名6', '地名5', '地名4']
    prompt = w.calls[0]['prompt']
    assert '兄妹' in prompt and len(prompt) < 1500


def test_reject_bad_editor_data_before_queue(writing, monkeypatch):
    from app.ai import views
    monkeypatch.setattr(views, '_submit_task', lambda *args, **kwargs: pytest.fail('无效输入不得入队'))
    for value in ['string', {'character_ids': [True]}, {'character_ids': [2**64]},
                  {'character_ids': [1, 2, 3, 4, 5]}, {'constraints': ['长' * 181]},
                  {'constraints': ['a'] * 11}, {'constraints': [{}]}, {'include_terms': 1},
                  {'scene_description': '长' * 801}, {'scene_title': 15}, {'unknown': '不应转发'}]:
        assert writing.send(history=[], editor_context=value).status_code == 400
    assert writing.send(editor_context={}).status_code == 400
    assert writing.send(scene_id=None, history=[], editor_context={}).status_code == 400
    assert writing.send(stateful=True, history=[], editor_context={}).status_code == 400
    assert writing.send(user_input=[]).status_code == 400
    assert writing.send(scene_id={}).status_code == 400
    assert writing.send(use_rag='false').status_code == 400
    assert writing.send(stateful='no').status_code == 400
    assert not writing.calls


def test_queued_editor_loses_permission_before_generation(writing, make_user, make_member):
    w = writing
    uid = make_user('coauthor').user_id
    member = make_member(w.pid, uid)
    params = dict(user_id=uid, project_id=w.pid, scene_id=w.sid, history=[], editor_context={})
    assert story.continue_story(**params)[0]
    member.role = 'viewer'
    db.session.commit()
    ok, error = story.continue_story(**params)
    assert not ok and '编辑权限' in error['message']
    assert len(w.calls) == 1
