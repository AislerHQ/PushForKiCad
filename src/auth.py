import base64
import hashlib
import html
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlparse, parse_qs

import requests

from .config import *


class AuthError(Exception):
    pass


class AislerAuth:
    """OAuth 2.0 authorization code flow with PKCE (RFC 7636) using a loopback
    redirect (RFC 8252), as required by AISLER to add revisions to existing projects."""

    def __init__(self, report):
        self.report = report
        self.store_path = self._store_path()
        self.store = self._load_store()

    def get_access_token(self):
        tokens = self.store.get('tokens')
        if tokens:
            # Refresh slightly before the token actually expires
            expires_at = tokens.get('expires_at')
            if expires_at is None or expires_at > time.time() + 60:
                return tokens['access_token']
            if tokens.get('refresh_token'):
                try:
                    return self._refresh(tokens['refresh_token'])
                except (AuthError, requests.exceptions.RequestException):
                    pass
        return self._authorize()

    def invalidate(self):
        self.store.pop('tokens', None)
        self._save_store()

    def _authorize(self):
        metadata = self._metadata()

        # Threaded, so idle connections opened by browsers do not hold up the actual callback
        server = ThreadingHTTPServer(('127.0.0.1', 0), _CallbackHandler)
        try:
            server.expected_host = '127.0.0.1:%d' % server.server_address[1]
            redirect_uri = 'http://%s/callback' % server.expected_host
            client_id = self._client_id(metadata, redirect_uri)

            state = secrets.token_urlsafe(32)
            code_verifier = secrets.token_urlsafe(64)
            code_challenge = base64.urlsafe_b64encode(
                hashlib.sha256(code_verifier.encode('ascii')).digest()
            ).decode('ascii').rstrip('=')

            params = {
                'response_type': 'code',
                'client_id': client_id,
                'redirect_uri': redirect_uri,
                'state': state,
                'code_challenge': code_challenge,
                'code_challenge_method': 'S256',
            }
            if oauthScope:
                params['scope'] = oauthScope

            # Open a local start page instead of AISLER directly. AISLER sends users who are not
            # signed in to its sign-in page and does not reliably return to the authorization
            # afterwards. The start page stays open, so the user can continue to it again.
            server.authorize_url = metadata['authorization_endpoint'] + '?' + urlencode(params)
            server.callback_params = None
            server.result_delivered = False
            server.timeout = 1

            self.report(60, 'Please continue in your browser to sign in to AISLER...')
            webbrowser.open('http://%s/' % server.expected_host)

            deadline = time.time() + oauthTimeout
            while server.callback_params is None and time.time() < deadline:
                server.handle_request()

            # Give the start page a moment to pick up the outcome
            deadline = time.time() + 3
            while server.callback_params is not None and not server.result_delivered and time.time() < deadline:
                server.handle_request()
        finally:
            server.server_close()

        result = server.callback_params
        if result is None:
            raise AuthError('Signing in to AISLER timed out. Please push again.')
        if result.get('state') != state:
            raise AuthError('Signing in to AISLER failed (state mismatch). Please push again.')
        if 'error' in result:
            raise AuthError('Signing in to AISLER failed: ' + result.get('error_description', result['error']))
        if 'code' not in result:
            raise AuthError('Signing in to AISLER failed. Please push again.')

        return self._request_token(metadata, {
            'grant_type': 'authorization_code',
            'code': result['code'],
            'redirect_uri': redirect_uri,
            'client_id': client_id,
            'code_verifier': code_verifier,
        })

    def _refresh(self, refresh_token):
        metadata = self._metadata()
        return self._request_token(metadata, {
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token,
            'client_id': oauthClientId or self.store.get('client_id'),
        })

    def _request_token(self, metadata, data):
        rsp = requests.post(metadata['token_endpoint'], data=data, timeout=30)
        if rsp.status_code != 200:
            raise AuthError('Signing in to AISLER failed (%d). Please push again.' % rsp.status_code)
        try:
            tokens = rsp.json()
        except ValueError:
            tokens = {}
        if 'access_token' not in tokens:
            raise AuthError('Signing in to AISLER failed. Please push again.')

        # Keep the previous refresh token if the server does not rotate it
        refresh_token = tokens.get('refresh_token') or data.get('refresh_token')
        expires_in = tokens.get('expires_in')
        self.store['tokens'] = {
            'access_token': tokens['access_token'],
            'refresh_token': refresh_token,
            'expires_at': time.time() + int(expires_in) if expires_in else None,
        }
        self._save_store()
        return tokens['access_token']

    def _client_id(self, metadata, redirect_uri):
        if oauthClientId:
            return oauthClientId

        # Without a pre-registered client, register one for the exact redirect URI of this
        # sign-in, so we do not rely on the server ignoring the port of loopback redirects.
        # The client ID is kept to refresh tokens later on.
        registration_endpoint = metadata.get('registration_endpoint')
        if not registration_endpoint:
            raise AuthError('AISLER does not support registering this plugin. Please contact the support.')

        # Dynamic client registration (RFC 7591)
        registration = {
            'client_name': oauthClientName,
            'redirect_uris': [redirect_uri],
            'grant_types': ['authorization_code', 'refresh_token'],
            'response_types': ['code'],
            'token_endpoint_auth_method': 'none',
        }
        if oauthScope:
            registration['scope'] = oauthScope
        rsp = requests.post(registration_endpoint, json=registration, timeout=30)
        try:
            client_id = rsp.json()['client_id'] if rsp.status_code in (200, 201) else None
        except (ValueError, KeyError):
            client_id = None
        if not client_id:
            raise AuthError('Registering the plugin at AISLER failed (%d). Please contact the support.' % rsp.status_code)

        self.store['client_id'] = client_id
        self._save_store()
        return client_id

    def _metadata(self):
        # Authorization server metadata (RFC 8414), with sensible fallbacks
        metadata = {
            'authorization_endpoint': baseUrl + '/oauth/authorize',
            'token_endpoint': baseUrl + '/oauth/token',
            'registration_endpoint': baseUrl + '/oauth/register',
        }
        try:
            rsp = requests.get(baseUrl + '/.well-known/oauth-authorization-server', timeout=30)
            if rsp.status_code == 200:
                metadata.update(rsp.json())
        except (requests.exceptions.RequestException, ValueError):
            pass
        return metadata

    def _store_path(self):
        try:
            directory = pcbnew.SETTINGS_MANAGER.GetUserSettingsPath()
        except Exception:
            directory = os.path.expanduser('~')
        return os.path.join(directory, tokenStoreFilename)

    def _load_store(self):
        try:
            with open(self.store_path, 'r') as f:
                stores = json.load(f)
            return stores.get(baseUrl, {})
        except (OSError, ValueError):
            return {}

    def _save_store(self):
        try:
            with open(self.store_path, 'r') as f:
                stores = json.load(f)
        except (OSError, ValueError):
            stores = {}
        stores[baseUrl] = self.store

        # Tokens grant access to the AISLER account, so restrict access to the current user
        try:
            fd = os.open(self.store_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                json.dump(stores, f)
        except OSError:
            # Tokens stay valid for this push, the user has to sign in again next time
            pass


_SIGNED_IN = 'You are signed in to AISLER. You can close this tab and return to KiCad.'
_SIGN_IN_FAILED = 'Signing in to AISLER failed. Please return to KiCad and push again.'
_NO_LONGER_WAITING = 'AISLER Push is no longer waiting for you to sign in. Please return to KiCad.'


def _page(content):
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>AISLER Push</title>'
            '<style>'
            'body { font-family: sans-serif; text-align: center; margin: 4em auto; max-width: 36em; color: #222; }'
            '.button { display: inline-block; padding: 0.8em 1.6em; border-radius: 4px; background: #1a73e8;'
            ' color: #fff; font-size: 1.1em; text-decoration: none; }'
            '.hint { color: #666; font-size: 0.9em; margin-top: 2em; }'
            '</style></head><body>' + content + '</body></html>').encode('utf-8')


