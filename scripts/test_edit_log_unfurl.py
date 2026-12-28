# 📌 編集ログのリンク自動展開除外と表示切り分けの回帰検査
"""影縫のmessage_edit通知が、Discordのリンク埋め込み自動展開だけでは
出ず、本文編集・添付削除・埋め込み削除や内容変更では出るか確かめる。
あわせて投稿者・チャンネル・本文のラベル切り分けと、埋め込みURLが
単独行で補足までリンク化されない形かも検査する。

使い方:
    python scripts/test_edit_log_unfurl.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeAttachment,
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeMessage,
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
    """💡 偽Discordで各種編集を流し、記録の有無と表示を検査する。"""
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
            {"event": "message_edit", "channel": log_channel},
            member=operator, guild=guild)
        author = FakeMember(
            id="100000000000000002", name="poster")
        bot_author = FakeMember(
            id="100000000000000003", name="somebot", bot=True)

        def edit(before: FakeMessage, after: FakeMessage):
            """💡 任意の前後で編集イベントを流す。"""
            return fake.dispatch_event(
                "message_edit",
                {"message": after, "before": before, "after": after,
                 "author": after.author, "member": after.author,
                 "channel": channel, "guild": guild},
                member=after.author, guild=guild)

        def msg(content: str, **kwargs) -> FakeMessage:
            """💡 既定の投稿者・チャンネルでメッセージを作る。"""
            kwargs.setdefault("author", author)
            return FakeMessage(
                content=content, channel=channel, guild=guild,
                **kwargs)

        link = "https://x.com/example/status/1"
        unfurled = [{
            "title": "投稿の題名",
            "description": "投稿の説明",
            "url": link,
            "image": "https://example.com/card.png",
        }]

        # 💡 リンク投稿へ埋め込みが後から付いただけでは記録しない
        result = edit(msg(link), msg(link, embeds=unfurled))
        assert descriptions(result) == [], (
            f"自動展開だけで編集ログが出ています: {descriptions(result)}")

        # 💡 埋め込みが複数増えただけでも記録しない
        result = edit(
            msg(link),
            msg(link, embeds=unfurled + [{"title": "2件目"}]))
        assert descriptions(result) == [], (
            f"埋め込み追加だけで編集ログが出ています: "
            f"{descriptions(result)}")

        # 💡 何も変わっていなければ記録しない
        result = edit(msg("同じ"), msg("同じ"))
        assert descriptions(result) == [], (
            f"無変更で編集ログが出ています: {descriptions(result)}")

        # 💡 本文編集は記録し、投稿者・チャンネル・本文を切り分ける
        result = edit(
            msg(f"前の本文 {link}"),
            msg(f"後の本文 {link}", embeds=unfurled))
        found = descriptions(result)
        assert len(found) == 1, f"本文編集ログが出ていません: {found}"
        text = found[0]
        for expected in (
                "**投稿者** テスター（@poster・<@100000000000000002>）",
                "**チャンネル** chat（<#200000000000000010>）",
                "**変更前**", f"前の本文 {link}",
                "**変更後**", f"後の本文 {link}",
                "**埋め込み** 投稿の題名", "画像あり"):
            assert expected in text, (
                f"「{expected}」がありません: {text[:900]}")
        # 💡 URLは単独行で、「／画像あり」までリンク化されない
        assert link in text.splitlines(), (
            f"埋め込みURLが単独行ではありません: {text[:900]}")
        for line in text.splitlines():
            if line == link:
                continue
            assert "／画像あり" not in line or link not in line, (
                f"画像ありがURLへ続いています: {line}")

        # 💡 添付の削除（件数減少）は本文同一でも記録する
        attachment = FakeAttachment(
            filename="photo.png", size=2048,
            content_type="image/png", width=64, height=64)
        result = edit(
            msg("添付あり", attachments=[attachment]),
            msg("添付あり"))
        found = descriptions(result)
        assert len(found) == 1, f"添付削除ログが出ていません: {found}"
        assert "**本文** 変わっていません" in found[0], (
            f"本文不変の案内がありません: {found[0][:600]}")

        # 💡 埋め込みの削除（件数減少）は本文同一でも記録する
        result = edit(msg(link, embeds=unfurled), msg(link))
        found = descriptions(result)
        assert len(found) == 1, f"埋め込み削除ログが出ていません: {found}"
        assert "**本文** 変わっていません" in found[0], (
            f"本文不変の案内がありません: {found[0][:600]}")

        # 💡 同件数での埋め込み内容変更は記録する
        result = edit(
            msg(link, embeds=[{"title": "変更前の題名"}]),
            msg(link, embeds=[{"title": "変更後の題名"}]))
        found = descriptions(result)
        assert len(found) == 1, (
            f"埋め込み内容変更ログが出ていません: {found}")
        assert "変更後の題名" in found[0], (
            f"変更後の埋め込みが出ていません: {found[0][:600]}")

        # 💡 Bot投稿の編集は従来どおり記録しない
        result = edit(
            msg("botの前", author=bot_author),
            msg("botの後", author=bot_author))
        assert descriptions(result) == [], (
            f"Bot編集でログが出ています: {descriptions(result)}")

        print("edit log unfurl ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
