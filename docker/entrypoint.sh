#!/bin/sh
# 📌 nightcalmコンテナの入口（store権限の維持と星燈AI接続の橋渡し）
# 💡 生成ファイルが660寄りになるよう umask 0007 で起動する
# 💡 SabaLangはstore生成時に明示的に600へ寄せるため、旧systemdの
# 💡 store-perms drop-in相当として起動8秒後に個体storeと
# 💡 shared.db（-wal/-shm含む）を660へ戻す
# 💡 星燈の/aiは allow_local "127.0.0.1:8083" 前提で、SabaLangの
# 💡 allow_localはループバックしか書けない（SSRF対策）。そのため
# 💡 NIGHTCALM_AI_FORWARD 指定時だけ、コンテナ内の127.0.0.1:8083を
# 💡 固定の転送先（例: llama:8083）へ橋渡しする。.sabaは無変更で、
# 💡 systemd版へ戻してもそのまま動く
umask 0007
if [ -n "${STORE_PERMS_PATH:-}" ]; then
  (
    sleep 8
    chmod 660 "$STORE_PERMS_PATH" "$STORE_PERMS_PATH-wal" \
      "$STORE_PERMS_PATH-shm" 2>/dev/null || true
    if [ -n "${SHARED_STORE_PERMS_PATH:-}" ]; then
      chmod 660 "$SHARED_STORE_PERMS_PATH" \
        "$SHARED_STORE_PERMS_PATH-wal" \
        "$SHARED_STORE_PERMS_PATH-shm" 2>/dev/null || true
    fi
  ) &
fi
if [ -n "${NIGHTCALM_AI_FORWARD:-}" ]; then
  python3 /usr/local/bin/nightcalm-ai-forward &
fi
exec "$@"
