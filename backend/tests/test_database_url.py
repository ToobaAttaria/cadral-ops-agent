import unittest

from backend.db.database import normalize_database_url


class DatabaseUrlTests(unittest.TestCase):
    def test_normalizes_postgresql_schemes_for_psycopg2(self) -> None:
        cases = (
            (
                "postgresql://db.example.test/cadral",
                "postgresql+psycopg2://db.example.test/cadral",
            ),
            (
                "postgres://db.example.test/cadral?sslmode=require",
                "postgresql+psycopg2://db.example.test/cadral?sslmode=require",
            ),
            ("sqlite:///./app.db", "sqlite:///./app.db"),
            (
                "postgresql+psycopg2://db.example.test/cadral",
                "postgresql+psycopg2://db.example.test/cadral",
            ),
        )

        for original, expected in cases:
            with self.subTest(scheme=original.split(":", maxsplit=1)[0]):
                self.assertEqual(normalize_database_url(original), expected)


if __name__ == "__main__":
    unittest.main()
