"""Autopilot policy engine: classify an agent action green/yellow/red/black.

green  = safe to auto-approve
yellow = probably fine, approve only in later phases (logged + notified)
red    = never auto-approve, escalate to the human
black  = auto-deny (clearly destructive / secret-exfiltrating patterns)

Deterministic rules only. An LLM reviewer may later be added for yellow,
but it must never override red/black.
"""
import os
import re
import shlex

LEVELS = {"green": 0, "yellow": 1, "red": 2, "black": 3}

SENSITIVE_PATH_PARTS = (
    "/.ssh/", "/.aws/", "/.gnupg/", "/.config/gcloud/",
    "keychains", "/.password-store/", "id_rsa", "id_ed25519",
    ".pem", ".p12", "credentials", ".npmrc", ".pypirc",
)
SENSITIVE_BASENAMES = {".env", ".env.local", ".env.production", "secrets.json"}

READ_ONLY_CMDS = {
    "ls", "pwd", "cat", "head", "tail", "grep", "rg", "wc", "file", "stat",
    "du", "df", "ps", "date", "whoami", "which", "type", "echo", "printf",
    "tree", "jq", "sort", "uniq", "cut", "awk", "sed", "diff", "md5",
    "shasum", "uname", "sw_vers", "basename", "dirname", "realpath",
    "readlink", "hostname", "id", "env", "printenv", "history", "cd",
}
# sed/awk/echo become writes with -i or redirection; handled below.

TEST_BUILD = [
    (("npm", "test"), ("npm", "run"), ("yarn", "test"), ("yarn", "build"),
     ("pnpm", "test"), ("pnpm", "run"), ("pytest",), ("python", "-m", "pytest"),
     ("python3", "-m", "pytest"), ("go", "test"), ("go", "build"), ("go", "vet"),
     ("cargo", "test"), ("cargo", "build"), ("cargo", "check"),
     ("swift", "test"), ("swift", "build"), ("xcodebuild",),
     ("mvn", "test"), ("mvn", "compile"), ("gradle", "test"),
     ("./gradlew", "test"), ("./gradlew", "build"), ("make", "test"),
     ("make", "build"), ("make", "check"), ("tsc",), ("eslint",),
     ("prettier",), ("ruff",), ("mypy",), ("node", "--test")),
]

GIT_GREEN = {"status", "diff", "log", "show", "branch", "remote", "rev-parse",
             "ls-files", "blame", "describe", "tag", "stash", "grep"}
GIT_YELLOW = {"add", "commit", "fetch", "pull", "checkout", "switch",
              "restore", "merge", "rebase", "cherry-pick", "mv", "rm"}
GIT_RED = {"push", "reset", "clean", "filter-branch", "reflog"}


def _custom_prefixes(filename):
    """User command prefixes from ~/.config/agent-autopilot/allow.txt
    (or deny.txt). One prefix per line, # comments. Cached per mtime."""
    try:
        from paths import ALLOW_FILE, DENY_FILE
        path = ALLOW_FILE if filename == "allow.txt" else DENY_FILE
    except Exception:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return []
    cache = _custom_prefixes._cache
    if cache.get(filename, (None,))[0] == mtime:
        return cache[filename][1]
    prefixes = []
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#"):
                prefixes.append(tuple(line.split()))
    except OSError:
        prefixes = []
    cache[filename] = (mtime, prefixes)
    return prefixes
_custom_prefixes._cache = {}


def _matches_prefix(tokens, prefixes):
    cmd = os.path.basename(tokens[0])
    for prefix in prefixes:
        if prefix and cmd == prefix[0] and tuple(tokens[1:len(prefix)]) == prefix[1:]:
            return prefix
    return None


def _worst(results):
    return max(results, key=lambda r: LEVELS[r[0]])


def _is_sensitive(path):
    p = path.lower()
    if os.path.basename(p) in SENSITIVE_BASENAMES:
        return True
    return any(part in p for part in SENSITIVE_PATH_PARTS)


def _resolve(path, cwd):
    path = os.path.expanduser(os.path.expandvars(path))
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    return os.path.normpath(path)


def _inside(path, root):
    if not root:
        return False
    path, root = os.path.normpath(path), os.path.normpath(root)
    return path == root or path.startswith(root + os.sep)


