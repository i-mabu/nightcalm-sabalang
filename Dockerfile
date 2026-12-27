# 📦 nightcalm個体イメージ（共通runtimeへ個体の.sabaだけを焼く）
# 🔐 秘密値はイメージへ焼かない。トークン等は実行時に env_file で渡す
# 💡 先に共通runtime mabu/sabalang-runtime:0.31.1 を用意してから使う
# 💡 例: docker build --build-arg BOT=tsuyu -t mabu/nightcalm-tsuyu:0.31.1-20261227 .

ARG RUNTIME_IMAGE=mabu/sabalang-runtime:0.31.1
ARG BOT=tsuyu

FROM ${RUNTIME_IMAGE}
ARG BOT
# 📌 store権限の維持対象（個体storeと5体共有shared.dbの両方）
ENV NIGHTCALM_BOT=${BOT} \
    STORE_PERMS_PATH=/var/lib/nightcalm-sabalang/data/${BOT}.store.db \
    SHARED_STORE_PERMS_PATH=/var/lib/nightcalm-sabalang/data/shared.db
WORKDIR /app
# 💡 実行ユーザーは数値UIDのため、誰でも読める実行権限を明示する
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/nightcalm-entrypoint
COPY --chmod=755 docker/ai_forward.py /usr/local/bin/nightcalm-ai-forward
COPY ${BOT}.saba /app/${BOT}.saba
# 📌 実行ユーザーはcompose側で現行UID:GIDを数値指定する
USER nobody
ENTRYPOINT ["/usr/local/bin/nightcalm-entrypoint"]
# 📌 storeは現行パスをそのままマウントする前提（compose.example.yaml参照）
CMD ["sh", "-c", "exec saba run --store /var/lib/nightcalm-sabalang/data/$NIGHTCALM_BOT.store.db /app/$NIGHTCALM_BOT.saba"]
