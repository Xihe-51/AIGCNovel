"""长篇剧本的图校验与发布回归。"""
from app import db
from app.models import BranchPath, ProjectRelease, Scene, ScriptContent
from app.project.story_graph import validate_story_graph


def _nodes(count):
    return [
        {'content_id': i, 'order_num': i, 'content_type': '描述'}
        for i in range(1, count + 1)
    ]


def _edge(source, target):
    return {'source_content_id': source, 'target_content_id': target, 'choice_text': '继续'}


def test_long_linear_story():
    result = validate_story_graph(_nodes(5000), [])

    assert result['ok']
    assert result['start_nodes'] == [1]
    assert result['terminal_nodes'] == [5000]
    assert result['graph']['synthetic_edges'] == 4999
    assert result['summary']['reachable_nodes'] == 5000
    assert result['summary']['path_count'] == 1
    assert result['cycles'] == []


def test_long_story_reports_exact_cycle():
    result = validate_story_graph(_nodes(5000), [_edge(5000, 2)])

    cycle = list(range(2, 5001)) + [2]
    assert not result['ok']
    assert result['cycles'] == [cycle]
    assert result['summary']['path_count'] == -1
    assert [e['code'] for e in result['errors']] == ['CYCLE']
    assert result['errors'][0]['detail']['cycle'] == cycle


def test_cycle_order_with_branches_duplicate_edges_and_disconnected_self_loop():
    edges = [_edge(s, t) for s, t in [
        (1, 2), (1, 3), (2, 1), (2, 4), (4, 2), (4, 2), (3, 4), (3, 1), (5, 5),
    ]]
    result = validate_story_graph(_nodes(5), edges, auto_sequence=False)

    assert result['cycles'] == [[1, 2, 1], [2, 4, 2], [1, 3, 1], [5, 5]]


def test_long_story_check_and_publish(client, make_user, make_project, bearer):
    owner = make_user()
    headers = bearer(owner.user_id)
    pid = make_project(owner.user_id).project_id
    scene = Scene(project_id=pid, title='长篇', order_num=1)
    db.session.add(scene)
    db.session.flush()
    db.session.add_all([
        ScriptContent(project_id=pid, scene_id=scene.scene_id, order_num=i,
                      content_type='描述', content_text=f'第{i}行')
        for i in range(1, 1201)
    ])
    db.session.commit()

    graph_url = f'/project/story_graph/{pid}'
    graph = client.get(graph_url, headers=headers)
    assert graph.status_code == 200
    data = graph.get_json()['data']
    assert data['validation']['ok']
    assert data['validation']['summary']['reachable_nodes'] == 1200

    simulated = client.get(f'/project/story_regression/{pid}', headers=headers)
    assert simulated.status_code == 200
    summary = simulated.get_json()['data']['summary']
    assert summary['state_count'] == summary['node_visited'] == 1200
    assert summary['path_count'] == 1 and summary['capped'] is False

    patrol = client.get(f'/project/story_patrol/{pid}', headers=headers).get_json()['data']
    assert patrol['summary']['path_count'] == 1 and patrol['summary']['dead_end_paths'] == 1
    assert patrol['paths'][0]['length'] == 1200 and patrol['paths'][0]['truncated']
    assert len(patrol['paths'][0]['nodes']) == 40

    validation = client.post(f'{graph_url}/validate', headers=headers)
    assert validation.status_code == 200
    assert validation.get_json()['data']['summary'] == data['validation']['summary']

    check = client.get(f'/project/publish_check/{pid}', headers=headers)
    assert check.status_code == 200
    assert check.get_json()['data']['ready']
    assert check.get_json()['data']['stats']['reachable_nodes'] == 1200

    publish_url = f'/project/publish/{pid}'
    published = client.post(publish_url, headers=headers, json={})
    assert published.status_code == 200
    assert published.get_json()['data']['release_no'] == 1

    # 加入真实回跳后，正常发布必须报告环路，不能新增版本。
    ids = [node['content_id'] for node in data['nodes']]
    db.session.add(BranchPath(project_id=pid, source_content_id=ids[-1],
                              target_content_id=ids[1], choice_text='返回'))
    db.session.commit()
    rejected = client.post(publish_url, headers=headers, json={})
    assert rejected.status_code == 409
    issues = rejected.get_json()['data']['issues']
    assert [i['detail']['cycle'] for i in issues if i['code'] == 'CYCLE'] == [ids[1:] + [ids[1]]]
    assert ProjectRelease.query.filter_by(project_id=pid).count() == 1
