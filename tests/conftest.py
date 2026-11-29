import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# default_cat không nằm trong repo; sinh lại bằng Pillow khi clone mới.
if not (ROOT / "assets" / "skins" / "default_cat" / "manifest.json").is_file():
    sys.path.insert(0, str(ROOT / "scripts"))
    import generate_assets

    generate_assets.generate(ROOT / "assets")
