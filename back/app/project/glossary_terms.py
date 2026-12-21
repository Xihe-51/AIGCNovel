"""术语编辑、审校与 AI 写作共用的别名解析。"""
import re

_VARIANT_SPLIT = re.compile(r'[,，、;；\n]')


def split_variants(raw):
    parts = (p.strip() for p in _VARIANT_SPLIT.split(str(raw or '')))
    return list(dict.fromkeys(p for p in parts if p))
