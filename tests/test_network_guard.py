import socket

import pytest


def test_outbound_connections_are_blocked() -> None:
    with pytest.raises(RuntimeError, match="Network access is blocked"):
        socket.create_connection(("127.0.0.1", 9), timeout=1)
