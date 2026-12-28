# 📌 固定メッセージ重複残留の回帰検査
"""影縫のスティッキーが、削除失敗・残留重複・占有中・自己削除
イベント・解除のいずれでも重複を残さないか偽Discordで確かめる。
あわせて既定の間引き（5件・30秒）とevery_post追随も検査する。

使い方:
    python scripts/test_sticky_duplicate.py
"""

from __future__ import annotations

import pathlib

from sabalang.errors import SabaError
from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent
BODY = "📌 名乗りの書き方\n名前：\n趣味：\n一言："


def texts(result) -> list[str]:
    """💡 アクション本文・埋め込み・返信を集める。"""
    found = [action.text or "" for action in result.actions]
    for action in result.actions:
        for embed in action.embeds:
            found.append(embed.get("title", ""))
            found.append(embed.get("description", ""))
    return found + list(result.replies)


class StickyRig:
    """💡 影縫1体・名乗りチャンネル1件の検査用ひな形。"""

    def __init__(self) -> None:
        self.fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
        self.chat = FakeChannel(
            id="200000000000000051", name="名乗り")
        self.log = FakeChannel(
            id="200000000000000052", name="log")
        self.guild = FakeGuild(
            channels=[self.chat, self.log], members=[])
        self.operator = FakeMember(
            id="100000000000000051", name="operator",
            permissions={"manage_guild"})
        self.human = FakeMember(
            id="100000000000000052", name="human")
        self.self_bot = FakeMember(
            id=self.fake.bot_info.id, name="kagenui", bot=True)
        self.fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": self.log},
            member=self.operator, guild=self.guild)

    def close(self) -> None:
        """💡 偽Discordを閉じる。"""
        self.fake.close()

    def entry(self) -> dict:
        """💡 保存中の固定メッセージ状態を返す。"""
        stickies = self.fake.store._data.get(
            ("guild", self.guild.id, "sticky_messages"), {})
        return stickies.get(self.chat.id, {})

    def set_entry(self, entry: dict) -> None:
        """💡 固定メッセージ状態を直接差し替える。"""
        self.fake.store._data[
            ("guild", self.guild.id, "sticky_messages")] = {
                self.chat.id: entry}

    def live_copies(self) -> list:
        """💡 残っている影縫名義の同文投稿を返す。"""
        return [
            message for message in self.fake.messages(self.chat)
            if message.author.id == self.fake.bot_info.id
            and message.content == BODY]

    def sticky_sends(self, result) -> int:
        """💡 結果内の固定文送信件数を数える。"""
        return sum(
            1 for action in result.actions
            if action.kind == "send"
            and action.channel is not None
            and action.channel.id == self.chat.id
            and BODY in (action.text or ""))

    def set_sticky(self, every_post: bool = True):
        """💡 /sticky setを実行する。"""
        return self.fake.run_command(
            "sticky set",
            {"channel": self.chat, "message": BODY,
             "every_post": every_post},
            member=self.operator, guild=self.guild)

    def post(self, text: str = "名前：テスト"):
        """💡 人の投稿を流す。"""
        return self.fake.dispatch_message(
            text, author=self.human, channel=self.chat,
            guild=self.guild)


def check_every_post_and_throttle() -> None:
    """💡 every_postは毎回1件だけ最下部へ、既定は間引く。"""
    rig = StickyRig()
    try:
        result = rig.set_sticky(every_post=True)
        assert any("設定しました" in text
                   for text in texts(result)), texts(result)
        assert len(rig.live_copies()) == 1
        assert rig.entry()["min_count"] == 1
        assert rig.entry()["min_interval"] == 0
        for index in range(3):
            result = rig.post(f"名乗り{index}")
            assert rig.sticky_sends(result) == 1, texts(result)
            assert len(rig.live_copies()) == 1, (
                "再投稿のたびに重複が残っています")
            assert rig.entry()["message_id"] == \
                rig.live_copies()[0].id
            assert rig.entry()["posting_at"] == 0
            # 💡 間引き設定が再投稿で落ちていないこと
            assert rig.entry()["min_count"] == 1

        # 💡 既定（every_postなし）は5件・30秒を満たすまで動かない
        rig.set_sticky(every_post=False)
        assert rig.entry()["min_count"] == 5
        assert rig.entry()["min_interval"] == 30
        for index in range(5):
            result = rig.post(f"投稿{index}")
            assert rig.sticky_sends(result) == 0, texts(result)
        rig.fake.advance_time(31)
        result = rig.post("間引き後の投稿")
        assert rig.sticky_sends(result) == 1, texts(result)
        assert len(rig.live_copies()) == 1
    finally:
        rig.close()


