# 📌 一時VC削除猶予（対象サーバーだけ残し、再入室で取消）の回帰検査
"""猶予が有効なサーバーでは空の一時VCをすぐ消さず、猶予経過後に
定期掃除で消すこと、再入室で猶予が取り消されること、猶予が
無効なサーバーでは空確認を挟んで削除されることを確かめる。
あわせて、音声状態キャッシュのずれで入室中・空の判定が参加者記録と
食い違っても、空の一時VCが残り続けたり在室中のVCが即時削除されたり
しないことを確かめる。

使い方:
    python scripts/test_temp_vc_grace.py
"""

from __future__ import annotations

import pathlib
import tempfile
from datetime import timedelta

from sabalang.fake import (
    FakeAttachment, FakeChannel, FakeDiscord, FakeGuild, FakeMember,
    FakeMessage)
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


# 💡 一時VCの記録（empty_since等）をstoreから読む
def temp_meta(fake, guild, temp):
    """💡 対象一時VCのmeta記録を返す。"""
    return fake.store._data[
        ("guild", guild.id, "vc_temp_meta")][temp.id]


# 💡 一時VCの記録へ古い状態を仕込む（キャッシュずれの再現用）
def set_temp_meta(fake, guild, temp, **fields) -> None:
    """💡 対象一時VCのmeta記録の項目を差し替える。"""
    key = ("guild", guild.id, "vc_temp_meta")
    all_meta = dict(fake.store._data[key])
    all_meta[temp.id] = {**all_meta[temp.id], **fields}
    fake.store._data[key] = all_meta


# 💡 キャッシュずれ回復の警告ログ件数を数える
def stale_warn_texts(fake) -> list[str]:
    """💡 回復開始時の警告ログ本文の一覧を返す。"""
    return [action.text for action in fake.adapter.actions
            if action.kind == "log" and "キャッシュずれ" in action.text]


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


# 💡 猶予無効サーバー: 空確認（60秒）を挟んでから削除
def check_no_grace() -> None:
    """💡 対象サーバー以外でも空直後には消さず、確認後に消える。"""
    fake, guild, member, temp, operator = build({})
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "空確認前に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=30))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "空確認の途中で一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=31))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "空確認後も一時VCが残っています"
        print("temp vc no-grace ok")
    finally:
        fake.close()


# 💡 参加者一覧が空に見えても、退出記録の無い人がいれば消さない
def check_occupied_cache_miss() -> None:
    """💡 キャッシュ欠落で空に見える通話中VCを強制削除しない。"""
    fake, guild, member, temp, operator = build({})
    try:
        other = FakeMember(id="100000000000000202", name="stayer")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=temp, guild=guild)
        # 💡 作成者だけ退出し、参加者一覧は空に見える状態にする
        # 💡 （音声状態キャッシュ欠落の再現。otherは入室中の記録が残る）
        temp.members = []
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "入室中の人がいる一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(hours=1))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "定期掃除で入室中の人がいる一時VCが消えています"
        # 💡 空判定と参加者記録の矛盾では古い空確認が取り消されている
        assert temp_meta(fake, guild, temp)["empty_since"] == 0, \
            "矛盾ケースでempty_sinceが残っています"
        # 💡 残っていた人が退出しても即時削除せず、空確認を数え直す
        fake.dispatch_voice_state(
            other, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, \
            "退出直後に空確認を挟まず一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "全員退出後も一時VCが残っています"
        print("temp vc occupied cache-miss ok")
    finally:
        fake.close()


# 💡 空確認中の再入室で確認が取り消され、退出から数え直しになる
def check_empty_confirmation_rejoin() -> None:
    """💡 空確認の途中で入室した人を、その後の掃除で切断しない。"""
    fake, guild, member, temp, operator = build({})
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=30))
        fake.dispatch_voice_state(
            member, before_channel=None, after_channel=temp, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=3600))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "再入室した一時VCが掃除で消えています"
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=30))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "退出直後の一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=31))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "空確認後も一時VCが残っています"
        print("temp vc empty confirmation rejoin ok")
    finally:
        fake.close()


