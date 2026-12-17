"""D-03/A08. Real HTTP and SMTP over loopback, including an ambiguous DATA reply."""

from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Event, Thread

import pytest

from backend.modules.d.main import app
from database.migrate import D_MIGRATIONS, migrate
from tests.test_m2_http import D, bearer, network, write

URL = "/service/v1/d/notifications"
TOKEN = "synthetic-mail-m3"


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


@pytest.fixture
def inbox(monkeypatch, tmp_path):
    path = tmp_path / "d.sqlite3"
    monkeypatch.setenv("CAMPUS_ENV", "test")
    monkeypatch.setenv("D_DB_PATH", str(path))
    monkeypatch.setenv("M3_D_SERVICE_TOKEN", TOKEN)
    monkeypatch.setenv("M1_D_SERVICE_TOKEN", "synthetic-mail-m1")
    monkeypatch.setenv("D_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("D_SMTP_FROM", "campus@example.invalid")
    for name in ("D_SMTP_USERNAME", "D_SMTP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    migrate(path, names=D_MIGRATIONS[:7])
    with network(app) as client:
        account = write(
            client,
            D + "/accounts/students",
            None,
            "register",
            {
                "studentNumber": "2026121701",
                "email": "user@example.invalid",
                "password": "synthetic-only",
            },
        )
        assert account.status_code == 201
    assert migrate(path) == list(D_MIGRATIONS[7:])
    assert not migrate(path)
    body = dict(
        eventKey="assign-1",
        recipientId=account.json()["userId"],
        businessModule="M3",
        businessId="order-1",
        kind="REPAIR_ASSIGNED",
        title="新维修任务",
        content="请查看维修工作台。",
    )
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
            yield server, body
        finally:
            server.release.set()
            server.shutdown()
            thread.join(timeout=5)


def test_concurrent_replay_restart_and_scope(inbox):
    server, body = inbox
    server.release.clear()
    with network(app) as client, ThreadPoolExecutor(1) as pool:
        first = pool.submit(write, client, URL, TOKEN, "request", body)
        try:
            assert server.received.wait(3)
            replay = write(client, URL, TOKEN, "other", body)
            assert replay.status_code == 201
            assert replay.json()["status"] == "DELIVERY_UNKNOWN"
        finally:
            server.release.set()
        result = first.result()
        assert result.status_code == 201
        receipt = result.json()
        assert receipt["notificationId"] == replay.json()["notificationId"]
        assert receipt["status"] == "DELIVERED"
        assert receipt["channels"] == [
            dict(
                channel="EMAIL",
                status="ACCEPTED",
                attempts=1,
                updatedAt=receipt["updatedAt"],
            )
        ]
        assert (
            "example.invalid" not in result.text and body["content"] not in result.text
        )
    with network(app) as client:
        path = URL + "/" + receipt["notificationId"]
        assert client.get(path, headers=bearer(TOKEN)).json() == receipt
        assert client.get(path, headers=bearer("synthetic-mail-m1")).status_code == 404
        assert client.get(path).status_code == 401
        assert write(client, URL, TOKEN, "request", body).json() == receipt
        assert (
            write(client, URL, TOKEN, "other", dict(body, eventKey="new")).status_code
            == 409
        )
        assert (
            write(client, URL, TOKEN, "new", dict(body, content="changed")).status_code
            == 409
        )
        assert len(server.messages) == 1
        message = server.messages[0]
        assert str(message["To"]) == "user@example.invalid"
        assert str(message["Subject"]) == body["title"]
        assert message.get_content().strip() == body["content"]
        m1 = dict(body, businessModule="M1", kind="BEFORE_START")
        other = write(client, URL, "synthetic-mail-m1", "request", m1)
        assert other.status_code == 201
        assert other.json()["notificationId"] != receipt["notificationId"]
        assert len(server.messages) == 2


@pytest.mark.parametrize(
    ("reply", "status"), [(None, "DELIVERY_UNKNOWN"), (b"550 rejected\r\n", "FAILED")]
)
def test_no_resend_after_failure_or_lost_reply(inbox, reply, status):
    server, body = inbox
    server.reply = reply
    with network(app) as client:
        response = write(client, URL, TOKEN, "request", body)
        assert response.status_code == 201
        result = response.json()
        assert result["status"] == result["channels"][0]["status"] == status
        assert result["channels"][0]["attempts"] == 1
        assert write(client, URL, TOKEN, "retry", body).json() == result
        assert (
            client.get(
                URL + "/" + result["notificationId"], headers=bearer(TOKEN)
            ).json()
            == result
        )
        assert len(server.messages) == 1


def test_fail_closed(inbox, monkeypatch):
    server, body = inbox
    with network(app) as client:
        for token, change, expected in [
            (None, {}, 401),
            ("synthetic-mail-m1", {}, 403),
            (TOKEN, {"kind": "NO_SHOW"}, 403),
            (TOKEN, {"recipientId": "missing"}, 404),
            (TOKEN, {"email": "extra"}, 422),
            (TOKEN, {"title": "line\r\nBcc: other@example.invalid"}, 422),
            (TOKEN, {"content": "x" * 1001}, 422),
            (TOKEN, {"kind": "INVALID"}, 422),
        ]:
            assert (
                write(client, URL, token, "request", body | change).status_code
                == expected
            )
        monkeypatch.delenv("D_SMTP_HOST")
        failed = write(client, URL, TOKEN, "request", body).json()
        assert failed["status"] == "FAILED"
        assert failed["channels"][0]["attempts"] == 0
        assert not server.messages
