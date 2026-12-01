# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for BunnyAgent --serve mode.
Target: standalone binary in dist/bunnyagent-backend/
"""

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, collect_data_files

block_cipher = None

# ── Project paths ──────────────────────────────────────────────
# PyInstaller spec doesn't have __file__, use cwd
PROJECT_ROOT = Path(os.getcwd())
SRC = PROJECT_ROOT / "src"
STATIC = SRC / "bunnyagent" / "static"

# ── Exclude massive unnecessary packages ───────────────────────
EXCLUDES = [
    # GUIs not needed
    "tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "wx",
    # Test/dev
    "unittest", "test", "pytest", "_pytest",
    # Python packaging (not needed at runtime)
    "pip", "setuptools", "distlib", "wheel",
    # IDLE
    "idlelib", "lib2to3", "turtledemo",
    # Docs / data
    "pydoc_data", "pydoc",
    # Browser automation (not needed in serve mode)
    "playwright", "selenium",
    # Scientific computing (not used)
    "numpy", "pandas", "matplotlib", "scipy", "sklearn",
    "cv2", "opencv",
    # ML frameworks (not used)
    "tensorflow", "torch", "torchvision", "torchaudio", "keras",
    # Cloud (not used)
    "boto3", "botocore", "azure", "google.cloud",
    # Network debugging
    "tornado", "django", "flask",
    # Email (keep because pkg_resources needs it)
    # ML frameworks (not used — litellm calls remote APIs, no local inference)
    "transformers", "onnxruntime", "torch",
    "tensorflow", "keras", "tf2onnx",
    # Database drivers not used (SQLite only)
    "psycopg2", "MySQLdb", "_mysql_connector",
    # HuggingFace hub (not needed without transformers)
    "hf_xet", "huggingface_hub",
    # Unnecessary stdlib
    "xml.etree.cElementTree",  # use xml.etree.ElementTree instead
    "dbm", "dbm.dumb", "dbm.gnu", "dbm.ndbm",
    "msilib", "msvcrt", "win32api", "win32com",
    "turtle", "turtledemo",
    "webbrowser",
    "pdb", "profile", "pstats", "cProfile",
    "audiodev", "audioop", "imghdr",
    "nis", "ossaudiodev", "sndhdr", "spwd",
    "tabnanny", "this", "antigravity",
    "uu", "xdrlib", "pyclbr",
    "filecmp", "fileinput",
    "wave", "wave", "chunk", "aifc", "sunau",
    "nis",
    # Cryptography: keep openssl backend — needed by python-jose for JWT signing
    # MCP / dev
    "IPython", "jupyter", "notebook", "ipykernel",
    "debugpy", "pydevd",
]

# ── Platform-specific exclusions ───────────────────────────────
# On Windows, some modules in the exclude list are actually needed
# (msvcrt, win32api, win32com, msilib). Remove them so PyInstaller
# keeps them bundled.
if sys.platform == "win32":
    _WIN_SAFE = {"msvcrt", "win32api", "win32com", "msilib"}
    EXCLUDES = [x for x in EXCLUDES if x not in _WIN_SAFE]

# ── Hidden imports (dynamic imports PyInstaller can't see) ─────
HIDDEN_IMPORTS = [
    # Serve mode
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.middleware",
    "uvicorn.middleware.proxy_headers",
    "starlette",
    "starlette.applications",
    "starlette.routing",
    "starlette.middleware",
    "starlette.middleware.cors",
    "starlette.responses",
    "starlette.staticfiles",
    "starlette.requests",
    "fastapi",
    "fastapi.routing",
    "fastapi.openapi",
    "fastapi.openapi.utils",
    "fastapi.middleware",
    "fastapi.middleware.cors",
    # API routers (imported dynamically in create_app)
    "bunnyagent.serve.api.agent",
    "bunnyagent.serve.api.auth",
    "bunnyagent.serve.api.branch",
    "bunnyagent.serve.api.confirm",
    "bunnyagent.serve.api.event",
    "bunnyagent.serve.api.files",
    "bunnyagent.serve.api.input",
    "bunnyagent.serve.api.mcp_server",
    "bunnyagent.serve.api.memory",
    "bunnyagent.serve.api.message",
    "bunnyagent.serve.api.molt",
    "bunnyagent.serve.api.notification",
    "bunnyagent.serve.api.prompt",
    "bunnyagent.serve.api.provider",
    "bunnyagent.serve.api.replay",
    "bunnyagent.serve.api.scheduled_task",
    "bunnyagent.serve.api.session",
    "bunnyagent.serve.api.settings",
    "bunnyagent.serve.api.todo",
    # Serve services
    "bunnyagent.serve.services",
    "bunnyagent.serve.services.persistence",
    "bunnyagent.serve.services.conversation",
    "bunnyagent.serve.services.message",
    "bunnyagent.serve.services.auth",
    "bunnyagent.serve.scheduler",
    "bunnyagent.serve.deps",
    "bunnyagent.serve.app",
    # Core modules
    "bunnyagent.core.database",
    "bunnyagent.core.config",
    "bunnyagent.core.event",
    "bunnyagent.core.provider_store",
    "bunnyagent.core.auth_utils",
    "bunnyagent.core.project_memory",
    "bunnyagent.core.tool_loader",
    # Agent tools (dynamically imported)
    "bunnyagent.core.agent.tools",
    "bunnyagent.core.agent.tools.bash",
    "bunnyagent.core.agent.tools.edit",
    "bunnyagent.core.agent.tools.glob",
    "bunnyagent.core.agent.tools.grep",
    "bunnyagent.core.agent.tools.image",
    "bunnyagent.core.agent.tools.read",
    "bunnyagent.core.agent.tools.web",
    "bunnyagent.core.agent.tools.write",
    "bunnyagent.core.agent.tools.registry",
    "bunnyagent.core.agent.tools.memory",
    "bunnyagent.core.agent.tools.custom_tool",
    "bunnyagent.core.agent.tools.sandbox",
    "bunnyagent.core.agent.tools.scheduled_task",
    "bunnyagent.core.agent.tools.agent",
    "bunnyagent.core.agent.tools.shared",
    "bunnyagent.core.agent.tools.browser",
    "bunnyagent.core.agent.tools.browser_dom",
    "bunnyagent.core.agent.tools.collaboration_browser",
    "bunnyagent.core.agent.tools.computer",
    # Agent modules
    "bunnyagent.core.agent.context",
    "bunnyagent.core.agent.loop",
    "bunnyagent.core.agent.compress",
    "bunnyagent.core.agent.reflect",
    "bunnyagent.core.agent.agents",
    "bunnyagent.core.agent.token_limits",
    "bunnyagent.core.agent.run_recorder",
    "bunnyagent.core.agent.middlewares",
    "bunnyagent.core.agent.middlewares.compress_middleware",
    "bunnyagent.core.agent.middlewares.reflect_middleware",
    "bunnyagent.core.agent.middlewares.title_middleware",
    "bunnyagent.core.agent.agent_switch",
    # Skill loader
    "bunnyagent.core.agent.skill",
    "bunnyagent.core.agent.skill.loader",
    # MCP
    "bunnyagent.core.mcp",
    "bunnyagent.core.mcp.client",
    "bunnyagent.core.mcp.tools",
    # Molt
    "bunnyagent.core.molt",
    "bunnyagent.core.molt.store",
    "bunnyagent.core.molt.snapshot",
    "bunnyagent.core.molt.rollback",
    "bunnyagent.core.molt.tools",
    # Todo
    "bunnyagent.core.todo",
    "bunnyagent.core.todo.store",
    "bunnyagent.core.todo.tools",
    # CLI
    "bunnyagent.cli",
    "bunnyagent.cli.tui",
    "bunnyagent.cli.tui2",
    # Libraries
    "rich",
    "rich.markdown",
    "rich.live",
    "rich.text",
    "rich.console",
    "rich.panel",
    "prompt_toolkit",
    "sqlalchemy",
    "sqlalchemy.sql",
    "sqlalchemy.orm",
    "sqlalchemy.ext.asyncio",
    "aiosqlite",
    "apscheduler",
    "apscheduler.triggers",
    "apscheduler.triggers.cron",
    "apscheduler.triggers.interval",
    "apscheduler.executors",
    "apscheduler.executors.asyncio",
    "apscheduler.jobstores",
    "apscheduler.jobstores.memory",
    "mcp",
    "httpx",
    "httpx_sse",
    "lxml",
    "lxml.etree",
    "ddgs",
    "bcrypt",
    "jose",
    "jose.jwt",
    "jose.backends",
    "jose.backends.cryptography_backend",
    "litellm",
    # Only the critical hidden imports that PyInstaller can't auto-discover.
    # DO NOT use collect_submodules('litellm') — it pulls 500+ modules and makes
    # the frozen binary extremely slow to start (~15s vs ~3s).
    "litellm.litellm_core_utils.tokenizers",
    "litellm.litellm_core_utils.token_counter",
    "tiktoken_ext",
    "tiktoken_ext.openai_public",
    "pydantic",
    "pydantic_settings",
]

# ── Data files: static frontend assets ─────────────────────────
DATAS = []
if STATIC.exists():
    for f in STATIC.rglob("*"):
        if f.is_file():
            rel = f.relative_to(SRC)
            DATAS.append((str(f), str(rel.parent)))

# ── litellm: all data files via collect_data_files (JSON, YAML, etc.) ──
_litellm_datas = collect_data_files('litellm', include_py_files=False)
DATAS.extend(_litellm_datas)
print(f"[spec] Collected {len(_litellm_datas)} litellm data files")

# ── bunnyagent: write VERSION file for fallback version resolution ──
_VERSION_FILE = SRC / "bunnyagent" / "VERSION"
_version = "0.0.0"
_PYPROJECT = PROJECT_ROOT / "pyproject.toml"
if _PYPROJECT.exists():
    for line in _PYPROJECT.read_text().splitlines():
        if line.strip().startswith("version") and "=" in line:
            _version = line.split("=", 1)[1].strip().strip('"').strip("'")
            break
try:
    _VERSION_FILE.write_text(_version)
except Exception:
    pass
DATAS.append((str(_VERSION_FILE), "bunnyagent"))
print(f"[spec] VERSION file: {_version}")


# ── Analysis ───────────────────────────────────────────────────
a = Analysis(
    [str(SRC / "bunnyagent" / "__main__.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=DATAS,
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(SRC / "bunnyagent" / "runtime_hooks.py")],
    excludes=EXCLUDES,
    noarchive=False,
)

# ── PYZ ────────────────────────────────────────────────────────
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ── EXE (scripts only — binaries/datas go in COLLECT for onedir) ──
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="bunnyagent-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# ── COLLECT (onedir: files on disk — no decompression overhead at startup) ──
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    a.zipfiles,
    name="bunnyagent-backend",
)

# ── macOS .app bundle (optional, uncomment when icon is ready) ─
# app = BUNDLE(
#     exe,
#     name="BunnyAgent.app",
#     icon=str(PROJECT_ROOT / "electron" / "build" / "icon.png"),
#     bundle_identifier="com.bunnyagent.app",
#     info_plist={
#         "CFBundleShortVersionString": "0.9.3",
#         "CFBundleVersion": "0.9.3",
#         "CFBundleName": "BunnyAgent",
#         "CFBundleDisplayName": "BunnyAgent",
#     },
# )
