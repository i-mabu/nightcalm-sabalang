# 📌 Botソースの読み込み（分割ファイル対応）
"""静的検査用に、入口ファイルと import 先を分割前の並びでつなぐ。

影縫・星燈は parts/ 配下へ機能ごとに分割されているため、
入口だけ読むと検査対象が欠けます。import の順に extension の
中身を取り出し、インデントを戻して1つの文字列として返します。
分割していないBotはそのまま返します。
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
IMPORT_RE = re.compile(r'^import "([^"]+)"\s*$', re.M)


def read_bot_source(name: str) -> str:
    """💡 入口＋import先を、分割前と同じ宣言順でつないで返す。"""
    entry = (ROOT / name).read_text(encoding="utf-8")
    chunks = [entry]
    for relative in IMPORT_RE.findall(entry):
        lines = (ROOT / relative).read_text(
            encoding="utf-8").splitlines()
        body = []
        in_extension = False
        for line in lines:
            if not in_extension:
                if line.startswith("extension ") and line.endswith("{"):
                    in_extension = True
                continue
            if line == "}":
                break
            body.append(line[2:] if line.startswith("  ") else line)
        chunks.append("\n".join(body))
    return "\n".join(chunks)
