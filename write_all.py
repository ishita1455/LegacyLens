import pathlib
ROOT = pathlib.Path(r"C:\Users\hp\OneDrive\Dokumen\LegacyLens\LegacyLens")
def w(rel, lines):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(lines, encoding="utf-8")
    print("OK:", rel)
print("helper ready")
