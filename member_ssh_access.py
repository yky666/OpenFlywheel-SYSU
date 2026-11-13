"""Admin-session bridge to the locally installed, owner-controlled SSH helper."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import parse_qs, urlparse


class MemberSSH:
    def __init__(self, helper=None):
        self.helper = Path(helper or '/home/yangkaiyuan/.local/lib/banzhi-member-ssh/member_ssh.py')

    def execute(self, *arguments):
        result = subprocess.run(['/usr/bin/python3', '-I', str(self.helper), *arguments],
                                capture_output=True, text=True, timeout=45)
        if result.returncode:
            raise ValueError(result.stderr.strip()[:500] or 'SSH 管理操作失败')
        return json.loads(result.stdout)

    def route(self, handler):
        url = urlparse(handler.path)
        if url.path != '/api/member-ssh':
            return False
        user = handler.user or {}
        if not user.get('admin') or user.get('via') == 'key':
            handler.send_json({'error': '仅系统管理员网页登录会话可管理 SSH'}, 403, close=True)
            return True
        if not self.helper.is_file():
            handler.send_json({'error': '此服务器尚未配置受控 SSH 入口'}, 503, close=True)
            return True
        try:
            if handler.command == 'GET':
                records = self.execute('list')
                users = {u['username']: u for u in handler.store.users()}
                for name, record in records.items():
                    account = users.get(name, {})
                    record['effective'] = bool(record['enabled'] and account.get('approved') and not account.get('guest'))
                handler.send_json({'members': records, 'host': '121.46.19.2', 'port': 21197,
                                   'login': 'yangkaiyuan', 'directory': '/workspace'})
            elif handler.command in ('PUT', 'DELETE'):
                name = parse_qs(url.query).get('username', [''])[0]
                if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{1,31}', name):
                    raise ValueError('SSH 用户名需以字母开头，2–32 位字母、数字、下划线或短横线')
                if name == user['username']:
                    raise ValueError('管理员自身的完整 SSH 入口不由此处修改')
                if handler.command == 'PUT':
                    body = handler.body()
                    handler.request_json = {'public_key_supplied': bool(body and body.get('public_key')),
                                            'gpu_access': body.get('gpu_access') if body else None}
                    if body and 'gpu_access' in body and type(body['gpu_access']) is not bool:
                        raise ValueError('GPU 权限必须是 true 或 false')
                    if body and 'public_key' not in body and 'gpu_access' in body:
                        result = self.execute('gpu', name, 'idle' if body['gpu_access'] else 'off')
                        handler.send_json(result)
                        return True
                    if not body or not isinstance(body.get('public_key'), str):
                        raise ValueError('请提供完整 SSH 公钥')
                    public_key = body['public_key'].strip()
                    if len(public_key) > 16384 or not re.fullmatch(r'(ssh-ed25519|ssh-rsa) [A-Za-z0-9+/=]+(?: [^\r\n]*)?', public_key):
                        raise ValueError('仅接受一行 ssh-ed25519 或 ssh-rsa 公钥，请勿提交私钥')
                    # mkstemp creates a private owner-only file outside the member workspace.
                    descriptor, temporary = tempfile.mkstemp(prefix='banzhi-ssh-', dir=self.helper.parent)
                    try:
                        with os.fdopen(descriptor, 'w') as output:
                            output.write(public_key)
                        arguments = ['add', name, temporary]
                        if 'gpu_access' in body:
                            arguments += ['--gpu', 'idle' if body['gpu_access'] else 'off']
                        result = self.execute(*arguments)
                    finally:
                        Path(temporary).unlink(missing_ok=True)
                else:
                    result = self.execute('revoke', name)
                handler.send_json(result)
            else:
                handler.send_json({'error': '不支持该 SSH 管理操作'}, 405, close=True)
        except ValueError as error:
            handler.send_json({'error': str(error)}, 400, close=True)
        except (OSError, subprocess.SubprocessError):
            handler.send_json({'error': 'SSH 管理入口暂时不可用，请检查服务器服务'}, 503, close=True)
        return True
