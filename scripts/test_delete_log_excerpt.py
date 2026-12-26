# 📌 メッセージ削除ログの抜粋表示の回帰検査
"""影縫のmessage_delete通知が長文を全文再投稿しないか確かめる。

使い方:
    python scripts/test_delete_log_excerpt.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


def descriptions(result) -> list[str]:
    """💡 送信された埋め込みの説明を集める。"""
    return [
        embed.get("description", "")
        for action in result.actions
        for embed in action.embeds
    ]


def main() -> None:
    """💡 偽Discordで長文と本文なしの削除を流し、通知本文を検査する。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000009", name="log")
        channel = FakeChannel(
            id="200000000000000010", name="chat")
        guild = FakeGuild(channels=[log_channel, channel])
        operator = FakeMember(permissions={"manage_guild"})
        fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": log_channel},
            member=operator, guild=guild)
        author = FakeMember(
            id="100000000000000002", name="poster")

        # 💡 長文は先頭500文字までの抜粋になり、末尾は載らない
        long_text = "あ" * 600 + "末尾の目印"
        result = fake.dispatch_message_delete(
            long_text, author=author, channel=channel, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        assert "末尾の目印" not in text, (
            f"長文が全文再投稿されています: {len(text)}文字")
        assert "…" in text, f"省略表示がありません: {text[:120]}"
        assert "<@100000000000000002>" in text, (
            f"投稿者が分かりません: {text[:200]}")
        assert "<#200000000000000010>" in text, (
            f"チャンネルが分かりません: {text[:200]}")
        assert "添付: 0件／埋め込み: 0件" in text, (
            f"添付・埋め込み件数がありません: {text[:300]}")
        assert "メッセージID:" in text, (
            f"メッセージIDがありません: {text[:300]}")

        # 💡 本文なし（埋め込みのみ等）でも項目が分かる
        result = fake.dispatch_message_delete(
            "", author=author, channel=channel, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        assert "（本文なし）" in text, (
            f"本文なし表示がありません: {text[:300]}")
        assert "<@100000000000000002>" in text, (
            f"投稿者が分かりません: {text[:200]}")
        print("delete log excerpt ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
