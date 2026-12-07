"""Headless phone (390x844): library-only County pins show locSource as Loc. accuracy;
approximate owner-name placements (004056, 004037/004038) are marked approx, a normal
library permit is not.
Usage: /workspace/.venv-pw/bin/python tools/test-lib-approx.py [--base URL] [--shots DIR]
"""
import argparse, functools, http.server, os, sys, threading
from playwright.sync_api import sync_playwright
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument('--base'); ap.add_argument('--shots', default='/tmp/lib-approx')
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

cases = [
    dict(name='004056', permits=['DEH2026-LWELL-004056'], lat=33.301083, lon=-116.967937,
         apn='132-160-20-00', approx=True,
         loc='owner-name match', addr_has="SAM'S MOUNTAIN RD", addr_not='(approximate:'),
    dict(name='004037-004038', permits=['DEH2026-LWELL-004037','DEH2026-LWELL-004038'],
         lat=33.293981, lon=-116.963302, apn='132-160-17-00', approx=True,
         loc='owner-name match', addr_has='SAMS MOUNTAIN RD', addr_not='(approximate:'),
    dict(name='004047-normal', permits=['DEH2026-LWELL-004047'], lat=33.294847, lon=-117.123103,
         apn='128-310-33-00', approx=False,
         loc='Parcel center (APN, assessor parcel)', addr_has='LILAC', addr_not='(approximate:'),
]
fails=[]
def check(ok, msg):
    print(('ok   ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    for c in cases:
        ctx = b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                            is_mobile=True, has_touch=True, service_workers='block')
        pg = ctx.new_page(); errs=[]; pageerr=[]
        pg.on('console', lambda m: errs.append(m.text) if m.type=='error' else None)
        pg.on('pageerror', lambda e: pageerr.append(str(e)))
        pg.goto(f'{base}index.html?lat={c["lat"]}&lon={c["lon"]}&r=0.25&view=both&all=1')
        pg.wait_for_selector('#summary:not(.hidden)', timeout=90000)
        pg.evaluate(f'() => WellsApp.map.setView([{c["lat"]},{c["lon"]}], 17, {{animate:false}})')
        pg.wait_for_timeout(4000)
        info = pg.evaluate('''(permits) => {
          const S = WellsApp.state.shown || [];
          const refs = S.filter(w => {
            const p = (w.permit || (w.county && w.county.permit) || '').toUpperCase();
            return permits.includes(p);
          });
          const mks = [...new Set(refs.map(w => w._marker).filter(Boolean))];
          const dashed = mks.some(m => m._icon && m._icon.querySelector('.pin-approx'));
          const recs = refs.map(w => ({
            group: w.group, permit: w.permit || (w.county && w.county.permit),
            llAccuracy: w.llAccuracy, locNote: w.locNote, approxLoc: !!w.approxLoc,
            address: w.address || (w.county && w.county.address) || ''
          }));
          if (mks[0]) { WellsApp.map.setView(mks[0].getLatLng(), 17, {animate:false}); mks[0].openPopup(); }
          return { n: refs.length, pins: mks.length, dashed, recs };
        }''', c['permits'])
        pg.wait_for_timeout(1500)
        # if list popup, click first matching item
        if pg.locator('.leaflet-popup .item').count():
            pg.locator('#map').screenshot(path=os.path.join(a.shots, f'{c["name"]}-list.png'))
            want = c['permits'][0]
            loc = pg.locator('.leaflet-popup .item', has_text=want)
            if loc.count():
                loc.locator('.open-item').first.click(); pg.wait_for_timeout(1200)
        txt = pg.inner_text('.leaflet-popup') if pg.locator('.leaflet-popup').count() else ''
        pg.locator('#map').screenshot(path=os.path.join(a.shots, f'{c["name"]}-popup.png'))
        print(c['name'], info)
        check(info['pins'] == 1, f'{c["name"]}: one pin (got {info["pins"]})')
        if c['approx']:
            check(info['dashed'] and all(r['approxLoc'] for r in info['recs']), f'{c["name"]}: pin is dashed / approxLoc')
            check('section-level' not in txt.lower(), f'{c["name"]}: distance does not say section-level')
            check('approximate' in txt.lower(), f'{c["name"]}: popup says approximate')
        else:
            check(not info['dashed'] and not any(r['approxLoc'] for r in info['recs'] if r['permit'] and r['permit'] in c['permits'] or True),
                  f'{c["name"]}: normal library pin is not approx (dashed={info["dashed"]} recs={info["recs"]})')
        check(c['loc'].lower() in txt.lower() or any(c['loc'].lower() in (r['llAccuracy'] or '').lower() for r in info['recs']),
              f'{c["name"]}: Loc. accuracy shows {c["loc"]!r}')
        # address
        addrs = ' '.join(r['address'] for r in info['recs']) + ' ' + txt
        check(c['addr_has'].upper() in addrs.upper(), f'{c["name"]}: address includes {c["addr_has"]}')
        check(c['addr_not'].lower() not in addrs.lower(), f'{c["name"]}: address does not include {c["addr_not"]}')
        check(not errs and not pageerr, f'{c["name"]}: no console errors {errs[:3]} {pageerr[:2]}')
        ctx.close()
    b.close()
print('FAILED' if fails else 'all passed', len(fails))
sys.exit(1 if fails else 0)
