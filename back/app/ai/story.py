# -*- coding=utf-8 -*-
"""
剧情续写编排 —— 计划书 3.3.1（LangChain 上下文）+ 3.3.2（RAG 人设库）的汇合点。

把三件事串起来：
  1. LangChain `ConversationSummaryBufferMemory` 管理多轮上下文（近期原文 + 远期摘要）
  2. RAG 检索角色人设，注入 prompt 保证人物一致性
  3. 复用第 1 批的文本后端（Ollama 本地 / DeepSeek 兜底）+ Redis 缓存

前端 `SceneEdit.vue` 不再需要自己拼 prompt，只要把「历史 + 本次要求」发过来即可。
"""
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from .. import db
from ..models import AIGeneration, Project, Scene, ScriptContent
from ..extensions import cache_get, cache_set
from ..project.permissions import can_write, find_project, resolve_project_role
from . import memory as memory_mod
from . import rag
from .writing_context import MAX_CHARACTERS, editor_personas, editor_references, validate_editor_context
from .services import (
    _cfg,
    _sanitize_forbidden_words,
    generate_text_via_backend,
    remove_think_tags,
)


# ==================== prompt 组装 ====================

def _scene_context(project_id: int, scene_id: Optional[int], *, load_lines=True,
                   editor_context=None) -> Tuple[str, List[Dict[str, Any]]]:
    """取项目/场景背景，以及该场景已写好的最近若干条剧情，作为即时上下文。"""
    project = db.session.get(Project, project_id) if project_id else None
    if project is not None and project.deleted_at is not None:
        project = None
    lines: List[str] = []
    recent: List[Dict[str, Any]] = []

    if project:
        lines.append(f'作品：《{project.title}》（题材：{project.genre}）')

    if scene_id:
        scene = db.session.get(Scene, scene_id)
        if not scene or scene.project_id != project_id:
            raise ValueError('场景不属于当前作品')
        # 显式空字符串表示刚清空了场景说明，不得回退到已保存的旧版本。
        fields = editor_context or {}
        title = fields.get('scene_title', scene.title)
        description = fields.get('scene_description', scene.description)
        lines.append(f'当前场景：{title}')
        if description:
            lines.append(f'场景说明：{description}')

        if not load_lines:
            return '\n'.join(lines), recent
        rows = (ScriptContent.query
                .filter_by(project_id=project_id, scene_id=scene_id)
                .order_by(ScriptContent.order_num.desc(), ScriptContent.content_id.desc())
                .limit(12).all())
        for c in reversed(rows):
            recent.append({
                'content_id': c.content_id,
                'content_type': c.content_type,
                'character_id': c.character_id,
                'content_text': c.content_text,
            })

    return '\n'.join(lines), recent


