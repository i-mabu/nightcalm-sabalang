# 📌 月結の参加申請招待リンク生成の回帰検査
"""承認済み申請専用の招待リクエスト取得・1回限り24時間招待の作成・
書き戻し（409時は作成した招待を削除）・無効化削除の配線を確かめる。
サイト通知の停止スイッチとは独立に動くことも合わせて見る。

使い方:
    python scripts/test_tsuyu_application_invite.py
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> None:
    """💡 招待生成ポーリングの配線を確認する。"""
    text = (ROOT / "tsuyu.saba").read_text(encoding="utf-8")
    # 💡 対象サーバー・着地チャンネルはenvで渡し、実IDを書かない
    assert '"NIGHTCALM_TSUYU_INVITE_GUILD_ID"' in text
    assert '"NIGHTCALM_TSUYU_INVITE_CHANNEL_ID"' in text
    # 💡 招待ポーリングは通知停止スイッチと独立したschedule
    poll = text.split("schedule invite_poll {", 1)[1].split(
        "schedule guild_blacklist_check {", 1)[0]
    assert "site_notifications_enabled()" not in poll
    assert "guild.id != invite_guild_id" in poll
    # 💡 連携API契約どおりの取得・書き戻し・無効化完了
    assert "/api/integration/invite-requests" in poll
    assert "/api/integration/invites/{request_id}" in poll
    assert "/api/integration/invites/{request_id}/deleted" in poll
    assert 'bearer_env: "YANAGI_INTEGRATION_SECRET"' in poll
    # 💡 1回限り・24時間・uniqueで作成し、期限も書き戻す
    assert "max_age: 86400, max_uses: 1, unique: true" in poll
    assert "discordInviteUrl: invite.url" in poll
    assert "expiresAt: add_seconds(now(), 86400)" in poll
    # 💡 先勝ちで負けた（409）ら自分が作った招待を削除する
    assert "write.status == 409" in poll
    assert "discard_invite(invite.code, application_number)" in poll
    # 💡 無効化はURLからコードを取り出してDiscord側で削除する
    assert "invite_code_from_url" in text
    assert "delete_invite code" in text
    assert 'error.message contains "404"' in text
    # 💡 招待リンク本体をログへ出さない
    for line in text.splitlines():
        if "log " in line or "log warn" in line:
            assert "invite.url" not in line
            assert "invite.code" not in line
            assert "discordInviteUrl" not in line
    print("tsuyu application invite polling is wired")


if __name__ == "__main__":
    main()