# 💡 退出を取りこぼしても、別のVCで見かけたら古い記録は閉じる
def check_close_participant_elsewhere() -> None:
    """💡 退出記録の残りで空の一時VCが残り続けないことを確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        elsewhere = FakeChannel(
            id="200000000000000053", name="elsewhere", type="voice")
        guild.channels.append(elsewhere)
        # 💡 一時VCからの退出イベントが届かず、別のVC入室だけ届いた形
        fake.dispatch_voice_state(
            member, before_channel=None, after_channel=elsewhere,
            guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "空確認前に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "古い参加者記録で一時VCが残り続けています"
        print("temp vc close participant elsewhere ok")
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
        assert not temp.deleted, "保全解除直後に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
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

        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.adapter.delete_channel = failing_delete
        try:
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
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


# 💡 再起動を挟んでも参加者記録・空確認・入室状態が引き継がれる
def check_restart_persistence() -> None:
    """💡 再起動直後に入室中VCを消さず、空VCも残し続けない。"""
    with tempfile.TemporaryDirectory() as tmp:
        store_path = pathlib.Path(tmp) / "kagenui.store.db"
        shared_path = pathlib.Path(tmp) / "shared.db"
        program = load_program(ROOT / "kagenui.saba")

        def new_fake(clock=None):
            fake = FakeDiscord(
                program, store_path=store_path,
                shared_store_path=shared_path)
            if clock is not None:
                fake.set_clock(clock)
            return fake

        category = FakeChannel(
            id="200000000000000051", name="cat", type="category")
        lobby = FakeChannel(
            id="200000000000000052", name="lobby", type="voice",
            category=category)
        guild = FakeGuild(id=GRACE_GUILD_ID, channels=[category, lobby])
        operator = FakeMember(permissions={"manage_guild"})
        member = FakeMember(id="100000000000000201", name="joiner")
        other = FakeMember(id="100000000000000202", name="stayer")

        fake = new_fake()
        try:
            fake.run_command(
                "vc-auto set",
                {"lobby": lobby, "mode": "numbered", "base": "甲の宴"},
                member=operator, guild=guild)
            before_ids = {channel.id for channel in guild.channels}
            fake.dispatch_voice_state(
                member, before_channel=None, after_channel=lobby,
                guild=guild)
            temp = [channel for channel in guild.channels
                    if channel.id not in before_ids][0]
            fake.dispatch_voice_state(
                other, before_channel=None, after_channel=temp,
                guild=guild)
            fake.dispatch_voice_state(
                member, before_channel=temp, after_channel=None,
                guild=guild)
            clock = fake.clock
        finally:
            fake.close()

        # 💡 再起動直後: otherが入室中（参加者一覧・記録とも残る）
        temp.members = [other]
        fake = new_fake(clock)
        try:
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            assert not temp.deleted, "再起動直後に入室中VCが消えています"
            fake.set_clock(fake.clock + timedelta(hours=1))
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            assert not temp.deleted, "再起動後の掃除で入室中VCが消えています"
            # 💡 全員退出すれば空確認後に消える
            temp.members = []
            fake.dispatch_voice_state(
                other, before_channel=temp, after_channel=None,
                guild=guild)
            fake.set_clock(fake.clock + timedelta(seconds=61))
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            assert temp.deleted, "再起動後の全員退出でもVCが残っています"
            # 💡 空になった直後に再起動しても、空確認が引き継がれる
            before_objs = {id(channel) for channel in guild.channels}
            fake.dispatch_voice_state(
                member, before_channel=None, after_channel=lobby,
                guild=guild)
            temp2 = [channel for channel in guild.channels
                     if id(channel) not in before_objs][0]
            fake.dispatch_voice_state(
                member, before_channel=temp2, after_channel=None,
                guild=guild)
            assert not temp2.deleted, "空確認前にVCが消えています"
            clock = fake.clock
        finally:
            fake.close()

        temp2.members = []
        fake = new_fake(clock + timedelta(seconds=61))
        try:
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            assert temp2.deleted, \
                "再起動を挟んだ空VCが残り続けています（empty_since未引継ぎ）"
            print("temp vc restart persistence ok")
        finally:
            fake.close()


# 💡 キャッシュずれで入室中に見えても、最終退出から30分で回復する
def check_stale_occupancy_recovery() -> None:
    """💡 30分未満では回復せず、30分以上で空確認を数え直して消える。"""
    fake, guild, member, temp, operator = build({})
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        # 💡 全員退出済みなのに参加者一覧へ残り続ける状態を再現する
        temp.members = [member]
        fake.set_clock(fake.clock + timedelta(minutes=29))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "最終退出から30分未満でキャッシュずれ回復しています"
        assert stale_warn_texts(fake) == [], \
            "回復していないのに警告ログが出ています"
        # 💡 入室中判定では古い空確認が取り消されている
        assert temp_meta(fake, guild, temp)["empty_since"] == 0, \
            "入室中判定でempty_sinceが残っています"
        fake.set_clock(fake.clock + timedelta(minutes=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "回復開始直後に空確認を挟まず一時VCが消えています"
        warns = stale_warn_texts(fake)
        assert len(warns) == 1, f"警告ログが1回ではありません: {warns}"
        assert member.id in warns[0] and "occupied" in warns[0], warns
        # 💡 空確認の途中では消えず、警告も連投しない
        fake.set_clock(fake.clock + timedelta(seconds=30))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "空確認の途中で一時VCが消えています"
        assert len(stale_warn_texts(fake)) == 1, \
            "警告ログが毎分の掃除で連投されています"
        # 💡 空確認後は、再確認でoccupiedに戻っても消える
        fake.set_clock(fake.clock + timedelta(seconds=31))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, \
            "キャッシュずれ回復後も一時VCが残り続けています"
        assert len(stale_warn_texts(fake)) == 1, \
            "警告ログが削除時にもう一度出ています"
        print("temp vc stale occupancy recovery ok")
    finally:
        fake.close()


# 💡 Botのみのキャッシュ残りも、猶予無効サーバーでは回復対象になる
def check_stale_bot_only_recovery() -> None:
    """💡 最終退出から30分以上経ったBotのみ判定を空として扱う。"""
    fake, guild, member, temp, operator = build({})
    try:
        reader_bot = FakeMember(
            id="100000000000000299", name="reader", bot=True)
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        temp.members = [reader_bot]
        fake.set_clock(fake.clock + timedelta(minutes=31))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "Botのみ判定の回復開始直後に一時VCが消えています"
        warns = stale_warn_texts(fake)
        assert len(warns) == 1 and "bot_only" in warns[0], warns
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, \
            "Botのみ判定のキャッシュずれ回復後も残り続けています"
        print("temp vc stale bot-only recovery ok")
    finally:
        fake.close()


# 💡 退出記録の無い人がいれば、30分経っても回復しない
def check_stale_occupancy_open_human_blocks() -> None:
    """💡 入室中の記録がある一時VCをキャッシュずれとして消さない。"""
    fake, guild, member, temp, operator = build({})
    try:
        other = FakeMember(id="100000000000000202", name="stayer")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=temp, guild=guild)
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        temp.members = [other]
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "退出記録の無い人がいる一時VCが回復で消えています"
        assert stale_warn_texts(fake) == [], \
            "回復していないのに警告ログが出ています"
        print("temp vc stale occupancy open-human block ok")
    finally:
        fake.close()


# 💡 猶予有効サーバーでも回復時は猶予を数え直す
def check_stale_occupancy_grace_recount() -> None:
    """💡 古いempty_sinceで即時削除せず、猶予の経過後に消える。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        temp.members = [member]
        fake.set_clock(fake.clock + timedelta(minutes=31))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "猶予有効サーバーで回復開始直後に一時VCが消えています"
        assert len(stale_warn_texts(fake)) == 1, stale_warn_texts(fake)
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "回復で数え直した猶予の経過前に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=120))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, \
            "回復で数え直した猶予の経過後も一時VCが残っています"
        print("temp vc stale occupancy grace recount ok")
    finally:
        fake.close()


