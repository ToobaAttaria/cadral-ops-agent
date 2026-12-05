import socket
import unittest


class TestNetworkIsolation(unittest.TestCase):
    def test_test_fixture_blocks_socket_connections(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            with self.assertRaisesRegex(OSError, "disabled during tests"):
                connection.connect(("hooks.slack.com", 443))

    def test_test_fixture_blocks_dns_resolution(self):
        with self.assertRaisesRegex(OSError, "disabled during tests"):
            socket.getaddrinfo("smtp.gmail.com", 465)
        with self.assertRaisesRegex(OSError, "disabled during tests"):
            socket.gethostbyname("hooks.slack.com")

    def test_test_fixture_blocks_local_database_service_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            with self.assertRaisesRegex(OSError, "disabled during tests"):
                connection.connect(("127.0.0.1", 5432))

    def test_test_fixture_blocks_unregistered_loopback_service_port(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            with self.assertRaisesRegex(OSError, "disabled during tests"):
                connection.connect(("127.0.0.1", 49152))

    def test_test_fixture_allows_a_loopback_test_server(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            with socket.create_connection(server.getsockname()) as client:
                accepted, _ = server.accept()
                accepted.close()
                self.assertIsNotNone(client.getpeername())
