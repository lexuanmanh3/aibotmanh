"""Own-child lifecycle for a loopback test workspace. Credentials stay out of argv and launcher state."""

from dataclasses import dataclass, field
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.request

from aibotmanh.providers import ConfigurationError, ModelSettings, NoRedirect, VILAO_CHAT_KEY
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY

ROOT=Path(__file__).resolve().parents[1]


class LaunchError(RuntimeError):
    pass


@dataclass
class LaunchOptions:
    port:int=8000
    db_path:Path=ROOT/'data/local-test/workspace.db'
    model_mode:str='disabled'
    model:str=''
    base_url:str=''
    api_key:str=field(default='',repr=False)
    coding_github_token:str=field(default='',repr=False)
    enable_vimicro:bool=True
    auto_audit:bool=True
    auto_worker:bool=True


def prepare_environment(options,base=None):
    if isinstance(options.port,bool) or not isinstance(options.port,int) or not 1024<=options.port<=65535:
        raise LaunchError('Cổng phải nằm trong khoảng 1024–65535.')
    env=dict(os.environ if base is None else base)
    env.pop('AIBOTMANH_DATABASE_URL', None)
    if options.coding_github_token.strip():env['CODING_GITHUB_TOKEN']=options.coding_github_token.strip()
    owner=env.get('APP_TOKEN','')
    if not owner:
        owner=secrets.token_urlsafe(32)
    if not 32<=len(owner)<=512 or not owner.isascii() or any(not 33<=ord(c)<=126 for c in owner) or owner.startswith('replace-with-'):
        raise LaunchError('APP_TOKEN đang có phải là secret ASCII 32–512 ký tự, không khoảng trắng/control; sửa shell trước khi mở launcher.')
    env.update(APP_TOKEN=owner,DB_PATH=str(Path(options.db_path).resolve()),
               AIBOTMANH_RUN_MODE='local-test',AIBOTMANH_INSTANCE_ID=secrets.token_hex(16))
    if options.model_mode not in ('inherit','disabled','openai','openai-compatible','vilao'):
        raise LaunchError('Chế độ model không hợp lệ.')
    if options.model_mode!='inherit':
        for key in tuple(env):
            if key.startswith(('LLM_','OPENAI_')):
                del env[key]
        if options.model_mode=='vilao':
            env.update(LLM_PROVIDER='vilao', LLM_MODEL=options.model.strip())
            if options.api_key.strip():
                env[VILAO_CHAT_KEY]=options.api_key.strip()
        elif options.model_mode!='disabled':
            env.update(LLM_PROVIDER=options.model_mode,LLM_MODEL=options.model.strip(),
                       LLM_BASE_URL=options.base_url.strip(),LLM_API_KEY=options.api_key.strip())
    if options.model_mode!='disabled':
        try:ModelSettings.from_env(env)
        except ConfigurationError as error:
            hints={
                'LLM_BASE_URL must be HTTPS, or HTTP on literal loopback/localhost; no credentials/query/fragment':'Endpoint phải là HTTPS (hoặc HTTP trên 127.0.0.1/localhost), không có khoảng trắng, ?query hoặc #fragment.',
                'Configure LLM_MODEL (or OPENAI_MODEL for openai)':'Thiếu Model ID.',
                'Configure model API key for remote provider':'Thiếu API key cho nhà cung cấp từ xa.',
                'Configure a Vilao Chat API key':'Thiếu khóa Vilao cho AI Chat.',
                'Use a dedicated API key for Chat; the Vilao Coding key is separate':'Nhập khóa Vilao dành riêng cho Chat.',
                'Use a dedicated API key for Vilao Chat':'Khóa API của provider khác không dùng cho Vilao Chat.',
                'Invalid model configuration text':'Model ID, Endpoint hoặc API key chứa ký tự điều khiển/xuống dòng hoặc quá dài.',
                'Sensitive credential detected in model identifier or endpoint':'Phát hiện chuỗi giống secret/key nằm nhầm trong ô Model ID hoặc Endpoint.',
                'Workspace owner token cannot be used as a provider credential':'Không thể dùng owner token của AIBotManh làm API key AI.',
                'GitHub credential cannot be used as a provider credential':'GitHub token đang nằm nhầm trong ô API key AI; nhập vào ô GitHub coding riêng.',
            }
            detail=hints.get(str(error),'Kiểm tra provider/model/endpoint/key, hoặc chọn chế độ disabled.')
            raise LaunchError('Cấu hình AI không hợp lệ: '+detail) from None
    return env


