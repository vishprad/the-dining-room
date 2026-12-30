"""Same-origin demo security, with optional password-protected staff mode."""
import base64
import hashlib
import hmac
import ipaddress
import os
import secrets
import time
from urllib.parse import urlsplit

from fastapi import Request, HTTPException
from starlette.responses import JSONResponse

# Process-local signing key: sessions expire at restart, use one server worker.
_SECRET = secrets.token_bytes(32)
STAFF_COOKIE = 'tdr_staff'
CUSTOMER_COOKIE = 'tdr_customer'
SESSION_SECONDS = 8 * 60 * 60
MAX_BODY_BYTES = 64 * 1024


def enabled():
    return bool(os.environ.get('RESTAURANT_STAFF_PASSWORD'))


def loopback_only(request):
    # TestClient's synthetic transport has no network peer; real Uvicorn peers use IPs.
    if request.client and request.client.host == 'testclient': return True
    try:
        peer=ipaddress.ip_address(request.client.host)
        host=request.url.hostname
        return peer.is_loopback and (host=='localhost' or ipaddress.ip_address(host).is_loopback)
    except (ValueError,AttributeError,TypeError):
        return False


def sign(value):
    payload = f'{value}.{int(time.time()) + SESSION_SECONDS}'
    return payload + '.' + hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()


def verify(token):
    try:
        payload, mac = token.rsplit('.', 1)
        value, expires = payload.rsplit('.', 1)
        expected = hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(mac.encode(), expected.encode()) and int(expires) > time.time():
            return value
    except (AttributeError, ValueError):
        pass
    return None


def set_cookie(response, request, name, value):
    response.set_cookie(name, sign(value), max_age=SESSION_SECONDS, httponly=True,
                        samesite='strict', secure=request.url.scheme=='https', path='/')


def staff_session(request):
    return verify(request.cookies.get(STAFF_COOKIE)) == 'staff'


def check_basic(request):
    try:
        scheme, data = request.headers.get('authorization','').split(' ',1)
        if scheme.lower() != 'basic': return False
        username, password = base64.b64decode(data, validate=True).decode('utf-8').split(':',1)
        return hmac.compare_digest(username.encode(), b'staff') & hmac.compare_digest(password.encode(), os.environ['RESTAURANT_STAFF_PASSWORD'].encode())
    except (ValueError, UnicodeError, KeyError):
        return False


def customer_session(request, table_id=None):
    value = verify(request.cookies.get(CUSTOMER_COOKIE))
    if not value: return None
    table, _, owner = value.partition(':')
    if not owner or (table_id is not None and table != str(table_id)): return None
    return owner


def require_order_owner(request, conn, order_id):
    if not enabled() or staff_session(request): return
    owner = customer_session(request)
    row = conn.execute('SELECT customer_session FROM orders WHERE id=?',(order_id,)).fetchone()
    if not owner or not row or row['customer_session'] != owner:
        raise HTTPException(404, 'Order not found')


def origin_allowed(request):
    if request.headers.get('sec-fetch-site') == 'cross-site': return False
    origin = request.headers.get('origin')
    if not origin: return True
    try:
        parsed = urlsplit(origin)
        return (parsed.scheme,parsed.netloc)==(request.url.scheme,request.url.netloc) and not parsed.path and not parsed.query and not parsed.fragment
    except ValueError:
        return False


class BodyLimit:
    """Buffer at most 64 KiB of API request body, including chunked requests."""
    def __init__(self, app): self.app=app
    async def __call__(self, scope, receive, send):
        if scope['type']!='http' or not scope['path'].startswith('/api/') or scope['method'] not in ('POST','PUT','PATCH','DELETE'):
            return await self.app(scope,receive,send)
        body=bytearray()
        while True:
            msg=await receive()
            if msg['type']=='http.disconnect': return
            chunk=msg.get('body',b'')
            if len(body)+len(chunk)>MAX_BODY_BYTES:
                return await JSONResponse({'error':'request_too_large'},status_code=413)(scope,receive,send)
            body.extend(chunk)
            if not msg.get('more_body',False): break
        delivered=False
        async def replay():
            nonlocal delivered
            if delivered: return await receive()
            delivered=True
            return {'type':'http.request','body':bytes(body),'more_body':False}
        return await self.app(scope,replay,send)
