"""Offline production composition/proxy/readiness checks; never binds externally."""
from contextlib import redirect_stdout
import io
import json
import logging
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from team_auth import OIDCConfig
from production_web import OperationalBoundary,StartupError,create_app,main,proxy_addresses,storage_ready


class ProductionTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.config=OIDCConfig('https://ronin.example','https://identity.example','offline-client','offline-secret')
        self.env={'LOVAT_TOKEN':'offline-fixture-value','OPENAI_API_KEY':'offline-fixture-value'}
    def app(self):
        with patch.dict('os.environ',self.env,clear=True),patch('socket.socket.connect',side_effect=AssertionError('No external I/O')):
            return create_app(data_root=self.root/'data',config=self.config,trusted_proxies=('127.0.0.1',))
    def request(self,app,path='/',**overrides):
        captured=[]
        env={'HTTP_HOST':'ronin.example','PATH_INFO':path,'QUERY_STRING':'','REQUEST_METHOD':'GET',
             'wsgi.url_scheme':'http','REMOTE_ADDR':'127.0.0.1','HTTP_X_FORWARDED_PROTO':'https','wsgi.input':io.BytesIO()}
        env.update(overrides)
        with patch('socket.socket.connect',side_effect=AssertionError('No external I/O')):
            body=b''.join(app(env,lambda status,headers:captured.append((status,dict(headers))))).decode()
        return captured[0],body
    def test_missing_provider_and_credentials_block_startup(self):
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaises(StartupError):create_app(data_root=self.root/'data')
            with self.assertRaises(StartupError):create_app(data_root=self.root/'data',config=self.config,trusted_proxies=('127.0.0.1',))
    def test_proxy_addresses_are_exact_ips_not_wildcards_networks_or_hostnames(self):
        self.assertEqual(proxy_addresses('127.0.0.1,::1'),('127.0.0.1','::1'))
        for value in ('','*','127.0.0.0/8','localhost','127.0.0.1,evil'):
            with self.assertRaises(StartupError):proxy_addresses(value)
    def test_data_path_must_be_absolute_and_not_a_symlink(self):
        with patch.dict('os.environ',self.env,clear=True):
            with self.assertRaises(StartupError):create_app(data_root='relative',config=self.config,trusted_proxies=('127.0.0.1',))
            (self.root/'link').symlink_to(self.root,target_is_directory=True)
            with self.assertRaises(StartupError):create_app(data_root=self.root/'link',config=self.config,trusted_proxies=('127.0.0.1',))
    def test_app_construction_is_no_network_and_members_remain_empty(self):
        app=self.app()
        with app.store._db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM users').fetchone()[0],0)
        self.assertEqual(app.router.mode,'production');self.assertEqual(app.public_app.origin,self.config.public_origin)
    def test_public_health_and_readiness_have_no_sensitive_detail(self):
        app=self.app()
        for path in ('/healthz','/readyz'):
            result,body=self.request(app,path)
            self.assertEqual(result[0],'200 OK');self.assertIn('X-Request-ID',result[1])
            self.assertEqual(set(json.loads(body)),{'status'})
            self.assertNotIn(str(self.root),body);self.assertNotIn('users',body);self.assertEqual(result[1]['Cache-Control'],'no-store')
        self.assertEqual(self.request(app,'/readyz',REQUEST_METHOD='POST')[0][0],'405 Method Not Allowed')
    def test_readiness_fails_for_missing_or_corrupt_database(self):
        app=self.app();self.assertTrue(storage_ready(app.store))
        app.store.path.unlink();self.assertFalse(storage_ready(app.store))
        app.store.path.write_bytes(b'not a database');self.assertFalse(storage_ready(app.store))
        self.assertEqual(self.request(app,'/readyz')[0][0],'503 Service Unavailable')
    def test_only_exact_host_and_allowlisted_proxy_can_assert_https(self):
        app=self.app()
        self.assertEqual(self.request(app,'/healthz',HTTP_HOST='evil.example')[0][0],'403 Forbidden')
        for extra in ({'REMOTE_ADDR':'203.0.113.2'},{'HTTP_X_FORWARDED_PROTO':'http'},{'HTTP_X_FORWARDED_PROTO':'https,http'}):
            self.assertEqual(self.request(app,'/healthz',**extra)[0][0],'403 Forbidden')
    def test_forwarded_host_and_identity_are_not_trusted(self):
        captured=[]
        def inner(env,start):captured.append(env);start('200 OK',[]);return [b'OK']
        wrapper=OperationalBoundary(inner,self.config.public_origin,('127.0.0.1',),lambda:True)
        self.request(wrapper,HTTP_X_FORWARDED_HOST='evil.example',HTTP_X_FORWARDED_USER='admin',HTTP_FORWARDED='proto=https;host=evil.example')
        self.assertFalse(any(key.startswith('HTTP_X_FORWARDED_') or key=='HTTP_FORWARDED' for key in captured[0]))
        self.assertEqual(captured[0]['wsgi.url_scheme'],'https')
    def test_private_routes_do_not_use_local_password_login_in_production(self):
        app=self.app();result,_=self.request(app,QUERY_STRING='view=strategy')
        self.assertEqual(result[0],'303 See Other');self.assertEqual(result[1]['Location'],'/auth/login')
        result,page=self.request(app,QUERY_STRING='view=lead-login')
        self.assertNotIn('Lead password',page)
    def test_logs_and_errors_omit_query_headers_credentials_and_exception_bodies(self):
        logger=Mock()
        def bad(env,start):raise ValueError('PRIVATE_RESPONSE_WITH_TOKEN')
        wrapper=OperationalBoundary(bad,self.config.public_origin,('127.0.0.1',),lambda:True,logger)
        result,page=self.request(wrapper,'/auth/callback',QUERY_STRING='code=PRIVATE_AUTH_CODE',HTTP_COOKIE='PRIVATE_COOKIE',HTTP_AUTHORIZATION='PRIVATE_BEARER')
        record=json.loads(logger.info.call_args.args[0])
        self.assertEqual(set(record),{'event','request_id','route','method','status','duration_ms'})
        self.assertEqual(result[0],'500 Internal Server Error');self.assertEqual(record['route'],'auth')
        for value in ('PRIVATE_RESPONSE_WITH_TOKEN','PRIVATE_AUTH_CODE','PRIVATE_COOKIE','PRIVATE_BEARER'):
            self.assertNotIn(value,page);self.assertNotIn(value,str(logger.info.call_args))
    def test_health_head_has_no_body_and_request_ids_are_generated(self):
        app=self.app();result,body=self.request(app,'/healthz',REQUEST_METHOD='HEAD',HTTP_X_REQUEST_ID='attacker-value')
        self.assertEqual(body,'');self.assertNotEqual(result[1]['X-Request-ID'],'attacker-value')
        self.assertNotEqual(result[1]['X-Request-ID'],self.request(app,'/healthz')[0][1]['X-Request-ID'])
    def test_check_does_not_start_server_or_call_provider(self):
        env={**self.env,'RONIN_PUBLIC_ORIGIN':'https://ronin.example','RONIN_OIDC_ISSUER':'https://identity.example',
             'RONIN_OIDC_CLIENT_ID':'offline-client','RONIN_OIDC_CLIENT_SECRET':'offline-secret',
             'RONIN_DATA_DIR':str(self.root/'data'),'RONIN_TRUSTED_PROXY_IPS':'127.0.0.1'}
        output=io.StringIO()
        with patch.dict('os.environ',env,clear=True),patch('waitress.serve') as serve,patch('socket.socket.connect',side_effect=AssertionError('No network')),redirect_stdout(output):
            self.assertEqual(main(['--check']),0);serve.assert_not_called()
        self.assertNotIn('offline-secret',output.getvalue())
    def test_actual_serve_is_loopback_only_and_tracebacks_disabled(self):
        dummy=Mock();dummy.ready.return_value=True
        with patch('production_web.create_app',return_value=dummy),patch('waitress.serve') as serve,redirect_stdout(io.StringIO()):
            self.assertEqual(main(['--port','8888']),0)
        self.assertEqual(serve.call_args.kwargs['host'],'127.0.0.1')
        self.assertFalse(serve.call_args.kwargs['expose_tracebacks'])
        self.assertEqual(serve.call_args.kwargs['port'],8888)
