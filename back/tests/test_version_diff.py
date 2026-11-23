# -*- coding: utf-8 -*-
"""版本快照与差异对比测试。

`diff_snapshot` 是「历史版本对比」的唯一实现，输出直接喂给前端 diff 面板：
字段名写错、总数与明细不一致都会让用户看到错误的改动结论。
这里用 SQLite 夹具直接落库，不经过 HTTP 层。
"""
from app import db
from app.models import BranchPath, Ending, Scene, ScriptContent
from app.project.version_service import (MAX_DIFF_ITEMS, build_snapshot,
                                         diff_snapshot)

EMPTY_SNAPSHOT = {'scenes': [], 'contents': [], 'branches': [], 'endings': []}


def _add_scene(project_id, title='诊所', order_num=1, description=None):
    scene = Scene(project_id=project_id, title=title, order_num=order_num,
                  description=description)
    db.session.add(scene)
    db.session.commit()
    return scene


def _add_content(project_id, scene_id, text='你相信我吗？', order_num=1,
                 content_type='对话'):
    row = ScriptContent(project_id=project_id, scene_id=scene_id,
                        content_type=content_type, content_text=text,
                        order_num=order_num)
    db.session.add(row)
    db.session.commit()
    return row


def test_added_scene_and_content_are_reported(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    scene = _add_scene(project.project_id)
    _add_content(project.project_id, scene.scene_id)

    diff = diff_snapshot(project.project_id, EMPTY_SNAPSHOT)

    assert [item['title'] for item in diff['scenes']['added']] == ['诊所']
    assert diff['contents']['added'][0]['scene_title'] == '诊所'
    assert diff['contents']['added'][0]['text'] == '你相信我吗？'
    assert diff['summary'] == {'scene_changed': 1, 'content_changed': 1, 'branch_changed': 0}


def test_modified_scene_title_lists_field_change(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    scene = _add_scene(project.project_id, title='旧标题')
    before = build_snapshot(project.project_id)

    scene.title = '新标题'
    db.session.commit()

    diff = diff_snapshot(project.project_id, before)

    assert diff['scenes']['added'] == []
    modified = diff['scenes']['modified']
    assert len(modified) == 1
    assert modified[0]['title'] == '新标题'
    assert modified[0]['changes'] == [
        {'field': '标题', 'before': '旧标题', 'after': '新标题'}]


def test_modified_content_truncates_long_text(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    scene = _add_scene(project.project_id)
    content = _add_content(project.project_id, scene.scene_id, text='旧台词')
    before = build_snapshot(project.project_id)

    content.content_text = '新' * 300
    db.session.commit()

    diff = diff_snapshot(project.project_id, before)

    item = diff['contents']['modified'][0]
    assert item['changes'] == [
        {'field': '文本', 'before': '旧台词', 'after': '新' * 300}]
    assert len(item['text']) == 121
    assert item['text'].endswith('…')


def test_removed_scene_is_reported(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)

    snapshot = {
        'scenes': [{'scene_id': 999, 'title': '被删掉的场景'}],
        'contents': [], 'branches': [], 'endings': [],
    }
    diff = diff_snapshot(project.project_id, snapshot)

    assert diff['scenes']['removed'] == [
        {'scene_id': 999, 'title': '被删掉的场景'}]
    assert diff['summary']['scene_changed'] == 1


def test_branch_and_ending_counts(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    scene = _add_scene(project.project_id)
    first = _add_content(project.project_id, scene.scene_id, order_num=1)
    second = _add_content(project.project_id, scene.scene_id, order_num=2)

    db.session.add(BranchPath(project_id=project.project_id,
                              source_content_id=first.content_id,
                              target_content_id=second.content_id,
                              choice_text='接受治疗'))
    db.session.add(Ending(project_id=project.project_id, title='雨停',
                          content_id=second.content_id))
    db.session.commit()

    diff = diff_snapshot(project.project_id, EMPTY_SNAPSHOT)

    assert diff['branches']['added'] == 1
    assert diff['branches']['total'] == 1
    assert diff['endings']['added'] == 1
    assert diff['endings']['total'] == 1
    assert diff['summary']['branch_changed'] == 1


def test_content_detail_is_capped_but_total_is_not(make_user, make_project):
    owner = make_user('owner')
    project = make_project(owner.user_id)
    scene = _add_scene(project.project_id)
    extra = 5
    for index in range(MAX_DIFF_ITEMS + extra):
        _add_content(project.project_id, scene.scene_id,
                     text=f'第 {index} 句', order_num=index)

    diff = diff_snapshot(project.project_id, EMPTY_SNAPSHOT)

    assert len(diff['contents']['added']) == MAX_DIFF_ITEMS
    assert diff['contents']['total'] == MAX_DIFF_ITEMS + extra
    assert diff['summary']['content_changed'] == MAX_DIFF_ITEMS + extra
