# 📌 ログ文面の見やすさの回帰検査
"""影縫のログが種別コード・ISO時刻・埋め込み全ダンプを
出さず、一目で分かる短い形か確かめる。

使い方:
    python scripts/test_log_readability.py
"""

from __future__ import annotations

import pathlib
import re

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeMessage,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source


def embeds(result) -> list[dict]:
    """💡 送信された埋め込みを集める。"""
    return [
        embed
        for action in result.actions
        for embed in action.embeds
    ]


def main() -> None:
    """💡 VC入室埋め込みの削除など、実画面で見にくかった形を流す。"""
    # 💡 全5体の埋め込みフッターは
    # 💡 「Bot名 | 夜凪 • ○○○○年 ○月○日 ○時○分」形式のみ
    # 💡 （日時はnow_jst_text()で日本時間へ整形し、
    # 💡 Discord標準タイムスタンプは付けません）
    bot_names = {
        "seito.saba": "星燈",
        "kagenui.saba": "影縫",
        "tsuyu.saba": "月結",
        "kotonoha.saba": "言ノ葉",
        "tsumugikoto.saba": "紡言",
    }
    total_embeds = 0
    for saba_name in sorted(bot_names):
        # 💡 分割ファイル（parts/配下）も含めて数えます
        lines = read_bot_source(saba_name).splitlines()
        embed_lines = [
            line for line in lines
            if re.search(r"\bembed\s*\{", line)
        ]
        footers = [
            line.strip() for line in lines
            if line.strip().startswith("footer ")
        ]
        total_embeds += len(embed_lines)
        # 💡 埋め込み1件につきフッター1件。付け忘れを数で検出します
        assert len(footers) == len(embed_lines), (
            f"{saba_name}: embed={len(embed_lines)} footer={len(footers)}")
        assert not any(
            line.strip() == "timestamp now" for line in lines), (
            f"{saba_name}: timestamp now が残っています")
        expected = (
            f'footer "{bot_names[saba_name]} | 夜凪 • '
            '{now_jst_text()}"')
        for footer in footers:
            assert footer == expected, f"{saba_name}: {footer}"
    # 🎙️ 言ノ葉・紡言の辞書ページ案内と文字起こし失敗案内が増えて108件
    assert total_embeds == 108, total_embeds
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000009", name="log")
        channel = FakeChannel(
            id="200000000000000010", name="join-log")
        guild = FakeGuild(channels=[log_channel, channel])
        operator = FakeMember(permissions={"manage_guild"})
        fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": log_channel},
            member=operator, guild=guild)
        bot = FakeMember(
            id="100000000000000005", name="影縫", bot=True)

        # 💡 スクリーンショット再現: VC入室ログ埋め込みが消えた場合
        message = FakeMessage(
            content="", author=bot, channel=channel, guild=guild,
            deleted=True,
            embeds=[{
                "title": "🎙️ VC入室",
                "description": "<@100000000000000006> → 評議の座",
                "color": 0x57F287,
                "timestamp": "2026-12-27T03:41:19+00:00",
                "footer": "影縫 | 夜凪 • 2026年 12月27日 12時41分",
                "fields": [
                    {"name": "種別", "value": "voice_join",
                     "inline": True},
                ],
            }])
        result = fake.dispatch_event(
            "message_delete",
            {"message": message, "author": bot, "member": bot,
             "channel": channel, "guild": guild},
            member=bot, guild=guild)
        found = embeds(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        embed = found[0]
        text = embed.get("description", "")
        assert embed.get("title") == "🗑️ メッセージ削除", embed
        assert re.fullmatch(
            r"影縫 \| 夜凪 • \d{4}年 \d{2}月\d{2}日 "
            r"\d{2}時\d{2}分",
            embed.get("footer", "")), embed
        assert not embed.get("fields"), (
            f"種別フィールドが残っています: {embed}")
        assert "**埋め込み** 🎙️ VC入室" in text, text
        assert "評議の座" in text, text
        for absent in (
                "voice_join", "message_delete", "種別", "#57F287",
                "フッター", "2026-12-27T", "（本文なし）",
                "メッセージID", "フィールド"):
            assert absent not in text, (
                f"生データ「{absent}」が出ています: {text}")
        assert len(text.splitlines()) <= 6, (
            f"削除ログが長すぎます: {text}")

        # 💡 通常メッセージ削除も見出し行＋本文だけ
        author = FakeMember(
            id="100000000000000002", name="poster")
        result = fake.dispatch_message_delete(
            "こんにちは", author=author, channel=channel,
            guild=guild)
        found = embeds(result)
        assert len(found) == 1, found
        text = found[0].get("description", "")
        assert text.splitlines()[-1] == "> こんにちは", text
        assert "内容（先頭" not in text, text
        assert not found[0].get("fields"), found[0]

        print("log readability ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
