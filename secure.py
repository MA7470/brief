"""Encrypt rendered briefs for a static, passphrase-gated site.

Payload per day: docs/d/<date>.json  = {"salt","iv","ct"} (base64, PBKDF2-SHA256 210k, AES-256-GCM)
Shell: docs/index.html — unlock UI, day list, decrypts in the browser; nothing readable without the key.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets

ITER = 210_000
KEYFILE = "secret.key"


def derive_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, ITER, dklen=32)


def encrypt(html_text: str, passphrase: str) -> dict:
    salt, iv = os.urandom(16), os.urandom(12)
    key = derive_key(passphrase, salt)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        ct = AESGCM(key).encrypt(iv, html_text.encode(), None)
    except ImportError:  # stdlib fallback: pyca/cryptography ships with Hermes, but never assume
        raise SystemExit("cryptography module missing; cannot encrypt")
    return {"salt": base64.b64encode(salt).decode(),
            "iv": base64.b64encode(iv).decode(),
            "ct": base64.b64encode(ct).decode()}


def make_passphrase(n: int = 4) -> str:
    words = ("amber anchor bison cable cedar cinder cobalt copper coral delta ember falcon fern "
             "flint garnet harbor hazel indigo ivory jasper kestrel lantern larch linen maple marble "
             "meadow mint nimbus onyx opal pike quartz quill raven reef ridge saffron sable slate "
             "spruce summit thistle tundra umber velvet walnut willow zephyr").split()
    picked = [secrets.choice(words) for _ in range(n)]
    return "-".join(picked) + "-" + str(secrets.randbelow(90) + 10)


SHELL = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>Daily Brief</title>
<style>
:root{--bg:#08080a;--panel:#121215;--line:#26262c;--ink:#f5f5f3;--dim:#9a9aa4;--accent:#ffd76a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 ui-sans-serif,system-ui,'Segoe UI',Roboto,sans-serif;display:grid;place-items:center;min-height:100vh}
.card{width:min(420px,92vw);background:var(--panel);border:1px solid var(--line);border-radius:20px;padding:26px 24px}
h1{font-size:15px;letter-spacing:.18em;text-transform:uppercase;margin:0 0 4px;font-weight:650}
p{color:var(--dim);font-size:14px;margin:0 0 18px}
input{width:100%;background:#0c0c0f;border:1px solid var(--line);border-radius:12px;color:var(--ink);font:inherit;padding:12px 14px;outline:none}
input:focus{border-color:#4a4a56}
button{margin-top:12px;width:100%;background:var(--accent);color:#1a1405;border:0;border-radius:12px;font:inherit;font-weight:650;padding:12px;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
.err{color:#ff9d9d;font-size:13px;margin-top:12px;min-height:18px}
.days{margin-top:18px;font-size:13px;color:var(--dim);display:flex;flex-wrap:wrap;gap:8px}
.days a{color:var(--dim);text-decoration:none;border:1px solid var(--line);padding:3px 9px;border-radius:999px}
.days a:hover{color:var(--ink)}
.frame{position:fixed;inset:0;border:0;width:100%;height:100%;display:none;background:#08080a}
</style></head>
<body>
<div class="card" id="gate">
  <h1>Daily Brief</h1>
  <p>Private. Enter the passphrase to read today's brief.</p>
  <input id="pw" type="password" autocomplete="current-password" placeholder="passphrase" autofocus>
  <button id="go">Unlock</button>
  <div class="err" id="err"></div>
  <div class="days" id="days"></div>
</div>
<iframe class="frame" id="frame" sandbox="allow-scripts allow-same-origin"></iframe>
<script>
const ITER = __ITER__;
const DAYS = __DAYS__;
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const enc = new TextEncoder();
async function key(pw, salt) {
  const base = await crypto.subtle.importKey('raw', enc.encode(pw), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2', salt, iterations:ITER, hash:'SHA-256'}, base,
    {name:'AES-GCM', length:256}, false, ['decrypt']);
}
async function unlock(day, pw) {
  const res = await fetch('d/' + day + '.json', {cache:'no-store'});
  if (!res.ok) throw new Error('brief not found');
  const p = await res.json();
  const k = await key(pw, b64(p.salt));
  const plain = await crypto.subtle.decrypt({name:'AES-GCM', iv:b64(p.iv)}, k, b64(p.ct));
  return new TextDecoder().decode(plain);
}
const qs = new URLSearchParams(location.search);
const day0 = qs.get('d') || DAYS[0];
document.getElementById('days').innerHTML = DAYS.slice(0, 8).map(d =>
  '<a href="?d=' + d + '"' + (d === day0 ? ' style="color:#f5f5f3;border-color:#4a4a56"' : '') + '>' + d + '</a>').join('');
const saved = localStorage.getItem('brief-key');
async function show(pw, remember) {
  const err = document.getElementById('err');
  err.textContent = '...';
  try {
    const html = await unlock(day0, pw);
    document.getElementById('gate').style.display = 'none';
    const f = document.getElementById('frame');
    f.style.display = 'block';
    f.srcdoc = html;
    if (remember) localStorage.setItem('brief-key', pw);
    err.textContent = '';
  } catch (e) {
    err.textContent = 'Wrong passphrase, or this brief is not available.';
    localStorage.removeItem('brief-key');
  }
}
document.getElementById('go').onclick = () => show(document.getElementById('pw').value, true);
document.getElementById('pw').addEventListener('keydown', e => { if (e.key === 'Enter') document.getElementById('go').click(); });
if (saved) show(saved, false);
const hashKey = new URLSearchParams(location.hash.slice(1)).get('k');
if (hashKey) {
  history.replaceState(null, '', location.pathname + location.search);
  document.getElementById('pw').value = '';
  show(hashKey, true);
}
</script></body></html>"""


def shell(days: list[str]) -> str:
    return (SHELL.replace("__ITER__", str(ITER))
                 .replace("__DAYS__", json.dumps(days)))