def build_prompt(*, project_id=None, scene_id=None, user_input='', history=None,
                 session_id=None, stateful=False, use_rag=True,
                 k_persona=None, editor_context=None) -> Dict[str, Any]:
    """
    组装续写 prompt。

    :return: {'prompt','summary','recent_count','persona_hits','memory_state'}
    """
    # 显式 [] 表示光标位于开头。仅当客户端没有提供前文时才允许读数据库末尾。
    if history is not None and not isinstance(history, list):
        raise ValueError('history 必须是数组')
    validate_editor_context(editor_context, scene_id=scene_id, history=history, stateful=stateful)
    use_session = history is None and stateful and session_id
    scene_block, saved = _scene_context(project_id, scene_id,
                                        editor_context=editor_context,
                                        load_lines=history is None and not use_session)
    summary, recent_msgs, mem_state = '', [], {}
    if use_session:
        mem = memory_mod.get_memory(session_id)
        # load_memory_variables 会把摘要也拼入 history，避免重复注入。
        summary, recent_msgs = memory_mod.bounded_context(
            mem.chat_memory.messages, mem.moving_summary_buffer or '')
        mem_state = memory_mod.memory_state(session_id)
        source = 'session'
        if not recent_msgs and not summary:
            scene_block, saved = _scene_context(project_id, scene_id)
            source = 'saved'
    else:
        source = 'editor' if history is not None else 'saved'
    if source != 'session':
        if source == 'saved':
            ids = {r['character_id'] for r in saved if r.get('character_id')}
            names = {}
            if ids:
                from ..models import Character
                names = dict(db.session.query(Character.character_id, Character.name).filter(
                    Character.project_id == project_id, Character.character_id.in_(ids)).all())
            history = [dict(r, character_name=names.get(r['character_id'])) for r in saved]
        summary, recent_msgs = memory_mod.compress_history(history)
    recent = '\n'.join(filter(None, (_message_text(m) for m in recent_msgs)))

    persona_block, persona_hits = '', []
    reference_block, references = '', None
    requested = (editor_context or {}).get('character_ids', [])
    if use_rag and project_id and _cfg('RAG_ENABLED', False) and len(set(requested)) < MAX_CHARACTERS:
        query = ' '.join(filter(None, [user_input, recent[-400:], summary])) or '主要角色'
        k = k_persona or int(_cfg('RAG_TOP_K', 3))
        if editor_context is None:
            persona_block, persona_hits = rag.get_persona_context(project_id, query, k=k)
        else:
            persona_hits = rag.search(project_id, query, k=min(k, MAX_CHARACTERS))
    if editor_context is not None:
        persona_block, persona_hits = editor_personas(project_id, requested, persona_hits)
        reference_block, references = editor_references(
            project_id, editor_context, user_input=user_input, recent=recent, scene=scene_block,
            summary=summary)

    prompt = (
        '你是一位专业的视觉小说编剧助手。遵循已有的人物设定与剧情走向，'
        '保持人物性格、说话风格和世界观的一致性。只输出可以直接放入剧本的正文，'
        '不要写解释、标题或 Markdown 标记。\n\n'
        f'{persona_block or "（暂无角色设定）"}\n\n'
        f'【作品与场景】\n{scene_block or "（未指定场景）"}\n\n'
        f'{reference_block}'
        f'【前情摘要】\n{summary or "（无）"}\n\n'
        f'【最近剧情】\n{recent or "（暂无已写剧情）"}\n\n'
        f'【本次创作要求】\n{user_input or "自然地推进剧情"}\n\n'
        '请按本次创作要求输出正文。'
    )

    return {
        'prompt': prompt,
        'summary': summary,
        'recent_count': len(recent_msgs),
        'context_source': source,
        'persona_hits': persona_hits,
        'references': references,
        'memory_state': mem_state,
    }


def _message_text(m) -> str:
    content = getattr(m, 'content', '')
    if isinstance(content, list):
        return ''.join(str(p.get('text', '')) if isinstance(p, dict) else str(p) for p in content)
    return str(content)


def _record_turn_safe(session_id: str, user_input: str, ai_output: str) -> Dict[str, Any]:
    """把一轮问答写入会话记忆；失败不抛异常，返回带告警的字典。"""
    try:
        return memory_mod.remember_turn(session_id, user_input or '（续写）', ai_output)
    except Exception as e:
        return {'session_id': session_id, 'error': f'写入记忆失败: {e}'}


# ==================== 主流程 ====================

