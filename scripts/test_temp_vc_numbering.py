# 📌 一時VC採番（カテゴリー別連番・全て無くなったら壱）と二重生成防止の回帰検査
"""影縫の一時VC採番がカテゴリーごとの連番になり、そのカテゴリーの
一時VCが全て無くなったら壱へ戻ることを確かめる。途中の番号が
空いても再利用しない。あわせて、ロビー内の状態変化や同じメンバーの
短時間の連続入室で二重生成しないことを見る。

使い方:
    python scripts/test_temp_vc_numbering.py
"""

from __future__ import annotations

import pathlib
from datetime import timedelta

from sabalang.errors import SabaError
from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source


# 💡 ソースの形そのものを確かめる静的確認
def check_source() -> None:
    """💡 旧累計カウンターが採番に使われていないことを見る。"""
    source = read_bot_source("kagenui.saba")
    assert "vc_counters: dict default {}" in source
    assert "vc_temp_meta: dict default {}" in source
    assert "vc_create_locks: dict default {}" in source
    # 💡 旧vc_counterは累計記録の加算だけに使い、命名には使わない
    allowed = {
        "vc_counter: number default 0",
        "guild_store.vc_counter += 1",
    }
    for line in source.splitlines():
        stripped = line.strip()
        if "vc_counter" in stripped and "vc_counters" not in stripped:
            assert stripped.startswith("#") or stripped in allowed, \
                f"旧vc_counterが採番などに使われています: {stripped}"
    # 💡 入室遷移判定とメンバー単位ロックがある
    assert "before.channel.id != after.channel.id" in source
    assert "vc_create_locks" in source


