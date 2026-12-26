"""Offline checks for the installable shell and strict public-only cache boundary."""

import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import unittest
from pwa import ASSET_DIR, ASSETS, PWA, pwa_csp


class PWATests(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def app(env, start):
            self.calls.append(env)
            start(
                "200 OK",
                [
                    ("Content-Type", "text/html; charset=utf-8"),
                    ("Cache-Control", "no-store"),
                    (
                        "Content-Security-Policy",
                        "default-src 'none'; script-src 'nonce-abc'; style-src 'unsafe-inline'; frame-ancestors 'none'",
                    ),
                    ("Content-Length", "1"),
                ],
            )
            return [
                b"<html><head><title>Ronin</title></head><body>private fixture</body></html>"
            ]

        self.app = PWA(app, host="127.0.0.1:8765")

    def request(self, path="/", method="GET", host="127.0.0.1:8765", query=""):
        response = []
        body = b"".join(
            self.app(
                {
                    "HTTP_HOST": host,
                    "PATH_INFO": path,
                    "REQUEST_METHOD": method,
                    "QUERY_STRING": query,
                    "wsgi.input": io.BytesIO(),
                },
                lambda status, headers: response.append((status, dict(headers))),
            )
        )
        return response[0][0], response[0][1], body

    def test_manifest_identity_scope_icons_and_standalone(self):
        status, headers, body = self.request("/manifest.webmanifest")
        manifest = json.loads(body)
        self.assertEqual(status, "200 OK")
        self.assertEqual(manifest["start_url"], "/?view=hub")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        self.assertIn("7447", manifest["name"])
        self.assertIn("application/manifest+json", headers["Content-Type"])
        self.assertTrue(
            {"192x192", "512x512"} <= {i["sizes"] for i in manifest["icons"]}
        )
        self.assertTrue(any(i["purpose"] == "maskable" for i in manifest["icons"]))

    def test_icons_have_real_png_dimensions(self):
        for url, size in (
            ("/pwa/icon-192.png", 192),
            ("/pwa/icon-512.png", 512),
            ("/pwa/icon-maskable-512.png", 512),
            ("/pwa/apple-touch-icon.png", 180),
        ):
            _, headers, image = self.request(url)
            self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack("!II", image[16:24]), (size, size))
            self.assertEqual(headers["Content-Type"], "image/png")

    def test_shell_added_to_private_html_without_caching_it(self):
        _, headers, body = self.request(query="view=strategy")
        self.assertIn(b'rel="manifest"', body)
        self.assertIn(b"/pwa/client.js", body)
        self.assertIn(b"private fixture", body)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertEqual(len(self.calls), 1)

    def test_csp_preserves_nonce_and_frame_restrictions(self):
        _, headers, _ = self.request()
        csp = headers["Content-Security-Policy"]
        self.assertIn("script-src 'nonce-abc' 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("worker-src 'self'", csp)
        self.assertIn("manifest-src 'self'", csp)
        self.assertNotIn("script-src 'unsafe-inline'", csp)

    def test_static_gets_bypass_only_explicit_public_routes(self):
        for path in ASSETS:
            status, headers, body = self.request(path)
            self.assertEqual(status, "200 OK")
            self.assertTrue(body)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.calls, [])

    def test_static_routes_do_not_accept_post(self):
        for path in ASSETS:
            status, headers, body = self.request(path, "POST")
            self.assertEqual(status, "405 Method Not Allowed")
        self.assertEqual(self.calls, [])

    def test_invalid_host_cannot_read_even_static_shell(self):
        for path in ("/", "/manifest.webmanifest", "/pwa/icon-192.png"):
            status, _, body = self.request(path, host="example.test")
            self.assertEqual(status, "403 Forbidden")
        self.assertEqual(self.calls, [])

    def test_malformed_hosts_never_bypass_public_asset_boundary(self):
        for host in (
            "",
            "127.0.0.1:8765.evil.test",
            "127.0.0.1:8765@evil.test",
            "evil.test, 127.0.0.1:8765",
            "127.0.0.1:8765\r\nX-Test: yes",
            None,
        ):
            status, _, _ = self.request("/manifest.webmanifest", host=host)
            self.assertEqual(status, "403 Forbidden")
        self.assertEqual(self.calls, [])

    def test_other_methods_cannot_mutate_static_assets(self):
        for method in ("PUT", "DELETE", "PATCH", "OPTIONS", "TRACE", ""):
            status, _, _ = self.request("/pwa/offline.html", method=method)
            self.assertEqual(status, "405 Method Not Allowed")
        self.assertEqual(self.calls, [])

    def test_dynamic_query_passes_through_unmodified_to_authorization(self):
        query = "view=hardware&view=strategy&run=private"
        self.request(query=query)
        self.assertEqual(self.calls[0]["QUERY_STRING"], query)
        # PWA must not rewrite ambiguous routes into an apparently public one.
        # The role gate is responsible for rejecting ambiguous routing queries.
        self.assertEqual(self.calls[0]["PATH_INFO"], "/")

    def test_unknown_or_traversal_path_does_not_serve_file(self):
        for path in ("/pwa/../lead_auth.py", "/pwa/.env", "/.env", "/pwa/private.json"):
            self.request(path)
        self.assertEqual(len(self.calls), 4)

    def test_head_has_no_response_body(self):
        for path in ("/", "/manifest.webmanifest", "/pwa/icon-192.png"):
            status, headers, body = self.request(path, "HEAD")
            self.assertEqual(status, "200 OK")
            self.assertEqual(body, b"")
            self.assertGreater(int(headers["Content-Length"]), 0)

    def test_worker_does_not_use_http_cache(self):
        _, headers, _ = self.request("/service-worker.js")
        self.assertEqual(headers["Cache-Control"], "no-cache")
        self.assertEqual(headers["Service-Worker-Allowed"], "/")

    def test_offline_fallback_has_no_private_data_or_submission_claims(self):
        _, _, body = self.request("/pwa/offline.html")
        self.assertIn(b"Reconnect to Ronin", body)
        self.assertIn(b"not saved offline", body)
        self.assertIn(b"does not confirm a submission", body)
        for secret in (
            b"LOVAT_TOKEN",
            b"OPENAI_API_KEY",
            b"private fixture",
            b"Authorization",
        ):
            self.assertNotIn(secret, body)

    def test_client_installation_is_conditional_and_connection_honest(self):
        script = (ASSET_DIR / "client.js").read_text()
        self.assertIn("beforeinstallprompt", script)
        self.assertIn("window.isSecureContext", script)
        self.assertIn("window.addEventListener('offline'", script)
        self.assertIn(
            "External forms and Lovat have their own submission status", script
        )
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertNotIn("caches.", script)

    @unittest.skipUnless(
        shutil.which("node"), "Node needed for isolated worker event simulation"
    )
    def test_real_worker_events_never_cache_private_navigation_or_posts(self):
        # Executes the shipped worker with mocked browser/network primitives.
        harness = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
