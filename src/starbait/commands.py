"""Find the GitHub repositories a shell command is about to fetch code from.

This is a best-effort reader for ordinary agent commands, not a sandbox: a command that
deliberately hides its target (variables, base64, a script on disk) will get past it.
"""

from __future__ import annotations

import re
import shlex

_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_URL = re.compile(
    rf"(?<![\w.-])(?:www\.|raw\.|codeload\.|ssh\.)?github(?:usercontent)?\.com"
    rf"(?::\d+)?[:/]+({_OWNER})/({_REPO})",
    re.IGNORECASE,
)
_PAGES = re.compile(rf"(?<![\w.-])({_OWNER})\.github\.io/({_REPO})", re.IGNORECASE)
_SHORT = re.compile(rf"(?:github:|gh:)?({_OWNER})/({_REPO})(?:[@#].*)?", re.IGNORECASE)
_PREFIXED = re.compile(rf"(?:github:|gh:)({_OWNER})/({_REPO})", re.IGNORECASE)

_NOT_OWNERS = {
    "about", "apps", "collections", "customer-stories", "enterprise", "features", "login",
    "marketplace", "notifications", "orgs", "search", "security", "settings", "site", "sponsors",
    "topics", "trending", "users",
}  # fmt: skip

_SHELLS = {"bash", "sh", "zsh", "dash", "fish", "eval", "pwsh", "powershell"}
_WRAPPERS = {
    "sudo", "doas", "env", "time", "timeout", "nohup", "nice", "command", "exec", "builtin",
    "xargs", "then", "do", "else", "if", "elif", "while", "until", "!", "{",
}  # fmt: skip
_ANY_URL = {
    "uv", "uvx", "pip", "pip3", "pipx", "poetry", "pdm", "rye", "conda", "mamba", "cargo", "go",
    "gem", "bundle", "deno", "npm", "npx", "pnpm", "pnpx", "yarn", "bun", "bunx",
    "curl", "wget", "aria2c", "irm", "iwr", "invoke-restmethod", "invoke-webrequest",
    "degit", "tiged", "claude", "gemini", "codex", "code", "nix", "docker", "podman",
}  # fmt: skip
_NODE_RUNNERS = {"npx", "pnpx", "bunx"}
_NODE_MANAGERS = {"npm", "pnpm", "yarn", "bun"}
_NODE_INSTALLS = {"install", "i", "add", "dlx", "exec", "x", "create", "ci"}

_HEREDOC = re.compile(r"^(?P<head>.*?)<<-?\s*(['\"]?)(?P<tag>\w+)\2(?P<rest>[^\n]*)$", re.MULTILINE)
_SUBSHELL = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def _clean(owner: str, repo: str) -> str | None:
    repo = re.sub(r"\.git$", "", repo).rstrip(".")
    if owner.lower() in _NOT_OWNERS or not repo or repo in {".", ".."}:
        return None
    return f"{owner}/{repo}"


def _from_urls(tokens: list[str]) -> list[str]:
    out = []
    for token in tokens:
        for pattern in (_URL, _PAGES, _PREFIXED):
            if pattern is _PREFIXED:
                match = pattern.match(token)
                matches = [match] if match else []
            else:
                matches = list(pattern.finditer(token))
            for m in matches:
                name = _clean(m[1], m[2])
                if name:
                    out.append(name)
    return out


def _short(token: str) -> list[str]:
    match = _SHORT.fullmatch(token)
    name = _clean(match[1], match[2]) if match else None
    return [name] if name else []


def _positional(tokens: list[str]) -> list[str]:
    return [t for t in tokens if not t.startswith("-")]


def _drop_heredocs(command: str) -> str:
    """Remove heredoc bodies, which are usually file contents, unless a shell reads them."""
    while True:
        for match in _HEREDOC.finditer(command):
            words = set(re.findall(r"[\w.-]+", match["head"] + match["rest"]))
            if words & (_SHELLS | {"ssh"}):
                continue
            end = re.compile(rf"^\s*{re.escape(match['tag'])}\s*$", re.MULTILINE).search(
                command, match.end()
            )
            stop = end.end() if end else len(command)
            command = command[: match.start()] + match["head"] + match["rest"] + command[stop:]
            break
        else:
            return command


