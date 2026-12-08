"""Gera a versão estática do site (para GitHub Pages) em _site/.

O motor Python é copiado para _site/py/ e roda no navegador via Pyodide.
Uso: python3 scripts/build_site.py [pasta_de_saida]
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "nba_manager"
STATIC = PKG / "web" / "static"
SKIP = {"web/app.py", "__main__.py", "web/__main__.py", "cli.py",
        "bbref_data.json"}  # só o necessário no navegador; dados do Basketball-Reference nunca vão pro site


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(STATIC, out)
    files = []
    for src in sorted([*PKG.rglob("*.py"), *PKG.glob("*.json")]):
        rel = src.relative_to(PKG).as_posix()
        if rel in SKIP or "__pycache__" in rel:
            continue
        dest = out / "py" / "nba_manager" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        files.append(f"nba_manager/{rel}")
    (out / "py" / "files.json").write_text(json.dumps(files, indent=1))
    (out / ".nojekyll").write_text("")
    print(f"Site gerado em {out} ({len(files)} arquivos do motor)")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
