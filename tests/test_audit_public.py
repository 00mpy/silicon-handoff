"""Check publication-audit decisions with synthetic header-only specimens."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_public


class PublicAuditTests(unittest.TestCase):
    def test_rejects_plain_and_typed_private_key_headers(self):
        # Assemble a header at runtime. No key material or fixture exceptions.
        for kind in (b"", b"RSA "):
            with self.subTest(kind=kind):
                header = b"-" * 5 + b"BEGIN " + kind + b"PRIVATE KEY" + b"-" * 5
                candidate = b"ordinary text\n" + header + b"\n"
                self.assertIn((2, "private-key"), audit_public.scan(candidate))

    def test_accepts_a_mention_without_a_pem_header(self):
        self.assertEqual(
            audit_public.scan(b"The documentation says PRIVATE KEY without a PEM header."),
            [],
        )


if __name__ == "__main__":
    unittest.main()
