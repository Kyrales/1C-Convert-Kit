from typing import Tuple
import os
import re
from pathlib import Path

def parse_ib_reference(value: str) -> Tuple[bool, str, str]:
    s = (value or "").strip()
    if not s:
        return False, "", ""
    sl = s.lower()
    if os.name != 'nt' and s.startswith(('/s', '/f')):
        # POSIX-пути с маленькой буквой не являются флагами /S и /F.
        return False, "", s
    if re.match(r'(?i)^(?:srvr|ref)\s*=', s):
        fields = {
            key.lower(): (quoted or plain).strip('\\/ ')
            for key, quoted, plain in re.findall(
                r'(?i)(?:^|;)\s*(srvr|ref)\s*=\s*(?:"([^"]*)"|([^;]*))', s,
            )
        }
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
    file_match = re.match(r'(?i)^file\s*=\s*(?:"([^"]*)"|([^;]*))', s)
    if file_match:
        path = (file_match.group(1) or file_match.group(2) or '').strip()
        return False, "", path
    return False, "", s


def is_explicit_ib_reference(value: str) -> bool:
    """Отличает явную ссылку на ИБ от обычного пути."""
    is_server, _, file_path = parse_ib_reference(value)
    return is_server or file_path != value.strip()
