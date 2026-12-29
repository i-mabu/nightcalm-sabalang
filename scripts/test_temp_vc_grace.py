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


def main() -> None:
    """💡 猶予あり・なしの両方を流す。"""
    check_grace()
    check_default_grace()
    check_no_grace()


if __name__ == "__main__":
    main()
