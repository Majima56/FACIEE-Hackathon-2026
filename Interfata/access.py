"""Shared transport and form protections for administrative and resident access."""
import ipaddress
import secrets
from urllib.parse import urlsplit
from flask import abort, current_app, request


LAN_NETWORKS = tuple(ipaddress.ip_network(network) for network in
                     ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7'))


def local_connection():
    try:
        loopback = ipaddress.ip_address(request.remote_addr).is_loopback
    except (ValueError, TypeError):
        loopback = False
    return loopback and urlsplit(request.host_url).hostname in ('localhost', '127.0.0.1', '::1')


def access_connection_allowed():
    if request.is_secure or local_connection():
        return True
    if not current_app.config.get('ALLOW_LAN_HTTP'):
        return False
    try:
        peer = ipaddress.ip_address(request.remote_addr)
        host = ipaddress.ip_address(urlsplit(request.host_url).hostname)
    except ValueError:
        return False
    return any(peer in network and host in network for network in LAN_NETWORKS)


def validate_form(expected):
    token = request.form.get('csrf', '')
    if not token.isascii() or not secrets.compare_digest(token, expected):
        abort(403)
    if request.headers.get('Origin') not in (None, request.host_url.rstrip('/')):
        abort(403)
