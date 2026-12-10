"""Shared transport and form protections for administrative and resident access."""
import ipaddress
import secrets
from urllib.parse import urlsplit
from flask import abort, request


def secure_connection():
    try:
        loopback = ipaddress.ip_address(request.remote_addr).is_loopback
    except (ValueError, TypeError):
        loopback = False
    return request.is_secure or (loopback and urlsplit(request.host_url).hostname in ('localhost', '127.0.0.1', '::1'))


def validate_form(expected):
    token = request.form.get('csrf', '')
    if not token.isascii() or not secrets.compare_digest(token, expected):
        abort(403)
    if request.headers.get('Origin') not in (None, request.host_url.rstrip('/')):
        abort(403)
