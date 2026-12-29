# 📌 一時VC削除猶予（対象サーバーだけ残し、再入室で取消）の回帰検査
"""猶予が有効なサーバーでは空の一時VCをすぐ消さず、猶予経過後に
定期掃除で消すこと、再入室で猶予が取り消されること、猶予が
無効なサーバーでは従来どおり即時削除されることを確かめる。

使い方:
    python scripts/test_temp_vc_grace.py
"""

from __future__ import annotations

import pathlib
from datetime import timedelta

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent
GRACE_GUILD_ID = "300000000000000001"


# 💡 ロビーと一時VCを用意する共通の組み立て
def build(environ: dict[str, str]):
    """💡 偽Discord・サーバー・ロビーを作り、一時VCを1件生成する。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"),
                       environ=environ)
    category = FakeChannel(
        id="200000000000000051", name="cat", type="category")
    lobby = FakeChannel(
        id="200000000000000052", name="lobby", type="voice",
        category=category)
    guild = FakeGuild(id=GRACE_GUILD_ID, channels=[category, lobby])
    operator = FakeMember(permissions={"manage_guild"})
    fake.run_command(
        "vc-auto set",
        {"lobby": lobby, "mode": "numbered", "base": "甲の宴"},
        member=operator, guild=guild)
    member = FakeMember(id="100000000000000201", name="joiner")
    before_ids = {channel.id for channel in guild.channels}
    fake.dispatch_voice_state(
        member, before_channel=None, after_channel=lobby, guild=guild)
    created = [channel for channel in guild.channels
               if channel.id not in before_ids]
    assert len(created) == 1, f"一時VCが1件作られていません: {created}"
    return fake, guild, member, created[0], operator


# 💡 猶予有効サーバー: 残る・再入室で取消・経過後に消える
def check_grace() -> None:
    """💡 空になっても残り、再入室で猶予が延び、経過後に消える。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "猶予中のはずの一時VCが消えています"
        # 💡 猶予の途中（9分）では定期掃除でも消えない
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "猶予経過前の一時VCが消えています"
        # 💡 再入室で猶予が取り消され、退出から数え直しになる
        fake.dispatch_voice_state(
            member, before_channel=None, after_channel=temp, guild=guild)
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "再入室で猶予が取り消されていません"
        # 💡 保全（hold）中は猶予を過ぎても消えない（通報対応用）
        fake.run_command(
            "vc-auto hold", {"target": temp},
            member=operator, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=1200))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "保全中の一時VCが消えています"
        # 💡 保全解除で猶予を数え直し、経過後に定期掃除で消える
        fake.run_command(
            "vc-auto release", {"target": temp},
            member=operator, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "保全解除直後の一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=120))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "猶予経過後の一時VCが消えていません"
        print("temp vc grace ok")
    finally:
        fake.close()


# 💡 既定の猶予は3日（envの秒数未設定でも日単位で残る）
def check_default_grace() -> None:
    """💡 秒数未設定では3日残り、経過後に定期掃除で消える。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
    })
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(days=2, hours=23))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "既定3日の猶予前に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "既定3日の猶予経過後に一時VCが消えていません"
        print("temp vc grace default 3days ok")
    finally:
        fake.close()


# 💡 猶予無効サーバー: 従来どおり即時削除
def check_no_grace() -> None:
    """💡 対象サーバー以外では空になったらすぐ消える。"""
    fake, guild, member, temp, operator = build({})
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert temp.deleted, "猶予無効なのに一時VCが残っています"
        print("temp vc no-grace ok")
    finally:
        fake.close()


# 💡 猶予無効サーバーでも保全（hold）は効き、解除で即時削除される
def check_hold_without_grace() -> None:
    """💡 通報保全が猶予設定に依存しないことを確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        fake.run_command(
            "vc-auto hold", {"target": temp},
            member=operator, guild=guild)
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "保全中の一時VCが消えています（猶予無効）"
        fake.run_command(
            "vc-auto release", {"target": temp},
            member=operator, guild=guild)
        assert temp.deleted, "保全解除後に一時VCが消えていません（猶予無効）"
        print("temp vc hold without grace ok")
    finally:
        fake.close()


# 💡 猶予開始後にenv対象から外れても、開始時の猶予どおり残る
def check_grace_survives_env_removal() -> None:
    """💡 env付け外しで保全中VCが一斉削除されないことを確かめる。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        # 💡 運用ミスで対象サーバー設定が外れた状態を再現する
        fake._environ["NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS"] = ""
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "env対象外になった途端に猶予中の一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=120))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "開始時の猶予経過後も一時VCが残っています"
        print("temp vc grace survives env removal ok")
    finally:
        fake.close()


# 💡 Botだけ残っても猶予は始まり、Botの再入室で延びない
def check_bot_only_grace() -> None:
    """💡 読み上げBotの居残りで保全が始まらない形を防ぐ。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        reader_bot = FakeMember(
            id="100000000000000299", name="reader", bot=True)
        temp.members = [reader_bot]
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "Botだけ残った一時VCが即時削除されています"
        # 💡 Botが入り直しても猶予は取り消されない
        fake.dispatch_voice_state(
            reader_bot, before_channel=None, after_channel=temp,
            guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=660))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, \
            "Botだけ残った一時VCが猶予経過後も消えていません"
        print("temp vc bot-only grace ok")
    finally:
        fake.close()