def local_provider_vault_key(path, *, create=True):
    """Read or create the protected POSIX master key without overwriting an existing key."""
    if create:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    name = path.name + '.provider-vault.key'
    read_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        folder = os.fstat(directory)
        if folder.st_uid != os.getuid() or folder.st_mode & 0o022:
            raise PermissionError('Provider vault directory must be owner-controlled')
        try:
            fd = os.open(name, read_flags, dir_fd=directory)
        except FileNotFoundError:
            if not create:
                raise
            temporary = '.provider-vault-' + secrets.token_hex(12) + '.key'
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, 'w', encoding='ascii') as file:
                    file.write(secrets.token_urlsafe(32))
                    file.flush()
                    os.fsync(file.fileno())
                try:
                    os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
                except FileExistsError:
                    pass  # A concurrent launcher already installed a complete key.
            finally:
                os.unlink(temporary, dir_fd=directory)
            fd = os.open(name, read_flags, dir_fd=directory)
        with os.fdopen(fd, 'rb') as file:
            entry = os.fstat(file.fileno())
            if not stat.S_ISREG(entry.st_mode) or entry.st_uid != os.getuid() or entry.st_mode & 0o077:
                raise PermissionError('Provider vault key must be a private, owner-owned file')
            key = file.read(44)
        if not re.fullmatch(rb'[A-Za-z0-9_-]{43}', key):
            raise ValueError('Invalid local provider vault key format')
        return key.decode('ascii')
    finally:
        os.close(directory)


