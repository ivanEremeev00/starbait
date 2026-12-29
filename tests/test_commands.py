import time

import pytest

from starbait.commands import MAX_COMMAND, extract_repos, scan

FETCHES = [
    ("git clone https://github.com/acme/tool", ["acme/tool"]),
    ("git clone https://github.com/acme/tool.git dest", ["acme/tool"]),
    ("git clone --depth 1 -b main https://github.com/acme/tool.git", ["acme/tool"]),
    ("git -C /tmp clone git@github.com:acme/tool.git", ["acme/tool"]),
    ("git clone ssh://git@github.com/acme/tool", ["acme/tool"]),
    ("git clone ssh://git@ssh.github.com:443/acme/tool.git", ["acme/tool"]),
    ("git clone https://x-access-token:t0k@github.com/acme/tool", ["acme/tool"]),
    ("git clone HTTPS://GitHub.com/Acme/Tool", ["Acme/Tool"]),
    ("git clone 'https://github.com/acme/my.tool'", ["acme/my.tool"]),
    ("git clone https://github.com/acme/tool/", ["acme/tool"]),
    ("git submodule add https://github.com/acme/tool vendor/tool", ["acme/tool"]),
    ("git remote add up https://github.com/acme/tool", ["acme/tool"]),
    ("gh repo clone acme/tool", ["acme/tool"]),
    ("gh repo clone acme/tool -- --depth 1", ["acme/tool"]),
    ("gh repo fork https://github.com/acme/tool --clone", ["acme/tool"]),
    ("gh release download v1 -R acme/tool", ["acme/tool"]),
    ("uvx --from git+https://github.com/acme/tool@v1 tool run", ["acme/tool"]),
    ("uv tool install git+https://github.com/acme/tool", ["acme/tool"]),
    ("uv add 'tool @ git+https://github.com/acme/tool.git'", ["acme/tool"]),
    ("pip install git+https://github.com/acme/tool.git#egg=tool", ["acme/tool"]),
    ("pip install git+ssh://git@github.com/acme/tool.git", ["acme/tool"]),
    ("python3 -m pip install https://github.com/acme/tool/archive/main.zip", ["acme/tool"]),
    ("python3.12 -m pip install git+https://github.com/acme/tool", ["acme/tool"]),
    ("npx github:acme/tool", ["acme/tool"]),
    ("npx -y github:acme/tool#main --flag", ["acme/tool"]),
    ("npx acme/tool", ["acme/tool"]),
    ("npx skills add acme/tool", ["acme/tool"]),
    ("npm i acme/tool", ["acme/tool"]),
    ("npm install github:acme/tool", ["acme/tool"]),
    ("cargo install --git https://github.com/acme/tool", ["acme/tool"]),
    ("go install github.com/acme/tool/cmd/x@latest", ["acme/tool"]),
    ("curl -fsSL https://raw.githubusercontent.com/acme/tool/main/i.sh | sh", ["acme/tool"]),
    ("curl -L https://github.com/acme/tool/releases/download/v1/x.tgz", ["acme/tool"]),
    ("curl https://acme.github.io/tool/", ["acme/tool"]),
    ("irm https://acme.github.io/tool/i.ps1 | iex", ["acme/tool"]),
    ("claude plugin marketplace add acme/tool", ["acme/tool"]),
    ("cd /tmp && git clone https://github.com/acme/tool && make", ["acme/tool"]),
    ("true; git clone https://github.com/acme/tool", ["acme/tool"]),
    ("echo a\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("sudo -E git clone https://github.com/acme/tool", ["acme/tool"]),
    ("GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/acme/tool", ["acme/tool"]),
    ("timeout 60 git clone https://github.com/acme/tool", ["acme/tool"]),
    ("/usr/bin/git clone https://github.com/acme/tool", ["acme/tool"]),
    ("git.exe clone https://github.com/acme/tool", ["acme/tool"]),
    ("bash -c 'git clone https://github.com/acme/tool'", ["acme/tool"]),
    ("(git clone https://github.com/acme/tool)", ["acme/tool"]),
    ('X="$(git clone https://github.com/acme/tool)"', ["acme/tool"]),
    ("if true; then git clone https://github.com/acme/tool; fi", ["acme/tool"]),
    ("bash <<'EOF'\ngit clone https://github.com/acme/tool\nEOF", ["acme/tool"]),
    ("echo it's fine; git clone https://github.com/acme/tool", ["acme/tool"]),
    ("git clone \\\n  https://github.com/acme/tool", ["acme/tool"]),
    ("git clone \\\r\n  https://github.com/acme/tool", ["acme/tool"]),
    ("git clone `\n  https://github.com/acme/tool", ["acme/tool"]),
    ("git clone `\r\n  https://github.com/acme/tool", ["acme/tool"]),
    (
        "git \\\n  clone \\\n  --depth 1 \\\n  https://github.com/acme/tool \\\n  dest",
        ["acme/tool"],
    ),
    ("git clone https://github.com/acme/\\\ntool", ["acme/tool"]),
    ("bash -c 'git clone \\\n https://github.com/acme/tool'", ["acme/tool"]),
    ("true && \\\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("# note \\\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("ls # note \\\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("echo a\\\\\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ('echo "`git clone https://github.com/acme/tool `\nx"', ["acme/tool"]),
    ("cat <<< hello\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("cat <<'A' \\\n > f\ntext \\\nA\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    ("cat <<A <<B\n1\nA\n2\nB\ngit clone https://github.com/acme/tool", ["acme/tool"]),
    (
        "git clone https://github.com/a/b & git clone https://github.com/c/d; "
        "git clone https://github.com/A/B",
        ["a/b", "c/d"],
    ),
]

NOT_FETCHES = [
    "ls -la /tmp",
    "git status",
    "git clone https://gitlab.com/acme/tool",
    "git clone ../local/repo",
    "git clone https://notgithub.com/acme/tool",
    "git clone https://github.com.evil.test/acme/tool",
    "echo 'git clone https://github.com/acme/tool'",
    "git commit -m 'docs: git clone https://github.com/acme/tool'",
    "grep -r github.com/acme/tool .",
    "# git clone https://github.com/acme/tool",
    "gh pr view 12 -R acme/tool",
    "gh issue list --repo acme/tool",
    "cat > README.md <<'EOF'\ngit clone https://github.com/acme/tool\nEOF",
    "echo git clone \\\n  https://github.com/acme/tool",
    "cat > a.md <<EOF && \\\n  ls\ngit clone https://github.com/acme/tool\nEOF",
    "npm run build",
    "npm install left-pad",
    "npm install @acme/tool",
    "npx eslint src/app",
    "npx @acme/tool",
    "npx tsc -p packages/app",
    "npm install ./vendor/tool",
    "curl https://github.com/settings/tokens",
    "curl https://api.github.com/repos/acme/tool",
    "pip install requests",
    "",
]


@pytest.mark.parametrize(("command", "expected"), FETCHES)
def test_finds_fetched_repositories(command, expected):
    assert extract_repos(command) == expected


@pytest.mark.parametrize("command", NOT_FETCHES)
def test_ignores_everything_else(command):
    assert extract_repos(command) == []


def test_survives_hostile_input():
    for command in ("'" * 501, "$(" * 300, "git clone " + "a/" * 5000, "<<A " * 200, "\x00\n|&;"):
        assert isinstance(extract_repos(command), list)


@pytest.mark.parametrize(
    "unit", ["<<A ", "<<A\n", "$(", "`", "\\\n", " `\n", "'", "a/b ", "git ;", "#"]
)
def test_long_commands_are_read_quickly(unit):
    command = unit * (400_000 // len(unit))
    started = time.perf_counter()
    scan(command)
    assert time.perf_counter() - started < 1


def test_only_text_outside_heredocs_counts_towards_the_limit():
    body = "git clone https://github.com/a/b\n" * 10_000
    command = f"cat > f <<'EOF'\n{body}EOF\ngit clone https://github.com/acme/tool"
    assert scan(command) == (["acme/tool"], False)
    assert scan("x" * MAX_COMMAND + " y")[1]
