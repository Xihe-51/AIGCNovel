# -*- coding: utf-8 -*-
"""账号唯一性与资料更新护栏。

`users` 表里只有 email/phone 有唯一约束，username 没有——两个同名账号注册后，
`login` 的 `filter_by(username=...).first()` 永远命中先注册的那个，后注册的人
拿着自己的密码永远登不进去；改名成别人的名字还能把自己顶回同名状态。
这里钉住「注册 / 改名都前置查重」以及「撞 email/phone 返回 400 而非 500」。
"""
from app import db
from app.models import User

PASSWORD = 'pass123456'


def _register(client, username, email=None, phone=None):
    payload = {
        'username': username,
        'email': email or f'{username}@example.com',
        'password': PASSWORD,
    }
    if phone is not None:
        payload['phone'] = phone
    return client.post('/user/register', json=payload)


def test_duplicate_username_is_rejected(client):
    assert _register(client, 'alice', 'alice-1@example.com').status_code == 200

    resp = _register(client, 'alice', 'alice-2@example.com')
    assert resp.status_code == 400
    assert '用户名' in resp.get_json()['error']


def test_duplicate_username_keeps_single_account(client, app):
    _register(client, 'alice', 'alice-1@example.com')
    _register(client, 'alice', 'alice-2@example.com')

    with app.app_context():
        assert User.query.filter_by(username='alice').count() == 1

    logged_in = client.post('/user/login', json={
        'username': 'alice', 'password': PASSWORD})
    assert logged_in.status_code == 200


def test_duplicate_email_is_rejected_with_message(client):
    _register(client, 'alice', 'same@example.com')

    resp = _register(client, 'bob', 'same@example.com')
    assert resp.status_code == 400
    assert '邮箱' in resp.get_json()['error']


def test_blank_phone_does_not_collide(client, app):
    """注册表单不填手机号时会提交空串；空串撞 unique 会让第二个用户注册失败。"""
    assert _register(client, 'p1', 'p1@example.com', phone='').status_code == 200
    assert _register(client, 'p2', 'p2@example.com', phone='').status_code == 200

    with app.app_context():
        assert User.query.filter_by(username='p1').first().phone is None


def test_duplicate_phone_is_rejected(client):
    _register(client, 'p1', 'p1@example.com', phone='13800000001')

    resp = _register(client, 'p2', 'p2@example.com', phone='13800000001')
    assert resp.status_code == 400
    assert '手机号' in resp.get_json()['error']


def test_update_profile_rejects_taken_username(client, make_user, bearer):
    make_user('alice')
    bob = make_user('bob')

    resp = client.put('/user/profile', headers=bearer(bob.user_id),
                      json={'username': 'alice'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '该用户名已被占用'


def test_update_profile_can_keep_own_username(client, make_user, bearer):
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'username': 'alice'})
    assert resp.status_code == 200


def test_update_profile_rejects_blank_username(client, make_user, bearer):
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'username': '   '})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '用户名不能为空'


def test_update_profile_email_conflict_is_400_not_500(client, make_user, bearer):
    make_user('alice')
    bob = make_user('bob')

    resp = client.put('/user/profile', headers=bearer(bob.user_id),
                      json={'email': 'alice@example.com'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '该邮箱已被使用'


def test_update_profile_phone_conflict_is_400_not_500(client, make_user, bearer):
    alice = make_user('alice')
    bob = make_user('bob')
    ax = db.session.get(User, alice.user_id)
    bx = db.session.get(User, bob.user_id)
    ax.phone = '13900000001'
    bx.phone = '13900000002'
    db.session.commit()

    resp = client.put('/user/profile', headers=bearer(bob.user_id),
                      json={'phone': '13900000001'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '该手机号已被使用'


def test_update_profile_clears_phone_with_empty_string(client, make_user, bearer):
    alice = make_user('alice')
    row = db.session.get(User, alice.user_id)
    row.phone = '13900000003'
    db.session.commit()

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'phone': ''})
    assert resp.status_code == 200

    db.session.expire_all()
    assert db.session.get(User, alice.user_id).phone is None


def test_update_profile_password_requires_old_password(client, make_user, bearer):
    """只凭 token 就能改密码等于账号被接管，必须校验旧密码。"""
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'password': 'newpass999'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '当前密码不正确'


def test_update_profile_password_rejects_wrong_old_password(client, make_user, bearer):
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'password': 'newpass999', 'old_password': 'not-my-password'})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '当前密码不正确'

    assert client.post('/user/login', json={
        'username': 'alice', 'password': 'newpass999'}).status_code == 401


def test_update_profile_password_succeeds_with_old_password(client, make_user, bearer):
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'password': 'newpass999', 'old_password': PASSWORD})
    assert resp.status_code == 200

    assert client.post('/user/login', json={
        'username': 'alice', 'password': 'newpass999'}).status_code == 200
    assert client.post('/user/login', json={
        'username': 'alice', 'password': PASSWORD}).status_code == 401


def test_update_profile_rejects_blank_new_password(client, make_user, bearer):
    alice = make_user('alice')

    resp = client.put('/user/profile', headers=bearer(alice.user_id),
                      json={'password': '', 'old_password': PASSWORD})
    assert resp.status_code == 400
    assert resp.get_json()['message'] == '新密码不能为空'
