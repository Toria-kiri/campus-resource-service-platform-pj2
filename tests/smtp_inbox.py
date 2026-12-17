"""Local-only SMTP sink for the D18 and M3 integration suites."""

from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Event, Thread


class Inbox(StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        self.wfile.write(b"220 local test\r\n")
        while line := self.rfile.readline():
            if line.startswith(b"data"):
                self.wfile.write(b"354 ready\r\n")
                raw = bytearray()
                while chunk := self.rfile.readline():
                    if chunk == b".\r\n":
                        break
                    raw.extend(chunk)
                self.server.messages.append(
                    BytesParser(policy=policy.default).parsebytes(raw)
                )
                self.server.received.set()
                self.server.release.wait(4)
                if self.server.reply is None:
                    return
                self.wfile.write(self.server.reply)
            else:
                self.wfile.write(b"250 ok\r\n")


@contextmanager
def local_inbox(monkeypatch):
    monkeypatch.setenv("D_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("D_SMTP_FROM", "campus@example.invalid")
    for name in ("D_SMTP_USERNAME", "D_SMTP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    with ThreadingTCPServer(("127.0.0.1", 0), Inbox) as server:
        monkeypatch.setenv("D_SMTP_PORT", str(server.server_address[1]))
        server.messages = []
        server.reply = b"250 accepted\r\n"
        server.received = Event()
        server.release = Event()
        server.release.set()
        thread = Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield server
        finally:
            server.release.set()
            server.shutdown()
            thread.join(timeout=5)