def _segments(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: fall back to plain words
        tokens = re.sub(r"([;&|()\n])", r" \1 ", command).replace("\n", " ; ").split(" ")
        tokens = [t.strip("'\"") for t in tokens if t]
    segments: list[list[str]] = [[]]
    comment = False
    for token in tokens:
        if token and set(token) <= set(";&|()\n"):
            comment = comment and "\n" not in token
            segments.append([])
        elif comment or (token.startswith("#") and not segments[-1]):
            comment = True
        else:
            segments[-1].append(token)
    return [s for s in segments if s]


def _program(tokens: list[str]) -> tuple[str, list[str]]:
    """Strip wrappers, assignments and wrapper options in front of the real program."""
    wrapped = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        base = re.split(r"[\\/]", token)[-1].lower()
        base = re.sub(r"\.(?:exe|cmd)$", "", base)
        if re.match(r"^[A-Za-z_]\w*=", token):
            i += 1
        elif base in _WRAPPERS:
            wrapped = True
            i += 1
        elif wrapped and (token.startswith("-") or re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", token)):
            i += 1
        else:
            return base, tokens[i + 1 :]
    return "", []


def _git(args: list[str]) -> list[str]:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in {"-C", "-c", "--git-dir", "--work-tree", "--namespace"} else 1
    if i >= len(args):
        return []
    sub, rest = args[i], args[i + 1 :]
    if sub in {"clone", "fetch", "pull"} or (
        sub in {"submodule", "remote", "subtree"} and "add" in rest
    ):
        return _from_urls(rest)
    return []


def _gh(args: list[str]) -> list[str]:
    words = _positional(args)
    if words[:2] in (["repo", "clone"], ["repo", "fork"], ["extension", "install"]):
        return [n for t in words[2:3] for n in (_from_urls([t]) or _short(t))]
    if words[:2] == ["release", "download"]:
        for i, token in enumerate(args):
            value = None
            if token in {"-R", "--repo"} and i + 1 < len(args):
                value = args[i + 1]
            elif token.startswith("--repo="):
                value = token[7:]
            if value:
                return _from_urls([value]) or _short(value)
    return []


def _node(program: str, args: list[str]) -> list[str]:
    """npm-style tools accept a bare owner/repo as shorthand for GitHub."""
    words = _positional(args)
    if program in _NODE_MANAGERS:
        if not words or words[0] not in _NODE_INSTALLS:
            return []
        candidates = words[1:]
    else:
        candidates = words[:1]
    if "skills" in words and "add" in words:  # npx skills add owner/repo
        candidates = words[words.index("add") + 1 :][:1]
    return [n for t in candidates for n in _short(t)]


def extract_repos(command: str, _depth: int = 0) -> list[str]:
    """Return owner/repo names in order, without duplicates."""
    if _depth > 3:
        return []
    found: list[str] = []
    for tokens in _segments(_drop_heredocs(command) if _depth == 0 else command):
        for token in tokens:
            for match in _SUBSHELL.finditer(token):
                found += extract_repos(match[1] or match[2] or "", _depth + 1)
        program, args = _program(tokens)
        if program in _SHELLS:
            for arg in args:
                if " " in arg:
                    found += extract_repos(arg, _depth + 1)
        elif program == "git":
            found += _git(args)
        elif program == "gh":
            found += _gh(args)
        elif program in _ANY_URL or re.fullmatch(r"python[\d.]*|py", program):
            if program in _NODE_RUNNERS | _NODE_MANAGERS:
                found += _node(program, args)
            elif program == "claude" and {"marketplace", "add"} <= set(args):
                found += [n for t in args[-1:] for n in _short(t)]
            found += _from_urls(args)
    unique: dict[str, str] = {}
    for name in found:
        unique.setdefault(name.lower(), name)
    return list(unique.values())