class _CallbackHandler(BaseHTTPRequestHandler):
    # Browsers may open connections without sending a request, close them eventually
    timeout = 10

    def do_GET(self):
        # Only answer requests addressed to this server, so other websites cannot read
        # the pages via DNS rebinding
        if self.headers.get('Host') != self.server.expected_host:
            self._send(400, 'text/plain; charset=utf-8', b'Bad Request')
            return

        url = urlparse(self.path)
        if url.path == '/':
            self._send(200, 'text/html; charset=utf-8', self._start_page())
        elif url.path == '/status':
            # Polled by the start page to show the outcome
            params = self.server.callback_params
            status = {'done': params is not None, 'ok': params is not None and 'code' in params}
            self._send(200, 'application/json', json.dumps(status).encode('utf-8'))
            if params is not None:
                self.server.result_delivered = True
        elif url.path == '/callback':
            params = {k: v[0] for k, v in parse_qs(url.query).items()}
            self._send(200, 'text/html; charset=utf-8', _page(
                '<p>' + (_SIGNED_IN if 'code' in params else _SIGN_IN_FAILED) + '</p>'))

            # Hand over only after the browser got its page, the server is closed right after.
            # The first callback wins, a later one could only come from authorizing twice.
            if self.server.callback_params is None:
                self.server.callback_params = params
        else:
            self._send(404, 'text/plain; charset=utf-8', b'Not Found')

    def _start_page(self):
        return _page(
            '<div id="waiting">'
            '<h2>Sign in to AISLER</h2>'
            '<p>AISLER Push for KiCad needs your permission to add revisions to your AISLER projects.</p>'
            '<p><a class="button" href="' + html.escape(self.server.authorize_url) + '" target="_blank"'
            ' rel="noopener noreferrer">Continue to AISLER</a></p>'
            '<p class="hint">If AISLER asks you to sign in first and does not show the <b>Authorize</b>'
            ' button afterwards, come back to this tab and click <b>Continue to AISLER</b> again.</p>'
            '</div>'
            '<p id="result" hidden></p>'
            '<script>'
            'function finish(message) {'
            ' document.getElementById("waiting").hidden = true;'
            ' var result = document.getElementById("result");'
            ' result.textContent = message;'
            ' result.hidden = false;'
            '}'
            'function poll() {'
            ' fetch("/status", {cache: "no-store"}).then(function (rsp) { return rsp.json(); }).then(function (status) {'
            '  if (!status.done) { setTimeout(poll, 1000); return; }'
            '  finish(status.ok ? ' + json.dumps(_SIGNED_IN) + ' : ' + json.dumps(_SIGN_IN_FAILED) + ');'
            # The tab AISLER returned to shows the same message. Browsers allow closing this tab as
            # it was not opened by a link; if not, it just keeps showing the message.
            '  window.close();'
            ' }).catch(function () {'
            '  finish(' + json.dumps(_NO_LONGER_WAITING) + ');'
            ' });'
            '}'
            'poll();'
            '</script>')

    def _send(self, status, content_type, body):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def log_message(self, format, *args):
        # KiCad has no console for the default request log
        pass
