"""Shared test setup. Tests must never touch the network."""

import socket
from typing import Any, NoReturn

import pytest


@pytest.fixture(autouse=True)
def _block_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("live") is not None:
        return  # opt-in live tests (pytest -m live) talk to the real API

    def refuse(*_args: Any, **_kwargs: Any) -> NoReturn:
        raise RuntimeError("Network access is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)
