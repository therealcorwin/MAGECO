"""Générateur d'assets multi-formats MAGECO :
- Icône Windows 11 Fluent multi-résolutions (.ico et .png 512/1024)
- Avatar GitHub profil & organisation (800x800)
- Aperçu social de dépôt GitHub (1280x640)
- Grande bannière de site web & documentation (1920x640)
"""
from pathlib import Path
from PIL import Image
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def render_svg_to_png(svg_path: Path, png_path: Path, width: int, height: int) -> None:
    """Rend un fichier SVG en PNG haute résolution avec anticrénelage."""
    renderer = QSvgRenderer(str(svg_path))
    pix = QPixmap(width, height)
    pix.fill(QColor(0, 0, 0, 0))  # Fond transparent
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    pix.save(str(png_path), "PNG")
    print(f"✅ PNG généré : {png_path.name} ({width}x{height})")


def generate_all_assets():
    project_root = Path(__file__).resolve().parent.parent
    res_dir = project_root / "mageco" / "resources"
    docs_assets = project_root / "docs" / "assets"
    docs_assets.mkdir(parents=True, exist_ok=True)

    _app = QGuiApplication.instance() or QGuiApplication([])

    # 1. Icône Application Windows 11
    win_svg = docs_assets / "app_icon_win11.svg"
    if not win_svg.exists():
        win_svg = res_dir / "logo_icon.svg"

    png_512 = res_dir / "app_icon.png"
    png_1024 = docs_assets / "app_icon_1024.png"
    render_svg_to_png(win_svg, png_512, 512, 512)
    render_svg_to_png(win_svg, png_1024, 1024, 1024)

    # Compilation de l'icône Windows multi-résolutions (.ICO)
    ico_path = res_dir / "app_icon.ico"
    img_ico = Image.open(png_512)
    win_sizes = [
        (16, 16), (20, 20), (24, 24), (30, 30), (32, 32), (36, 36),
        (40, 40), (48, 48), (64, 64), (72, 72), (96, 96), (128, 128), (256, 256),
    ]
    img_ico.save(ico_path, format="ICO", sizes=win_sizes)
    print(f"✅ ICO Windows multi-résolution généré : {ico_path.name} ({len(win_sizes)} résolutions de 16 à 256px)")

    # 2. Avatar GitHub (800x800)
    gh_av_svg = docs_assets / "github_avatar.svg"
    if gh_av_svg.exists():
        render_svg_to_png(gh_av_svg, docs_assets / "github_avatar.png", 800, 800)

    # 3. Aperçu Social GitHub Repository (1280x640)
    gh_soc_svg = docs_assets / "github_social_preview.svg"
    if gh_soc_svg.exists():
        render_svg_to_png(gh_soc_svg, docs_assets / "github_social_preview.png", 1280, 640)

    # 4. Bannière de site web / Hero Landing Page (1920x640)
    web_svg = docs_assets / "website_banner.svg"
    if web_svg.exists():
        render_svg_to_png(web_svg, docs_assets / "website_banner.png", 1920, 640)

    print("\n🎉 Tous les assets visuels MAGECO ont été générés avec succès !")


if __name__ == "__main__":
    generate_all_assets()
