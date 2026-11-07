"""Loopback-only TCP interruption fixture; MongoDB correctness remains real."""
import select
import socket
import threading
from urllib.parse import urlsplit


class MongoFaultProxy:
    def __init__(self, uri):
        target = urlsplit(uri)
        if target.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("Fault proxy must never target a remote database")
        self.target = (target.hostname, target.port or 27017)
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(0.1)
        self.uri = f"mongodb://127.0.0.1:{self.listener.getsockname()[1]}/?directConnection=true"
        self.running = True
        self.blocked = False
        self.connections = set()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.accept, daemon=True)
        self.thread.start()

    def accept(self):
        while self.running:
            try:
                peer, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if self.blocked:
                peer.close()
                continue
            threading.Thread(target=self.forward, args=(peer,), daemon=True).start()

    def forward(self, peer):
        target = None
        try:
            target = socket.create_connection(self.target, timeout=1)
            with self.lock:
                self.connections.update((peer, target))
            while self.running and not self.blocked:
                ready, _, _ = select.select([peer, target], [], [], 0.1)
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    (target if source is peer else peer).sendall(data)
        except OSError:
            pass
        finally:
            with self.lock:
                self.connections.discard(peer)
                self.connections.discard(target)
            peer.close()
            if target:
                target.close()

    def block(self):
        self.blocked = True
        with self.lock:
            for connection in list(self.connections):
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                    connection.close()
                except OSError:
                    pass

    def restore(self):
        self.blocked = False

    def close(self):
        self.running = False
        self.block()
        self.listener.close()
        self.thread.join(timeout=2)
