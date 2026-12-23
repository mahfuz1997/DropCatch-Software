"""Write DropCatch-X-windows-portable.zip.json: what the in-app update needs to know when GitHub's API refuses to say."""
import hashlib
import json
from pathlib import Path

for z in Path("dist").glob("*-portable.zip"):
    data = z.read_bytes()
    z.with_name(z.name + ".json").write_text(json.dumps({"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}))
    print(z.name, len(data))
