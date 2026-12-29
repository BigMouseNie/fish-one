"""Pack the shared chat UI into a signed Android WebView app on Windows."""

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import win32crypt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID


def signer(folder, create=False):
    path = folder / "android-signing.dpapi"
    if path.exists():
        raw = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)[1]
        key, cert, _ = pkcs12.load_key_and_certificates(raw, None)
        return key, cert
    if not create:
        raise SystemExit("No signing key. For a NEW app only, run build.bat init")
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "FishOne Android")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=11000))
        .sign(key, hashes.SHA256())
    )
    raw = pkcs12.serialize_key_and_certificates(
        b"fishone", key, cert, None, serialization.NoEncryption()
    )
    with path.open("xb") as stream:
        stream.write(
            win32crypt.CryptProtectData(raw, "FishOne Android", None, None, None, 1)
        )
    return key, cert


def toolchain(sdk):
    # Preserve the original portable toolchain. Fresh installs can use Android Studio.
    tools = sdk / "android-15"
    jar = sdk / "android-35/android.jar"
    jvm = sdk / "java/jdk4py/java-runtime/bin/java.exe"
    if not tools.exists():
        home = Path(
            os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", ""))
        )
        tools = home / "build-tools/35.0.0"
        jar = home / "platforms/android-35/android.jar"
    if not jvm.exists():
        jvm = Path(os.environ.get("JAVA_HOME", "")) / "bin/java.exe"
    for path in [
        tools / "aapt.exe",
        tools / "lib/d8.jar",
        tools / "lib/apksigner.jar",
        jar,
        jvm,
    ]:
        if not path.is_file():
            raise SystemExit(f"Missing {path}. See README.md")
    sdk.mkdir(parents=True, exist_ok=True)
    ecj = sdk / "ecj.jar"
    url = (
        "https://repo.maven.apache.org/maven2/org/eclipse/jdt/ecj/3.38.0/ecj-3.38.0.jar"
    )
    if ecj.exists():
        data = ecj.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
    if (
        hashlib.sha256(data).hexdigest()
        != "97c566b120009c203a2fc8b291f4a9adbc171cf1ccb70f06f6b4e1828c00ce8e"
    ):
        raise SystemExit("Unexpected ECJ 3.38.0 checksum")
    if not ecj.exists():
        ecj.write_bytes(data)
    return tools, jar, jvm


