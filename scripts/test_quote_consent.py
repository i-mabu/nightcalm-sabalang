# 📌 名言画像の同意フロー検査
"""他人の発言は本人の「いいよ」なしに画像化されない形を固定する。"""

from bot_source import read_bot_source

source = read_bot_source("seito.saba")

# 💡 入口と同意ボタンは「いいよ」「だめ」だけ
assert 'context_menu message "名言画像にする"' in source
assert 'button quote_ok "いいよ"' in source
assert 'button quote_ng "だめ"' in source
assert "今後もOK" not in source
assert "今回だけ" not in source

# 💡 押せるのは本人だけ、期限切れと拒否では作らない
assert 'author.id != dict_get(request, "target_id", "")' in source
assert "quote_request_ttl" in source
assert "本人が「だめ」を押したため、作りませんでした" in source

# 💡 自分の発言だけ同意なし、Botと長文は対象外
assert "target.author.id == author.id" in source
assert "target.author.bot" in source
assert 'target.author.id == ""' in source
assert "count(text) > 300" in source

print("quote consent OK")
