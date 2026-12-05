import ipaddress
import socket

import pytest


BLOCKED_LOCAL_SERVICE_PORTS = {
    25,
    143,
    465,
    587,
    993,
    1433,
    3000,
    3306,
    5432,
    6379,
    8000,
    7860,
    27017,
}
TEST_EPHEMERAL_PORT_MINIMUM = 32768


def _network_disabled(*args, **kwargs):
    raise OSError("Network access is disabled during tests; use a mock.")


def _is_test_local_address(address) -> bool:
    if not isinstance(address, tuple) or len(address) < 2:
        return False
    try:
        is_loopback = ipaddress.ip_address(address[0]).is_loopback
        port = int(address[1])
    except (TypeError, ValueError):
        return False
    return (
        is_loopback
        and port >= TEST_EPHEMERAL_PORT_MINIMUM
        and port not in BLOCKED_LOCAL_SERVICE_PORTS
    )


@pytest.fixture(autouse=True)
def block_external_services(monkeypatch):
    """Block service networking; permit only sockets bound by local tests."""
    test_server_addresses = set()
    original_bind = socket.socket.bind
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_create_connection = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo

    def guarded_bind(connection, address):
        result = original_bind(connection, address)
        bound_address = connection.getsockname()
        if _is_test_local_address(bound_address):
            test_server_addresses.add(
                (str(ipaddress.ip_address(bound_address[0])), int(bound_address[1]))
            )
        return result

    def is_test_server_address(address):
        if not isinstance(address, tuple) or len(address) < 2:
            return False
        try:
            host = str(ipaddress.ip_address(address[0]))
            port = int(address[1])
        except (TypeError, ValueError):
            if str(address[0]).casefold() not in {
                "localhost",
                "localhost.localdomain",
            }:
                return False
            port = int(address[1])
            resolved = original_getaddrinfo(
                address[0],
                port,
                type=socket.SOCK_STREAM,
            )
            return any(
                (str(ipaddress.ip_address(item[4][0])), port)
                in test_server_addresses
                for item in resolved
            )
        return (host, port) in test_server_addresses

    def guarded_connect(connection, address):
        if is_test_server_address(address):
            return original_connect(connection, address)
        return _network_disabled(address)

    def guarded_connect_ex(connection, address):
        if is_test_server_address(address):
            return original_connect_ex(connection, address)
        return _network_disabled(address)

    def guarded_create_connection(address, *args, **kwargs):
        if is_test_server_address(address):
            return original_create_connection(address, *args, **kwargs)
        return _network_disabled(address)

    def guarded_getaddrinfo(host, *args, **kwargs):
        if str(host).casefold() in {"localhost", "localhost.localdomain"}:
            return original_getaddrinfo(host, *args, **kwargs)
        try:
            if ipaddress.ip_address(host).is_loopback:
                return original_getaddrinfo(host, *args, **kwargs)
        except (TypeError, ValueError):
            pass
        return _network_disabled(host)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket.socket, "bind", guarded_bind)
    monkeypatch.setattr(socket.socket, "sendto", _network_disabled)
    monkeypatch.setattr(socket, "create_connection", guarded_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket, "gethostbyname", _network_disabled)
    monkeypatch.setattr(socket, "gethostbyname_ex", _network_disabled)
