"""Shared navigation between existing local workspaces; no role authorization."""
from html import escape

DESTINATIONS = (
    ('hub', 'Scout Hub'),
    ('strategy', 'Strategy Center'),
    ('hardware', 'Robot Profiles'),
    ('runs', 'Past Runs'),
    ('lead', 'Lead Tools'),
)


def app_navigation(active,role=None):
    links = []
    # Member entry stays focused on scouting. This is presentation, not authentication.
    destinations = (('hub', 'Scout Hub'), ('hardware', 'Robot Profiles'), ('lead', 'Lead Tools')) if active in ('hub', 'hardware') else DESTINATIONS
    if role=='scout':
        destinations=(('hub','Scout Hub'),('hardware','Robot Profiles'),('lead','Member sign-in'))
    elif role=='scout-member':
        destinations=(('hub','Scout Hub'),('hardware','Robot Profiles'))
    elif role in ('lead','admin') and active not in ('hub', 'hardware'):
        destinations=DESTINATIONS + ((('admin','Administration'),) if role=='admin' else ())
    for view, label in destinations:
        current = ' aria-current="page"' if view == active else ''
        links.append('<a href="/?view=' + escape(view) + '"' + current + '>' + label + '</a>')
    return '<nav class="app-navigation" aria-label="Main navigation">' + ''.join(links) + '</nav>'


NAVIGATION_STYLE = '''
.app-navigation{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 32px;padding:0 0 20px;border-bottom:1px solid var(--line)}
.app-navigation a{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:12px 18px;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--muted);font-size:17px;font-weight:600;text-decoration:none;line-height:1.4}
.app-navigation a:hover{background:var(--secondary,#283a49);color:var(--ink);border-color:var(--accent)}
.app-navigation a[aria-current=page]{background:var(--accent);border-color:var(--accent);color:#102027}
.app-navigation a:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.app-navigation .session-signout{margin-left:auto;display:flex}
.app-navigation .session-signout button{min-height:48px;padding:12px 18px}
@media(max-width:520px){.app-navigation{gap:8px}.app-navigation a{flex:1 1 140px;font-size:16px;padding:12px}}
'''
