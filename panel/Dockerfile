# 🌙 夜凪運営パネル（Python標準ライブラリのみ、依存インストールなし）
FROM python:3.12-slim

# 💡 非rootユーザーで動かします
RUN useradd --create-home --uid 10001 panel
WORKDIR /app
COPY panel.py /app/panel.py

USER panel
EXPOSE 8795
CMD ["python3", "/app/panel.py"]
