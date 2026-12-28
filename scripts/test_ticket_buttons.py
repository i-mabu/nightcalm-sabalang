# 📌 チケットのボタン基本操作とclosed化の回帰検査
"""星燈チケットが確認ステップ・closed化・再オープン・担当・優先度・
取り消し・クールダウン・定期保守を備え、月隠れ相談だけ即時削除で
あることを確かめる。

使い方:
    python scripts/test_ticket_buttons.py
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> None:
    """💡 seito.sabaのチケット関連ハンドラと文面を検査する。"""
    text = (ROOT / "seito.saba").read_text(encoding="utf-8")
    for handler in (
        "ticket_open", "ticket_open_confirm", "ticket_open_cancel",
        "ticket_close_btn", "ticket_close_confirm", "ticket_close_cancel",
        "ticket_reopen", "ticket_assign", "ticket_priority",
        "ticket_cancel_create", "tsuki_open", "tsuki_open_confirm",
    ):
        assert f"on button {handler} {{" in text, handler
    for phrase in (
        "チケットを開きますか？",
        "closed-{target.name}",
        "7日後に自動で削除",
        "再オープンする",
        "担当する",
        "優先度",
        "取り消し猶予（5分）",
        "あと約{left}分",
        "schedule ticket_maintenance",
        "未担当チケットの再通知",
        "放置チケットの確認",
        "ticket_mention_role",
        "ticket_closed_category",
        "月隠れ相談を閉じました（記録は残しません）",
    ):
        assert phrase in text, phrase
    # 🔐 実IDをコードへ直書きしない（CIの検査と同じ条件）
    assert not re.search(r"[0-9]{17,20}", text)
    print("OK: ticket buttons / closed / maintenance")


if __name__ == "__main__":
    main()
