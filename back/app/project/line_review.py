"""同一台词的配音、各语种译文分别跟踪。只保存尚未核对的原文摘要。"""
from hashlib import sha256
import re

TRANSLATION_LANGUAGES = ('zh-TW', 'en', 'ja')


def new_translations(raw):
    """仅用于新台词或新选项。已落库的译文由独立校对接口负责更新。"""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError('译文必须是按语种组织的对象')
    result = {}
    for language, value in raw.items():
        if language not in TRANSLATION_LANGUAGES or not isinstance(value, str):
            raise ValueError('译文语言或文本格式不正确')
        text = value.strip()
        if len(text.encode('utf-8')) > 65535:
            raise ValueError('译文长度超出限制')
        if text:
            result[language] = text
    return result


def review_status(sources):
    sources = sources or {}
    return {'voice': 'voice' in sources,
            'languages': [lang for lang in TRANSLATION_LANGUAGES if lang in sources]}


def imported_sources(raw, voice_url, languages):
    """外部工程包只允许为实际存在的资源附带有效的摘要。"""
    if not isinstance(raw, dict):
        return None
    keys = set(TRANSLATION_LANGUAGES).intersection(languages)
    if voice_url:
        keys.add('voice')
    return {k: v for k, v in raw.items()
            if k in keys and isinstance(v, str) and re.fullmatch(r'[a-f0-9]{64}', v)} or None


def mark_reviewed(line, key):
    if line.review_sources and key in line.review_sources:
        remaining = dict(line.review_sources)
        del remaining[key]
        line.review_sources = remaining or None


def update_line_text(line, text, voice_url, translations):
    """一并处理原文和录音变更。多次改稿保留各资源最初对应的原文，撤回时只解除匹配项。"""
    if line.content_text is not None and text != line.content_text:
        original = sha256(line.content_text.encode()).hexdigest()
        target = sha256(text.encode()).hexdigest()
        kept = [lang for lang in TRANSLATION_LANGUAGES if translations.get(lang)]
        if voice_url and voice_url == line.voice_url:
            kept.append('voice')
        previous = line.review_sources or {}
        sources = {key: previous.get(key, original) for key in kept}
        line.review_sources = {k: v for k, v in sources.items() if v != target} or None
    elif voice_url != line.voice_url:
        mark_reviewed(line, 'voice')
    line.content_text = text
    line.voice_url = voice_url