def build(sdk):
    src = Path(__file__).resolve().parent
    root = src.parent
    dest = root / ".local/android"
    dest.mkdir(parents=True, exist_ok=True)
    tools, jar, jvm = toolchain(sdk)
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        work = Path(folder)

        def run(*args, env=None):
            subprocess.run(args, cwd=work, check=True, env=env)

        for d in ["assets", "classes", "res/drawable"]:
            (work / d).mkdir(parents=True)
        host = (
            (root / ".local/cloud-host").read_text(encoding="utf-8-sig").strip().lower()
        )
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host):
            raise ValueError("Expected a hostname or IPv4 address in .local/cloud-host")
        source = (src / "Main.java").read_text("utf8")
        (work / "Main.java").write_text(
            source.replace("__CHAT_ORIGIN__", f"https://{host}/one/"), "utf8"
        )
        import base64

        photo = src / "avatar.jpg"
        if photo.exists():
            mime = "jpeg"
            avatar = photo.read_bytes()
            shutil.copyfile(photo, work / "res/drawable/avatar.jpg")
        else:
            mime = "svg+xml"
            avatar = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="13" fill="#416de7"/><path fill="white" d="M6 15L15 21Q29 7 42 24Q29 41 15 27L6 33Z"/><circle cx="32" cy="22" r="2" fill="#416de7"/></svg>'
            shutil.copyfile(
                src / "default-avatar.xml", work / "res/drawable/avatar.xml"
            )
        html = (
            (src / "chat.html")
            .read_text("utf8")
            .replace(
                "image/jpeg;base64,AVATAR",
                "image/" + mime + ";base64," + base64.b64encode(avatar).decode(),
            )
        )
        manifest = (src / "AndroidManifest.xml").read_text("utf8")
        (work / "AndroidManifest.xml").write_text(manifest, "utf8")
        policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; form-action 'none'; base-uri 'none'; frame-src 'self'"
        html = html.replace(
            "<title>",
            f'<meta http-equiv="Content-Security-Policy" content="{policy}"><title>',
            1,
        )
        html = html.replace("/*NAV*/", (src / "ui.js").read_text("utf8")).replace(
            "/*STYLE*/", (src / "ui.css").read_text("utf8")
        )
        views = work / "assets/views"
        views.mkdir()
        shutil.copyfile(src / "bridge.js", views / "bridge.js")
        for name in ("tide", "recall"):
            plugin = src.parent / ".local" / name / ("astrbot_plugin_fish_" + name)
            shutil.copytree(plugin / "views" / name, views / name)
            shutil.copyfile(plugin / "LICENSE", views / name / "LICENSE.txt")
            # Only adjust the APK copy. Preserve focus feedback for keyboard users.
            if name == "tide":
                # Reuse the same line icons in the chat status sheet.
                tide = (views / name / "tide.js").read_text("utf8")
                icons = dict(
                    re.findall(
                        r'^  (joy|stress|social|attachment|curiosity|reflection|duty|intimacy): "([^"]+)"',
                        tide,
                        re.M,
                    )
                )
                if len(icons) != 8:
                    raise ValueError("Check Tide dimension icons")
                html = html.replace("/*TIDE_ICONS*/", json.dumps(icons))
                style = """
                #lagoon, #lagoon * { -webkit-tap-highlight-color:transparent; }
                #lagoon button:is(:active,:hover,:focus:not(:focus-visible)) {
                    background:transparent; box-shadow:none;
                }
                #lagoon button:focus:not(:focus-visible) { outline:none; }
                """
            else:
                script = views / name / "recall.js"
                content = script.read_text("utf8")
                marker = '["ready", "独立运行"]'
                if marker not in content:
                    raise ValueError("Check upstream recall status rendering")
                content = content.replace(marker, '["ready", ""]').replace(
                    'states.get(data.state) || "状态待核"',
                    'states.get(data.state) ?? "状态待核"',
                )
                hooks = {
                    "const selected = recent.filter(": "const selected = filteredRecent().filter(",
                    '  drawRows();\n  $("view").hidden = false;': '  setupMetrics();\n  drawRows();\n  $("view").hidden = false;',
                }
                for old, new in hooks.items():
                    if content.count(old) != 1:
                        raise ValueError("Check upstream recall metrics")
                    content = content.replace(old, new)
                content += "\n" + (src / "recall-metrics.js").read_text("utf8")
                script.write_text(content, "utf8")
                style = "#mode:empty { display:none!important }"
            style += (src / "views.css").read_text("utf8")
            # A hidden iframe still sees document.hidden == false.
            script = views / name / (name + ".js")
            content = script.read_text("utf8")
            guard = (
                "if (busy || document.hidden) return;"
                if name == "tide"
                else "if (document.hidden) return;"
            )
            if content.count(guard) != 1:
                raise ValueError("Check upstream refresh guard for " + name)
            content = content.replace(
                guard,
                guard.replace(
                    "document.hidden", "document.hidden || !window.pluginActive()"
                ),
            )
            content = content.replace("稍后点击刷新", "稍后下拉刷新")
            script.write_text(content, "utf8")
            page = views / name / "index.html"
            rules = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'none'; object-src 'none'; form-action 'none'"
            bridge = f'<meta http-equiv="Content-Security-Policy" content="{rules}"><script src="../bridge.js"></script>'
            page.write_text(
                page.read_text("utf8")
                .replace("<title>", bridge + "<title>")
                .replace("</head>", f"<style>{style}</style></head>"),
                "utf8",
            )
        (work / "assets/room.html").write_text(html, "utf8")
        run(
            tools / "aapt.exe",
            "package",
            "-A",
            "assets",
            "-f",
            "-M",
            work / "AndroidManifest.xml",
            "-S",
            "res",
            "-I",
            jar,
            "-F",
            "raw.apk",
        )
        run(
            jvm,
            "-jar",
            sdk / "ecj.jar",
            "-proc:none",
            "-encoding",
            "UTF-8",
            "-1.8",
            "-bootclasspath",
            str(jar) + os.pathsep + str(tools / "core-lambda-stubs.jar"),
            "-d",
            "classes",
            work / "Main.java",
            src / "InboxState.java",
        )
        run(
            jvm,
            "-cp",
            tools / "lib/d8.jar",
            "com.android.tools.r8.D8",
            "--min-api",
            "26",
            "--lib",
            jar,
            *list((work / "classes").rglob("*.class")),
        )
        with zipfile.ZipFile(work / "raw.apk", "a", zipfile.ZIP_DEFLATED) as apk:
            apk.write(work / "classes.dex", "classes.dex")
        run(tools / "zipalign.exe", "-f", "4", "raw.apk", "aligned.apk")
        sign = [jvm, "-jar", tools / "lib/apksigner.jar"]
        key, cert = signer(dest, create=sys.argv[2:] == ["init"])
        password = secrets.token_urlsafe(36)
        (work / "sign.p12").write_bytes(
            pkcs12.serialize_key_and_certificates(
                b"fishone",
                key,
                cert,
                None,
                serialization.BestAvailableEncryption(password.encode()),
            )
        )
        run(
            *sign,
            "sign",
            "--ks",
            "sign.p12",
            "--ks-type",
            "PKCS12",
            "--ks-pass",
            "env:FISHONE_SIGN",
            "--out",
            "client.apk",
            "aligned.apk",
            env={**os.environ, "FISHONE_SIGN": password},
        )
        run(*sign, "verify", "--verbose", "client.apk")
        shutil.copyfile(
            work / "client.apk",
            root / "大肥鱼.apk",
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