def check_residual_duplicates_cleaned() -> None:
    """💡 記録に無い残留重複も、再投稿と定期照合で掃除する。"""
    rig = StickyRig()
    try:
        rig.set_sticky(every_post=True)
        # 💡 取り残された重複を2件仕込む（記録は最新1件だけ指す）
        for _ in range(2):
            rig.fake.add_message(
                BODY, author=rig.self_bot, channel=rig.chat,
                guild=rig.guild)
        assert len(rig.live_copies()) == 3
        result = rig.post()
        assert rig.sticky_sends(result) == 1, texts(result)
        assert len(rig.live_copies()) == 1, (
            "残留重複が掃除されていません")

        # 💡 定期照合は最新1件を残して重複だけ消し、新規投稿しない
        rig.fake.add_message(
            BODY, author=rig.self_bot, channel=rig.chat,
            guild=rig.guild)
        assert len(rig.live_copies()) == 2
        result = rig.fake.advance_time(301)
        assert rig.sticky_sends(result) == 0, texts(result)
        assert len(rig.live_copies()) == 1, (
            "定期照合で重複が掃除されていません")
        assert rig.entry()["message_id"] == \
            rig.live_copies()[0].id
    finally:
        rig.close()


def check_delete_failure_aborts_repost() -> None:
    """💡 旧固定を消せないときは新規投稿せず、次回に回す。"""
    rig = StickyRig()
    try:
        rig.set_sticky(every_post=True)
        original_delete = rig.fake.adapter.delete_message

        def failing_delete(message, options):
            if message.content == BODY:
                raise SabaError("削除権限がありません（テスト）")
            return original_delete(message, options)

        rig.fake.adapter.delete_message = failing_delete
        result = rig.post()
        assert rig.sticky_sends(result) == 0, (
            "削除失敗のまま新規投稿しています", texts(result))
        assert len(rig.live_copies()) == 1
        assert rig.entry()["posting_at"] == 0, (
            "占有が解けていません")
        rig.fake.adapter.delete_message = original_delete
        result = rig.post("次の名乗り")
        assert rig.sticky_sends(result) == 1, texts(result)
        assert len(rig.live_copies()) == 1
    finally:
        rig.close()


def check_busy_claim_and_self_delete() -> None:
    """💡 占有中は再投稿せず、自己削除イベントでも再入しない。"""
    rig = StickyRig()
    try:
        rig.set_sticky(every_post=True)
        entry = dict(rig.entry())
        entry["posting_at"] = int(rig.fake.clock.timestamp())
        entry["deleting_id"] = entry["message_id"]
        rig.set_entry(entry)
        result = rig.post()
        assert rig.sticky_sends(result) == 0, (
            "占有中に再投稿しています", texts(result))
        assert rig.entry()["pending"] is True

        # 💡 自分が消した旧固定の削除イベントはログも再投稿も出さない
        old = rig.live_copies()[0]
        result = rig.fake.dispatch_event(
            "message_delete",
            {"message": old, "author": old.author,
             "member": old.author, "channel": rig.chat,
             "guild": rig.guild},
            member=old.author, guild=rig.guild)
        assert rig.sticky_sends(result) == 0, texts(result)
        assert not any(
            action.kind == "send"
            and action.channel is not None
            and action.channel.id == rig.log.id
            for action in result.actions), texts(result)

        # 💡 占有が期限切れなら引き継いで再投稿できる（再起動対策）
        rig.fake.advance_time(121)
        result = rig.post("期限切れ後の名乗り")
        assert rig.sticky_sends(result) == 1, texts(result)
        assert len(rig.live_copies()) == 1
        assert rig.entry()["posting_at"] == 0
    finally:
        rig.close()


def check_external_delete_and_remove() -> None:
    """💡 外部削除では投稿し直し、解除では全写しが消えて復活しない。"""
    rig = StickyRig()
    try:
        rig.set_sticky(every_post=True)
        current = rig.live_copies()[0]
        current.deleted = True
        result = rig.fake.dispatch_event(
            "message_delete",
            {"message": current, "author": current.author,
             "member": current.author, "channel": rig.chat,
             "guild": rig.guild},
            member=current.author, guild=rig.guild)
        assert rig.sticky_sends(result) == 1, texts(result)
        assert len(rig.live_copies()) == 1

        # 💡 解除は残留重複も含めて消し、削除イベントで復活しない
        rig.fake.add_message(
            BODY, author=rig.self_bot, channel=rig.chat,
            guild=rig.guild)
        assert len(rig.live_copies()) == 2
        result = rig.fake.run_command(
            "sticky remove", {"channel": rig.chat},
            member=rig.operator, guild=rig.guild)
        assert any("解除しました" in text
                   for text in texts(result)), texts(result)
        assert len(rig.live_copies()) == 0
        assert rig.entry() == {}
        result = rig.post("解除後の名乗り")
        assert rig.sticky_sends(result) == 0, texts(result)
    finally:
        rig.close()


def main() -> None:
    """💡 全検査を実行する。"""
    check_every_post_and_throttle()
    check_residual_duplicates_cleaned()
    check_delete_failure_aborts_repost()
    check_busy_claim_and_self_delete()
    check_external_delete_and_remove()
    print("sticky duplicate checks passed")


if __name__ == "__main__":
    main()
