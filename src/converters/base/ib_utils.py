from typing import Tuple
import os
import re
from pathlib import Path

def parse_ib_reference(value: str) -> Tuple[bool, str, str]:
    s = (value or "").strip()
    if not s:
        return False, "", ""
    sl = s.lower()
    if os.name != 'nt' and sl.startswith(('/s', '/f')):
        raw = Path(s)
        if raw.exists() or (not s.startswith(('/S', '/F')) and raw.parent != Path('/') and raw.parent.is_dir()):
            return False, "", s
    fields = dict(
        (key.lower(), (quoted or plain).strip('\\/ '))
        for key, quoted, plain in re.findall(
            r'(?i)(?:^|;)\s*(srvr|ref)\s*=\s*(?:"([^"]*)"|([^;]*))', s,
        )
    )
    if fields:
        return True, fields.get('srvr', ''), fields.get('ref', '')
    if sl.startswith('/s'):
        rest = s[2:]
        if rest.startswith('\\') or rest.startswith('/'):
            rest = rest[1:]
        rest = rest.replace('/', '\\')
        parts = rest.split('\\', 1)
        server = parts[0].strip('\\/ ')
        base = (parts[1] if len(parts) > 1 else '').strip('\\/ ')
        return True, server, base
    if sl.startswith('/f'):
        path = s[2:].strip().strip('"')
        return False, "", path
    if 'file=' in sl:
        m = re.search(r'(?i)file\s*=\s*"?([^";]+)"?', s)
        if m:
            path = m.group(1).strip()
            return False, "", path
    return False, "", s
