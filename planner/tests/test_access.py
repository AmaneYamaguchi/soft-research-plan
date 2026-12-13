"""外（Cloudflare 経由）から来た共著者の見分けと権限（planner/access.py・server.py）．

pixi run test（標準の unittest）．試しの RSA の鍵で JWT を作って確かめる（Cloudflare には問い合わせない）．
"""

import base64
import hashlib
import json
import random
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # planner/

from claude_dock import DockConfig  # noqa: E402

import access  # noqa: E402
import server  # noqa: E402

# ---------------------------------------------------------------- 試しの RSA の鍵と JWT

def _prime(bits: int, rng: random.Random) -> int:
    while True:
        n = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if all(n % p for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31)) and _probable_prime(n, rng):
            return n


def _probable_prime(n: int, rng: random.Random) -> bool:
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(20):
        x = pow(rng.randrange(2, n - 1), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


RNG = random.Random(1)
E = 65537
while True:
    P, Q = _prime(512, RNG), _prime(512, RNG)
    PHI = (P - 1) * (Q - 1)
    if PHI % E:
        break
N, D = P * Q, pow(E, -1, PHI)
TEAM, AUD = "lab.cloudflareaccess.com", "aud-tag"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt(email: str, aud: str = AUD, exp: float | None = None, kid: str = "k1", d: int = D) -> str:
    head = _b64(json.dumps({"alg": "RS256", "kid": kid}).encode())
    body = _b64(json.dumps({"email": email, "aud": [aud], "iss": f"https://{TEAM}",
                            "exp": exp or time.time() + 600, "nbf": time.time() - 5}).encode())
    k = (N.bit_length() + 7) // 8
    em = b"\x00\x01" + b"\xff" * (k - 3 - 19 - 32) + b"\x00" + access._SHA256_PREFIX + hashlib.sha256(f"{head}.{body}".encode()).digest()
    sig = pow(int.from_bytes(em, "big"), d, N).to_bytes(k, "big")
    return f"{head}.{body}.{_b64(sig)}"



OWNER_HTML_MARK = "<claude-dock"


class GuestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls._access = access.ACCESS
        access.ACCESS = tmp / "access.json"
        cls._keys = access._keys
        access._keys = lambda team, refresh=False: {"k1": (N, E)}
        access.save({"team": TEAM, "aud": AUD, "users": {
            "viewer@x.org": {"role": "view", "name": "見る人"},
            "commenter@x.org": {"role": "comment", "name": "書く人"},
            "fake@x.org": {"role": "comment", "name": "持ち主（自宅）"}},
            "domains": {"lab.org": "view"},
            "owner": {"name": "持ち主", "devices": {"lab-desktop": "自宅"}}})
        cls.config = DockConfig(cwd=tmp, app_name="試し", comments=True)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(cls.config))
        cls.srv.daemon_threads = True
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        access.ACCESS, access._keys = cls._access, cls._keys
        cls.tmp.cleanup()

    def req(self, path, email=None, cf=True, body=None, token=None):
        h = {"Cf-Ray": "abc"} if cf else {}
        if email or token:
            h["Cf-Access-Jwt-Assertion"] = token or jwt(email)
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(self.base + path, data=data, headers=h, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(r, timeout=5) as res:
                return res.status, res.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    # ---- 見分け

    def test_domain_view(self):
        """名簿に無くても，ドメインに権限があれば見られる．書くことはできない．ほかのドメインは断る．"""
        self.assertEqual(self.req("/plan", "anyone@lab.org")[0], 200)
        self.assertEqual(self.req("/plan", "anyone@other.org")[0], 403)
        st, _ = self.req("/api/check", "anyone@lab.org", body={"path": "x.md", "i": 0, "checked": True})
        self.assertEqual(st, 403)

    def test_verify_jwt(self):
        keys = {"k1": (N, E)}
        self.assertEqual(access.verify_jwt(jwt("a@x.org"), TEAM, AUD, keys)["email"], "a@x.org")
        self.assertIsNone(access.verify_jwt(jwt("a@x.org", aud="other"), TEAM, AUD, keys))
        self.assertIsNone(access.verify_jwt(jwt("a@x.org", exp=time.time() - 10), TEAM, AUD, keys))
        self.assertIsNone(access.verify_jwt(jwt("a@x.org", d=D + 2), TEAM, AUD, keys))

    def test_outside_without_login_is_403(self):
        self.assertEqual(self.req("/plan")[0], 403)
        self.assertEqual(self.req("/doc/overview.md")[0], 403)

    def test_unregistered_or_forged_is_403(self):
        self.assertEqual(self.req("/plan", email="stranger@x.org")[0], 403)
        self.assertEqual(self.req("/plan", token=jwt("viewer@x.org", d=D + 2))[0], 403)

    def test_owner_from_this_pc_sees_claude(self):
        st, body = self.req("/plan", cf=False)
        self.assertEqual(st, 200)
        self.assertIn(OWNER_HTML_MARK, body)

    # ---- 見る

    def test_viewer_sees_all_docs_without_claude(self):
        for p in ("/plan", "/doc/overview.md", "/doc/plan/README.md", "/api/plan", "/style.css", "/plan.js"):
            self.assertEqual(self.req(p, email="viewer@x.org")[0], 200, p)
        st, body = self.req("/doc/overview.md", email="viewer@x.org")
        self.assertNotIn(OWNER_HTML_MARK, body)
        self.assertIn("dock-off", body)

    def test_guest_cannot_use_claude(self):
        for p in ("/api/chat", "/api/chat/sessions", "/api/chat/apps", "/claude-dock/api/peer-log", "/claude-dock/api"):
            self.assertEqual(self.req(p, email="commenter@x.org")[0], 403, p)
        self.assertEqual(self.req("/api/chat", email="commenter@x.org", body={"text": "hi"})[0], 403)
        self.assertEqual(self.req("/claude-dock/api/peer", email="commenter@x.org", body={"text": "hi"})[0], 403)

    def test_guest_comment_list_hides_pending(self):
        st, body = self.req(server.COMMENTS + "?page=" + urllib.parse.quote("研究計画"), email="viewer@x.org")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["pending"], 0)

    # ---- コメント

    def add(self, email, **kw):
        return self.req(server.COMMENTS, email=email, body={"op": "add", "page": "研究計画", "key": "RQ", "text": "試し", **kw})

    def test_viewer_cannot_comment(self):
        self.assertEqual(self.add("viewer@x.org")[0], 403)

    def test_commenter_can_comment_but_not_as_claude_or_change_state(self):
        st, body = self.add("commenter@x.org")
        self.assertEqual(st, 200)
        c = json.loads(body)["comment"]
        self.assertEqual(c["by"]["name"], "書く人")
        self.assertNotEqual(c["by"]["kind"], "guest")
        self.assertEqual(self.add("commenter@x.org", **{"as": "claude"})[0], 403)
        self.assertEqual(self.req(server.COMMENTS, email="commenter@x.org",
                                  body={"op": "state", "id": c["id"], "state": "done"})[0], 403)
        self.assertEqual(self.req(server.COMMENTS, email="commenter@x.org",
                                  body={"op": "task", "text": "x", "refs": [c["id"]]})[0], 403)
        self.assertEqual(self.req(server.COMMENTS, email="commenter@x.org",
                                  body={"op": "reply", "id": c["id"], "text": "返事"})[0], 200)

    def test_guest_cannot_take_owner_name(self):
        st, body = self.add("fake@x.org")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(body)["comment"]["by"]["name"], "持ち主（自宅）（fake@x.org）")

    def test_cross_origin_post_is_refused(self):
        r = urllib.request.Request(self.base + server.COMMENTS, method="POST", headers={
            "Cf-Ray": "abc", "Cf-Access-Jwt-Assertion": jwt("commenter@x.org"), "Content-Type": "application/json",
            "Origin": "https://evil.example"},
            data=json.dumps({"op": "add", "page": "研究計画", "key": "RQ", "text": "x"}).encode())
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=5)
        self.assertEqual(e.exception.code, 403)

    def test_settings_missing_denies_everyone_outside(self):
        saved = access.ACCESS.read_text()
        try:
            access.ACCESS.write_text(json.dumps({"users": {"viewer@x.org": {"role": "view"}}}))
            self.assertEqual(self.req("/plan", email="viewer@x.org")[0], 403)
        finally:
            access.ACCESS.write_text(saved)


if __name__ == "__main__":
    unittest.main()