# 💡 偽Discordで実際にロビーへ入って採番を見る動作確認
def check_behavior() -> None:
    """💡 連番・空き番号不使用・全削除後の壱戻り・二重生成防止を見る。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        category_a = FakeChannel(
            id="200000000000000041", name="cat-a", type="category")
        category_b = FakeChannel(
            id="200000000000000042", name="cat-b", type="category")
        lobby_a = FakeChannel(
            id="200000000000000043", name="lobby-a", type="voice",
            category=category_a)
        lobby_b = FakeChannel(
            id="200000000000000044", name="lobby-b", type="voice",
            category=category_b)
        lobby_c = FakeChannel(
            id="200000000000000045", name="lobby-c", type="voice",
            category=category_a)
        guild = FakeGuild(channels=[
            category_a, category_b, lobby_a, lobby_b, lobby_c])
        operator = FakeMember(permissions={"manage_guild"})
        for lobby, base in ((lobby_a, "甲の宴"), (lobby_b, "乙の宴")):
            fake.run_command(
                "vc-auto set",
                {"lobby": lobby, "mode": "numbered", "base": base},
                member=operator, guild=guild)
        fake.run_command(
            "vc-auto set", {"lobby": lobby_c},
            member=operator, guild=guild)

        member_seq = 0

        def new_member() -> FakeMember:
            """💡 ロックに引っかからないよう毎回別のメンバーを使う。"""
            nonlocal member_seq
            member_seq += 1
            return FakeMember(
                id=f"1000000000000001{member_seq:02d}",
                name=f"joiner{member_seq}")

        creators: dict[str, FakeMember] = {}

        def join(lobby: FakeChannel,
                 member: FakeMember | None = None) -> FakeChannel:
            """💡 ロビーへ入り、新しく作られた一時VCを返す。"""
            creator = member or new_member()
            before_ids = {channel.id for channel in guild.channels}
            fake.dispatch_voice_state(
                creator, before_channel=None,
                after_channel=lobby, guild=guild)
            created = [
                channel for channel in guild.channels
                if channel.id not in before_ids]
            assert len(created) == 1, \
                f"一時VCが1件作られていません: {created}"
            creators[created[0].id] = creator
            return created[0]

        def leave(channel: FakeChannel) -> None:
            """💡 作成者が退出し、空確認（60秒）後に消えることを見る。"""
            fake.dispatch_voice_state(
                creators[channel.id], before_channel=channel,
                after_channel=None, guild=guild)
            fake.set_clock(fake.clock + timedelta(seconds=61))
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
            assert channel.deleted, f"空の一時VCが消えていません: {channel.name}"

        # 💡 各カテゴリーは壱から始まり、相手の採番に引きずられない
        first_a = join(lobby_a)
        assert first_a.name == "甲の宴・壱", first_a.name
        first_b = join(lobby_b)
        assert first_b.name == "乙の宴・壱", first_b.name
        second_a = join(lobby_a)
        assert second_a.name == "甲の宴・弐", second_a.name

        # 💡 壱が消えても空き番号は再利用せず、連番の続き（参）を使う
        leave(first_a)
        third_a = join(lobby_a)
        assert third_a.name == "甲の宴・参", third_a.name

        # 💡 ロビー内の状態変化（ミュート等）では作り直さない
        before_ids = {channel.id for channel in guild.channels}
        fake.dispatch_voice_state(
            new_member(), before_channel=lobby_a, after_channel=lobby_a,
            guild=guild, self_mute=True)
        assert {channel.id for channel in guild.channels} == before_ids, \
            "ロビー内の状態変化で一時VCが二重生成されました"

        # 💡 同じメンバーの短時間の連続入室では二重生成しない
        repeat_member = new_member()
        fourth_a = join(lobby_a, member=repeat_member)
        assert fourth_a.name == "甲の宴・肆", fourth_a.name
        before_ids = {channel.id for channel in guild.channels}
        fake.dispatch_voice_state(
            repeat_member, before_channel=lobby_b, after_channel=lobby_a,
            guild=guild)
        assert {channel.id for channel in guild.channels} == before_ids, \
            "同じメンバーの連続入室で一時VCが二重生成されました"

        # 💡 一覧にはカテゴリーごとに次に付く名前が出る
        result = fake.run_command(
            "vc-auto list", {}, member=operator, guild=guild)
        descriptions = [
            embed.get("description", "")
            for action in result.actions
            for embed in action.embeds
        ]
        assert len(descriptions) == 1, descriptions
        assert "次は「甲の宴・伍」" in descriptions[0], descriptions
        assert "次は「乙の宴・弐」" in descriptions[0], descriptions

        # 💡 そのカテゴリーの一時VCが全て無くなったら壱へ戻る
        leave(second_a)
        leave(third_a)
        leave(fourth_a)
        again_a = join(lobby_a)
        assert again_a.name == "甲の宴・壱", again_a.name
        # 💡 乙の宴はまだ壱が残っているため、次は弐のまま
        second_b = join(lobby_b)
        assert second_b.name == "乙の宴・弐", second_b.name

        # 💡 ユーザー名方式は従来どおり採番しない
        assert join(lobby_c).name.endswith("の部屋")

        # 💡 削除に失敗しても記録が残り、次の退出で再試行して消える
        # 💡 （先に記録を消すと空の一時VCが残り続ける不具合の回帰検査）
        retry_vc = join(lobby_a)
        original_delete = fake.adapter.delete_channel

        def failing_delete(channel, options):
            raise SabaError("削除できませんでした（テスト）")

        fake.dispatch_voice_state(
            creators[retry_vc.id], before_channel=retry_vc,
            after_channel=None, guild=guild)
        fake.set_clock(fake.clock + timedelta(seconds=61))
        fake.adapter.delete_channel = failing_delete
        try:
            fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        finally:
            fake.adapter.delete_channel = original_delete
        assert not retry_vc.deleted, "削除失敗のはずが消えています"
        result = fake.run_command(
            "vc-auto list", {}, member=operator, guild=guild)
        descriptions = [
            embed.get("description", "")
            for action in result.actions
            for embed in action.embeds
        ]
        assert "生成中の一時VC: 0件" not in descriptions[0], \
            f"削除失敗後に記録が消えています: {descriptions}"
        # 💡 再試行間隔を過ぎたら、残っていた記録で定期掃除が消す
        fake.set_clock(fake.clock + timedelta(seconds=121))
        fake.dispatch_schedule("temp_vc_grace_sweep", guild=guild)
        assert retry_vc.deleted, "削除失敗後の再試行で消えていません"

        print("temp vc numbering ok")
    finally:
        fake.close()


def main() -> None:
    """💡 静的確認と動作確認を順に流す。"""
    check_source()
    check_behavior()


if __name__ == "__main__":
    main()
