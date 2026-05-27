#!/usr/bin/env python3
"""
Deploy Keep-Alive System to HuggingFace Spaces
===============================================
This script creates/updates three HF Spaces:
1. TomatitoToho/zelin-keepalive  — NEW keep-alive space
2. TomatitoToho/agent-nav-3d     — MC bot (update app.py with ping-back)
3. TomatitoToho/zelin-v6x        — DC bot (update proxy.js with ping-back)

Usage:
    python3 deploy-to-hf.py --token YOUR_HF_TOKEN

You can get an HF token from: https://huggingface.co/settings/tokens
(Needs "write" access)
"""

import os
import sys
import argparse
import tempfile
import shutil
from pathlib import Path

try:
    from huggingface_hub import HfApi, upload_file
except ImportError:
    print("ERROR: huggingface_hub not installed. Run: pip install huggingface_hub")
    sys.exit(1)


def deploy_keepalive_space(api: HfApi, source_dir: str):
    """Create and deploy the keep-alive space."""
    repo_id = "TomatitoToho/zelin-keepalive"
    print(f"\n{'='*60}")
    print(f"📦 Deploying keep-alive space: {repo_id}")
    print(f"{'='*60}")

    # Create the space
    try:
        api.create_repo(
            repo_id=repo_id,
            repo_type="space",
            space_sdk="docker",
            exist_ok=True,
        )
        print(f"✅ Space created/verified: {repo_id}")
    except Exception as e:
        print(f"⚠️ Space creation: {e}")

    # Upload files
    for filename in ["app.py", "Dockerfile", "README.md"]:
        filepath = os.path.join(source_dir, filename)
        if os.path.exists(filepath):
            try:
                api.upload_file(
                    path_or_fileobj=filepath,
                    path_in_repo=filename,
                    repo_id=repo_id,
                    repo_type="space",
                    commit_message=f"Deploy {filename}",
                )
                print(f"  ✅ Uploaded {filename}")
            except Exception as e:
                print(f"  ❌ Failed to upload {filename}: {e}")
        else:
            print(f"  ⚠️ File not found: {filepath}")

    print(f"🚀 Keep-alive space deployed! URL: https://huggingface.co/spaces/{repo_id}")


def update_mc_space(api: HfApi, app_py_path: str):
    """Update the MC bot space with keep-alive ping-back."""
    repo_id = "TomatitoToho/agent-nav-3d"
    print(f"\n{'='*60}")
    print(f"🎮 Updating MC bot space: {repo_id}")
    print(f"{'='*60}")

    # Verify the space exists
    try:
        api.repo_info(repo_id=repo_id, repo_type="space")
        print(f"✅ Space exists: {repo_id}")
    except Exception as e:
        print(f"❌ Space not found: {e}")
        return

    # Upload the modified app.py
    try:
        api.upload_file(
            path_or_fileobj=app_py_path,
            path_in_repo="app.py",
            repo_id=repo_id,
            repo_type="space",
            commit_message="Add keep-alive ping-back to zelin-keepalive space",
        )
        print(f"  ✅ Uploaded app.py with keep-alive ping-back")
    except Exception as e:
        print(f"  ❌ Failed to upload app.py: {e}")

    print(f"🚀 MC bot space updated! It will now ping the keep-alive space.")


def update_dc_space(api: HfApi, proxy_js_path: str):
    """Update the DC bot space with keep-alive ping-back."""
    repo_id = "TomatitoToho/zelin-v6x"
    print(f"\n{'='*60}")
    print(f"🤖 Updating DC bot space: {repo_id}")
    print(f"{'='*60}")

    # Verify the space exists
    try:
        api.repo_info(repo_id=repo_id, repo_type="space")
        print(f"✅ Space exists: {repo_id}")
    except Exception as e:
        print(f"❌ Space not found: {e}")
        return

    # Upload the modified proxy.js
    try:
        api.upload_file(
            path_or_fileobj=proxy_js_path,
            path_in_repo="proxy.js",
            repo_id=repo_id,
            repo_type="space",
            commit_message="Add keep-alive ping-back to zelin-keepalive space",
        )
        print(f"  ✅ Uploaded proxy.js with keep-alive ping-back")
    except Exception as e:
        print(f"  ❌ Failed to upload proxy.js: {e}")

    print(f"🚀 DC bot space updated! It will now ping the keep-alive space.")


def main():
    parser = argparse.ArgumentParser(description="Deploy Keep-Alive System to HF Spaces")
    parser.add_argument("--token", required=True, help="HuggingFace API token with write access")
    parser.add_argument("--only", choices=["keepalive", "mc", "dc", "all"], default="all",
                        help="Which space(s) to deploy (default: all)")
    args = parser.parse_args()

    # Initialize API
    print(f"🔑 Authenticating with HuggingFace...")
    api = HfApi(token=args.token)
    try:
        user_info = api.whoami()
        print(f"✅ Authenticated as: {user_info.get('name', user_info.get('fullname', 'unknown'))}")
    except Exception as e:
        print(f"❌ Authentication failed: {e}")
        sys.exit(1)

    # Get the project root directory
    project_dir = Path(__file__).parent

    # Deploy based on selection
    if args.only in ["keepalive", "all"]:
        keepalive_dir = project_dir / "zelin-keepalive"
        if keepalive_dir.exists():
            deploy_keepalive_space(api, str(keepalive_dir))
        else:
            print(f"❌ Keep-alive directory not found: {keepalive_dir}")

    if args.only in ["mc", "all"]:
        app_py = project_dir / "zelin-mc" / "app.py"
        if app_py.exists():
            update_mc_space(api, str(app_py))
        else:
            print(f"❌ MC app.py not found: {app_py}")

    if args.only in ["dc", "all"]:
        proxy_js = project_dir / "zelin-dc" / "proxy.js"
        if proxy_js.exists():
            update_dc_space(api, str(proxy_js))
        else:
            print(f"❌ DC proxy.js not found: {proxy_js}")

    print(f"\n{'='*60}")
    print(f"✨ Deployment complete!")
    print(f"{'='*60}")
    print(f"\n🔗 Keep-Alive Dashboard: https://tomatitotoho-zelin-keepalive.hf.space")
    print(f"🎮 MC Bot:              https://tomatitotoho-agent-nav-3d.hf.space")
    print(f"🤖 DC Bot:              https://tomatitotoho-zelin-v6x.hf.space")
    print(f"\n💡 The keep-alive ring is now active:")
    print(f"   zelin-keepalive  →  agent-nav-3d  (every 5 min)")
    print(f"   zelin-keepalive  →  zelin-v6x     (every 5 min)")
    print(f"   agent-nav-3d     →  zelin-keepalive (ping-back)")
    print(f"   zelin-v6x        →  zelin-keepalive (ping-back)")


if __name__ == "__main__":
    main()
