"""剧本编辑器的即时参考资料。只按当前作品查角色、术语，不读取任何后续节点。"""
from heapq import nsmallest

from ..models import Character, ProjectTerm
from ..project.glossary_terms import split_variants
from . import rag

MAX_CHARACTERS = 4
MAX_TERMS = 6
MAX_RULES = 10


def validate_editor_context(value, *, scene_id, history, stateful):
    """在入队前校验。编辑器快照必须明确光标前文，不能和会话历史混用。"""
    if value is None:
        return
    if not isinstance(value, dict) or not scene_id or not isinstance(history, list) or stateful:
        raise ValueError('编辑器上下文需要指定场景和光标前文，不能同时使用会话记忆')
    if value.keys() - {'scene_title', 'scene_description', 'character_ids', 'include_terms', 'constraints'}:
        raise ValueError('编辑器上下文包含未知字段')
    for key, limit in [('scene_title', 100), ('scene_description', 800)]:
        field = value.get(key, '')
        if not isinstance(field, str) or len(field) > limit:
            raise ValueError(f'{key} 必须是 {limit} 字以内的文本')
    ids = value.get('character_ids', [])
    if (not isinstance(ids, list) or len(ids) > MAX_CHARACTERS
            or any(type(i) is not int or not 0 < i < 2**63 for i in ids)):
        raise ValueError(f'最多可指定 {MAX_CHARACTERS} 个有效角色编号')
    if type(value.get('include_terms', False)) is not bool:
        raise ValueError('include_terms 必须是布尔值')
    rules = value.get('constraints', [])
    if (not isinstance(rules, list) or len(rules) > MAX_RULES
            or any(not isinstance(r, str) or not r.strip() or len(r) > 180 for r in rules)):
        raise ValueError(f'最多可指定 {MAX_RULES} 条分支与变量规则，每条不超过 180 字')


def _clip(text, limit):
    return text[:limit - 1] + '…' if len(text) > limit else text


def editor_personas(project_id, ids, retrieved):
    """向量索引只推荐编号。二次按项目加载，避免引用陈旧或已删除的人设。"""
    sources = dict.fromkeys(ids)
    for hit in retrieved[:MAX_CHARACTERS]:
        key = hit.get('character_id')
        if type(key) is int and 0 < key < 2**63:
            sources.setdefault(key, hit.get('score'))
    if not sources:
        return '', []
    rows = Character.query.filter(Character.project_id == project_id,
                                  Character.character_id.in_(sources.keys())).all()
    characters = {ch.character_id: ch for ch in rows}
    docs, hits = [], []
    for cid, score in sources.items():
        ch = characters.get(cid)
        if not ch:
            continue
        docs.append(_clip(rag.character_to_doc(ch, field_limit=180), 420))
        hits.append(dict(character_id=cid, name=ch.name, score=score,
                         source='editor' if cid in ids else 'rag'))
        if len(hits) == MAX_CHARACTERS:
            break
    return ('【角色设定与关系】\n' + '\n---\n'.join(docs) if docs else ''), hits


def _matched_terms(project_id, texts):
    """按创作要求、最近原文、场景、摘要依次匹配，同一来源优先更靠近末尾的提及。"""
    sources = [t.casefold() for t in texts if t]

    def candidates():
        rows = ProjectTerm.query.filter_by(project_id=project_id).yield_per(200)
        for row in rows:
            aliases = [row.standard, *split_variants(row.variants)]
            for priority, text in enumerate(sources):
                mentions = [(text.rfind(name.casefold()), len(name), name) for name in aliases if name]
                pos, size, matched = max(mentions, default=(-1, 0, ''))
                if pos >= 0:
                    yield (priority, -pos, -size, row.term_id), row, matched
                    break

    return nsmallest(MAX_TERMS, candidates(), key=lambda item: item[0])


def editor_references(project_id, context, *, user_input, recent, scene, summary):
    blocks, terms = [], []
    if context.get('include_terms'):
        sources = [user_input, recent, scene, summary]
        lines = []
        for _, row, matched in _matched_terms(project_id, sources):
            terms.append(row.standard)
            alias = f'（将“{_clip(matched, 60)}”写作此名称）' if matched != row.standard else ''
            note = ' · ' + _clip(row.note, 100) if row.note else ''
            lines.append(f'- {row.standard}{alias}{note}')
        if lines:
            blocks.append('【作品术语，使用标准写法】\n' + '\n'.join(lines))
    rules = context.get('constraints', [])
    if rules:
        blocks.append('【分支与变量规则】\n这些是触发条件和可能的变化，不能据此推断当前数值或'
                      '玩家已经做出选择。不要在正文中复述规则。\n- ' + '\n- '.join(rules))
    return ''.join(block + '\n\n' for block in blocks), {'terms': terms, 'constraints': rules}
