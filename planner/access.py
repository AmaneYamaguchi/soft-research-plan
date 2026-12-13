"""外（Cloudflare のトンネル経由）から来た共著者の見分けと権限．

トンネルはこの PC から接続するので，外から来た要求も接続元は 127.0.0.1 に見える．Cf-Connecting-IP・Cf-Ray のヘッダで見分ける．
外から来た人は Cloudflare Access（メールに届く One-time PIN でログイン）を通ったうえで，そのメールが .planner-state/access.json に
登録されていれば，登録された権限だけを持つ．登録が無い・Access の署名（Cf-Access-Jwt-Assertion）が確かめられないときは断る．

access.json（git に入れない．場所は planner.yaml の paths.state）
  {"team": "<チーム名>.cloudflareaccess.com", "aud": "<Access アプリの AUD タグ>",
   "tunnel": "<名前付きトンネル>", "url": "https://plan.example.org"（tunnel があれば画面の起動と一緒にトンネルを立てる）,
   "users": {"someone@example.com": {"role": "view|comment|edit", "name": "表示名"}},
   "domains": {"example.ac.jp": "view"}（そのドメインのメールの人全員に与える権限．users に載っている人は users を優先）,
   "owner": {"name": "持ち主の名前", "devices": {"<端末の名前の一部>": "<場所>"}}（持ち主の名前を「名前（自宅）」のように出す）}

権限
  view     見るだけ（docs/ の全部，グラフ，文献メモ，コメント）
  comment  view ＋ 画面のコメントを書く・返事する・自分のものを直す・消す
  edit     comment ＋ タスクの状態を変える（済みにする・開き直す）・タスクを作る，文書のチェックボックス，論文の書庫の PDF を開く
どの権限でも，Claude の欄とアプリどうしの会話は使えない（持ち主だけ）．
"""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass

from pathlib import Path

import settings

STATE = settings.path("state")

ACCESS = STATE / "access.json"
ROLES = ("view", "comment", "edit")
CERTS_TTL = 3600


