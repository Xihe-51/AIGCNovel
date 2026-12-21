# -*- coding=utf-8 -*-
"""
LangChain 多轮上下文管理 —— 计划书 3.3.1「上下文管理」。

替代前端 `SceneEdit.vue` 里自制的 `generateHistorySummary()`
（近邻 5 条原文 + 远期按固定规则截断拼串）。改用 LangChain 的
`ConversationSummaryBufferMemory`：近期对话保留原文，超出 token 上限的旧对话
自动用 LLM 压缩成摘要，从而在有限上下文窗口内保住长期剧情记忆。

### 两种工作模式

1. **有状态**（传 `session_id`）：对话历史与滚动摘要落 Redis，跨请求累积。
2. **无状态**（传 `history` 数组）：按 token 预算保留靠近光标的原文，
   必要时使用本地模型压缩较早剧情。

### 可降级

无状态模式不依赖 Redis，缺少 LangChain 或摘要模型时使用原文摘录。
有状态模式需要 LangChain，Redis 不可用时使用进程内存储。
"""
import json
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app

# 无 Redis 时的进程内兜底存储
_MEM_STORE: Dict[str, List[Any]] = {}
_MEM_LOCK = threading.Lock()

_LLM = None
_LLM_ERR: Optional[str] = None

SUMMARY_KEY_PREFIX = 'ai:memsum:'
CHAT_KEY_PREFIX = 'ai:chat:'

DEFAULT_MAX_TOKENS = 1200


def _cfg(key, default=None):
    try:
        return current_app.config.get(key, default)
    except Exception:
        return default


def available() -> Dict[str, Any]:
    """探测 LangChain 记忆依赖是否可用。"""
    reasons = []
    try:
        from langchain_classic.memory import ConversationSummaryBufferMemory  # noqa: F401
    except Exception as e:
        reasons.append(f'langchain_classic.memory 不可用: {e}')
    try:
        from langchain_ollama import ChatOllama  # noqa: F401
    except Exception as e:
        reasons.append(f'langchain_ollama 不可用: {e}')
    from ..extensions import get_redis
    r = get_redis()
    redis_ok = False
    try:
        redis_ok = bool(r and r.ping())
    except Exception:
        redis_ok = False
    return {
        'ok': not reasons,
        'enabled': bool(_cfg('MEMORY_ENABLED', True)),
        'backend': 'redis' if redis_ok else 'in-process',
        'max_tokens': _cfg('MEMORY_MAX_TOKENS', DEFAULT_MAX_TOKENS),
        'reasons': reasons,
    }


# ==================== 摘要 LLM ====================

