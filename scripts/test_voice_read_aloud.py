# 📌 読み上げ・文字起こしの回帰検査
"""言ノ葉・紡言の音声まわりを偽Discordで確かめる。

- 話者IDの実在確認と上限、辞書の壊れる入力とページ範囲外
- 自動読み上げはVC参加者だけ、対象未設定時はVC内テキストだけ、
  明示対象・古い対象はそのチャンネルだけ、ミュート切替で誤退出しない
- 文字起こしの告知先・投稿先、停止後の二重開始防止、
  長文結果の分割、全員退出時の破棄

使い方:
    python scripts/test_voice_read_aloud.py
"""

from __future__ import annotations

import os
import pathlib

os.environ.setdefault("YANAGI_HEARTBEAT_SECRET", "test")

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program
from sabalang.stt import Recording, Transcript

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source
GUILD = "300000000000000001"


def build(name: str):
    text = FakeChannel(id="200000000000000101", name="general")
    dest = FakeChannel(id="200000000000000104", name="transcript")
    vc = FakeChannel(id="200000000000000102", name="vc", type="voice")
    human = FakeMember(
        id="100000000000000011", display_name="あかり", voice_channel=vc)
    other = FakeMember(
        id="100000000000000012", display_name="そら", voice_channel=vc)
    outsider = FakeMember(id="100000000000000013", display_name="ゆき")
    vc.members = [human, other]
    guild = FakeGuild(
        id=GUILD, name="dev", channels=[text, dest, vc],
        members=[human, other, outsider])
    fake = FakeDiscord(load_program(ROOT / name), environ={
        "NIGHTCALM_ALLOWED_GUILD_IDS": GUILD,
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
    })
    fake.set_tts_speakers([
        {"id": 3, "name": "ずんだもん", "style": "ノーマル",
         "speaker_uuid": "test"}])
    return fake, guild, text, dest, vc, human, other, outsider


def texts(result) -> list[str]:
    found = []
    for action in result.actions:
        if action.text:
            found.append(action.text)
        for embed in action.embeds:
            found.append(embed.get("title", ""))
            found.append(embed.get("description", ""))
    return found


def kinds(result) -> list[str]:
    return [action.kind for action in result.actions]


def send_channel_ids(result) -> list[str]:
    return [str(getattr(action.channel, "id", ""))
            for action in result.actions if action.kind == "send"]