@dataclass(frozen=True)
class Guest:
    email: str
    name: str
    role: str

    def can(self, need: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(need)


def via_cloudflare(headers) -> bool:
    return bool(headers.get("Cf-Connecting-IP") or headers.get("Cf-Ray"))


# ---------------------------------------------------------------- 設定（access.json）

def load() -> dict:
    try:
        d = json.loads(ACCESS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("team", "")
    d.setdefault("aud", "")
    d.setdefault("users", {})
    d.setdefault("domains", {})
    d.setdefault("owner", {})
    d.setdefault("tunnel", "")
    d.setdefault("url", "")
    return d


def save(d: dict) -> dict:
    team = str(d.get("team", "")).strip().removeprefix("https://").rstrip("/")
    if team and not team.endswith(".cloudflareaccess.com"):
        raise ValueError("チームの名前は <チーム名>.cloudflareaccess.com の形です")
    users = {}
    for email, u in (d.get("users") or {}).items():
        email = str(email).strip().lower()
        if "@" not in email:
            raise ValueError(f"メールの形ではありません：{email}")
        role = str(u.get("role", "view"))
        if role not in ROLES:
            raise ValueError(f"権限は {', '.join(ROLES)} のどれかです")
        users[email] = {"role": role, "name": str(u.get("name", "")).strip()[:40]}
    domains = {}
    for dom, role in (d.get("domains") or {}).items():
        dom = str(dom).strip().lower().lstrip("@")
        if "." not in dom or role not in ROLES:
            raise ValueError(f"ドメインと権限の形ではありません：{dom}")
        domains[dom] = role
    old = load()
    owner = d.get("owner", old["owner"])
    out = {"team": team, "aud": str(d.get("aud", "")).strip(), "users": users, "domains": domains, "owner": owner if isinstance(owner, dict) else {},
           "tunnel": str(d.get("tunnel", old["tunnel"])).strip(), "url": str(d.get("url", old["url"])).strip().rstrip("/")}
    ACCESS.parent.mkdir(parents=True, exist_ok=True)
    tmp = ACCESS.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(ACCESS)
    return out


def owner_name(device: dict) -> dict:
    """持ち主（この PC・Tailscale の端末）の名前を「名前（研究室）」のようにする．owner が無ければ端末の名前のまま．
    devices は端末の名前（の一部）→ 場所．当たらなければ，スマートフォン・タブレットはその種類を添える．"""
    o = load().get("owner") or {}
    base = str(o.get("name") or "").strip()
    if not base:
        return device
    dev = str(device.get("name", ""))
    label = next((v for k, v in (o.get("devices") or {}).items() if k and k.lower() in dev.lower()), "")
    if not label:
        label = {"phone": "スマホ", "tablet": "タブレット"}.get(device.get("kind", ""), "")
    return {**device, "name": f"{base}（{label}）" if label else base}


def guest_name(g: "Guest") -> str:
    """外の人の表示名．持ち主の名前や端末の名前とぶつかるときはメールを添える
    （claude-dock はコメントを直す・消す本人を名前の一致で確かめるので，持ち主になりすませないように）．"""
    o = load().get("owner") or {}
    taken = [str(o.get("name") or "").strip()] + [str(k) for k in (o.get("devices") or {})]
    low = g.name.lower()
    if any(t and (low.startswith(t.lower()) or t.lower() in low) for t in taken):
        return f"{g.name}（{g.email}）"
    return g.name


# ---------------------------------------------------------------- Cloudflare Access の署名（RS256）を確かめる

_certs: dict = {"team": "", "at": 0.0, "keys": {}}
_lock = threading.Lock()


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _fetch_certs(team: str) -> dict:
    with urllib.request.urlopen(f"https://{team}/cdn-cgi/access/certs", timeout=5) as r:  # 決まった https の URL
        data = json.load(r)
    return {k["kid"]: (int.from_bytes(_b64(k["n"]), "big"), int.from_bytes(_b64(k["e"]), "big"))
            for k in data.get("keys", []) if k.get("kty") == "RSA" and k.get("kid")}


def _keys(team: str, refresh: bool = False) -> dict:
    with _lock:
        if (refresh and time.time() - _certs["at"] > 60) or _certs["team"] != team or time.time() - _certs["at"] > CERTS_TTL:
            try:
                _certs.update(team=team, at=time.time(), keys=_fetch_certs(team))
            except (OSError, ValueError, KeyError):
                if _certs["team"] != team:
                    _certs.update(team=team, at=0.0, keys={})
        return dict(_certs["keys"])


_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def rsa_verify(n: int, e: int, msg: bytes, sig: bytes) -> bool:
    """RSASSA-PKCS1-v1_5（SHA-256）の署名を確かめる．"""
    k = (n.bit_length() + 7) // 8
    if len(sig) != k:
        return False
    em = pow(int.from_bytes(sig, "big"), e, n).to_bytes(k, "big")
    want = b"\x00\x01" + b"\xff" * (k - 3 - len(_SHA256_PREFIX) - 32) + b"\x00" + _SHA256_PREFIX + hashlib.sha256(msg).digest()
    return em == want


def verify_jwt(token: str, team: str, aud: str, keys: dict | None = None, now: float | None = None) -> dict | None:
    """Cf-Access-Jwt-Assertion を確かめ，中身（email など）を返す．確かめられなければ None．"""
    try:
        h64, p64, s64 = token.split(".")
        head, body = json.loads(_b64(h64)), json.loads(_b64(p64))
    except (ValueError, TypeError):
        return None
    if head.get("alg") != "RS256":
        return None
    if keys is None:
        keys = _keys(team)
        if head.get("kid") not in keys:  # 鍵が入れ替わったとき
            keys = _keys(team, refresh=True)
    key = keys.get(head.get("kid"))
    if not key or not rsa_verify(*key, f"{h64}.{p64}".encode(), _b64(s64)):
        return None
    now = time.time() if now is None else now
    auds = body.get("aud") if isinstance(body.get("aud"), list) else [body.get("aud")]
    if aud not in auds or body.get("iss") != f"https://{team}" or not (body.get("exp", 0) > now >= body.get("nbf", 0) - 60):
        return None
    return body


def guest(headers) -> Guest | None:
    """外から来た人の権限（登録が無い・署名が確かめられないときは None）．"""
    d = load()
    if not d["team"] or not d["aud"]:
        return None  # Access の設定が無いうちは外の人を誰も入れない
    claims = verify_jwt(headers.get("Cf-Access-Jwt-Assertion") or "", d["team"], d["aud"])
    if not claims:
        return None
    email = str(claims.get("email", "")).lower()
    u = d["users"].get(email)
    if not u and "@" in email:  # 名簿に無ければ，ドメインごとの権限
        role = d["domains"].get(email.rsplit("@", 1)[1])
        u = {"role": role} if role else None
    if not email or not u or u.get("role") not in ROLES:
        return None
    return Guest(email=email, name=u.get("name") or email.split("@")[0], role=u["role"])


# ---------------------------------------------------------------- 名前付きトンネル（アプリの起動と一緒に）

def start_tunnel() -> subprocess.Popen | None:
    """access.json に tunnel があれば，名前付きトンネルを立てる（すでに動いていれば立てない．一本でほかのアプリの名前も受け持つ）．
    立てたものはアプリを止めるとき一緒に止める（server.py の main で）．"""
    d = load()
    name = d.get("tunnel")
    if not name:
        return None
    url = d.get("url") or ""
    exe = shutil.which("cloudflared")
    if not exe:
        print("  cloudflared が見つからないので，外向けの URL は立てません", flush=True)
        return None
    running = subprocess.run(["pgrep", "-f", f"tunnel run {name}$"], capture_output=True, text=True, check=False)
    if running.stdout.strip():
        print(f"  外向けの URL: {url}（トンネル {name} はすでに動いている）", flush=True)
        return None
    log = STATE / "cloudflared.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([exe, "--no-autoupdate", "tunnel", "run", name],
                            stdout=log.open("a"), stderr=subprocess.STDOUT, start_new_session=True)
    print(f"  外向けの URL: {url}（トンネル {name} を起動した．ログ {log}．アプリを止めると一緒に止まる）", flush=True)
    return proc
