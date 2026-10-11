#!/usr/bin/env python3
"""Gzip the page and the vendored xterm.js into components/web/dist/ for embedding.
Run after editing anything in web/ (the firmware build only embeds dist/)."""
import gzip, os, shutil
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
src = {'index.html': 'web/index.html', 'app.js': 'web/app.js', 'tables.js': 'web/tables.js',
       'xterm.js': 'web/vendor/xterm.js', 'xterm.css': 'web/vendor/xterm.css',
       'addon-fit.js': 'web/vendor/addon-fit.js'}
dist = os.path.join(root, 'components/web/dist')
os.makedirs(dist, exist_ok=True)
total = 0
for name, rel in src.items():
    data = open(os.path.join(root, rel), 'rb').read()
    gz = gzip.compress(data, compresslevel=9, mtime=0)
    open(os.path.join(dist, name + '.gz'), 'wb').write(gz)
    total += len(gz)
    print(f'{name:14s} {len(data):7d} -> {len(gz):6d} bytes')
print(f'total embedded: {total} bytes')
