"""Tách 'Signature:' và 'usage_rules:' từ docstring mẫu cảnh (sẽ nạp vào bảng scene_templates)."""
from __future__ import annotations

import re
import textwrap


def parse_template_doc(doc: str) -> dict:
    doc = textwrap.dedent(doc or "").strip()
    m = re.search(r"^Signature:\s*\n(?P<sig>.*?)(?=^\S[^\n]*:\s*$|\Z)", doc, re.S | re.M)
    u = re.search(r"^usage_rules:\s*\n(?P<rules>.*?)(?=^\S[^\n]*:\s*$|\Z)", doc, re.S | re.M)
    summary = doc.split("\n\n", 1)[0].replace("\n", " ").strip()
    signature = textwrap.dedent(m.group("sig")).strip() if m else ""
    rules = []
    if u:
        for line in textwrap.dedent(u.group("rules")).splitlines():
            line = line.strip()
            if line.startswith("- "):
                rules.append(line[2:].strip())
    return {"summary": summary, "signature": signature, "usage_rules": rules}
