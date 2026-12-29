# 📌 チケットのボタン基本操作とclosed・cancelled化、チャンネル名の回帰検査
"""星燈チケットが確認ステップ・closed化・再オープン・担当・優先度・
取り消し・クールダウン・定期保守を備え、チャンネル名が
ticket-<id> / closed-<id> / cancelled-<id> で統一され、月隠れ相談
だけ即時削除であることを確かめる。

使い方:
    python scripts/test_ticket_buttons.py
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source


def main() -> None:
    """💡 seito.sabaのチケット関連ハンドラと文面を検査する。"""
    text = read_bot_source("seito.saba")
    for handler in (
        "ticket_open", "ticket_open_confirm", "ticket_open_cancel",
        "ticket_close_btn", "ticket_close_confirm", "ticket_close_cancel",
        "ticket_reopen", "ticket_assign", "ticket_priority",
        "ticket_cancel_create", "tsuki_open", "tsuki_open_confirm",
    ):
        assert f"on button {handler} {{" in text, handler
    for phrase in (
        "チケットを開きますか？",
        # 🎫 チャンネル名は状態ごとの接頭辞＋同じidで統一する
        'return "ticket-{ticket_id}"',
        'return "closed-{ticket_id}"',
        'return "cancelled-{ticket_id}"',
        "ticket_next_id",
        "allocate_ticket_id",
        "rename_ticket_channel",
        # 🎫 取り消しは即時削除せずcancelled化して7日後に自動削除する
        "fn cancel_ticket",
        'dict_set(ticket, "state", "cancelled")',
        "cancelledチャンネルとして閲覧のみになり、7日後に自動で削除されます",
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
        # 🎫 受付パネルの文面は新仕様（確認画面・1人1件・closed保持・
        # 🎫 取り消し・月隠れの記録なし削除）を短く伝える
        "誤って押しても大丈夫です",
        "同時に開けるのは1人1件まで",
        "閲覧のみで7日間残り、再オープンもできます",
        "5分以内で発言が無ければ取り消せます",
        "記録には残しません。閉じると部屋は削除されます",
        "月隠れ相談を閉じました（記録は残しません）",
    ):
        assert phrase in text, phrase
    # 🎫 旧形式の命名（ユーザー名入り・closed-の二重接頭辞）が残っていない
    for old in (
        'make_channel("ticket-{lower(author.name)}"',
        'make_channel("ticket-site-{item.number}"',
        '"closed-{target.name}"',
        'replace(target.name, "closed-", "")',
    ):
        assert old not in text, old
    # 🔐 実IDをコードへ直書きしない（CIの検査と同じ条件）
    assert not re.search(r"[0-9]{17,20}", text)
    print("OK: ticket buttons / closed / cancelled / naming / maintenance")


if __name__ == "__main__":
    main()