# 💡 生成先カテゴリーが消えていたら、全体に見える場所へ作らない
def check_missing_category_aborts() -> None:
    """💡 カテゴリー消失時に無所属の一時VCを作らないことを確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        lobby = [channel for channel in guild.channels
                 if channel.name == "lobby"][0]
        category = lobby.category
        guild.channels = [
            channel for channel in guild.channels
            if channel is not category]
        before_ids = {channel.id for channel in guild.channels}
        other = FakeMember(id="100000000000000298", name="other")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=lobby, guild=guild)
        created = [channel for channel in guild.channels
                   if channel.id not in before_ids]
        assert created == [], \
            f"カテゴリー消失時に一時VCが作られています: {created}"
        print("temp vc missing category abort ok")
    finally:
        fake.close()


# 💡 猶予無効でも定期掃除が削除失敗分の受け皿になる
def check_schedule_sweep_without_grace() -> None:
    """💡 削除失敗で残った空の一時VCを定期掃除で消す。"""
    from sabalang.errors import SabaError
    fake, guild, member, temp, operator = build({})
    try:
        original_delete = fake.adapter.delete_channel

        def failing_delete(channel, options):
            raise SabaError("削除できませんでした（テスト）")

        fake.adapter.delete_channel = failing_delete
        try:
            fake.dispatch_voice_state(
                member, before_channel=temp, after_channel=None,
                guild=guild)
        finally:
            fake.adapter.delete_channel = original_delete
        assert not temp.deleted, "削除失敗のはずが消えています"
        # 💡 再試行間隔を過ぎたら定期掃除で消える
        fake.set_clock(fake.clock + timedelta(seconds=180))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "定期掃除で一時VCが消えていません（猶予無効）"
        print("temp vc schedule sweep without grace ok")
    finally:
        fake.close()


# 💡 ロビー登録の生成先はカテゴリーだけ受け付ける
def check_lobby_category_validation() -> None:
    """💡 通常チャンネルを生成先に指定したら拒否される。"""
    fake, guild, member, temp, operator = build({})
    try:
        lobby = [channel for channel in guild.channels
                 if channel.name == "lobby"][0]
        text_channel = FakeChannel(
            id="200000000000000099", name="text", type="text")
        guild.channels.append(text_channel)
        result = fake.run_command(
            "vc-auto set",
            {"lobby": lobby, "category": text_channel},
            member=operator, guild=guild)
        texts = [action.text for action in result.actions]
        assert any("カテゴリーを指定" in text for text in texts), texts
        result = fake.run_command(
            "vc-auto set",
            {"lobby": lobby, "category": lobby.category},
            member=operator, guild=guild)
        texts = [action.text for action in result.actions]
        assert any("登録しました" in text for text in texts), texts
        print("temp vc lobby category validation ok")
    finally:
        fake.close()


def main() -> None:
    """💡 猶予あり・なしの両方を流す。"""
    check_grace()
    check_default_grace()
    check_no_grace()
    check_hold_without_grace()
    check_grace_survives_env_removal()
    check_bot_only_grace()
    check_missing_category_aborts()
    check_schedule_sweep_without_grace()
    check_lobby_category_validation()


if __name__ == "__main__":
    main()
