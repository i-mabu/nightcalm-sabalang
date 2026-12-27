# 📌 星燈AI接続の橋渡し（コンテナ内127.0.0.1から固定の転送先へ）
# 💡 seito.sabaの/aiは allow_local "127.0.0.1:8083" 前提で、
# 💡 SabaLangのallow_localはループバックしか書けない（SSRF対策）。
# 💡 そのためコンテナ内だけで127.0.0.1:8083を受け、composeで固定した
# 💡 転送先（NIGHTCALM_AI_FORWARD、例: llama:8083）へTCP転送する。
# 💡 待ち受けはコンテナ内ループバックのみで、ポート公開はしない。
# 💡 転送先は接続のたびに名前解決するので、相手の再作成にも追随する

import os
import socket
import socketserver
import sys
import threading

# 📌 転送先（環境変数で固定。未指定なら何もしない）
TARGET = os.environ.get("NIGHTCALM_AI_FORWARD", "").strip()


# 📌 双方向に流し続ける
def pump(source: socket.socket, destination: socket.socket) -> None:
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            destination.sendall(data)
    except OSError:
        pass
    finally:
        try:
            destination.shutdown(socket.SHUT_WR)
        except OSError:
            pass


# 📌 1接続分の処理
class ForwardHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        host, _, port_text = TARGET.rpartition(":")
        try:
            upstream = socket.create_connection(
                (host, int(port_text)), timeout=10)
        except (OSError, ValueError) as error:
            print(f"ai-forward: 転送先へ接続できません: {error}",
                  file=sys.stderr, flush=True)
            return
        with upstream:
            thread = threading.Thread(
                target=pump, args=(self.request, upstream), daemon=True)
            thread.start()
            pump(upstream, self.request)
            thread.join(timeout=5)


# 📌 入口
def main() -> int:
    if not TARGET:
        return 0
    _, _, port_text = TARGET.rpartition(":")
    try:
        listen_port = int(port_text)
    except ValueError:
        print("ai-forward: NIGHTCALM_AI_FORWARD の形式が不正です",
              file=sys.stderr, flush=True)
        return 1
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    socketserver.ThreadingTCPServer.daemon_threads = True
    with socketserver.ThreadingTCPServer(
            ("127.0.0.1", listen_port), ForwardHandler) as server:
        print(f"ai-forward: 127.0.0.1:{listen_port} -> {TARGET}",
              file=sys.stderr, flush=True)
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
