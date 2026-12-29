# 🧪 式神設定コマンドの監査指摘（fail-closed・履歴・メンション拒否）の回帰検査
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source


def read(name):
    return read_bot_source(name)


class TestOpsAudit(unittest.TestCase):
    def test_channel_limit_fail_closed(self):
        # 🛡️ 未登録時に素通り（fail-open）しないこと
        for name in ("kagenui.saba", "kotonoha.saba", "tsumugikoto.saba",
                     "seito.saba"):
            text = read(name)
            self.assertIn("式神設定チャンネルが未登録のため", text, name)
            self.assertNotIn(
                'if guild_store.ops_channel_id == "" {\n    return false',
                text, name)

    def test_mention_guard_present(self):
        for name in ("kagenui.saba", "kotonoha.saba", "tsumugikoto.saba",
                     "seito.saba"):
            text = read(name)
            self.assertIn("fn ops_mention_denied", text, name)
            self.assertGreaterEqual(text.count("ops_mention_denied("), 2, name)

    def test_history_and_undo_coverage(self):
        # 💡 読み上げ・募集側にも履歴と取り消しがあること
        for name, bot in (("kotonoha.saba", "kotonoha"),
                          ("tsumugikoto.saba", "tsumugikoto")):
            text = read(name)
            self.assertIn("command undo", text, name)
            self.assertIn('ops_record("%s:ra_channel"' % bot, text, name)
            self.assertIn('"%s:ra_dictionary"' % bot, text, name)
        seito = read("seito.saba")
        self.assertIn("command undo", seito)
        self.assertIn('"募集ジャンル投稿先"', seito)
        kagenui = read("kagenui.saba")
        # 💡 無効化・解除も履歴へ残ること
        self.assertGreaterEqual(kagenui.count("ops_record("), 8)

    def test_view_permissions(self):
        # 💡 サーバー設定・サーバー用辞書の閲覧は夜衛以上
        for name in ("kotonoha.saba", "tsumugikoto.saba"):
            text = read(name)
            self.assertGreaterEqual(text.count("staff_rank() < 1"), 2, name)


if __name__ == "__main__":
    unittest.main()
