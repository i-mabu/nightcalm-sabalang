# 📌 メッセージ削除ログの抜粋・メディア表示の回帰検査
"""影縫のmessage_delete通知が長文を全文再投稿せず、
画像・動画・埋め込み・スタンプ等の内訳を出すか確かめる。

使い方:
    python scripts/test_delete_log_excerpt.py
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
    FakeSticker,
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


def attachment_names(result) -> list[str]:
    """💡 再添付されたファイル名を集める。"""
    return [item.get("filename", "") for item in result.attachments]


def main() -> None:
    """💡 偽Discordで各種削除を流し、通知本文と再添付を検査する。"""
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

        def delete(message: FakeMessage):
            """💡 任意の内容で削除イベントを流す。"""
            return fake.dispatch_event(
                "message_delete",
                {"message": message, "author": author,
                 "member": author, "channel": channel,
                 "guild": guild},
                member=author, guild=guild)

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
        assert "メッセージID" not in text, (
            f"メッセージIDが出ています: {text[:300]}")
        assert "投稿" in text and "T" not in text.splitlines()[0], (
            f"投稿時刻が日本時間表記ではありません: {text[:300]}")

        # 💡 本文なし（埋め込みのみ等）でも見出し行だけで済む
        result = fake.dispatch_message_delete(
            "", author=author, channel=channel, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        assert "（本文なし）" not in text, (
            f"本文なし表示が出ています: {text[:300]}")
        assert "<@100000000000000002>" in text, (
            f"投稿者が分かりません: {text[:200]}")

        # 💡 画像・動画・音声・その他ファイルの詳細と再添付
        media = FakeMessage(
            content="メディア付き", author=author, channel=channel,
            guild=guild, deleted=True,
            attachments=[
                FakeAttachment(
                    filename="photo.png", size=1536000,
                    content_type="image/png", width=800, height=600,
                    description="テスト画像"),
                FakeAttachment(
                    filename="movie.mp4", size=5242880,
                    content_type="video/mp4", width=1280, height=720,
                    duration_seconds=12.5),
                FakeAttachment(
                    filename="voice.ogg", size=204800,
                    content_type="audio/ogg", duration_seconds=3.0),
                FakeAttachment(
                    filename="data.zip", size=10240,
                    content_type="application/zip"),
                FakeAttachment(
                    filename="huge.mp4", size=20_000_000,
                    content_type="video/mp4"),
            ])
        result = delete(media)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        for expected in (
                "**添付（5件・うち3件を再添付↓）**",
                "🖼️ 画像 photo.png", "1.5 MB",
                "800×600", "説明: テスト画像",
                "🎬 動画 movie.mp4", "1280×720", "12.5秒",
                "🎵 音声 voice.ogg", "📎 ファイル data.zip",
                "ID 700000000000000001"):
            assert expected in text, (
                f"「{expected}」がありません: {text[:600]}")
        # 💡 上限内のメディアだけ再添付し、その他と巨大動画は除く
        names = attachment_names(result)
        assert names == ["photo.png", "movie.mp4", "voice.ogg"], (
            f"再添付が想定と違います: {names}")

        # 💡 埋め込み・スタンプ・返信元・メンション・リアクション
        reference = FakeMessage(
            content="元の投稿です", author=operator, channel=channel,
            guild=guild, id="400000000000000099")
        rich = FakeMessage(
            content="", author=author, channel=channel, guild=guild,
            deleted=True, reference=reference,
            mentions=[operator], pinned=True,
            embeds=[{
                "title": "📣 募集",
                "description": "募集の説明文です",
                "url": "https://example.com/recruit",
            }],
            stickers=[FakeSticker(name="saba", format="png")],
            reactions=[{"emoji": "👍", "count": 3}])
        result = delete(rich)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        for expected in (
                "**投稿者** <@100000000000000002>（@poster）",
                "**チャンネル** <#200000000000000010>",
                "**埋め込み** 📣 募集",
                "募集の説明文です", "https://example.com/recruit",
                "**スタンプ** saba", "**返信元**",
                "元の投稿です", "**メンション**",
                "👍×3", "ピン留め"):
            assert expected in text, (
                f"「{expected}」がありません: {text[:800]}")
        # 💡 URLは単独行で、補足までリンク化されない
        assert "https://example.com/recruit" in text.splitlines(), (
            f"URLが単独行ではありません: {text[:800]}")

        # 💡 投稿時に一時保存したメディアは削除後も再添付できる
        fake.dispatch_message(
            "一時保存の確認", author=author, channel=channel,
            guild=guild,
            attachments=[FakeAttachment(
                filename="cached.png", size=2048,
                content_type="image/png", width=64, height=64,
                data=b"\x89PNG" + b"\x00" * 2044)])
        cached = FakeMessage(
            content="一時保存の確認", author=author, channel=channel,
            guild=guild, deleted=True,
            attachments=[FakeAttachment(
                filename="cached.png", size=2048,
                content_type="image/png", width=64, height=64)])
        result = delete(cached)
        names = attachment_names(result)
        assert names == ["cached.png"], (
            f"一時保存からの再添付ができていません: {names}")
        found = descriptions(result)
        assert "再添付" in found[0], (
            f"再添付の案内がありません: {found[0][:600]}")

        # 💡 再添付できない添付は、元の添付URLと添付IDを代替記録に残す
        # 💡 再添付できない添付は、1行のリンク付きで代替記録に残す
        huge_only = FakeMessage(
            content="巨大動画", author=author, channel=channel,
            guild=guild, deleted=True, id="400000000000000555",
            attachments=[FakeAttachment(
                id="700000000000000099", filename="huge.mp4",
                size=20_000_000, content_type="video/mp4",
                width=854, height=480, duration_seconds=9.4,
                url=("https://cdn.discordapp.com/attachments/"
                     "111/222/huge.mp4?ex=abc&is=def&hm=ghi"))])
        result = delete(huge_only)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        for expected in (
                "**添付（1件・再添付失敗・リンクは期限付き）**",
                "🎬 動画 [huge.mp4](https://cdn.discordapp.com/attachments/"
                "111/222/huge.mp4?ex=abc&is=def&hm=ghi)",
                "854×480", "9.4秒",
                "ID 700000000000000099"):
            assert expected in text, (
                f"「{expected}」がありません: {text[:800]}")
        assert "元の添付URL" not in text, text
        assert text.count("700000000000000099") == 1, text
        assert attachment_names(result) == [], (
            f"上限超えが再添付されています: {attachment_names(result)}")

        # 💡 本文が画像のみなら空行を挟まず、本当に19 Bの添付は19 Bと表示する
        image_only = FakeMessage(
            content="", author=author, channel=channel, guild=guild,
            deleted=True, id="400000000000000556",
            attachments=[FakeAttachment(
                id="700000000000000088", filename="photo.png",
                size=19, content_type="image/png",
                width=1179, height=2556)])
        result = delete(image_only)
        found = descriptions(result)
        assert len(found) == 1, found
        lines = found[0].splitlines()
        assert "" not in lines, f"画像のみで空行があります: {lines}"
        assert "19 B" in found[0], found[0]
        assert "1179×2556" in found[0], found[0]

        # 💡 IR VM（19フィールドのattachment辞書）で19 B表示と合計16MB上限が効くこと
        from sabalang.ir import compile_program
        from sabalang.ir_vm import IrVm
        vm = IrVm(compile_program(program))

        def make_ir_att(idx: int, size: int) -> dict:
            return {
                "id": f"7000000000000000{idx:02d}",
                "name": f"file{idx}.png",
                "filename": f"file{idx}.png",
                "url": f"https://cdn.discordapp.com/attachments/111/222/file{idx}.png",
                "proxy_url": "",
                "size": size,
                "content_type": "image/png",
                "extension": "png",
                "width": 800,
                "height": 600,
                "duration_seconds": 0,
                "description": "",
                "spoiler": False,
                "is_image": True,
                "is_video": False,
                "is_audio": False,
                "waveform": "",
                "title": "",
                "flags": 0,
            }

        att_19 = make_ir_att(1, 19)
        assert len(att_19) == 19
        ir_summary_19 = vm._expr(
            {"kind": "call", "name": "attachment_summary_mode", "args": [
                {"kind": "var", "name": "m"},
                {"kind": "literal", "value": "normal"},
                {"kind": "literal", "value": 0},
            ]},
            {"m": {"id": "400000000000000901", "attachments": [att_19], "attachment_count": 1}},
        )
        assert "19 B" in ir_summary_19, ir_summary_19

        att_mb = make_ir_att(2, 1_572_864)
        ir_summary_mb = vm._expr(
            {"kind": "call", "name": "attachment_summary_mode", "args": [
                {"kind": "var", "name": "m"},
                {"kind": "literal", "value": "normal"},
                {"kind": "literal", "value": 0},
            ]},
            {"m": {"id": "400000000000000902", "attachments": [att_mb], "attachment_count": 1}},
        )
        assert "1.5 MB" in ir_summary_mb and "19 B" not in ir_summary_mb, ir_summary_mb

        # 💡 6 MB x 3 = 18 MB > 16 MB（16777216 B）のため先頭2件だけ再添付対象になる
        ir_over = {
            "id": "400000000000000903",
            "attachments": [
                make_ir_att(1, 6 * 1024 * 1024),
                make_ir_att(2, 6 * 1024 * 1024),
                make_ir_att(3, 6 * 1024 * 1024),
            ],
            "attachment_count": 3,
        }
        selected = vm._expr(
            {"kind": "call", "name": "reattach_files", "args": [{"kind": "var", "name": "m"}]},
            {"m": ir_over},
        )
        assert [a["filename"] for a in selected] == ["file1.png", "file2.png"], selected

        # 💡 埋め込みは要点だけ（種別・色・フッター・時刻は出さない）
        detail = FakeMessage(
            content="", author=author, channel=channel, guild=guild,
            deleted=True,
            embeds=[{
                "title": "詳細つき",
                "description": "説明です",
                "url": "https://example.com/page?token=secret-value",
                "color": 0x5865F2,
                "timestamp": "2026-12-27T01:00:00+00:00",
                "footer": "フッター文",
                "author": "著者名",
                "thumbnail": "https://example.com/thumb.png",
                "image": "https://example.com/image.png",
                "image_width": 640, "image_height": 480,
                "fields": [
                    {"name": "項目1", "value": "値1", "inline": True},
                    {"name": "項目2", "value": "値2"},
                ],
            }])
        result = delete(detail)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        for expected in (
                "詳細つき", "項目1: 値1",
                "項目2: 値2", "画像あり",
                "https://example.com/page?…（秘匿のため省略）"):
            assert expected in text, (
                f"「{expected}」がありません: {text[:900]}")
        assert "secret-value" not in text, (
            f"秘匿クエリがそのまま出ています: {text[:900]}")
        # 💡 「画像あり」はURLと同じ行に無く、リンク範囲へ入らない
        for line in text.splitlines():
            if "example.com/page" in line:
                assert "画像あり" not in line, (
                    f"画像ありがURL行に混ざっています: {line}")
        assert "example.com/image.png" not in text, (
            "画像URLは有無だけを出す想定です")
        for absent in ("色 #", "フッター", "2026-12-27T", "著者名"):
            assert absent not in text, (
                f"生データ「{absent}」が出ています: {text[:900]}")

        # 💡 本文が同じで埋め込みが増えただけ（リンク自動展開）は記録しない
        fake.run_command(
            "logs set",
            {"event": "message_edit", "channel": log_channel},
            member=operator, guild=guild)
        before_msg = FakeMessage(
            content="同じ本文", author=author, channel=channel,
            guild=guild)
        after_msg = FakeMessage(
            content="同じ本文", author=author, channel=channel,
            guild=guild,
            embeds=[{"title": "後から付いた埋め込み",
                     "footer": "編集フッター"}])
        result = fake.dispatch_event(
            "message_edit",
            {"message": after_msg, "before": before_msg,
             "after": after_msg, "author": author, "member": author,
             "channel": channel, "guild": guild},
            member=author, guild=guild)
        found = descriptions(result)
        assert len(found) == 0, (
            f"自動展開だけで編集ログが出ています: {found}")

        print("delete log excerpt ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
