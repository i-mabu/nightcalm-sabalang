# 📌 年越しカウントダウンと年越し限定おみくじの回帰検査
"""星燈の年越し企画を偽Discordで確かめる。

- 事前確認サーバーでは、あと4分（準備）→あと3分（月明かり）→
  あと2分（夜桜）→あと1分→あと10秒→最終形の順に同じメッセージが
  編集更新され、おみくじサンプルも投稿される
- 本番想定サーバーでは12月31日23時50分に準備シーンで投稿され、
  1分ごとに編集され（あと3分で月明かり、あと2分で夜桜）、
  23時59分50秒であと10秒、0時0分で開設直後の挨拶の最終形になる
- 対象外サーバー・期間外では何も投稿されない
- 年越し期間（1月1日〜3日）と事前確認サーバーでは、おみくじが
  AA付き限定表示になる。元日だけ「大吉」の代わりに「初日の出」が
  出ることがあり、願い事などの欄付きで表示される。結果は
  全員に見える形（ephemeralでない）で返る
- 最終形への🎍リアクションは元日0時30分台に集計され、記録先
  チャンネル（本番は新宵語り）へ「一緒に年を越した人たち」として
  投稿される（Botは除く・重複なし）
- 0時台前半に止まっていても最終形は0時29分まで復旧投稿され、
  足跡集計は失敗・停止時も2時59分まで再試行される
- env未設定・投稿先チャンネル不在では何も投稿されず、
  事前確認envへ本番対象を誤って入れても事前確認投稿は出ない

使い方:
    python scripts/test_newyear.py
"""

from __future__ import annotations

import os
import pathlib
from datetime import datetime, timedelta, timezone

# 💡 bearer_envは実環境変数を見るため、検査用のダミーを入れておく
os.environ.setdefault("YANAGI_INTEGRATION_SECRET", "test-secret")

from sabalang.fake import (FakeChannel, FakeDiscord, FakeGuild,
                           FakeMember)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9))
PROD_GUILD = "300000000000000001"
PREVIEW_GUILD = "300000000000000002"
OTHER_GUILD = "300000000000000003"
CHANNEL = "200000000000000101"
OMIKUJI_CHANNEL = "200000000000000102"


def embed_texts(result) -> list[str]:
    """💡 アクションの埋め込みタイトルと説明を集める。"""
    texts = []
    for action in result.actions:
        for embed in getattr(action, "embeds", []) or []:
            texts.append(embed.get("title", ""))
            texts.append(embed.get("description", ""))
            for field in embed.get("fields", []) or []:
                texts.append(field.get("name", ""))
                texts.append(field.get("value", ""))
    return texts


def add_footprint_reactions(channel) -> None:
    """💡 最終形メッセージへ🎍リアクション（人2人＋Bot1体）を付ける。"""
    message = channel.messages[0]
    message.reaction_users["🎍"] = [
        FakeMember(id="100000000000000011", display_name="あかり"),
        FakeMember(id="100000000000000012", display_name="そら"),
        FakeMember(id="100000000000000013", display_name="星燈",
                   bot=True),
    ]


def build(environ: dict[str, str], guild_id: str):
    """💡 偽Discordとサーバーを用意する。"""
    channel = FakeChannel(id=CHANNEL, name="announce")
    omikuji = FakeChannel(id=OMIKUJI_CHANNEL, name="omikuji")
    guild = FakeGuild(id=guild_id, name="夜凪",
                      channels=[channel, omikuji])
    fake = FakeDiscord(load_program(ROOT / "seito.saba"),
                       environ=environ)
    return fake, guild, channel, omikuji


