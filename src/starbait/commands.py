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

MAX_COMMAND = 64_000  # characters left after heredoc bodies are removed

# A backslash (sh) or a space and backtick (PowerShell) at the end of a line continues the command.
# The join is remembered as a NUL, which no real command contains, because a comment ends there.
_JOIN = "\0"
_CONTINUED = re.compile(r"(?<!\\)((?:\\\\)*)\\\r?\n|(?<=[ \t])`\r?\n")
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*\\?(['\"]?)([A-Za-z_][\w.-]*)\1")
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


def _join_lines(command: str) -> str:
    """Join continued lines, so `git clone \\` and the address on the next line stay together."""

    def join(match: re.Match[str]) -> str:
        if match[1] is None:
            start = command.rfind("\n", 0, match.start()) + 1
            if command.count("`", start, match.start()) % 2:
                return match[0]  # this backtick closes a command substitution
        return (match[1] or "") + _JOIN

    return _CONTINUED.sub(join, command)


def _drop_heredocs(command: str) -> str:
    """Remove heredoc bodies, which are usually file contents, unless a shell reads them."""
    lines = command.split("\n")
    ends = [line.rpartition(_JOIN)[2].strip() for line in lines]
    last = {text: i for i, text in enumerate(ends)}
    kept = []
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        tags = [m[2] for m in _HEREDOC.finditer(line)]
        if tags and not set(re.findall(r"[\w.-]+", line)) & (_SHELLS | {"ssh"}):
            line = _HEREDOC.sub("", line)
            for tag in tags:
                if last.get(tag, -1) >= i:  # an unfinished heredoc hides nothing
                    while ends[i] != tag:
                        i += 1
                    i += 1
        kept.append(line)
    return "\n".join(kept)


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
        if _JOIN in token:
            before, _, after = token.rpartition(_JOIN)
            if comment or before.startswith("#") or any(t[0] == "#" for t in segments[-1] if t):
                comment = False
                segments.append([])
                token = after
            token = token.replace(_JOIN, "")
            if not token:
                continue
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


def scan(command: str) -> tuple[list[str], bool]:
    """Return owner/repo names in order, and whether the command was too long to read fully."""
    command = _drop_heredocs(_join_lines(command.replace(_JOIN, "")))
    unique: dict[str, str] = {}
    for name in _extract(command[:MAX_COMMAND], 0):
        unique.setdefault(name.lower(), name)
    return list(unique.values()), len(command) > MAX_COMMAND


def extract_repos(command: str) -> list[str]:
    """Return owner/repo names in order, without duplicates."""
    return scan(command)[0]


def _extract(command: str, depth: int) -> list[str]:
    if depth > 3:
        return []
    found: list[str] = []
    for tokens in _segments(command):
        for token in tokens:
            for match in _SUBSHELL.finditer(token):
                found += _extract(match[1] or match[2] or "", depth + 1)
        program, args = _program(tokens)
        if program in _SHELLS:
            for arg in args:
                if " " in arg:
                    found += _extract(arg, depth + 1)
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
    return found
