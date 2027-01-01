"""
No-send guard: fail if any code path that could send an email appears.

Why: the `gmail.compose` OAuth scope also allows sending, so the guarantee
"nothing is ever sent automatically" rests on our code alone.

Static analysis only: no network, no credentials, no third-party package.

Tests:
  1. The detector catches planted violations (a check never seen failing
     proves nothing) and accepts the legitimate draft call
  2. No sending code anywhere in the repository
  3. The Gmail draft call is still there (the scan looks at the right code)

Limit: this catches mistakes and regressions, not deliberately hidden code.
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "env", "build", "dist"}

# Methods that send: Gmail `.send()`, smtplib `.sendmail()` / `.send_message()`
SEND_METHODS = {"send", "sendmail", "send_message"}
MAIL_MODULES = {"smtplib", "aiosmtplib"}

# Text patterns, for Python strings and for JS/TS source
SEND_TEXT = re.compile(
    r"(?:messages|drafts)/send\b"                            # REST endpoints
    r"|auth/gmail\.(?:send|modify)\b|https://mail\.google\.com/"  # wider scopes
)
SEND_TOOL_NAME = re.compile(r"(?:gmail_)?send(?:_(?:message|e?mail|draft))?")
SEND_JS = re.compile(
    r"\b(?:messages|drafts)(?:\(\))?\.send\s*\(|\bsendMail\s*\(|\bnodemailer\b"
)


def find_in_python(source: str) -> list[tuple[int, str]]:
    """Return (line, reason) for every construct able to send an email."""
    hits = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr in SEND_METHODS:
            hits.append((node.lineno, f"method .{node.attr}"))
        elif isinstance(node, ast.Import):
            hits += [(node.lineno, f"import {a.name}") for a in node.names
                     if a.name.split(".")[0] in MAIL_MODULES]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in MAIL_MODULES:
                hits.append((node.lineno, f"import from {node.module}"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Exact tool/method names, e.g. getattr(x, "send"), call_tool("send_email")
            if SEND_TEXT.search(node.value) or SEND_TOOL_NAME.fullmatch(node.value):
                hits.append((node.lineno, f"string {node.value[:60]!r}"))
    return hits


def find_in_js(source: str) -> list[tuple[int, str]]:
    """Same check for JavaScript / TypeScript, on text patterns."""
    return [
        (source.count("\n", 0, m.start()) + 1, f"text {m.group()!r}")
        for pattern in (SEND_TEXT, SEND_JS)
        for m in pattern.finditer(source)
    ]


def source_files() -> list[Path]:
    """Every source file except this one (it contains planted violations)."""
    return sorted(
        p for p in ROOT.rglob("*")
        if p.suffix in {".py", ".js", ".ts", ".html"}
        and p != Path(__file__).resolve()
        and not any(part in SKIP_DIRS or part.startswith(".")
                    for part in p.relative_to(ROOT).parts)
    )


def find_violations() -> list[str]:
    """Scan the repository; an empty list means nothing can send an email."""
    violations = []
    for path in source_files():
        source = path.read_text(encoding="utf-8-sig")
        find = find_in_python if path.suffix == ".py" else find_in_js
        violations += [f"{path.relative_to(ROOT).as_posix()}:{line}: {reason}"
                       for line, reason in find(source)]
    return violations


def test_detector_catches_planted_violations():
    """Each planted violation is caught; the legitimate call is not."""
    bad_python = [
        'service.users().messages().send(userId="me", body=b).execute()',
        'service.users().drafts().send(userId="me", body=b).execute()',
        'd = service.users().drafts()\nd.send(userId="me", body=b)',
        'getattr(service.users().drafts(), "send")(userId="me")',
        'session.call_tool("send_email", {})',
        'import smtplib',
        'from smtplib import SMTP',
        'requests.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send")',
        'SCOPES = ["https://www.googleapis.com/auth/gmail.send"]',
        'SCOPES = ["https://mail.google.com/"]',
    ]
    bad_js = [
        'gmail.users.messages.send({userId: "me"})',
        'gmail.users.drafts.send({userId: "me"})',
        'transporter.sendMail(msg)',
        'fetch("/gmail/v1/users/me/drafts/send")',
    ]
    for code in bad_python:
        assert find_in_python(code), f"Not caught: {code}"
    for code in bad_js:
        assert find_in_js(code), f"Not caught: {code}"

    good = ('service.users().drafts().create(userId="me", body=b).execute()\n'
            'S = ["https://www.googleapis.com/auth/gmail.compose"]')
    assert not find_in_python(good), find_in_python(good)
    assert not find_in_js("socket.send(data)")
    print(f"✓ detector: {len(bad_python) + len(bad_js)} planted violations caught")


def test_no_sending_code():
    """Nothing in the repository can send an email."""
    violations = find_violations()
    assert not violations, "Sending code found:\n  " + "\n  ".join(violations)
    print(f"✓ no sending code in {len(source_files())} source files")


def test_draft_call_is_scanned():
    """The scan covers the module that creates the Gmail draft."""
    path = ROOT / "tools" / "mcp_clients.py"
    assert path in source_files(), f"{path} is not scanned"
    assert ".drafts().create(" in path.read_text(encoding="utf-8-sig")
    print("✓ drafts().create() found in a scanned file")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    test_detector_catches_planted_violations()
    test_no_sending_code()
    test_draft_call_is_scanned()
    print("\n✓ All no-send tests passed")
