# 📌 サイト通知停止スイッチの回帰検査
"""NIGHTCALM_SITE_NOTIFICATIONS_ENABLED=false で月結の
サイト通知ポーリングが取得前に止まり、カーソルを進めない形を確かめる。

使い方:
    python scripts/test_site_notify_stop.py
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> None:
    """💡 停止スイッチの配線を確認する。"""
    text = (ROOT / "tsuyu.saba").read_text(encoding="utf-8")
    # 💡 env許可リストと判定関数がある
    assert '"NIGHTCALM_SITE_NOTIFICATIONS_ENABLED"' in text
    assert "fn site_notifications_enabled()" in text
    assert 'value != "false"' in text
    # 💡 site_poll は取得（http_get）より前に停止判定で抜ける
    poll = text.split("schedule site_poll {", 1)[1]
    assert poll.index("site_notifications_enabled()") < poll.index("http_get")
    assert "カーソルも進めません" in poll
    # 💡 heartbeat は停止対象外で残る
    assert "schedule heartbeat {" in text
    # 💡 /notify show で停止中であることが分かる
    assert "サイト通知は現在停止中です" in text
    print("site notification stop switch is wired before polling")


if __name__ == "__main__":
    main()