def continue_story(*, user_id: int, project_id: Optional[int] = None,
                   scene_id: Optional[int] = None, user_input: str = '',
                   history=None, session_id: Optional[str] = None,
                   stateful: bool = False, use_rag: bool = True,
                   length: int = 500, forbidden_words=None,
                   temperature: float = 0.8, model: Optional[str] = None,
                   k_persona: Optional[int] = None, refresh: bool = False,
                   editor_context=None) -> Tuple[bool, Dict[str, Any]]:
    """
    续写剧情。返回 (ok, result)。

    - stateful=True 需提供 session_id：多轮记忆落 Redis，跨请求累积
    - stateful=False（默认）：由前端传 history，后端压缩后生成（替代前端自拼 prompt）
    """
    try:
        if not project_id:
            return False, {'message': 'project_id 不能为空'}
        # 异步任务可能在协作者被移除或作品移入回收站后才开始执行。
        if not can_write(resolve_project_role(find_project(project_id), user_id)):
            return False, {'message': '作品不存在或已失去编辑权限'}
        if stateful:
            session_id = memory_mod.make_session_id(project_id, user_id, session_id)

        built = build_prompt(
            project_id=project_id, scene_id=scene_id, user_input=user_input,
            history=history, session_id=session_id, stateful=stateful,
            use_rag=use_rag, k_persona=k_persona, editor_context=editor_context,
        )
        prompt = built['prompt']

        forbidden_words = _sanitize_forbidden_words(forbidden_words)
        backend = (_cfg('TEXT_BACKEND', 'ollama') or 'ollama').lower()
        defaults = {'ollama': _cfg('OLLAMA_MODEL', 'qwen2.5:7b'),
                    'deepseek': _cfg('DEEPSEEK_MODEL', 'deepseek-chat')}
        # 只缓存生成结果。角色命中与记忆统计来自本次构造的请求，不能随旧结果返回。
        cache_key = None
        hit = None
        if _cfg('CACHE_ENABLED', False):
            raw = json.dumps([user_id, project_id, scene_id, prompt, backend, model, defaults,
                              length, temperature, forbidden_words], ensure_ascii=False)
            cache_key = 'ai:story:v2:' + hashlib.sha256(raw.encode('utf-8')).hexdigest()
            if not refresh:
                hit = cache_get(cache_key)
        memory = {
            'summary': built['summary'], 'recent_count': built['recent_count'],
            'message_count': built['memory_state'].get('message_count', 0),
            'context_source': built['context_source'],
        }
        hits = [{k: h[k] for k in ('character_id', 'name', 'score', 'source') if k in h}
                for h in built['persona_hits']]
        metadata = dict(session_id=session_id, stateful=bool(stateful), persona_hits=hits)
        if built['references'] is not None:
            metadata['references'] = built['references']
        if isinstance(hit, dict) and hit.get('generated_text'):
            if stateful and session_id:
                memory = _record_turn_safe(session_id, user_input, hit['generated_text'])
            return True, dict(hit, cached=True, memory=memory, **metadata)

        # ---- 生成 ----
        generated_text, backend_used = generate_text_via_backend(
            prompt=prompt, model=model, length=length, temperature=temperature,
        )
        generated_text = remove_think_tags(generated_text or '').strip()
        if not generated_text:
            return False, {'message': '模型未返回正文，请重新生成'}
        for w in forbidden_words:
            generated_text = generated_text.replace(w, '[已过滤]')

        # ---- 落库 ----
        record = AIGeneration(
            user_id=user_id,
            prompt_text=prompt,
            generated_text=generated_text,
            length=len(generated_text),
            type='story',
            forbidden_words=','.join(forbidden_words) if forbidden_words else None,
        )
        db.session.add(record)
        db.session.commit()

        result: Dict[str, Any] = {
            'generation_id': record.generation_id,
            'generated_text': generated_text,
            'model': model or defaults.get(backend_used.split('(')[0], backend_used),
            'backend': backend_used,
            'length': len(generated_text),
            'forbidden_words': forbidden_words,
            'project_id': project_id,
            'scene_id': scene_id,
            'memory': memory,
            **metadata,
            'prompt_chars': len(prompt),
            'created_at': record.created_at.isoformat(),
        }

        # ---- 有状态模式：把本轮写入记忆（必须发生在写缓存之前）----
        if stateful and session_id:
            result['memory'] = _record_turn_safe(session_id, user_input, generated_text)

        if cache_key:
            # 剥离 memory 再缓存，避免会话信息串味
            to_cache = {k: v for k, v in result.items() if k != 'memory' and k not in metadata}
            cache_set(cache_key, to_cache, ttl=_cfg('CACHE_TTL', 3600))

        return True, result

    except Exception as e:
        db.session.rollback()
        return False, {'message': f'续写失败: {e}'}
