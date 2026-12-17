"""Round trips through a running four-service course lab."""

import secrets
import time

import httpx

from tests.course_demo import M1, D, bearer, checked, presentation, write
from tests.demo_clock import PATH


def test_examples_and_reset():
    password = secrets.token_urlsafe(16)
    with presentation(password, profile="examples") as (clients, tokens, clock, _):
        m1 = clients["m1"]
        headers = {"X-Demo-Key": clock.secret}
        with httpx.Client(
            base_url=clients["d"].base_url, trust_env=False, timeout=2
        ) as d:
            initial = checked(d.get(PATH, headers=headers))
            assert initial["now"][11:19] == "10:05:00"
            for name, status in (
                ("waiting", "RESERVED"),
                ("history", "COMPLETED"),
                ("studying", "CHECKED_IN"),
                ("planned", "RESERVED"),
            ):
                rows = checked(
                    m1.get(M1 + "/reservations/my", headers=bearer(tokens[name]))
                )["items"]
                assert len(rows) == 1 and rows[0]["status"] == status
            assert not checked(
                m1.get(M1 + "/reservations/my", headers=bearer(tokens["learner"]))
            )["items"]
            assert "bookings" not in checked(d.get(PATH))
            assert (
                d.get(
                    D + "/rooms/101/check-in-code", headers=bearer(tokens["waiting"])
                ).status_code
                == 403
            )
            command = dict(
                action="reset",
                profile="empty",
                round=initial["round"],
                revision=initial["revision"],
            )
            assert d.post(PATH, json=command, headers=headers).status_code == 422
            command["confirm"] = "RESET"
            assert d.post(PATH, json=command).status_code == 403
            assert (
                d.post(
                    PATH, json=command | dict(profile="bad"), headers=headers
                ).status_code
                == 422
            )
            assert (
                d.post(
                    PATH, json=command | dict(revision=-1), headers=headers
                ).status_code
                == 409
            )
            assert (
                checked(
                    d.post(
                        PATH,
                        headers=headers,
                        json=dict(
                            action="advance",
                            seconds=600,
                            round=initial["round"],
                            revision=initial["revision"],
                        ),
                    )
                )["now"][11:19]
                == "10:15:00"
            )
            state = checked(
                m1.get(M1 + "/eligibility", headers=bearer(tokens["warning"]))
            )
            assert not state["canCreate"] and state["violationCount"] == 3
            command["revision"] += 1
            assert checked(d.post(PATH, headers=headers, json=command))["resetting"]
            deadline = time.monotonic() + 45
            while True:
                assert time.monotonic() < deadline, "新一轮未就绪"
                time.sleep(0.3)
                try:
                    response = d.get(PATH, headers=headers)
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    continue
            fresh = checked(response)
            assert fresh["round"] != initial["round"] and fresh["profile"] == "empty"
            assert fresh["bookings"] == fresh["events"] == []
            assert fresh["now"][11:19] == "08:00:00"
            assert (
                d.get(D + "/context", headers=bearer(tokens["learner"])).status_code
                == 401
            )
            assert (
                d.post(
                    PATH, headers=headers, json=command | dict(revision=0)
                ).status_code
                == 409
            )
            assert (
                write(
                    d,
                    D + "/sessions",
                    "",
                    "fresh-user",
                    dict(account="learner", password=password),
                ).status_code
                == 200
            )
