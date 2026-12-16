"""续写输入、上下文长度、生成缓存。替换推理及缓存传输，保留真实 HTTP、编排与记录写入。"""
from types import SimpleNamespace

import pytest

from app import db
from app.ai import memory, story, services
from app.models import AIGeneration, Scene, ScriptContent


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
    assert writing.send(history=[], refresh=True).status_code == 202
    assert writing.send().status_code == 202
    assert submitted[0]['history'] == [] and submitted[0]['refresh'] is True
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
