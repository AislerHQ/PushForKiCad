import json

import requests

from .config import *


class McpError(Exception):
    pass


class McpUnauthorized(McpError):
    pass


class McpToolError(McpError):
    pass


class AislerMcp:
    """Minimal client for the MCP server of AISLER (JSON-RPC over Streamable HTTP), which is
    the interface AISLER offers to applications signed in with OAuth."""

    def __init__(self, access_token):
        self.url = baseUrl + '/mcp'
        self.headers = {
            'Authorization': 'Bearer ' + access_token,
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
        }
        self.next_id = 1
        self.initialized = False

    def call_tool(self, name, arguments):
        if not self.initialized:
            result = self._request('initialize', {
                'protocolVersion': mcpProtocolVersion,
                'capabilities': {},
                'clientInfo': {'name': oauthClientName, 'version': '1'},
            })
            self.headers['MCP-Protocol-Version'] = result.get('protocolVersion', mcpProtocolVersion)
            self._post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
            self.initialized = True

        result = self._request('tools/call', {'name': name, 'arguments': arguments})
        if result.get('isError'):
            raise McpToolError(self.text(result) or 'AISLER could not run ' + name)
        return result

    @staticmethod
    def text(result):
        return '\n'.join(item.get('text', '') for item in result.get('content', [])
                         if item.get('type') == 'text').strip()

    def _request(self, method, params):
        msg_id = self.next_id
        self.next_id += 1
        rsp = self._post({'jsonrpc': '2.0', 'id': msg_id, 'method': method, 'params': params})
        if not rsp.ok:
            details = 'MCP %s: HTTP %d' % (method, rsp.status_code)
            if rsp.headers.get('X-Request-Id'):
                details += ', request ' + rsp.headers['X-Request-Id']
            raise McpError(details)

        message = None
        if rsp.headers.get('Content-Type', '').startswith('text/event-stream'):
            # The response may be streamed as server-sent events
            for line in rsp.text.splitlines():
                if line.startswith('data:'):
                    event = json.loads(line[5:])
                    if event.get('id') == msg_id:
                        message = event
                        break
        else:
            message = rsp.json()

        if not isinstance(message, dict):
            raise McpError('MCP %s: no response' % method)
        if 'error' in message:
            error = message['error']
            text = error.get('message') or 'MCP %s failed' % method
            if isinstance(error.get('data'), str):
                text += ' (%s)' % error['data']
            raise McpToolError(text)
        return message.get('result') or {}

    def _post(self, body):
        rsp = requests.post(self.url, headers=self.headers, json=body, timeout=60)
        if rsp.status_code == 401:
            raise McpUnauthorized('MCP: HTTP 401')
        # Stateful servers hand out a session that has to be sent along with further requests
        if rsp.headers.get('Mcp-Session-Id'):
            self.headers['Mcp-Session-Id'] = rsp.headers['Mcp-Session-Id']
        return rsp
