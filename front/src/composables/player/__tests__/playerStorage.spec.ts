import { afterEach, expect, it } from 'vitest'
import { createPlayerStorage } from '../playerStorage'

const login = (identity: number) => {
  localStorage.setItem('token', `test.${btoa(JSON.stringify({ identity }))}.test`)
}
const member = { user_id: 1, role: 'owner' as const, is_public: true }
const create = () => createPlayerStorage(() => 7)
afterEach(() => {
  localStorage.clear()
  history.replaceState(null, '', '/')
})

it('同一设备上的两个账号、访客、作者试玩和作者正式读档分别隔离', () => {
  for (const name of ['reads', 'debugSnapshots', 'playthrough', 'progress'] as const) {
    localStorage.clear()
    const guest = create()
    const guestKey = guest.key(name)
    login(1)
    expect(guest.active()).toBe(false)
    const draft = create()
    draft.configure(member)
    const draftKey = draft.key(name)
    const published = create()
    published.configure({ ...member, published_version_id: 15 }, true)
    const publicKey = published.key(name)
    login(2)
    expect(draft.active()).toBe(false)
    expect(() => published.key(name)).toThrow()
    const reader = create()
    reader.configure({ ...member, role: undefined, playback_mode: 'reader' })
    expect(new Set([reader.key(name), guestKey, draftKey, publicKey]).size).toBe(4)
    login(1)
    expect(draft.key(name)).toBe(draftKey)
  }
})

it('没有可靠的登录身份、项目信息或项目已改变时不读写', () => {
  localStorage.setItem('token', 'broken')
  expect(create().active()).toBe(false)
  login(1)
  let id = 7
  const storage = createPlayerStorage(() => id)
  storage.configure(undefined)
  expect(storage.active()).toBe(false)
  storage.configure(member)
  expect(storage.active()).toBe(true)
  id++
  expect(storage.active()).toBe(false)
})

it('静态包以部署目录为界，与在线登录态、网页读档隔离', () => {
  const open = () => createPlayerStorage(() => 7, true).key('progress')
  history.replaceState(null, '', '/first/index.html')
  const first = open()
  login(1)
  history.replaceState(null, '', '/first/')
  expect(open()).toBe(first)
  expect(create().key('progress')).not.toBe(first)
  history.replaceState(null, '', '/second/index.html')
  expect(open()).not.toBe(first)
})