def _estimate_tokens(text: str) -> int:
    """
    中文字符感知的 token 估算。

    为什么不用 LangChain 默认实现：`BaseLanguageModel.get_num_tokens_from_messages`
    会去 import transformers 并加载 tokenizer，而本项目 torch 是 CPU 版、
    transformers 又因 huggingface-hub 版本冲突不可用——这条路径会直接抛 ImportError。
    对中文剧本来说，按「CJK 字符≈1 token、其余≈4 字符/token」估算既轻量又比
    GPT 系 tokenizer 更接近实际。
    """
    if not text:
        return 0
    cjk = 0
    for ch in text:
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF:
            cjk += 1
    other = len(text) - cjk
    return cjk + max(1, other // 4)


def _message_text(m) -> str:
    content = getattr(m, 'content', '')
    if isinstance(content, list):
        return ''.join(str(part.get('text', '')) if isinstance(part, dict) else str(part)
                       for part in content)
    return str(content)


def _get_llm():
    """惰性构造用于「压缩摘要」的本地 LLM（覆盖 token 估算，避免 transformers 依赖）。"""
    global _LLM, _LLM_ERR
    if _LLM is not None:
        return _LLM
    if _LLM_ERR:
        raise RuntimeError(_LLM_ERR)
    try:
        from langchain_ollama import ChatOllama

        class _LocalChatOllama(ChatOllama):
            """用轻量估算替换 transformers 分词器。"""

            def get_num_tokens(self, text: str) -> int:
                return _estimate_tokens(text)

            def get_num_tokens_from_messages(self, messages, tools=None) -> int:
                return sum(_estimate_tokens(_message_text(m)) for m in messages)

        _LLM = _LocalChatOllama(
            model=_cfg('OLLAMA_MODEL', 'qwen2.5:7b'),
            base_url=_cfg('OLLAMA_BASE_URL', 'http://127.0.0.1:11434'),
            temperature=0.3,
        )
        return _LLM
    except Exception as e:
        _LLM_ERR = f'构造 ChatOllama 失败: {e}'
        raise RuntimeError(_LLM_ERR)


# ==================== 消息历史（Redis 持久化） ====================

def _make_history(session_id: str):
    """构造 LangChain 的 BaseChatMessageHistory（Redis 优先，内存兜底）。"""
    from langchain_core.chat_history import BaseChatMessageHistory
    from langchain_core.messages import messages_from_dict, message_to_dict
    from ..extensions import get_redis

    ttl = int(_cfg('MEMORY_TTL', 86400))
    key = CHAT_KEY_PREFIX + session_id

    class _RedisOrMemoryHistory(BaseChatMessageHistory):
        def __init__(self):
            self.key = key

        @property
        def messages(self):
            r = get_redis()
            if r is not None:
                try:
                    raw = r.lrange(self.key, 0, -1)
                    out = []
                    for item in raw:
                        try:
                            # 注意：messages_from_dict 接收的是「消息字典的列表」，不是单个字典
                            out.append(messages_from_dict([json.loads(item)])[0])
                        except Exception:
                            continue
                    return out
                except Exception:
                    pass
            with _MEM_LOCK:
                return list(_MEM_STORE.get(self.key, []))

        def add_message(self, message) -> None:
            r = get_redis()
            if r is not None:
                try:
                    r.rpush(self.key, json.dumps(message_to_dict(message),
                                                 ensure_ascii=False, default=str))
                    r.expire(self.key, ttl)
                    return
                except Exception:
                    pass
            with _MEM_LOCK:
                _MEM_STORE.setdefault(self.key, []).append(message)

        def clear(self) -> None:
            r = get_redis()
            if r is not None:
                try:
                    r.delete(self.key)
                except Exception:
                    pass
            with _MEM_LOCK:
                _MEM_STORE.pop(self.key, None)

    return _RedisOrMemoryHistory()


def _load_summary(session_id: str) -> str:
    """读回滚动摘要（ConversationSummaryBufferMemory 自身不持久化摘要）。"""
    from ..extensions import get_redis
    r = get_redis()
    if r is None:
        return ''
    try:
        v = r.get(SUMMARY_KEY_PREFIX + session_id)
        return v.decode('utf-8') if isinstance(v, bytes) else (v or '')
    except Exception:
        return ''


def _save_summary(session_id: str, summary: str) -> None:
    from ..extensions import get_redis
    r = get_redis()
    if r is None or not summary:
        return
    try:
        r.setex(SUMMARY_KEY_PREFIX + session_id, int(_cfg('MEMORY_TTL', 86400)), summary)
    except Exception:
        pass


# ==================== Memory 实例 ====================

def get_memory(session_id: str):
    """
    构造带持久化的 ConversationSummaryBufferMemory。

    摘要会从 Redis 恢复，因此即使 Celery 每次在新进程里执行，
    多轮上下文也不会丢。
    """
    from langchain_classic.memory import ConversationSummaryBufferMemory

    max_tokens = int(_cfg('MEMORY_MAX_TOKENS', DEFAULT_MAX_TOKENS))
    mem = ConversationSummaryBufferMemory(
        llm=_get_llm(),
        max_token_limit=max_tokens,
        chat_memory=_make_history(session_id),
        memory_key='history',
        input_key='input',
        output_key='output',
        return_messages=True,
    )
    saved = _load_summary(session_id)
    if saved:
        # 恢复上次压缩后的滚动摘要
        try:
            mem.moving_summary_buffer = saved
        except Exception:
            pass
    return mem


_SESSION_SCOPE = re.compile(r'p([1-9][0-9]{0,18})_u([1-9][0-9]{0,18})(?::[^/\x00-\x1f\x7f]{1,128})?')


def session_project(session_id: str, user_id) -> Optional[int]:
    """仅识别当前账号下有明确作品归属的会话。"""
    match = _SESSION_SCOPE.fullmatch(session_id)
    if not match or int(match.group(2)) != int(user_id or 0):
        return None
    project_id = int(match.group(1))
    return project_id if project_id < 2**63 else None


def make_session_id(project_id, user_id, session_id: Optional[str] = None) -> str:
    """保留既有标准编号。命名会话也必须绑定作品，返回的编号可在后续轮次直接复用。"""
    base = f'p{int(project_id)}_u{int(user_id)}'
    if session_id is None or session_id == '':
        return base
    if not isinstance(session_id, str):
        raise ValueError('会话名必须是文本')
    if _SESSION_SCOPE.fullmatch(session_id):
        if session_project(session_id, user_id) != int(project_id):
            raise ValueError('会话与当前作品或账号不匹配')
        return session_id
    scoped = f'{base}:{session_id}'
    if not session_id.strip() or not _SESSION_SCOPE.fullmatch(scoped):
        raise ValueError('会话名最多 128 字，不能包含斜线或控制字符')
    return scoped


# ==================== 历史消息转换 ====================

def _history_entries(history):
    """把对话和剧本条目统一成 (是否用户发言, 纯文本)，跳过空行。"""
    for item in history or []:
        if isinstance(item, str):
            if item.strip():
                yield True, item.strip()
            continue
        if not isinstance(item, dict):
            continue
        role = str(item.get('role') or '').lower()
        text = item.get('content') or item.get('content_text') or item.get('text')
        if not isinstance(text, str) or not text.strip():
            continue
        text = text.strip()
        if role in ('user', 'human', 'assistant', 'ai'):
            yield role in ('user', 'human'), text
            continue
        name = item.get('character_name') or item.get('name')
        if item.get('content_type') == '选择':
            yield False, f'【选择】{text}'
        elif item.get('content_type') == '描述' or not name or name == '旁白':
            yield False, f'【旁白】{text}'
        else:
            yield False, f'{name}：{text}'


def normalize_history(history: Any) -> List[Any]:
    """兼容只部署文本后端、未装 LangChain 的无状态编辑器。"""
    if not isinstance(history, list) or not history:
        return []
    try:
        from langchain_core.messages import AIMessage, HumanMessage
    except ImportError:
        from types import SimpleNamespace
        return [SimpleNamespace(content=text) for _, text in _history_entries(history)]
    return [(HumanMessage if human else AIMessage)(content=text)
            for human, text in _history_entries(history)]


def _tail(text, budget):
    """以估算 token 为单位截取末尾，保留最靠近插入点的内容。"""
    if _estimate_tokens(text) <= budget:
        return text
    lo, hi = 0, min(len(text), 4 * budget + 3)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _estimate_tokens(text[-mid:]) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[-lo:] if lo else ''


def compress_history(history: Any, session_id: Optional[str] = None) -> Tuple[str, List[Any]]:
    """先给最近原文留预算，超长时单次摘要。摘要不可用则保留较早原文摘录。"""
    return bounded_context(normalize_history(history))


def bounded_context(msgs, saved_summary=''):
    """有状态和无状态共用同一预算，优先复用已生成的滚动摘要。"""
    budget = max(8, int(_cfg('MEMORY_MAX_TOKENS', DEFAULT_MAX_TOKENS)))
    summary = _tail(saved_summary, budget // 4)
    if not msgs:
        return summary, []
    costs = [_estimate_tokens(_message_text(m)) + 1 for m in msgs]
    if sum(costs) + _estimate_tokens(summary) <= budget:
        return summary, msgs

    # 直接向 chat_memory 添加消息不会触发 LangChain 的自动 prune。
    # 从尾部切分一次，避免对整部长篇反复计数，旧剧情也不会同时出现在两个段落。
    remaining = budget - budget // 4
    cut = len(msgs)
    while cut and costs[cut - 1] <= remaining:
        cut -= 1
        remaining -= costs[cut]
    if cut == len(msgs):
        from types import SimpleNamespace
        cut -= 1
        recent = [SimpleNamespace(content=_tail(_message_text(msgs[-1]), remaining - 1))]
    else:
        recent = msgs[cut:]
    if summary or not cut:
        return summary, recent

    older = '\n'.join(_message_text(m) for m in msgs[:cut])
    excerpt = _tail(older, budget)
    if _cfg('MEMORY_ENABLED', True):
        try:
            from langchain_classic.memory import ConversationSummaryBufferMemory
            from langchain_core.messages import AIMessage
            mem = ConversationSummaryBufferMemory(llm=_get_llm(), return_messages=True)
            summary = mem.predict_new_summary([AIMessage(content=excerpt)], '')
            if summary and summary.strip():
                return _tail(summary.strip(), budget // 4), recent
        except Exception:
            # 摘要模型可独立于主生成后端离线。不得因此放弃本次续写。
            pass
    return _tail(excerpt, budget // 4), recent


def remember_turn(session_id: str, user_input: str, ai_output: str) -> Dict[str, Any]:
    """有状态模式：把一轮问答写入记忆，并回写滚动摘要。"""
    mem = get_memory(session_id)
    mem.save_context({'input': user_input}, {'output': ai_output})
    _save_summary(session_id, mem.moving_summary_buffer or '')
    return memory_state(session_id)


def memory_state(session_id: str) -> Dict[str, Any]:
    """查看某会话的记忆状态（消息条数 / 摘要长度）。"""
    # 查看数量不需要加载 LangChain，也无需逐条反序列化历史消息。
    from ..extensions import get_redis
    key = CHAT_KEY_PREFIX + session_id
    r = get_redis()
    count = None
    if r is not None:
        try:
            count = r.llen(key)
        except Exception:
            pass
    if count is None:
        with _MEM_LOCK:
            count = len(_MEM_STORE.get(key, []))
    summary = _load_summary(session_id)
    return {
        'session_id': session_id,
        'message_count': count,
        'summary_length': len(summary),
        'summary': summary[:500],
    }


def reset_session(session_id: str) -> bool:
    """清空某会话的历史与摘要。"""
    from ..extensions import get_redis
    key = CHAT_KEY_PREFIX + session_id
    with _MEM_LOCK:
        _MEM_STORE.pop(key, None)
    r = get_redis()
    if r is not None:
        try:
            r.delete(key, SUMMARY_KEY_PREFIX + session_id)
        except Exception:
            return False
    return True