def base_environ() -> dict[str, str]:
    """💡 共通の環境変数。"""
    return {
        "NIGHTCALM_ALLOWED_GUILD_IDS":
            f"{PROD_GUILD},{PREVIEW_GUILD},{OTHER_GUILD}",
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
        "NIGHTCALM_OMIKUJI_CHANNEL_IDS": OMIKUJI_CHANNEL,
        "NIGHTCALM_NEWYEAR_GUILD_IDS": PROD_GUILD,
        "NIGHTCALM_NEWYEAR_CHANNEL_ID": CHANNEL,
        "NIGHTCALM_NEWYEAR_PREVIEW_GUILD_IDS": PREVIEW_GUILD,
        "NIGHTCALM_NEWYEAR_PREVIEW_CHANNEL_ID": CHANNEL,
        "NIGHTCALM_NEWYEAR_FOOTPRINTS_CHANNEL_ID": CHANNEL,
    }


def check_preview() -> None:
    """💡 事前確認: 全シーン（あと4分→3分→2分→1分→10秒→最終形）。"""
    fake, guild, channel, omikuji = build(base_environ(), PREVIEW_GUILD)
    try:
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        texts = embed_texts(result)
        assert any("式神たちが何か準備している" in text
                   for text in texts), texts
        assert any("あと4分" in text for text in texts), texts
        assert any("開いたばかりの夜凪" in text for text in texts), texts
        assert any("年越し限定おみくじ" in text for text in texts), texts
        assert any("初日の出おみくじ" in text for text in texts), texts
        assert any("願い事" in text for text in texts), texts

        expected = [
            ("月明かりが見えてきました", "あと3分"),
            ("夜桜も咲きはじめました", "あと2分"),
            ("もうすぐ新しい年です", "あと1分"),
        ]
        for title, remaining in expected:
            result = fake.dispatch_schedule(
                "newyear_countdown", guild=guild)
            texts = embed_texts(result)
            assert any(title in text for text in texts), texts
            assert any(remaining in text for text in texts), texts

        # 👣 最終形への🎍リアクションを先に付けておく（編集後も残る）
        add_footprint_reactions(channel)
        # 💡 50秒後のリマインダーであと10秒、さらに10秒で最終形
        result = fake.advance_time(50)
        texts = embed_texts(result)
        assert any("もうすぐ新しい年です" in text
                   for text in texts), texts
        assert any("あと10秒" in text for text in texts), texts
        result = fake.advance_time(10)
        texts = embed_texts(result)
        assert any("あけましておめでとう" in text
                   for text in texts), texts
        assert any("開設して間もない夜凪" in text
                   for text in texts), texts
        assert any("今年も夜凪を" in text for text in texts), texts

        # 👣 最終形の翌分に足跡集計（Botは除き、人だけ記録される）
        # 💡 advance_timeで毎分scheduleも回るため、集計済みの
        # 💡 メッセージ自体を読み戻して確かめる
        final_embed = channel.messages[-1].embeds[0]
        assert "年越しの足跡" in final_embed.get("title", ""), final_embed
        field_texts = [f.get("name", "") + f.get("value", "")
                       for f in final_embed.get("fields", [])]
        assert any("一緒に年を越した人たち" in text
                   for text in field_texts), field_texts
        assert any("あかり" in text and "そら" in text
                   for text in field_texts), field_texts
        assert not any("星燈" in text for text in field_texts), field_texts

        # 💡 集計のあとは再投稿・再編集されない（重複防止）
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)

        # 💡 事前確認サーバーではおみくじもAA付き限定表示
        result = fake.run_command(
            "omikuji", {}, channel=omikuji, guild=guild)
        assert result.actions and all(
            not action.ephemeral for action in result.actions
            if action.kind == "reply"), result.actions
        texts = embed_texts(result)
        assert any("年越し限定おみくじ" in text
                   or "初日の出おみくじ" in text for text in texts), texts
        assert any("🌸" in text or "初日の出" in text
                   for text in texts), texts
        # 🌅 元日扱いの事前確認では「大吉」は出ない
        assert not any("**大吉**" in text for text in texts), texts
        print("newyear preview ok")
    finally:
        fake.close()