# 💡 在室中なのに立った古いempty_sinceは掃除の読み直しで取り消す
def check_stale_empty_since_cleared_while_occupied() -> None:
    """💡 在室中のVCで退出直後の即時削除が起きないことを確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        other = FakeMember(id="100000000000000202", name="stayer")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=temp, guild=guild)
        temp.members = [member, other]
        # 💡 2人在室中なのに古い空確認が立ったままの状態を再現する
        set_temp_meta(
            fake, guild, temp,
            empty_since=int(fake.clock.timestamp()) - 3600)
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "在室中の一時VCが掃除で消えています"
        assert temp_meta(fake, guild, temp)["empty_since"] == 0, \
            "在室中と分かってもempty_sinceが取り消されていません"
        # 💡 全員退出しても即時削除せず、空確認を数え直す
        temp.members = []
        fake.dispatch_voice_state(
            other, before_channel=temp, after_channel=None, guild=guild)
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, \
            "退出直後に空確認を挟まず一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "全員退出後も一時VCが残っています"
        print("temp vc stale empty-since cleared while occupied ok")
    finally:
        fake.close()


# 💡 猶予有効サーバーでも矛盾ケースでは猶予を始めない
def check_contradiction_clears_grace() -> None:
    """💡 空判定でも退出記録の無い人がいれば猶予を数え直す。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        other = FakeMember(id="100000000000000202", name="stayer")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=temp, guild=guild)
        temp.members = []
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        assert temp_meta(fake, guild, temp)["empty_since"] == 0, \
            "矛盾ケースで猶予が始まっています"
        fake.set_clock(fake.clock + timedelta(hours=1))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "退出記録の無い人がいる一時VCが掃除で消えています"
        assert temp_meta(fake, guild, temp)["empty_since"] == 0, \
            "矛盾ケースでempty_sinceが残っています"
        # 💡 残っていた人の退出から猶予を数え直す
        fake.dispatch_voice_state(
            other, before_channel=temp, after_channel=None, guild=guild)
        assert not temp.deleted, "退出直後に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=540))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "数え直した猶予の経過前に一時VCが消えています"
        fake.set_clock(fake.clock + timedelta(seconds=120))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "数え直した猶予の経過後も残っています"
        print("temp vc contradiction clears grace ok")
    finally:
        fake.close()


