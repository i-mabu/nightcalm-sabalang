# 📌 ゲーム系コマンド廃止の回帰検査
"""廃止したコマンドが戻っていないことと、既存データ項目が
残置されていることを確かめる。

使い方:
    python scripts/test_removed_game_commands.py
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def commands(name: str) -> set[str]:
    """💡 トップレベルコマンド名を集める。"""
    text = (ROOT / name).read_text(encoding="utf-8")
    return set(re.findall(r"^command(?:_group)? ([\w-]+) \{", text, re.M))


def main() -> None:
    """💡 廃止対象の不在と残置データを確認する。"""
    seito = commands("seito.saba")
    removed_seito = {
        "points", "lottery", "shop", "buy", "game",
        "today", "random", "profile", "ranking",
    }
    assert not (seito & removed_seito), seito & removed_seito
    assert "omikuji" in seito
    assert len(seito) == 10, sorted(seito)

    kagenui = commands("kagenui.saba")
    removed_kagenui = {
        "game-config", "game-points", "game-logs", "game-stats",
    }
    assert not (kagenui & removed_kagenui), kagenui & removed_kagenui
    assert len(kagenui) == 6, sorted(kagenui)

    seito_text = (ROOT / "seito.saba").read_text(encoding="utf-8")
    kagenui_text = (ROOT / "kagenui.saba").read_text(encoding="utf-8")
    # 💡 既存データは削除せず残置する
    for field in ("points:", "plays:", "wins:", "owned_items:",
                  "shop_items:", "history shared game_logs"):
        assert field in seito_text, field
    assert "history shared game_logs" in kagenui_text
    # 💡 ゲームボタンと投稿時ポイント付与も止まっている
    assert "on button game_" not in seito_text
    assert "member_store.points +=" not in kagenui_text
    print("removed game commands stay removed; data fields retained")


if __name__ == "__main__":
    main()
