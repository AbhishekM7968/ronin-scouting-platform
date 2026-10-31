# Ronin website and installable app shell

The same Python website now advertises a web app manifest and original Ronin R
icons (192px, 512px, maskable 512px, Apple 180px). A small service worker provides
only a generic reconnect screen. It does **not** provide offline scouting, profile
lookup or strategy storage. No framework or cloud dependency is added.

## Local integration

Wrap the protected WSGI application outermost:

```python
from pwa import PWA
web_app = PWA(LeadGate(app, password_path), host=app.host)
```

The wrapper serves exact allowlisted static paths, checks the same host as the
application, rejects writes to static routes, adds manifest/install/connection
support to HTML, and preserves the access gate's redirects and cookies. Existing
CSP nonces and frame restrictions survive; only same-origin shell assets, workers
and manifests are permitted in the necessary directives. Dynamic HTML stays
`Cache-Control: no-store`.

## Install

- Desktop Chrome/Edge: open the local app and use the browser's install command
  when offered. An **Install app** button appears in navigation only after the
  browser supplies an install prompt. Browser eligibility and policy vary.
- iPhone/iPad Safari (after HTTPS hosting is configured): open the website, use
  Share → Add to Home Screen. A local laptop's `127.0.0.1` address is not reachable
  from a phone; do not expose this development server to the LAN to work around it.
- Android Chrome (after HTTPS hosting): use the browser's install/Add to Home
  Screen command when available.
- Installed mode uses the same routes and permission checks. Installing does not
  grant lead or administrator access.

Production installation requires a secure HTTPS origin. Loopback development is
an allowed secure-context exception in supporting browsers. The manifest declares
standalone mode; this alone is not evidence that installation succeeded on a
particular device. Native-device installation and behavior must be tested after
hosting is selected. [MDN installation guide](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable)

## Offline and cache boundary

Only six exact public assets are stored in Cache Storage: the generic offline HTML,
shell CSS, and four icons. Query strings cannot turn a private URL into an asset.
Only a plain public root or Scout Hub navigation is intercepted for a generic
reconnect screen on network failure; its live response is never cached. Canceled
navigations are not mislabeled as offline. All private pages, profile pages and
query-bearing workflows use the browser's native network navigation, untouched by
the worker. Their server responses remain `Cache-Control: no-store`; offline they
may show the browser's own connection error. No POST is intercepted or queued.
No reports, AI results, tokens, login pages, media URLs, private form
answers, credentials, or user identifiers are written by the service worker.
There is no background submission or paid-request replay.

The connection banner is shown when the browser reports offline. An online signal
is not a guarantee that the Ronin server, Google Forms, Lovat or OpenAI is reachable.
Users must confirm submissions in the external collection application. An already
open page can remain in the browser's memory; logout/access controls, shared-device
procedures and deployment TLS still matter. [MDN service-worker guide](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers)

## Icons

The original cyan R monogram is within the center 40%-radius safe circle on an
opaque navy background. It has no imported photographs or third-party logos.
[Maskable-icon safe area](https://web.dev/articles/maskable-icon)

## Validation

`python -m unittest test_pwa` checks manifest identity, actual PNG dimensions,
static route/host/method boundaries, CSP preservation, gated redirects, no-store
HTML, honest fallback copy and real shipped service-worker event behavior in an
isolated Node harness with mocked cache/network primitives when Node is installed.
No external API or paid request is made by these tests. Browser installation and
real offline behavior should be reported separately from offline test results.
