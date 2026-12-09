"""Script pour compiler tous les fichiers .ui de mageco/ui/forms/ en code Python avec pyside6-uic."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

FORMS_DIR = Path(__file__).resolve().parent.parent / "mageco" / "ui" / "forms"


def get_uic_path() -> Path:
    venv_dir = Path(sys.prefix)
    scripts_dir = venv_dir / "Scripts"
    uic_exe = scripts_dir / "pyside6-uic.exe"
    if uic_exe.exists():
        return uic_exe
    return Path("pyside6-uic")


def compile_all():
    if not FORMS_DIR.exists():
        print(f"Dossier {FORMS_DIR} inexistant.")
        return

    ui_files = list(FORMS_DIR.glob("*.ui"))
    if not ui_files:
        print(f"Aucun fichier .ui trouvé dans {FORMS_DIR}.")
        return

    uic_path = get_uic_path()

    for ui_file in ui_files:
        output_file = FORMS_DIR / f"ui_{ui_file.stem}.py"
        print(f"Compilation de {ui_file.name} -> {output_file.name}...")
        res = subprocess.run(
            [str(uic_path), str(ui_file), "-o", str(output_file)],
            capture_output=True,
            text=True,
        )

        if res.returncode == 0:
            print(f"  OK : {output_file.name}")
        else:
            print(f"  Erreur : {res.stderr}")


if __name__ == "__main__":
    compile_all()