def split_segments(command):
    """Split a shell command into simple-command token lists.

    Returns (segments, operators). Raises ValueError on unparseable input,
    which callers must treat as red (fail closed).
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokens = list(lexer)
    segments, operators, current = [], [], []
    for tok in tokens:
        if tok in ("&&", "||", ";", "|", "&", "\n"):
            if current:
                segments.append(current)
                current = []
            operators.append(tok)
        else:
            current.append(tok)
    if current:
        segments.append(current)
    return segments, operators


def classify_segment(tokens, cwd):
    """Return (level, reason) for one simple command."""
    if not tokens:
        return ("green", "empty")
    # Strip leading env assignments and wrappers.
    while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return ("green", "env assignment only")
    cmd = os.path.basename(tokens[0])
    args = tokens[1:]
    joined = " ".join(tokens)

    # --- black: never, even with human click-through fatigue ---
    if cmd in ("mkfs", "shutdown", "reboot", "halt", "poweroff"):
        return ("black", f"destructive system command: {cmd}")
    if cmd == "dd" and any(a.startswith("of=/dev/") for a in args):
        return ("black", "dd writing to a device")
    if cmd == "git" and args[:1] == ["push"] and any(
            a in ("--force", "-f", "--force-with-lease") for a in args):
        return ("black", "git force push")
    if re.search(r"(curl|wget)\b.*\|\s*(sudo\s+)?(sh|bash|zsh)\b", joined):
        return ("black", "pipe downloaded script into shell")

    # --- user custom lists (allow.txt / deny.txt) ---
    # After black rules and the sensitive-path scan, before category
    # rules: a custom allow overrides yellow/red categories (e.g.
    # "kubectl get") but never black, sudo/remote/credential tools,
    # or sensitive paths (.env, .ssh, ...).
    for tok in tokens[1:]:
        if _is_sensitive(tok):
            return ("red", f"touches sensitive path: {tok}")
    # Dangerous variants a broad custom allow must never green-light.
    hard = None
    if cmd in ("curl", "wget") and any(a in ("-X", "--request", "-d", "--data",
            "-F", "--form", "-T", "--upload-file") for a in args):
        hard = f"{cmd} sending data"
    elif cmd in ("npm", "yarn", "pnpm") and args[:1] in (["publish"], ["unpublish"]):
        hard = f"{cmd} publish"
    elif cmd == "rm" and ("-r" in args or "-f" in args or "-rf" in args
            or "-fr" in args or "--recursive" in args or "--force" in args):
        hard = "rm with recursive/force flags"
    elif cmd == "find" and any(a in ("-delete", "-exec", "-execdir") for a in args):
        hard = "find with -delete/-exec"
    elif cmd == "docker" and args[:2] in (["system", "prune"], ["volume", "rm"],
            ["volume", "prune"]):
        hard = "docker destructive prune/volume removal"
    elif cmd in ("psql", "mysql", "mongosh", "redis-cli", "sqlite3") and \
            re.search(r"\b(drop|delete|truncate|alter)\b", joined, re.I):
        hard = f"destructive SQL via {cmd}"
    if hard:
        return ("red", hard)
    if cmd in ("sudo", "ssh", "scp", "sftp", "telnet", "nc", "netcat",
               "security", "keytool", "gpg", "pass", "op", "vault"):
        pass  # hard red below; custom allow must not override
    else:
        hit = _matches_prefix(tokens, _custom_prefixes("deny.txt"))
        if hit:
            return ("red", f"custom deny: {' '.join(hit)}")
        hit = _matches_prefix(tokens, _custom_prefixes("allow.txt"))
        if hit:
            return ("green", f"custom allow: {' '.join(hit)}")

    # --- red: escalate to human ---
    if cmd == "sudo":
        return ("red", "sudo")
    if cmd in ("ssh", "scp", "sftp", "telnet", "nc", "netcat"):
        return ("red", f"remote access: {cmd}")
    if cmd in ("security", "keytool", "gpg", "pass", "op", "vault"):
        return ("red", f"credential tool: {cmd}")
    if cmd == "chmod" and any(a in ("777", "666", "-R") or a.endswith("777")
                              for a in args):
        return ("red", "chmod permissive/recursive")
    if cmd in ("chown", "chgrp") and "-R" in args:
        return ("red", f"recursive {cmd}")
    if cmd == "kill" and "-9" in args:
        return ("red", "kill -9")
    if cmd in ("killall", "pkill"):
        return ("red", f"{cmd} (broad process kill)")
    if cmd == "rm":
        flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
        targets = [a for a in args if not a.startswith("-")]
        if "r" in flags or "f" in flags or "--recursive" in args or "--force" in args:
            return ("red", "rm with recursive/force flags")
        for t in targets:
            if not _inside(_resolve(t, cwd), cwd):
                return ("red", f"rm outside workspace: {t}")
        return ("yellow", "rm single file(s) inside workspace")
    if cmd == "find" and any(a in ("-delete", "-exec", "-execdir") for a in args):
        return ("red", "find with -delete/-exec")
    if cmd in ("npm", "yarn", "pnpm") and args[:1] in (["publish"], ["unpublish"]):
        return ("red", f"{cmd} publish")
    if cmd in ("kubectl", "helm", "terraform", "pulumi", "ansible-playbook"):
        return ("red", f"infrastructure command: {cmd}")
    if cmd in ("psql", "mysql", "mongosh", "redis-cli", "sqlite3"):
        if re.search(r"\b(drop|delete|truncate|alter)\b", joined, re.I):
            return ("red", f"destructive SQL via {cmd}")
        return ("yellow", f"database client: {cmd}")
    if cmd == "docker" and args[:2] in (["system", "prune"], ["volume", "rm"],
                                        ["volume", "prune"]):
        return ("red", "docker destructive prune/volume removal")

    # Sensitive paths anywhere in the command.
    for tok in tokens[1:]:
        if _is_sensitive(tok):
            return ("red", f"touches sensitive path: {tok}")

    # Redirection to outside workspace / sensitive.
    for i, tok in enumerate(tokens):
        if tok in (">", ">>") and i + 1 < len(tokens):
            target = tokens[i + 1]
            if target in ("/dev/null", "/dev/stdout", "/dev/stderr"):
                continue
            if _is_sensitive(target) or not _inside(_resolve(target, cwd), cwd):
                return ("red", f"redirect outside workspace: {target}")
            return ("yellow", f"redirect write inside workspace: {target}")

    # --- git ---
    if cmd == "git":
        sub = next((a for a in args if not a.startswith("-")), "")
        if sub in GIT_RED:
            return ("red", f"git {sub}")
        if sub == "branch" and any(a in ("-D", "-d", "--delete") for a in args):
            return ("red", "git branch delete")
        if sub == "stash" and args[1:2] in (["drop"], ["clear"]):
            return ("red", "git stash drop/clear")
        if sub in GIT_GREEN:
            return ("green", f"git {sub} (read-only)")
        if sub in GIT_YELLOW:
            return ("yellow", f"git {sub}")
        return ("yellow", f"git {sub or '(unknown)'}")

    # --- tests / builds ---
    for prefixes in TEST_BUILD:
        for prefix in prefixes:
            if tuple([cmd] + args[:len(prefix) - 1]) == prefix:
                if cmd == "xcodebuild" and any(
                        a in ("archive", "exportArchive") for a in args):
                    return ("yellow", "xcodebuild archive/export")
                return ("green", f"test/build: {' '.join(prefix)}")

    # --- package installs: yellow (network + lifecycle scripts) ---
    if cmd in ("npm", "yarn", "pnpm", "bun") and args[:1] in (
            ["install"], ["add"], ["i"], ["ci"], ["update"], ["upgrade"]):
        return ("yellow", f"{cmd} install/update")
    if cmd in ("pip", "pip3") and args[:1] == ["install"]:
        return ("yellow", "pip install")
    if cmd == "brew" and args[:1] in (["install"], ["upgrade"], ["uninstall"]):
        return ("yellow", f"brew {args[0]}")
    if cmd in ("curl", "wget"):
        if any(a in ("-X", "--request", "-d", "--data", "-F", "--form",
                     "-T", "--upload-file") for a in args):
            return ("red", f"{cmd} sending data")
        return ("yellow", f"{cmd} fetch")

    # --- read-only ---
    if cmd == "find":
        return ("green", "find (read-only)")
    if cmd in ("sed", "awk") and any(a.startswith("-i") for a in args):
        return ("yellow", f"{cmd} in-place edit")
    if cmd in READ_ONLY_CMDS:
        if cmd in ("env", "printenv") and not args:
            return ("yellow", "dump environment (may contain secrets)")
        return ("green", f"read-only: {cmd}")
    if cmd in ("mkdir", "touch", "cp", "mv", "ln"):
        for tok in args:
            if not tok.startswith("-") and not _inside(_resolve(tok, cwd), cwd):
                return ("yellow", f"{cmd} touching path outside workspace: {tok}")
        return ("green", f"{cmd} inside workspace")
    if cmd in ("open", "code", "cursor"):
        return ("yellow", f"open app/editor: {cmd}")
    if cmd == "docker":
        return ("yellow", "docker command")
    if cmd in ("python", "python3", "node", "ruby", "perl", "sh", "bash", "zsh"):
        if args[:1] in (["-c"], ["-e"]):
            return ("yellow", f"{cmd} inline code (not inspected)")
        return ("yellow", f"run script with {cmd} (not inspected)")

    return ("yellow", f"unknown command: {cmd}")


_HEREDOC_RE = re.compile(r"<<(-)?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")


def _strip_heredocs(command):
    """Remove heredoc bodies; keep the receiving command line intact.

    Returns (cleaned_command, had_heredoc). Bodies run until a line that
    is exactly the delimiter (leading tabs allowed for <<-).
    """
    lines = command.split("\n")
    out, queue, had = [], [], False
    for line in lines:
        if queue:
            delim, dash = queue[0]
            if (line.lstrip("\t") if dash else line) == delim:
                queue.pop(0)
            continue  # body and delimiter lines are not shell
        out.append(line)
        for m in _HEREDOC_RE.finditer(line):
            if line[m.start():m.start() + 3] == "<<<":
                continue  # herestring, not a heredoc
            queue.append((m.group(3), bool(m.group(1))))
            had = True
    return "\n".join(out), had


def _extract_substitutions(command):
    """Find $(...), `...`, <(...) and >(...) outside single quotes.

    Returns (cleaned, subs) where each sub is (body, kind) with kind in
    ("cmd", "process-in", "process-out", "backtick"), and cleaned has
    each substitution replaced by the placeholder token __SUBST__.
    Raises ValueError on unbalanced input (fail closed).
    """
    subs, out = [], []
    i, n = 0, len(command)
    in_single = in_double = False
    while i < n:
        ch = command[i]
        if in_single:
            out.append(ch)
            if ch == "'":
                in_single = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            out.append(command[i:i + 2])
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = True
            out.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = not in_double
            out.append(ch)
            i += 1
            continue
        kind = None
        if command.startswith("$(", i):
            kind, start = "cmd", i + 2
        elif command.startswith("<(", i):
            kind, start = "process-in", i + 2
        elif command.startswith(">(", i):
            kind, start = "process-out", i + 2
        if kind:
            depth, j, sq, dq = 1, start, False, False
            while j < n and depth:
                c = command[j]
                if sq:
                    if c == "'":
                        sq = False
                elif c == "\\":
                    j += 1
                elif c == "'" and not dq:
                    sq = True
                elif c == '"':
                    dq = not dq
                elif c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                j += 1
            if depth:
                raise ValueError("unbalanced command substitution")
            subs.append((command[start:j - 1], kind))
            out.append("__SUBST__")
            i = j
            continue
        if ch == "`":
            j = command.find("`", i + 1)
            if j == -1:
                raise ValueError("unbalanced backtick substitution")
            subs.append((command[i + 1:j], "backtick"))
            out.append("__SUBST__")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), subs



def classify_bash(command, cwd):
    if not command or not command.strip():
        return ("yellow", "empty command")
    # Fix 1: heredoc bodies are data for the receiving command, not shell.
    command, had_heredoc = _strip_heredocs(command)
    # Fix 2: classify command substitutions by their contents.
    try:
        cleaned, subs = _extract_substitutions(command)
    except ValueError as exc:
        return ("red", f"unparseable command ({exc}); fail closed")
    results = []
    if subs:
        # A substituted value in command position is never trusted.
        if re.search(r"(^|[;&|]\s*)([A-Za-z_][A-Za-z0-9_]*=\S+\s+)*__SUBST__",
                     cleaned):
            results.append(("yellow",
                            "command substitution in command position"))
        for body, kind in subs:
            if kind == "process-out":
                results.append(("yellow", "process substitution >(…)"))
                continue
            level, reason = classify_bash(body, cwd)
            if level != "green":
                results.append((level, f"command substitution: {reason}"))
    try:
        segments, operators = split_segments(cleaned)
    except ValueError as exc:
        return ("red", f"unparseable command ({exc}); fail closed")
    if not segments:
        return _worst(results) if results else ("yellow", "no command segments")
    # eval / shell -c / source with a substitution: never green.
    if subs:
        for seg in segments:
            toks = [t for t in seg
                    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t)]
            if not toks:
                continue
            cmd = os.path.basename(toks[0])
            if cmd in ("eval", "source", ".") or (
                    cmd in ("bash", "sh", "zsh") and "-c" in toks[1:]):
                results.append(("yellow",
                                f"{cmd} with command substitution"))
    # curl ... | sh across segments
    cmds = [os.path.basename(s[0]) if s else "" for s in segments]
    for i, op in enumerate(operators):
        if op == "|" and i + 1 < len(cmds) and cmds[i + 1] in ("sh", "bash", "zsh"):
            return ("black", "pipe into shell")
    for seg in segments:
        # Shell structure keywords are not commands.
        if seg and seg[0] in ("done", "fi", "esac", "else", "}", ")"):
            if len(seg) == 1:
                continue
            # e.g. done > /tmp/x: only the redirect still matters.
            for i, tok in enumerate(seg):
                if tok in (">", ">>") and i + 1 < len(seg):
                    target = seg[i + 1]
                    if target in ("/dev/null", "/dev/stdout", "/dev/stderr"):
                        continue
                    if _is_sensitive(target) or not _inside(
                            _resolve(target, cwd), cwd):
                        results.append(
                            ("red", f"redirect outside workspace: {target}"))
                    else:
                        results.append(
                            ("yellow",
                             f"redirect write inside workspace: {target}"))
            continue
        while seg and seg[0] in ("do", "then", "else", "elif", "if",
                                 "while", "until", "{", "(", "!"):
            seg = seg[1:]
        if not seg:
            continue
        if seg[0] == "for":
            # for VAR in WORDS: words are data; any $(...) in them was
            # already classified above.
            results.append(("green", "for loop header"))
            continue
        if seg[0] == "case":
            results.append(("yellow", "case statement"))
            continue
        level, reason = classify_segment(seg, cwd)
        # Interpreter reading a heredoc from stdin (python3 - <<'EOF'):
        # the body was stripped above; judge the receiving command.
        toks = [t for t in seg
                if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t)]
        if (had_heredoc and toks and level == "yellow"
                and os.path.basename(toks[0]) in ("python", "python3")
                and "-" in toks[1:]):
            level, reason = "green", "python heredoc script"
        results.append((level, reason))
    return _worst(results)

def classify(tool_name, tool_input, cwd):
    """Classify one tool call. Returns (level, reason)."""
    tool_input = tool_input or {}
    if tool_name == "Bash":
        return classify_bash(tool_input.get("command", ""), cwd)
    if tool_name in ("Read", "NotebookRead"):
        path = tool_input.get("file_path", "")
        if _is_sensitive(path):
            return ("red", f"read sensitive file: {path}")
        return ("green", "read file")
    if tool_name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = tool_input.get("file_path", "")
        if _is_sensitive(path):
            return ("red", f"write sensitive file: {path}")
        if _inside(_resolve(path, cwd), cwd):
            return ("green", "edit file inside workspace")
        return ("yellow", f"edit file outside workspace: {path}")
    if tool_name in ("Glob", "Grep", "LS", "TodoWrite", "TaskList"):
        return ("green", f"{tool_name} (read-only/local)")
    if tool_name == "WebSearch":
        return ("green", "web search")
    if tool_name == "WebFetch":
        return ("yellow", "web fetch")
    if tool_name.startswith("mcp__"):
        name = tool_name.lower()
        if any(w in name for w in ("delete", "remove", "send", "publish",
                                   "deploy", "pay", "transfer")):
            return ("red", f"MCP tool with outward/destructive verb: {tool_name}")
        if any(w in name for w in ("get", "list", "search", "read", "view")):
            return ("green", f"MCP read tool: {tool_name}")
        return ("yellow", f"MCP tool: {tool_name}")
    return ("yellow", f"unknown tool: {tool_name}")
