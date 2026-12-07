"""Headless phone (390x844) check: septic status on the parcel card for the permits that
logged a geo.sandag.org CORS error (DEH2011-LWELL-20919, DEH2025-LWELL-003849) and a
parcel where status already loaded (Ramona, APN 284-291-60-00).
Usage: /workspace/.venv-pw/bin/python tools/test-septic-cors.py [--base URL] [--shots DIR]
"""
import argparse, functools, http.server, json, os, sys, threading
from playwright.sync_api import sync_playwright
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument('--base'); ap.add_argument('--shots', default='/tmp/septic-cors')
a = ap.parse_args()
os.makedirs(a.shots, exist_ok=True)
base = a.base
if not base:
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *x): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=root))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{srv.server_address[1]}/'
else:
    base = base.rstrip('/') + '/'

# 20919: GIS permit at 403 North Ln, El Cajon (parcel 509-080-49-00)
# 003849: library-only, 15525 Olde Hwy 80, El Cajon (396-121-10-00)
# ramona: known-good "Septic (confirmed)" parcel used by tools/test-septic.py
cases = [
    dict(name='20919', permit='DEH2011-LWELL-20919', lat=32.807877735109486, lon=-116.87094036909272,
         apn='509-080-49-00', expect='Probably septic'),
    dict(name='003849', permit='DEH2025-LWELL-003849', lat=32.855336, lon=-116.837091,
         apn='396-121-10-00', expect='Septic (confirmed)'),
    dict(name='ramona-known', permit=None, lat=33.0375787, lon=-116.8452545,
         apn='284-291-60-00', expect='Septic (confirmed)'),
]
fails = []
def check(ok, msg):
    print(('ok   ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    for c in cases:
        ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True, service_workers='block')
        pg = ctx.new_page()
        errs, pageerr, sandag = [], [], []
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: pageerr.append(str(e)))
        pg.on('response', lambda r: sandag.append((r.status, r.url[:180])) if 'sandag' in r.url and 'WW_Septic' in r.url else None)
        pg.goto(f'{base}index.html?lat={c["lat"]}&lon={c["lon"]}&r=0.25&view=both&all=1')
        pg.wait_for_selector('#summary:not(.hidden)', timeout=90000)
        try:
            pg.wait_for_function("() => { const el = document.querySelector('#parcelCard .sep-status, #parcelCard .sep-st'); return el && /septic|sewer|could not be loaded|Not in the layer|Not known/i.test(el.innerText); }", timeout=40000)
        except Exception as e:
            print('wait status:', e)
        pg.wait_for_timeout(1500)
        card = pg.inner_text('#parcelCard') if pg.locator('#parcelCard').count() else ''
        # scroll parcel card into view and shoot
        pg.evaluate("() => { const el = document.getElementById('parcelCard'); if (el) el.scrollIntoView(); }")
        pg.wait_for_timeout(400)
        pg.screenshot(path=os.path.join(a.shots, f'{c["name"]}-card.png'), full_page=True)
        # open the permit pin when we have one
        if c['permit']:
            opened = pg.evaluate('''(pid) => {
              const S = WellsApp.state.shown || [];
              const w = S.find(x => (x.permit||'').toUpperCase()===pid
                || (x.county && x.county.permit && x.county.permit.toUpperCase()===pid));
              if (w && w._marker) { WellsApp.map.setView(w._marker.getLatLng(), 17, {animate:false}); w._marker.openPopup(); return true; }
              return false;
            }''', c['permit'])
            pg.wait_for_timeout(2000)
            pg.locator('#map').screenshot(path=os.path.join(a.shots, f'{c["name"]}-popup.png'))
            check(opened, f'{c["name"]}: found the County pin')
        ver = pg.evaluate("() => (document.body.innerText.match(/App v\\d+/)||[''])[0]")
        print(c['name'], 'version-ish', ver, 'sandag', sandag)
        check(c['apn'] in card, f'{c["name"]}: parcel card shows APN {c["apn"]}')
        check(c['expect'] in card, f'{c["name"]}: septic status is {c["expect"]!r} (got {card[card.find("Sewer"):card.find("Sewer")+180] if "Sewer" in card else card[-180]!r})')
        check('could not be loaded' not in card.lower(), f'{c["name"]}: status actually loaded (not the fallback note)')
        cors = [t for t in errs if 'cors' in t.lower() or 'cross-origin' in t.lower() or 'sandag' in t.lower()]
        check(not errs and not pageerr, f'{c["name"]}: no console errors {errs[:4]} {pageerr[:2]}')
        check(not cors, f'{c["name"]}: no CORS / sandag console error {cors}')
        ctx.close()
    b.close()
print('FAILED' if fails else 'all passed', len(fails))
sys.exit(1 if fails else 0)
