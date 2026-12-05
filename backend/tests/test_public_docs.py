import unittest

from fastapi.testclient import TestClient

from backend.main import app


class PublicApiDocsTests(unittest.TestCase):
    def test_api_documentation_routes_are_disabled(self):
        client = TestClient(app)
        try:
            for path in ("/docs", "/redoc", "/openapi.json"):
                with self.subTest(path=path):
                    self.assertEqual(client.get(path).status_code, 404)
        finally:
            client.close()