def check_bot(name: str) -> None:
    fake, guild, text, dest, vc, human, other, outsider = build(name)
    try:
        # 💡 実在しない話者は設定できず、実在する話者は設定できる
        result = fake.run_command(
            "config user set", {"speaker": 9999},
            member=human, channel=text, guild=guild)
        assert any("エンジンにありません" in t for t in texts(result)), \
            texts(result)
        result = fake.run_command(
            "config user set", {"enabled": True, "speaker": 3},
            member=human, channel=text, guild=guild)
        assert any("更新しました" in t for t in texts(result)), \
            texts(result)

        # 💡 辞書の壊れる入力は拒否し、範囲外ページは案内する
        for word, reading in (("a=b", "えー"), ("単語", "たん\nご")):
            result = fake.run_command(
                "dictionary add", {"word": word, "reading": reading},
                member=human, channel=text, guild=guild)
            assert any("入れられません" in t for t in texts(result)), \
                texts(result)
        fake.run_command(
            "dictionary add", {"word": "夜凪", "reading": "やなぎ"},
            member=human, channel=text, guild=guild)
        result = fake.run_command(
            "dictionary list", {"page": 99},
            member=human, channel=text, guild=guild)
        assert any("そのページはありません" in t
                   for t in texts(result)), texts(result)

        # 💡 自動読み上げはVC参加者だけ、対象未設定時はVC内テキストだけ
        fake.run_command("join", {}, member=human, channel=text,
                         guild=guild)
        result = fake.dispatch_message(
            "テストです", author=human, channel=vc, guild=guild)
        assert "speak" in kinds(result), kinds(result)
        # 💡 VC参加者でも他チャンネル（運営チャンネル等）は読まない
        result = fake.dispatch_message(
            "運営の話", author=human, channel=text, guild=guild)
        assert "speak" not in kinds(result), kinds(result)
        result = fake.dispatch_message(
            "外から", author=outsider, channel=vc, guild=guild)
        assert "speak" not in kinds(result), kinds(result)
        # 💡 明示対象チャンネルを設定したらそのチャンネルだけ読む
        fake.store._data[("guild", GUILD, "ra_channel")] = text.id
        result = fake.dispatch_message(
            "対象です", author=human, channel=text, guild=guild)
        assert "speak" in kinds(result), kinds(result)
        result = fake.dispatch_message(
            "VC内です", author=human, channel=vc, guild=guild)
        assert "speak" not in kinds(result), kinds(result)
        # 💡 古い一時VC等を指す明示対象は安全側で何も読まない
        fake.store._data[("guild", GUILD, "ra_channel")] = \
            "200000000000000999"
        for target in (text, vc):
            result = fake.dispatch_message(
                "読まない", author=human, channel=target, guild=guild)
            assert "speak" not in kinds(result), kinds(result)
        fake.store._data[("guild", GUILD, "ra_channel")] = ""

        # 💡 ミュート切替では、参加者一覧が空でも誤退出しない
        vc.members = []
        result = fake.dispatch_voice_state(
            human, before_channel=vc, after_channel=vc, guild=guild,
            self_mute=True)
        assert "leave_voice" not in kinds(result), kinds(result)
        assert fake.voice_status(guild)["connected"]
        # 💡 実際に全員退出したら自動退出する
        vc.members = [other]
        result = fake.dispatch_voice_state(
            human, before_channel=vc, after_channel=None, guild=guild)
        assert "leave_voice" not in kinds(result), kinds(result)
        vc.members = []
        result = fake.dispatch_voice_state(
            other, before_channel=vc, after_channel=None, guild=guild)
        assert "leave_voice" in kinds(result), kinds(result)
        assert not fake.voice_status(guild)["connected"]

        # 💡 文字起こし: 告知は実行チャンネルと投稿先の両方へ
        vc.members = [human, other]
        human.voice_channel = vc
        other.voice_channel = vc
        fake.run_command("join", {}, member=human, channel=text,
                         guild=guild)
        result = fake.run_command(
            "transcribe start", {"channel": dest},
            member=human, channel=text, guild=guild)
        assert send_channel_ids(result) == [text.id, dest.id], \
            send_channel_ids(result)
        assert "start_recording" in kinds(result), kinds(result)
        # 💡 録音中に入った人への告知も両方へ（重複なし）
        result = fake.dispatch_voice_state(
            outsider, before_channel=None, after_channel=vc,
            guild=guild)
        assert send_channel_ids(result) == [dest.id, text.id], \
            send_channel_ids(result)
        # 💡 停止後は結果処理が終わるまで再開始できない
        fake.run_command("transcribe stop", {}, member=human,
                         channel=text, guild=guild)
        result = fake.run_command(
            "transcribe start", {"channel": dest},
            member=human, channel=text, guild=guild)
        assert any("処理中" in t for t in texts(result)), texts(result)
        # 💡 長い結果は切り捨てず分割して投稿先へ送る
        long_text = "あ" * 8000
        fake.adapter.transcribe_file = (
            lambda source, options: Transcript(
                text=long_text, language="ja"))
        result = fake.finish_recording(guild)
        sends = [a for a in result.actions if a.kind == "send"]
        assert len(sends) == 3, len(sends)
        assert all(str(a.channel.id) == dest.id for a in sends)
        joined = "".join(
            a.embeds[0]["description"] for a in sends)
        assert joined == long_text
        assert "delete_recording" in kinds(result), kinds(result)

        # 💡 全員退出した録音は、遅れて終了イベントが来ても投稿しない
        fake.run_command(
            "transcribe start", {"channel": dest},
            member=human, channel=text, guild=guild)
        vc.members = []
        result = fake.dispatch_voice_state(
            human, before_channel=vc, after_channel=None, guild=guild)
        assert "leave_voice" in kinds(result), kinds(result)
        recording = Recording(
            path="recordings/recording-test.wav", channel=vc,
            guild=guild)
        result = fake.dispatch_event(
            "recording_end",
            {"recording": recording, "channel": vc, "guild": guild},
            guild=guild)
        assert "send" not in kinds(result), kinds(result)
        assert "delete_recording" in kinds(result), kinds(result)
    finally:
        fake.close()


def main() -> None:
    for name in ("kotonoha.saba", "tsumugikoto.saba"):
        text = read_bot_source(name)
        assert "max_chars 100" in text, name
        assert "max 10000" in text and "max 100000" not in text, name
        # 💡 結果処理中はpendingを保持し、投稿先は冒頭で固定します
        assert "let result_channel_id = guild_store.transcribe_channel" in text, name
        assert "clear_transcribe_pending(pending_since)" in text, name
        # 💡 メンバー向け表示に内部の環境変数名を出しません
        assert "whisper実接続" not in text, name
        assert "SABA_STT_URL（または" not in text, name
        check_bot(name)
    print("voice read-aloud/transcribe: ok")


if __name__ == "__main__":
    main()
