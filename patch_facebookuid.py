"""Rend `facebookUid` optionnel dans le modèle d'auth de tiddl, de façon idempotente.

Reprend le correctif du tuto (tiddl 2.x : `facebookUid: int` -> ValidationError à la
connexion) mais sans les défauts du one-liner PowerShell :
  - ne touche que les lignes SANS valeur par défaut (pas de double patch) ;
  - ne fait rien si la ligne est déjà optionnelle (tiddl 3.x) ;
  - échoue le build si le champ reste obligatoire après patch.
"""
import re
import sys
from pathlib import Path

import tiddl

root = Path(tiddl.__file__).parent
pattern = re.compile(r"^(\s*facebookUid:\s*)(\w+)(\s*)$", re.MULTILINE)
patched = 0

for f in root.rglob("*.py"):
    src = f.read_text(encoding="utf-8")
    new, n = pattern.subn(lambda m: f"{m.group(1)}{m.group(2)} | None = None", src)
    if n:
        f.write_text(new, encoding="utf-8")
        print(f"patch appliqué : {f} ({n})")
        patched += n

if not patched:
    print("facebookUid : rien à patcher (déjà optionnel).")

for f in root.rglob("*.py"):
    for line in f.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\s*facebookUid:\s*\w+\s*$", line):
            sys.exit(f"facebookUid toujours obligatoire dans {f}")