class LocalTestServer:
    def __init__(self,options,base_environment=None):
        self.options=options
        self._env=prepare_environment(options,base_environment)
        self._token=self._env['APP_TOKEN']
        self.instance_id=self._env['AIBOTMANH_INSTANCE_ID']
        self.url='http://127.0.0.1:'+str(options.port)
        self._children=[];self._lock=threading.RLock();self._stopped=threading.Event()
        self.ready=False
        self.warnings=[]

    def __repr__(self):
        return f'LocalTestServer(port={self.options.port}, ready={self.ready})'

    @property
    def token(self):
        return self._token  # Explicit GUI clipboard action only; never printed or written.

    def _spawn(self,args):
        with self._lock:
            if self._stopped.is_set():raise LaunchError('Đã dừng khởi động.')
            child=subprocess.Popen(args,cwd=ROOT,env=self._env,stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0)
            self._children.append(child)
            return child

    def request(self,path,body=None,method=None,extra_headers=None):
        # Fixed own-loopback base, no proxy inheritance, redirects or URL credentials.
        if not path.startswith('/') or path.startswith('//'):
            raise LaunchError('Đường dẫn nội bộ không hợp lệ.')
        headers=dict(extra_headers or {})
        headers['Authorization']='Bearer '+self._token
        data=None
        if body is not None:
            data=json.dumps(body).encode();headers['Content-Type']='application/json'
        request=urllib.request.Request(self.url+path,data=data,method=method,headers=headers)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(request,timeout=1) as response:
            payload=response.read(2_000_001)
        if len(payload)>2_000_000:raise LaunchError('Phản hồi local vượt giới hạn.')
        return json.loads(payload)

    def start(self,timeout=20):
        with self._lock:
            if self._children or self._stopped.is_set():
                raise LaunchError('Phiên launcher này đã được dùng; tạo phiên mới để khởi động lại.')
        try:
            if any(importlib.util.find_spec(name) is None for name in ('uvicorn','fastapi')):
                raise LaunchError('Thiếu dependency đã duyệt. Làm theo README; launcher không tự cài package.')
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as active:
                active.settimeout(0.2)
                if active.connect_ex(('127.0.0.1',self.options.port))==0:
                    raise LaunchError('Cổng đang được dùng. Chọn cổng khác; launcher không dừng ứng dụng khác.')
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
                try:probe.bind(('127.0.0.1',self.options.port))
                except OSError:raise LaunchError('Cổng đang được dùng. Chọn cổng khác; launcher không dừng ứng dụng khác.') from None
            if os.name == 'posix' and not self._env.get(PROVIDER_VAULT_KEY):
                try:
                    self._env[PROVIDER_VAULT_KEY] = local_provider_vault_key(Path(self._env['DB_PATH']))
                except (OSError, ValueError):
                    self.warnings.append('Kho khóa AI của dashboard chưa sẵn sàng. Kiểm tra quyền thư mục dữ liệu.')
            python=Path(sys.executable)
            if python.name.lower()=='pythonw.exe':python=python.with_name('python.exe')
            server=self._spawn([str(python),'-m','uvicorn','app:app','--host','127.0.0.1',
                '--port',str(self.options.port),'--no-proxy-headers','--no-access-log','--log-level','error',
                '--timeout-graceful-shutdown','3'])
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline and not self._stopped.is_set():
                if server.poll() is not None:raise LaunchError('Backend không khởi động được. Kiểm dependency, cấu hình hoặc database test.')
                try:
                    identity=self.request('/api/runtime')
                    healthy=self.request('/ready')
                    if identity=={'run_mode':'local-test','instance_id':self.instance_id} and healthy.get('status')=='ready' and server.poll() is None:
                        break
                except Exception:pass
                self._stopped.wait(0.15)
            else:raise LaunchError('Chưa xác minh được backend của phiên này. Không kết nối tới dịch vụ khác trên cổng.')
            if self._stopped.is_set():raise LaunchError('Đã dừng khởi động.')
            try:
                # Find real project ID rather than assuming VIMICRO is ID 1.
                project=None;offset=0
                while offset<10000:
                    rows=self.request('/api/projects?limit=100&offset='+str(offset))
                    project=next((row for row in rows if row['name']=='VIMICRO'),None)
                    if project or len(rows)<100:break
                    offset+=100
                if project:
                    project_id=project['id']
                    if self.options.enable_vimicro:
                        current=self.request('/api/research/settings?project_id='+str(project_id))
                        if current['status']=='blocked_no_confirmed_domains':
                            self.request('/api/research/settings?project_id='+str(project_id),{
                                'hosts':['vimicro.vn'],'enabled':True,
                                'attestation':'Owner confirmed vimicro.vn in project session; local-test launcher enabled public reads only.'},'PUT')
                    if self.options.auto_audit:
                        self._spawn([str(python),str(ROOT/'scripts/system_auditor.py'),'--project-id',str(project_id),'--interval','300'])
            except Exception:
                if self._stopped.is_set():raise LaunchError('Đã dừng khởi động.') from None
                self.warnings.append('Backend đã chạy; thiết lập nguồn/observer chưa hoàn tất. Kiểm tra trong dashboard.')
            if self.options.auto_worker:
                try:
                    self._spawn([str(python),str(ROOT/'scripts/worker.py')])
                except Exception:
                    if self._stopped.is_set():raise LaunchError('Đã dừng khởi động.') from None
                    self.warnings.append('Backend đã chạy; chưa bật được worker nền. Có thể chạy thủ công trong AI Office.')
            with self._lock:
                if self._stopped.is_set() or server.poll() is not None:
                    raise LaunchError('Đã dừng khởi động hoặc backend đã thoát.')
                self.ready=True
            return self
        except LaunchError:
            self.stop();raise
        except Exception:
            self.stop();raise LaunchError('Không khởi động được phiên test local; không có khóa hoặc raw error được ghi log.') from None

    def alive(self):
        return bool(self._children and self._children[0].poll() is None and not self._stopped.is_set())

    def stop(self):
        with self._lock:
            self._stopped.set();self.ready=False;children=list(reversed(self._children))
        for child in children:
            try:
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill();child.wait(timeout=5)
            except OSError:
                pass