def check_production() -> None:
    """💡 本番想定: 23時50分から1分ごと、59分50秒から10秒ごと。"""
    fake, guild, channel, omikuji = build(base_environ(), PROD_GUILD)
    try:
        # 💡 期間外は何も投稿されない
        fake.set_clock(datetime(2026, 12, 29, 20, 0, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)

        fake.set_clock(datetime(2026, 12, 31, 23, 50, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        texts = embed_texts(result)
        assert any("式神たちが何か準備している" in text
                   for text in texts), texts
        assert any("あと10分" in text for text in texts), texts
        assert any("開いたばかりの夜凪" in text for text in texts), texts
        assert not any("事前確認" in text for text in texts), texts

        scenes = {
            57: "月明かりが見えてきました",
            58: "夜桜も咲きはじめました",
            59: "もうすぐ新しい年です",
        }
        for minute in range(51, 60):
            fake.set_clock(
                datetime(2026, 12, 31, 23, minute, tzinfo=JST))
            result = fake.dispatch_schedule(
                "newyear_countdown", guild=guild)
            texts = embed_texts(result)
            assert any(f"あと{60 - minute}分" in text
                       for text in texts), (minute, texts)
            if minute in scenes:
                assert any(scenes[minute] in text
                           for text in texts), (minute, texts)
            else:
                assert any("式神たちが何か準備している" in text
                           for text in texts), (minute, texts)

        # 💡 23時59分50秒であと10秒、0時0分で最終形
        result = fake.advance_time(50)
        texts = embed_texts(result)
        assert any("もうすぐ新しい年です" in text
                   for text in texts), texts
        assert any("あと10秒" in text for text in texts), texts
        result = fake.advance_time(10)
        texts = embed_texts(result)
        assert any("あけましておめでとう" in text
                   for text in texts), texts
        assert any("開設して間もない夜凪" in text
                   for text in texts), texts
        assert any("今年も夜凪を" in text for text in texts), texts

        # 💡 0時台に再実行されても最終形は重複投稿されない
        fake.set_clock(datetime(2027, 1, 1, 0, 1, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)

        # 👣 0時30分に足跡集計、再実行では重複集計されない
        add_footprint_reactions(channel)
        fake.set_clock(datetime(2027, 1, 1, 0, 30, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        texts = embed_texts(result)
        assert any("一緒に年を越した人たち" in text
                   for text in texts), texts
        assert any("あかり" in text and "そら" in text
                   for text in texts), texts
        fake.set_clock(datetime(2027, 1, 1, 0, 31, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)

        # 💡 1月1日はおみくじがAA付き限定表示
        fake.set_clock(datetime(2027, 1, 1, 12, 0, tzinfo=JST))
        result = fake.run_command(
            "omikuji", {}, channel=omikuji, guild=guild)
        texts = embed_texts(result)
        assert any("年越し限定おみくじ" in text for text in texts), texts
        print("newyear production ok")
    finally:
        fake.close()


def check_other_guild() -> None:
    """💡 対象外サーバーでは年越し時刻でも何も投稿されない。"""
    fake, guild, channel, omikuji = build(base_environ(), OTHER_GUILD)
    try:
        fake.set_clock(datetime(2026, 12, 31, 23, 55, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)
        print("newyear other guild ok")
    finally:
        fake.close()


def check_recovery() -> None:
    """💡 停止・再起動を挟んでも最終形と足跡集計が復旧する。"""
    # 💡 0時6分に復旧しても最終形が投稿される
    fake, guild, channel, omikuji = build(base_environ(), PROD_GUILD)
    try:
        fake.set_clock(datetime(2027, 1, 1, 0, 6, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        texts = embed_texts(result)
        assert any("あけましておめでとう" in text
                   for text in texts), texts
        # 💡 足跡集計は0時30分台に止まっていても1時台に再試行される
        add_footprint_reactions(channel)
        fake.set_clock(datetime(2027, 1, 1, 1, 30, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        texts = embed_texts(result)
        assert any("一緒に年を越した人たち" in text
                   for text in texts), texts
        assert any("あかり" in text and "そら" in text
                   for text in texts), texts
        # 💡 集計済みのあとは再集計されない
        fake.set_clock(datetime(2027, 1, 1, 2, 30, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)
        print("newyear recovery ok")
    finally:
        fake.close()


def check_env_safety() -> None:
    """💡 env未設定・投稿先不在・事前確認env誤設定では投稿されない。"""
    # 💡 年越しenvが未設定なら本番・事前確認とも何もしない
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS":
            f"{PROD_GUILD},{PREVIEW_GUILD}",
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
        "NIGHTCALM_OMIKUJI_CHANNEL_IDS": OMIKUJI_CHANNEL,
    }
    for guild_id in (PROD_GUILD, PREVIEW_GUILD):
        fake, guild, channel, omikuji = build(environ, guild_id)
        try:
            fake.set_clock(datetime(2026, 12, 31, 23, 55, tzinfo=JST))
            result = fake.dispatch_schedule(
                "newyear_countdown", guild=guild)
            assert not embed_texts(result), embed_texts(result)
        finally:
            fake.close()

    # 💡 投稿先チャンネルが見つからなければ投稿しない
    environ = base_environ()
    environ["NIGHTCALM_NEWYEAR_CHANNEL_ID"] = "200000000000000999"
    fake, guild, channel, omikuji = build(environ, PROD_GUILD)
    try:
        fake.set_clock(datetime(2026, 12, 31, 23, 50, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)
    finally:
        fake.close()

    # 💡 事前確認envへ本番対象を誤って入れても事前確認投稿は出ない
    environ = base_environ()
    environ["NIGHTCALM_NEWYEAR_PREVIEW_GUILD_IDS"] = PROD_GUILD
    fake, guild, channel, omikuji = build(environ, PROD_GUILD)
    try:
        fake.set_clock(datetime(2026, 12, 29, 20, 0, tzinfo=JST))
        result = fake.dispatch_schedule("newyear_countdown", guild=guild)
        assert not embed_texts(result), embed_texts(result)
        # 💡 おみくじも期間外は通常表示のまま（初日の出扱いにならない）
        result = fake.run_command(
            "omikuji", {}, channel=omikuji, guild=guild)
        texts = embed_texts(result)
        assert any("今日のおみくじ" in text for text in texts), texts
        assert not any("初日の出" in text for text in texts), texts
        print("newyear env safety ok")
    finally:
        fake.close()


def check_omikuji_periods() -> None:
    """💡 おみくじの期間判定（12月31日・1月1日〜3日・1月4日）。"""
    cases = [
        (datetime(2026, 12, 31, 12, 0, tzinfo=JST), False),
        (datetime(2027, 1, 1, 12, 0, tzinfo=JST), True),
        (datetime(2027, 1, 3, 23, 59, tzinfo=JST), True),
        (datetime(2027, 1, 4, 0, 1, tzinfo=JST), False),
    ]
    for moment, limited in cases:
        fake, guild, channel, omikuji = build(
            base_environ(), PROD_GUILD)
        try:
            fake.set_clock(moment)
            result = fake.run_command(
                "omikuji", {}, channel=omikuji, guild=guild)
            texts = embed_texts(result)
            has_limited = any(
                "年越し限定おみくじ" in text
                or "初日の出おみくじ" in text for text in texts)
            assert has_limited == limited, (moment, texts)
            # 💡 元日以外では初日の出は出ない
            if not (moment.month == 1 and moment.day == 1):
                assert not any(
                    "初日の出" in text for text in texts), texts
        finally:
            fake.close()
    print("newyear omikuji periods ok")


def main() -> None:
    """💡 全ての確認を回す。"""
    check_preview()
    check_production()
    check_other_guild()
    check_recovery()
    check_env_safety()
    check_omikuji_periods()
    print("newyear: ok")


if __name__ == "__main__":
    main()