# 💡 入室中と確認済みでも、掃除では毎回読み直す
def check_sweep_rereads_occupied() -> None:
    """💡 確認済み時刻が新しくても読み直しを省略しない。"""
    fake, guild, member, temp, operator = build({})
    try:
        other = FakeMember(id="100000000000000202", name="stayer")
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=temp, guild=guild)
        temp.members = [member, other]
        checked_at = int(fake.clock.timestamp())
        set_temp_meta(
            fake, guild, temp,
            empty_since=0, occupancy_checked_at=checked_at)
        # 💡 生成直後の保護（60秒）を過ぎ、確認済み時刻は新しいままにする
        fake.set_clock(fake.clock + timedelta(seconds=70))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "在室中の一時VCが掃除で消えています"
        assert temp_meta(fake, guild, temp)["occupancy_checked_at"] \
            > checked_at, \
            "確認済み時刻が新しいため掃除の読み直しが省略されています"
        print("temp vc sweep rereads occupied ok")
    finally:
        fake.close()


# 💡 イベントVCは自動生成・自動削除の対象外にできる
def check_excluded_event_vc() -> None:
    """💡 除外したVCでは生成・採番・空削除が起きないことを確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        event = FakeChannel(
            id="200000000000000060", name="event", type="voice")
        guild.channels.append(event)
        result = fake.run_command(
            "vc-auto exclude", {"target": event},
            member=operator, guild=guild)
        texts = [action.text for action in result.actions]
        assert any("対象外にしました" in text for text in texts), texts
        # 💡 対象外VCへ入室しても一時VCは生成されない
        other = FakeMember(id="100000000000000202", name="guest")
        before_ids = {channel.id for channel in guild.channels}
        fake.dispatch_voice_state(
            other, before_channel=None, after_channel=event, guild=guild)
        created = [channel for channel in guild.channels
                   if channel.id not in before_ids]
        assert created == [], \
            f"対象外VCへの入室で一時VCが作られています: {created}"
        # 💡 対象外VCはロビー登録もできない
        result = fake.run_command(
            "vc-auto set", {"lobby": event},
            member=operator, guild=guild)
        texts = [action.text for action in result.actions]
        assert any("対象外に登録" in text for text in texts), texts
        # 💡 空になっても掃除で削除されない
        fake.dispatch_voice_state(
            other, before_channel=event, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not event.deleted, "対象外VCが掃除で削除されています"
        # 💡 一時VCをイベント用に転用する場合は記録から外れる
        fake.run_command(
            "vc-auto exclude", {"target": temp},
            member=operator, guild=guild)
        excluded = fake.store._data[
            ("guild", guild.id, "vc_excluded_channels")]
        assert temp.id in excluded, "転用した一時VCが対象外に入っていません"
        assert excluded[temp.id]["previous_meta"], \
            "転用前の参加者記録が控えられていません"
        assert temp.id not in fake.store._data[
            ("guild", guild.id, "vc_temp_meta")], \
            "転用後も一時VC記録が残っています"
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, "転用した一時VCが空削除されています"
        # 💡 一覧に対象外が出る
        result = fake.run_command(
            "vc-auto list", {}, member=operator, guild=guild)
        texts = [embed.get("description", "")
                 for action in result.actions
                 for embed in getattr(action, "embeds", [])]
        assert any("対象外VC" in text and event.id in text
                   for text in texts), texts
        # 💡 対象外を解除しても一時VCへは自動で戻らない
        fake.run_command(
            "vc-auto unexclude", {"target": temp},
            member=operator, guild=guild)
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not temp.deleted, \
            "対象外解除後に一時VCへ戻って削除されています"
        print("temp vc excluded event vc ok")
    finally:
        fake.close()


# 💡 削除後も関係情報が履歴として残り、索引で引けて失効する
def check_history_archive() -> None:
    """💡 履歴・索引・hold記録・スナップショット・失効を確かめる。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
        "NIGHTCALM_VC_HISTORY_RETENTION_DAYS": "1",
    })
    try:
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        # 💡 猶予開始でスナップショットが記録へ残る
        meta = temp_meta(fake, guild, temp)
        assert meta["snapshots"], "スナップショットが記録されていません"
        assert meta["snapshots"][0]["participants"], meta["snapshots"]
        # 💡 hold／releaseの実行記録が残る
        fake.run_command(
            "vc-auto hold", {"target": temp},
            member=operator, guild=guild)
        fake.run_command(
            "vc-auto release", {"target": temp},
            member=operator, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=660))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "猶予経過後の一時VCが消えていません"
        history = fake.store._data[
            ("guild", guild.id, "vc_temp_history")][temp.id]
        assert history["channel_name"] == temp.name, history
        assert history["guild_id"] == guild.id, history
        assert history["lobby_id"], history
        assert history["category_id"], history
        assert history["created_at"] > 0, history
        assert history["deleted_at"] >= history["created_at"], history
        assert history["deleted_date"], history
        assert history["delete_reason"] == "deleted", history
        assert history["snapshots"], history
        actions = [event["action"] for event in history["hold_events"]]
        assert actions == ["hold", "release"], history["hold_events"]
        assert all(event["by"] for event in history["hold_events"])
        participants = history["participants"]
        assert participants[0]["id"] == member.id, participants
        assert participants[0]["joined_at"] > 0, participants
        assert participants[0]["left_at"] >= participants[0]["joined_at"]
        assert participants[0]["stay_known"], participants
        # 💡 ユーザー別・削除日別の索引で引ける
        by_user = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_user")]
        assert temp.id in by_user[member.id], by_user
        by_date = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_date")]
        assert temp.id in by_date[history["deleted_date"]], by_date
        # 💡 保持期間（1日）を過ぎたら失効し、索引からも消える
        fake.set_clock(fake.clock + timedelta(days=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.id not in fake.store._data[
            ("guild", guild.id, "vc_temp_history")], \
            "保持期間を過ぎた履歴が残っています"
        by_user = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_user")]
        assert temp.id not in by_user.get(member.id, []), by_user
        print("temp vc history archive ok")
    finally:
        fake.close()


# 💡 保全中の案件の履歴は保持期間を過ぎても失効しない
def check_history_hold_exempt() -> None:
    """💡 hold中の履歴が失効対象から外れることを確かめる。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_HISTORY_RETENTION_DAYS": "1",
    })
    try:
        old = int(fake.clock.timestamp()) - 86400 * 30
        fake.store._data[("guild", guild.id, "vc_temp_history")] = {
            "200000000000000070": {
                "channel_id": "200000000000000070",
                "deleted_at": old, "deleted_date": "2026-11-30",
                "hold": True,
                "participants": [{"id": member.id}],
            },
            "200000000000000071": {
                "channel_id": "200000000000000071",
                "deleted_at": old, "deleted_date": "2026-11-30",
                "hold": False,
                "participants": [{"id": member.id}],
            },
        }
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        history = fake.store._data[
            ("guild", guild.id, "vc_temp_history")]
        assert "200000000000000070" in history, \
            "保全中の履歴が失効しています"
        assert "200000000000000071" not in history, \
            "保全中でない古い履歴が残っています"
        print("temp vc history hold exempt ok")
    finally:
        fake.close()


# 💡 対象外VC（イベントVC）も記録だけ残り、生成・削除は起きない
def check_excluded_history() -> None:
    """💡 対象外VCの入退室記録と削除時の履歴確定を確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        event = FakeChannel(
            id="200000000000000060", name="event", type="voice")
        guild.channels.append(event)
        fake.run_command(
            "vc-auto exclude", {"target": event},
            member=operator, guild=guild)
        guest = FakeMember(id="100000000000000202", name="guest")
        before_ids = {channel.id for channel in guild.channels}
        fake.dispatch_voice_state(
            guest, before_channel=None, after_channel=event, guild=guild)
        created = [channel for channel in guild.channels
                   if channel.id not in before_ids]
        assert created == [], \
            f"対象外VCへの入室で一時VCが作られています: {created}"
        fake.set_clock(fake.clock + timedelta(minutes=30))
        fake.dispatch_voice_state(
            guest, before_channel=event, after_channel=None, guild=guild)
        # 💡 空になっても削除・猶予・スナップショット投稿は起きない
        fake.set_clock(fake.clock + timedelta(hours=2))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert not event.deleted, "対象外VCが掃除で削除されています"
        record = fake.store._data[
            ("guild", guild.id, "vc_excluded_channels")][event.id]
        assert record["participants"], "対象外VCの参加者が記録されていません"
        entry = record["participants"][0]
        assert entry["id"] == guest.id, entry
        assert entry["left_at"] - entry["joined_at"] == 1800, entry
        # 💡 手動削除で履歴へ確定し、登録は外れる
        guild.channels = [
            channel for channel in guild.channels if channel is not event]
        fake.dispatch_event(
            "channel_delete", {"channel": event}, guild=guild)
        assert event.id not in fake.store._data[
            ("guild", guild.id, "vc_excluded_channels")], \
            "削除後も対象外登録が残っています"
        history = fake.store._data[
            ("guild", guild.id, "vc_temp_history")][event.id]
        assert history["kind"] == "excluded", history
        assert history["channel_name"] == "event", history
        assert history["delete_reason"] == "deleted", history
        assert history["participants"][0]["stay_seconds"] == 1800, history
        by_user = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_user")]
        assert event.id in by_user[guest.id], by_user
        print("temp vc excluded history ok")
    finally:
        fake.close()


# 💡 VC内テキストの投稿・編集・削除が履歴へ控えられる
def check_vc_message_history() -> None:
    """💡 一時VC内テキストの控えと既存分取り込みを確かめる。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        # 💡 反映前からある投稿は、掃除で一度だけ読み取って取り込む
        old = fake.add_message(
            "反映前の投稿", author=member, channel=temp,
            guild=guild, id="400000000000000010")
        set_temp_meta(
            fake, guild, temp, messages_backfilled_at=0,
            messages_backfill_attempted_at=0,
            messages_backfill_all_at=0,
            messages_backfill_checked_at=0,
            messages_backfill_cursor="",
            messages_backfill_imported=0)
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        meta = temp_meta(fake, guild, temp)
        assert [m["id"] for m in meta["messages"]] == [old.id], meta
        assert meta["messages"][0]["source"] == "backfill", meta
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert len(temp_meta(fake, guild, temp)["messages"]) == 1

        def post(message: FakeMessage) -> None:
            fake.dispatch_event(
                "message",
                {"message": message, "author": message.author,
                 "member": message.author, "channel": temp,
                 "guild": guild},
                member=message.author, guild=guild)

        first = FakeMessage(
            content="最初の投稿", author=member, channel=temp,
            guild=guild, id="400000000000000011",
            attachments=[FakeAttachment(
                id="700000000000000011", filename="photo.png",
                size=2048, content_type="image/png", width=64,
                height=64,
                url="https://cdn.example.com/photo.png?token=secret")])
        post(first)
        bot = FakeMember(
            id="100000000000000299", name="readbot", bot=True)
        bot_message = FakeMessage(
            content="Botの投稿", author=bot, channel=temp,
            guild=guild, id="400000000000000012")
        post(bot_message)
        post(FakeMessage(
            content="システム", author=member, channel=temp,
            guild=guild, id="400000000000000013", system=True))
        bulk = FakeMessage(
            content="一括削除される投稿", author=member, channel=temp,
            guild=guild, id="400000000000000014")
        post(bulk)
        # 💡 通常チャンネルの投稿は控えない
        text_channel = FakeChannel(
            id="200000000000000099", name="chat", type="text")
        guild.channels.append(text_channel)
        fake.dispatch_event(
            "message",
            {"message": FakeMessage(
                content="通常の投稿", author=member,
                channel=text_channel, guild=guild,
                id="400000000000000015"),
             "author": member, "member": member,
             "channel": text_channel, "guild": guild},
            member=member, guild=guild)
        meta = temp_meta(fake, guild, temp)
        assert [m["id"] for m in meta["messages"]] == [
            old.id, first.id, bot_message.id, bulk.id], meta["messages"]
        # 💡 編集前後と削除が控えへ追随する（本文は消えない）
        edited = FakeMessage(
            content="編集後の投稿", author=member, channel=temp,
            guild=guild, id=first.id,
            edited_at="2026-12-30T05:00:00+00:00",
            attachments=first.attachments)
        fake.dispatch_event(
            "message_edit",
            {"message": edited, "before": first, "after": edited,
             "author": member, "member": member, "channel": temp,
             "guild": guild},
            member=member, guild=guild)
        fake.dispatch_event(
            "message_delete",
            {"message": bot_message, "author": bot, "member": bot,
             "channel": temp, "guild": guild},
            member=bot, guild=guild)
        fake.dispatch_message_bulk_delete(
            [bulk], channel=temp, guild=guild)
        # 💡 空になって猶予を過ぎたら、控えごと履歴へ確定する
        fake.dispatch_voice_state(
            member, before_channel=temp, after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=660))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert temp.deleted, "猶予経過後の一時VCが消えていません"
        history = fake.store._data[
            ("guild", guild.id, "vc_temp_history")][temp.id]
        messages = {m["id"]: m for m in history["messages"]}
        assert messages[old.id]["content"] == "反映前の投稿", messages
        assert messages[first.id]["content"] == "編集後の投稿", messages
        edits = messages[first.id]["edits"]
        assert edits[0]["before_content"] == "最初の投稿", edits
        assert edits[0]["after_content"] == "編集後の投稿", edits
        attachment = messages[first.id]["attachments"][0]
        assert attachment["filename"] == "photo.png", attachment
        assert attachment["size"] == 2048, attachment
        assert "secret" not in attachment["url"], attachment
        assert messages[bot_message.id]["author_bot"], messages
        assert messages[bot_message.id]["deleted_at"] > 0, messages
        assert messages[bulk.id]["deleted_at"] > 0, messages
        assert history["messages_backfilled_at"] > 0, history
        # 💡 投稿者でもユーザー別索引で引ける
        by_user = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_user")]
        assert temp.id in by_user[bot.id], by_user
        print("temp vc message history ok")
    finally:
        fake.close()


# 💡 対象外VC（イベントVC）もVC内テキストだけは控える
def check_excluded_message_history() -> None:
    """💡 対象外VCの既存分取り込みと削除時の履歴確定を確かめる。"""
    fake, guild, member, temp, operator = build({})
    try:
        event = FakeChannel(
            id="200000000000000060", name="event", type="voice")
        guild.channels.append(event)
        fake.run_command(
            "vc-auto exclude", {"target": event},
            member=operator, guild=guild)
        old = fake.add_message(
            "イベントの既存投稿", author=member, channel=event,
            guild=guild, id="400000000000000020")
        for index in range(11):
            fake.add_message(
                f"既存投稿{index}", author=member, channel=event,
                guild=guild, id=f"4000000000000001{index:02d}")
        # 💡 既存分は掃除1回で10件ずつ取り込む
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        record = fake.store._data[
            ("guild", guild.id, "vc_excluded_channels")][event.id]
        assert len(record["messages"]) == 10, record
        assert record["messages"][0]["id"] == old.id, record
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        record = fake.store._data[
            ("guild", guild.id, "vc_excluded_channels")][event.id]
        assert len(record["messages"]) == 12, record
        assert record["messages_backfilled_at"] > 0, record
        assert not event.deleted, "対象外VCが掃除で削除されています"
        # 💡 手動削除で控えごと履歴へ確定する
        guild.channels = [
            channel for channel in guild.channels if channel is not event]
        fake.dispatch_event(
            "channel_delete", {"channel": event}, guild=guild)
        history = fake.store._data[
            ("guild", guild.id, "vc_temp_history")][event.id]
        assert history["kind"] == "excluded", history
        assert history["messages"][0]["content"] == \
            "イベントの既存投稿", history
        print("temp vc excluded message history ok")
    finally:
        fake.close()


# 💡 既存分は直近100件で止まらず、VC内すべてを取り込む
def check_vc_message_backfill_all() -> None:
    """💡 100件を超える既存投稿をページングで最古まで取り込む。"""
    fake, guild, member, temp, operator = build({
        "NIGHTCALM_VC_DELETE_GRACE_GUILD_IDS": GRACE_GUILD_ID,
        "NIGHTCALM_VC_DELETE_GRACE_SECONDS": "600",
    })
    try:
        ids = []
        for index in range(230):
            message_id = f"400000000000000{index:03d}"
            ids.append(message_id)
            fake.add_message(
                f"既存投稿{index}", author=member, channel=temp,
                guild=guild, id=message_id)
        set_temp_meta(
            fake, guild, temp, messages_backfilled_at=0,
            messages_backfill_attempted_at=0,
            messages_backfill_all_at=0,
            messages_backfill_checked_at=0,
            messages_backfill_cursor="",
            messages_backfill_imported=0)
        # 💡 掃除1回で10件ずつ、ページを処理し終えたらカーソルが進む
        for _ in range(10):
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        meta = temp_meta(fake, guild, temp)
        assert len(meta["messages"]) == 100, len(meta["messages"])
        assert meta["messages_backfill_cursor"] == ids[130], meta
        assert not meta.get("messages_backfill_all_at"), meta
        for _ in range(17):
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            if temp_meta(fake, guild, temp).get(
                    "messages_backfill_all_at"):
                break
        meta = temp_meta(fake, guild, temp)
        recorded_ids = [m["id"] for m in meta["messages"]]
        assert sorted(recorded_ids) == ids, len(recorded_ids)
        assert len(set(recorded_ids)) == 230, len(recorded_ids)
        assert meta["messages_backfill_all_at"] > 0, meta
        assert meta["messages_backfill_imported"] == 230, meta
        assert meta["messages_backfill_cursor"] == ids[0], meta
        # 💡 完了後の日次見直しで、停止中の投稿も拾う
        missed = fake.add_message(
            "停止中の投稿", author=member, channel=temp,
            guild=guild, id="400000000000000999")
        set_temp_meta(fake, guild, temp, messages_backfill_checked_at=1)
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        meta = temp_meta(fake, guild, temp)
        assert missed.id in [m["id"] for m in meta["messages"]], meta
        assert meta["messages_backfill_checked_at"] > 1, meta
        print("temp vc message backfill all ok")
    finally:
        fake.close()


# 💡 履歴が大きくても、消えた一時VCの後始末で生成が止まらない
def check_large_history_generation() -> None:
    """💡 索引の全件再構築で命令数上限に当たる不具合の回帰検査。"""
    fake, guild, member, temp, operator = build({})
    try:
        now = int(fake.clock.timestamp())
        # 💡 本番で上限へ当たった規模（履歴17件・投稿2563件）を超える分
        history = {}
        for index in range(17):
            history_id = f"2000000000000001{index:02d}"
            history[history_id] = {
                "channel_id": history_id,
                "deleted_at": now, "deleted_date": "2027-01-01",
                "hold": False,
                "participants": [{"id": member.id}],
                "messages": [
                    {} for _ in range(400)],
            }
        fake.store._data[("guild", guild.id, "vc_temp_history")] = history
        # 💡 実体が消えた一時VCの記録を残し、採番時の後始末を通す
        meta_key = ("guild", guild.id, "vc_temp_meta")
        all_meta = dict(fake.store._data[meta_key])
        all_meta["200000000000000099"] = {
            "key": "200000000000000051", "number": 9, "base": "甲の宴",
            "category_id": "200000000000000051",
            "created_at": now - 3600, "empty_since": now - 3600,
            "participants": [{"id": member.id, "joined_at": now - 3600,
                              "left_at": now - 3500}],
            "messages": [{"author_id": member.id} for _ in range(50)],
        }
        fake.store._data[meta_key] = all_meta
        lobby = [channel for channel in guild.channels
                 if channel.name == "lobby"][0]
        joiner = FakeMember(id="100000000000000299", name="joiner2")
        before_ids = {channel.id for channel in guild.channels}
        fake.dispatch_voice_state(
            joiner, before_channel=None, after_channel=lobby, guild=guild)
        created = [channel for channel in guild.channels
                   if channel.id not in before_ids]
        assert len(created) == 1, \
            f"大きな履歴があると一時VCが作られていません: {created}"
        by_user = fake.store._data[
            ("guild", guild.id, "vc_temp_history_by_user")]
        assert "200000000000000099" in by_user[member.id], by_user
        print("temp vc large history generation ok")
    finally:
        fake.close()


def main() -> None:
    """💡 猶予あり・なしの両方を流す。"""
    check_grace()
    check_default_grace()
    check_no_grace()
    check_occupied_cache_miss()
    check_empty_confirmation_rejoin()
    check_close_participant_elsewhere()
    check_hold_without_grace()
    check_grace_survives_env_removal()
    check_bot_only_grace()
    check_missing_category_aborts()
    check_schedule_sweep_without_grace()
    check_lobby_category_validation()
    check_restart_persistence()
    check_stale_occupancy_recovery()
    check_stale_bot_only_recovery()
    check_stale_occupancy_open_human_blocks()
    check_stale_occupancy_grace_recount()
    check_stale_empty_since_cleared_while_occupied()
    check_contradiction_clears_grace()
    check_sweep_rereads_occupied()
    check_excluded_event_vc()
    check_history_archive()
    check_history_hold_exempt()
    check_excluded_history()
    check_vc_message_history()
    check_excluded_message_history()
    check_vc_message_backfill_all()
    check_large_history_generation()


if __name__ == "__main__":
    main()
