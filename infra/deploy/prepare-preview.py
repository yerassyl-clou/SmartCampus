"""Export the runtime inputs for two isolated Preview deployments without credentials."""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "infra" / "deploy"
INPUTS = {
    "backend": ["app", ".python-version", "requirements.txt"],
    "frontend": ["src", "public", "index.html", "package.json", "package-lock.json", "vite.config.js"],
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=INPUTS)
    parser.add_argument("revision", help="Full Git commit ID")
    parser.add_argument("output", type=Path, help="New export directory")
    parser.add_argument("--backend-origin", help="Exact protected backend deployment for the frontend rewrite")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("Supply the full candidate commit ID")
    if args.service == "frontend":
        if not re.fullmatch(r"https://smartcampus-backend-[a-z0-9]+-yerassyl-clous-projects\.vercel\.app", args.backend_origin or ""):
            parser.error("Supply an immutable SmartCampus backend Preview origin")
    elif args.backend_origin:
        parser.error("Only the frontend uses --backend-origin")

    paths = [f"{args.service}/{name}" for name in INPUTS[args.service]]
    raw = subprocess.check_output(["git", "archive", args.revision + "^{commit}", *paths], cwd=ROOT)
    config = json.loads((TEMPLATES / f"{args.service}.vercel.template.json").read_text())
    if args.service == "frontend":
        config["rewrites"][0]["destination"] = args.backend_origin + "/api/:path*"
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for item in archive:
            if not (item.isdir() or item.isfile()) or any(
                part.startswith(".env") or part in {".git", "node_modules", "__pycache__"}
                for part in Path(item.name).parts
            ) or Path(item.name).suffix.lower() in {".db", ".sqlite", ".pem", ".key"}:
                parser.error(f"Unexpected deployment input {item.name}")
        args.output.mkdir(parents=True, exist_ok=False)
        archive.extractall(args.output, filter="data")
    (args.output / args.service / "vercel.json").write_text(json.dumps(config, indent=2) + "\n")

if __name__ == "__main__":
    main()