(async()=>{
 let listeners={},cached=new Map(),writes=[],network=[],fail=false;
 const cache={addAll:async urls=>{for(const url of urls){cached.set(url,'STATIC:'+url);writes.push(url)}},match:async key=>cached.get(typeof key==='string'?key:new URL(key.url).pathname)};
 const sandbox={URL,Response:{error:()=> 'ERROR'},self:{location:{origin:'https://ronin.test'},skipWaiting:async()=>{},clients:{claim:async()=>{}},addEventListener:(n,f)=>listeners[n]=f},caches:{open:async()=>cache,keys:async()=>[],delete:async()=>true},fetch:async(req,options)=>{network.push({req,options});if(fail)throw Object.assign(Error('network unavailable'),{name:fail==='abort'?'AbortError':'TypeError'});return 'LIVE'}};
 vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),sandbox);
 let pending;listeners.install({waitUntil:p=>pending=p});await pending;
 assert(writes.length>0);assert(writes.every(url=>url.startsWith('/pwa/')));assert(!writes.some(url=>url.includes('?')));
 const initial=writes.length;
 async function request(url,method='GET',mode='navigate',aborted=false){
  let result;listeners.fetch({request:{url:'https://ronin.test'+url,method,mode,signal:{aborted}},respondWith:p=>result=p});
  return result===undefined?undefined:await result;
 }
 assert.equal(await request('/?view=strategy'),undefined);
 assert.equal(await request('/?run=secret'),undefined);
 assert.equal(await request('/?view=admin'),undefined);
 assert.equal(await request('/?view=hardware'),undefined);
 assert.equal(await request('/?view=hub&run=private'),undefined);
 assert.equal(await request('/?view=hub&view=admin'),undefined);
 assert.equal(await request('/?view=lead-login'),undefined);
 assert.equal(await request('/?view=hub'),'LIVE');
 assert.equal(await request('/'),'LIVE');
 assert.equal(await request('/?view=lead-login','POST'),undefined);
 assert.equal(await request('/pwa/icon-192.png','GET','no-cors'),'STATIC:/pwa/icon-192.png');
 assert.equal(await request('/pwa/icon-192.png?private=yes','GET','no-cors'),undefined);
 assert.equal(writes.length,initial);
 assert(network.every(row=>row.options.cache==='no-store'));
 fail=true;assert.equal(await request('/?view=admin'),undefined);
 assert.equal(await request('/?view=hub'),'STATIC:/pwa/offline.html');
 assert.equal(await request('/'),'STATIC:/pwa/offline.html');
 await assert.rejects(request('/?view=hub','GET','navigate',true));
 fail='abort';await assert.rejects(request('/?view=hub'));
 assert.equal(writes.length,initial);
})().catch(error=>{console.error(error);process.exit(1)});
"""
        result = subprocess.run(
            ["node", "-e", harness, str(ASSET_DIR / "service-worker.js")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_gate_redirect_is_preserved_no_injection_on_empty_response(self):
        def gate(env, start):
            start(
                "303 See Other",
                [("Location", "/?view=lead-login"), ("Cache-Control", "no-store")],
            )
            return [b""]

        self.app = PWA(gate, host="127.0.0.1:8765")
        status, headers, body = self.request(query="view=strategy")
        self.assertEqual(status, "303 See Other")
        self.assertEqual(headers["Location"], "/?view=lead-login")
        self.assertEqual(body, b"")


if __name__ == "__main__":
    unittest.main()
