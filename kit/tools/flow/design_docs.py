"""design_docs.py: technical design documents (TDDs) from the team's design-docs repo.

TDDs live in a separate git repository on Azure DevOps (Azure Repos) and are taken
from a configured branch, defaulting to main. flow.py pins the commit a feature is built against and
keeps a read-only copy of the pinned files in .flow-kit/.local/design-docs/, which git
ignores. The cache is a plain bare clone of main; pinned commits are resolved locally.

Credentials are never stored or handled here: git uses the developer's credential
manager or SSH key. Agent runs are non-interactive, so git fails instead of prompting;
the developer signs in once with `flow.py design-sync --interactive` in a terminal.

Standard library only. Python 3.8+.
"""

import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

DEFAULT_BRANCH = "main"
BRANCH = DEFAULT_BRANCH
CONFIG_FILE = "config.json"
LOCAL_CONFIG_FILE = ".local/config.json"
CACHE_DIR = ".local/design-docs"
CONFIG_KEY = "design_docs"
# Local paths and file:// URLs are accepted in the shared config only when this is set (tests).
# A developer's own override (.flow-kit/.local/config.json) may always name a local clone.
ALLOW_LOCAL_ENV = "FLOW_KIT_ALLOW_LOCAL_DESIGN_REPO"
TIMEOUT_ENV = "FLOW_KIT_GIT_TIMEOUT"
DEFAULT_TIMEOUT = 120
LOCK_WAIT = 60
LOCK_STALE = 600
MAX_LIST = 200

SIGN_IN = ("Sign in once from your own terminal (not the agent): "
           "python3 tools/flow/flow.py design-sync --interactive (Windows: py). "
           "flow-kit never stores credentials; git uses Git Credential Manager or your SSH key.")
URL_HELP = ("Use https://dev.azure.com/<org>/<project>/_git/<repo> or "
            "git@ssh.dev.azure.com:v3/<org>/<project>/<repo>.")

SCP_RE = re.compile(r"^(?P<user>[A-Za-z0-9._-]+)@(?P<host>[A-Za-z0-9.-]+):(?P<path>[^:\s][^\s]*)$")
AZURE_PATTERNS = (
    (re.compile(r"^https://(?:[^@/]+@)?dev\.azure\.com/([^/]+)/([^/]+)/_git/([^/]+?)/?$", re.I), None),
    (re.compile(r"^https://(?:[^@/]+@)?([^./@]+)\.visualstudio\.com/(?:DefaultCollection/)?([^/]+)/_git/([^/]+?)/?$",
                re.I), "vs"),
    (re.compile(r"^(?:ssh://)?git@ssh\.dev\.azure\.com(?::22)?[:/]v3/([^/]+)/([^/]+)/([^/]+?)/?$", re.I), None),
    (re.compile(r"^(?:ssh://)?[^@/]+@vs-ssh\.visualstudio\.com(?::22)?[:/]v3/([^/]+)/([^/]+)/([^/]+?)/?$", re.I),
     "vs"),
)
LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|<img\b[^>]*\bsrc=[\"']([^\"']+)[\"']", re.I)


class DesignError(Exception):
    """A design-doc problem with a machine-readable kind and the developer's next step."""

    def __init__(self, kind, message, next_step=None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.next_step = next_step

    def as_dict(self):
        out = {"error": self.message, "error_kind": self.kind}
        if self.next_step:
            out["next_step"] = self.next_step
        return out


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# ------------------------------------------------------------------ config

def _read_json(path):
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise DesignError("config", f"{path.name} is not valid JSON: {exc}")
    return data if isinstance(data, dict) else {}


def load_config(flow_dir):
    """Team settings from .flow-kit/config.json; the developer's repo URL override from
    .flow-kit/.local/config.json (used only when it names the same repo)."""
    team_data = _read_json(flow_dir / CONFIG_FILE)
    team = team_data.get(CONFIG_KEY) or {}
    local = _read_json(flow_dir / LOCAL_CONFIG_FILE).get(CONFIG_KEY) or {}
    basic = team_data.get("basic_design_docs") or {}
    if not isinstance(basic, dict):
        raise DesignError("config", "basic_design_docs in config.json must be a JSON object.")
    repo = (team.get("repo") or "").strip()
    if repo:
        check_url(repo)
    local_repo = (local.get("repo") or "").strip()
    if local_repo:
        check_url(local_repo, allow_local=True)
    return {
        "repo": repo,
        "subpath": normalise_subpath(team.get("subpath") or ""),
        "branch": normalise_branch(team.get("branch") or DEFAULT_BRANCH),
        "local_repo": local_repo,
        "basic_design_docs": {
            "subpath": normalise_subpath(basic.get("subpath") or ""),
            "branch": normalise_branch(team.get("branch") or DEFAULT_BRANCH),
            "path": check_doc_path(basic["path"]) if basic.get("path") else "",
        },
    }


def write_config(path, repo=None, subpath=None, branch=None, basic_subpath=None,
                 basic_doc=None,
                 allow_local=False):
    """Merge design_docs settings into a config file, keeping other keys."""
    data = _read_json(path)
    section = dict(data.get(CONFIG_KEY) or {})
    if repo is not None:
        section["repo"] = check_url(repo, allow_local=allow_local)
    if subpath is not None:
        section["subpath"] = normalise_subpath(subpath)
    if branch is not None:
        section["branch"] = normalise_branch(branch)
    if isinstance(data.get("basic_design_docs"), dict):
        data["basic_design_docs"].pop("branch", None)
    if basic_subpath is not None or basic_doc is not None:
        current_basic = data.get("basic_design_docs") or {}
        if not isinstance(current_basic, dict):
            raise DesignError("config", "basic_design_docs in config.json must be a JSON object.")
        basic = dict(current_basic)
        basic.pop("branch", None)
        if basic_subpath is not None:
            basic["subpath"] = normalise_subpath(basic_subpath)
        if basic_doc is not None:
            basic["path"] = check_doc_path(basic_doc)
        data["basic_design_docs"] = basic
    data[CONFIG_KEY] = section
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return section


def fetch_url(repo, config):
    """The URL to fetch `repo` with: the developer's override when it is the same repo,
    or a local clone of it."""
    local = config.get("local_repo")
    if not local:
        return repo
    if same_repo(local, repo) or (is_local(local) and clone_remote(local, repo)):
        return local
    return repo


# ------------------------------------------------------------ local clones

def is_local(url):
    lower = (url or "").strip().lower()
    return lower.startswith("file://") or (not lower.startswith(("https://", "ssh://", "http://"))
                                           and not SCP_RE.match(url or "") and Path(url).is_absolute())


def local_path(url):
    url = (url or "").strip()
    return Path(url[len("file://"):] if url.lower().startswith("file://") else url)


def clone_remote(path, repo):
    """Name of the remote in the local clone at `path` that points at `repo`, or None."""
    if not repo or not local_path(path).is_dir():
        return None
    code, out = run_git(["-C", str(local_path(path)), "config", "--get-regexp", r"^remote\..*\.url$"],
                        check=False, url=str(path))
    if code != 0:
        return None
    for line in out.splitlines():
        key, _, value = line.partition(" ")
        try:
            if same_repo(value.strip(), repo):
                return key[len("remote."):-len(".url")]
        except (ValueError, DesignError):
            continue
    return None


def source_ref(url, repo, branch=DEFAULT_BRANCH):
    """The ref to read the configured branch from: the branch itself, or
    <remote>/<branch> in a local clone of `repo`."""
    branch = normalise_branch(branch)
    main_ref = f"refs/heads/{branch}"
    if url == repo or same_repo(url, repo) or not is_local(url):
        return main_ref
    remote = clone_remote(url, repo)
    if not remote:
        raise DesignError("config", f"{url} is not a clone of the design repo {repo}: none of its remotes "
                                    "points at it.", "python3 tools/flow/flow.py design-config --local "
                                                     "--repo <path to a clone of the design-docs repo>")
    return f"refs/remotes/{remote}/{branch}"


# ---------------------------------------------------------------- URLs

def local_allowed():
    return os.environ.get(ALLOW_LOCAL_ENV) == "1"


def check_url(url, allow_local=False):
    """Return the URL if flow-kit may fetch it; raise DesignError otherwise.
    Embedded credentials, insecure or command-running transports are refused. Local clones
    (absolute paths or file://) are allowed for a developer's own override (`allow_local`)."""
    url = (url or "").strip()
    if not url:
        raise DesignError("not_configured", "The design-docs repo is not configured.",
                          "python3 tools/flow/flow.py design-config --repo <URL>. " + URL_HELP)
    if url.startswith("-") or "::" in url or any(c.isspace() or ord(c) < 32 for c in url):
        raise DesignError("config", f"Unsafe design repo URL: {url!r}. " + URL_HELP)
    lower = url.lower()
    if lower.startswith(("https://", "ssh://")):
        try:
            parts = urlsplit(url)
            parts.port
        except ValueError:
            raise DesignError("config", f"Invalid design repo URL: {url}. " + URL_HELP)
        # On https a bare username can carry a token (https://<PAT>@host/...). Only Azure's own
        # clone form, where the username is the organisation, is allowed.
        azure = azure_parts(url) if lower.startswith("https://") else None
        https_user_ok = not parts.username or (azure and unquote(parts.username).lower() == azure[0].lower())
        if (parts.password is not None or (parts.username and ":" in parts.username)
                or (lower.startswith("https://") and not https_user_ok)):
            raise DesignError("config", "The design repo URL contains a password or token. Remove it: "
                              "flow-kit never stores credentials (git uses Git Credential Manager or SSH). "
                              + URL_HELP)
        if not parts.hostname or parts.query or parts.fragment:
            raise DesignError("config", f"Invalid design repo URL: {url}. " + URL_HELP)
        return url
    if lower.startswith("http://"):
        raise DesignError("config", "Plain http:// is not allowed for the design repo. " + URL_HELP)
    if SCP_RE.match(url):
        return url
    if allow_local or local_allowed():
        if local_path(url).is_absolute():
            return url
        raise DesignError("config", f"Use an absolute path for a local clone: {url}.")
    hint = (" A local clone can be used on your own machine: python3 tools/flow/flow.py design-config "
            "--local --repo <path to the clone>." if is_local(url) else "")
    raise DesignError("config", f"Unsupported design repo URL: {url}. " + URL_HELP + hint)


def azure_parts(url):
    """(org, project, repo, web base URL) for Azure Repos URLs, else None."""
    for pattern, kind in AZURE_PATTERNS:
        match = pattern.match(url or "")
        if match:
            org, project, repo = match.groups()
            repo = repo[:-4] if repo.lower().endswith(".git") else repo
            base = (f"https://{org}.visualstudio.com/{project}/_git/{repo}" if kind == "vs"
                    else f"https://dev.azure.com/{org}/{project}/_git/{repo}")
            return org, project, repo, base
    return None


def identity(url):
    """A stable name for a repo, the same for its HTTPS and SSH URLs."""
    url = (url or "").strip()
    azure = azure_parts(url)
    if azure:
        org, project, repo, _ = azure
        return f"azure:{org}/{unquote(project)}/{unquote(repo)}".lower()
    lower = url.lower()
    if lower.startswith(("https://", "ssh://")):
        parts = urlsplit(url)
        host, path = (parts.hostname or "").lower(), parts.path
    elif SCP_RE.match(url):
        match = SCP_RE.match(url)
        host, path = match["host"].lower(), "/" + match["path"]
    else:
        local = url[len("file://"):] if lower.startswith("file://") else url
        return "local:" + Path(local).expanduser().resolve().as_posix()
    path = path.rstrip("/")
    path = path[:-4] if path.lower().endswith(".git") else path
    return f"{host}{path}".lower()


def same_repo(a, b):
    return bool(a and b) and identity(a) == identity(b)


def web_base(url):
    azure = azure_parts(url)
    return azure[3] if azure else None


def web_link(url, sha, path):
    """Azure DevOps link to a file at a commit, or None for other hosts."""
    base = web_base(url)
    if not base or not sha:
        return None
    return f"{base}?path={quote('/' + path, safe='/')}&version=GC{sha}"


def repo_name(url):
    azure = azure_parts(url)
    if azure:
        return unquote(azure[2])
    tail = (url or "").rstrip("/").replace(":", "/").split("/")[-1]
    return tail[:-4] if tail.lower().endswith(".git") else tail


# ---------------------------------------------------------------- paths

def normalise_subpath(raw):
    if not isinstance(raw, str):
        raise DesignError("config", "Design-doc search folders must be strings.")
    raw = (raw or "").strip().replace("\\", "/").strip("/")
    return check_doc_path(raw, kind="subpath") if raw else ""


def normalise_branch(raw):
    """A valid, fully qualified Git branch name without requiring a remote."""
    if not isinstance(raw, str):
        raise DesignError("config", "Design-doc branch names must be strings.")
    branch = raw.strip()
    invalid = (
        not branch or branch.startswith("-") or branch.startswith("/") or branch.endswith("/")
        or branch.endswith(".") or ".." in branch or "//" in branch or "@{" in branch
        or any(c.isspace() or ord(c) < 32 or c in "~^:?*[\\ " for c in branch)
        or any(part.startswith(".") or part.endswith(".") or part.endswith(".lock") for part in branch.split("/"))
        or branch == "@"
    )
    if invalid:
        raise DesignError("config", f"Invalid design docs branch {raw!r}. "
                                    "Use a Git branch name, e.g. main or release/docs.")
    return branch


def check_doc_path(raw, kind="path"):
    """A clean POSIX path relative to the design repo root, or DesignError."""
    if not isinstance(raw, str):
        raise DesignError(kind, f"Invalid design doc {kind} {raw!r}: give a path relative to the root "
                                  "of the design-docs repo.")
    path = (raw or "").strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    if (not path or path.startswith(("/", "-")) or "\0" in path or re.match(r"^[A-Za-z]:", path)
            or any(part in ("", ".", "..") for part in path.rstrip("/").split("/"))):
        raise DesignError("path", f"Invalid design doc {kind} {raw!r}: give a path relative to the root "
                                  "of the design-docs repo, e.g. payments/refunds.md.")
    return path.rstrip("/")


# ---------------------------------------------------------------- git

_SSH_COMMAND = None


def _user_ssh_command():
    global _SSH_COMMAND
    if _SSH_COMMAND is None:
        try:
            out = subprocess.run(["git", "config", "--get", "core.sshCommand"], capture_output=True, text=True)
            _SSH_COMMAND = out.stdout.strip()
        except FileNotFoundError:
            _SSH_COMMAND = ""
    return _SSH_COMMAND


def _env(interactive):
    env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="")
    if not interactive:
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        env["GIT_ASKPASS"] = ""
        env.pop("SSH_ASKPASS", None)
        if not env.get("GIT_SSH_COMMAND") and not env.get("GIT_SSH") and not _user_ssh_command():
            env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return env


def classify(stderr, url="", branch=DEFAULT_BRANCH):
    text = (stderr or "").strip()
    low = text.lower()
    last = text.splitlines()[-1] if text else "git failed"
    if "couldn't find remote ref" in low or "remote ref does not exist" in low:
        return DesignError("no_main", f"The design repo {url} has no '{branch}' branch.",
                           "Check the URL and branch: python3 tools/flow/flow.py design-config.")
    if any(k in low for k in ("authentication failed", "could not read username", "could not read password",
                              "terminal prompts disabled", "permission denied", "host key verification failed",
                              "returned error: 401", "returned error: 403", "tf401019", "access denied",
                              "not authorized", "credential")):
        return DesignError("auth", f"Could not sign in to the design repo {url}: {last}", SIGN_IN)
    if any(k in low for k in ("could not resolve host", "failed to connect", "connection refused", "timed out",
                              "network is unreachable", "connection reset", "unable to access", "ssl",
                              "proxy", "could not read from remote")):
        return DesignError("network", f"Could not reach the design repo {url}: {last}",
                           "Check the network or VPN and retry. Cached design docs are used meanwhile. " + SIGN_IN)
    if "not found" in low or "does not appear to be a git repository" in low or "does not exist" in low:
        return DesignError("not_found", f"Design repo not found or no access: {url}: {last}",
                           "Check the URL with python3 tools/flow/flow.py design-config. " + SIGN_IN)
    return DesignError("git", f"git failed for the design repo {url}: {last}")


def run_git(args, interactive=False, binary=False, check=True, url="", branch=DEFAULT_BRANCH):
    """Run git with transports restricted and, unless interactive, without prompts.
    Return (returncode, stdout)."""
    cmd = ["git", "-c", "protocol.ext.allow=never", "-c", "core.quotepath=off"]
    if not interactive:
        cmd += ["-c", "core.askPass=", "-c", "credential.interactive=never"]
    cmd += list(args)
    timeout = None if interactive else float(os.environ.get(TIMEOUT_ENV) or DEFAULT_TIMEOUT)
    try:
        result = subprocess.run(cmd, env=_env(interactive),
                                stdin=None if interactive else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=None if interactive else subprocess.PIPE,
                                timeout=timeout)
    except FileNotFoundError:
        raise DesignError("git_missing", "git is not installed or not on PATH.")
    except subprocess.TimeoutExpired:
        raise DesignError("timeout", f"git timed out after {timeout:g}s talking to the design repo {url}.",
                          "It may be waiting for sign-in. " + SIGN_IN)
    stderr = (result.stderr or b"").decode("utf-8", "replace")
    if result.returncode != 0 and check:
        raise classify(stderr, url, branch)
    out = result.stdout if binary else result.stdout.decode("utf-8", "replace")
    return result.returncode, out


# ---------------------------------------------------------------- cache

def repo_key(url):
    return hashlib.sha1(identity(url).encode("utf-8")).hexdigest()[:12]


class Cache:
    """Bare clone of the design repo's configured branch, plus read-only snapshots per commit."""

    def __init__(self, flow_dir, repo, branch=DEFAULT_BRANCH):
        self.repo = repo
        self.branch = normalise_branch(branch)
        key = repo_key(repo) if self.branch == DEFAULT_BRANCH else repo_key(repo) + "-" + hashlib.sha1(
            self.branch.encode("utf-8")).hexdigest()[:8]
        self.root = flow_dir / CACHE_DIR / key
        self.git_dir = self.root / "repo.git"
        self.meta_file = self.root / "meta.json"
        self.branch_ref = f"refs/heads/{self.branch}"

    # -- plumbing
    def git(self, *args, **kw):
        return run_git(["--git-dir", str(self.git_dir), *args], url=self.repo, branch=self.branch, **kw)

    def exists(self):
        return (self.git_dir / "HEAD").is_file()

    def meta(self):
        try:
            return _read_json(self.meta_file)
        except DesignError:
            return {}

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        lock = self.root / "lock"
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                break
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > LOCK_STALE:
                        lock.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > deadline:
                    raise DesignError("busy", f"Another flow.py run is updating {self.root}.",
                                      "Wait for it to finish and retry.")
                time.sleep(0.2)
        try:
            yield
        finally:
            try:
                lock.unlink()
            except FileNotFoundError:
                pass

    # -- network
    def fetch(self, url=None, interactive=False):
        """Fetch the configured branch from the design repo. Return the new branch commit."""
        url = url or self.repo
        with self.locked():
            if not self.exists():
                run_git(["init", "--bare", "-q", str(self.git_dir)], url=self.repo)
            args = ["fetch", "--no-tags", "--quiet"]
            if self.is_shallow():
                args.append("--unshallow")
            source = source_ref(url, self.repo, self.branch)
            code, _ = self.git(*args, "--", url, f"+{source}:{self.branch_ref}", interactive=interactive,
                               check=source == self.branch_ref)
            if code != 0:
                raise DesignError("no_main", f"Your local clone {url} has no {source[len('refs/remotes/'):]}.",
                                  f"Run git fetch in {url}, then retry.")
            main = self.main()
            meta = {"repo": identity(self.repo), "branch": self.branch, "main": main, "last_fetch": now_utc()}
            if source != self.branch_ref:
                meta["via_local_clone"] = {"path": url, "ref": source}
            with open(self.meta_file, "w", encoding="utf-8", newline="") as f:
                f.write(json.dumps(meta, indent=2) + "\n")
        return main

    def ensure_commit(self, sha, url=None):
        """Make sure a pinned commit is in the cache: fetch main again, then try the commit itself."""
        if self.has_commit(sha):
            return True
        self.fetch(url)
        if self.has_commit(sha):
            return True
        if re.fullmatch(r"[0-9a-f]{40}", sha or ""):
            with self.locked():
                self.git("fetch", "--no-tags", "--quiet", "--", url or self.repo, sha, check=False)
        return self.has_commit(sha)

    # -- local reads (no network)
    def is_shallow(self):
        if not self.exists():
            return False
        return self.git("rev-parse", "--is-shallow-repository", check=False)[1].strip() == "true"

    def main(self):
        if not self.exists():
            return None
        code, out = self.git("rev-parse", "--verify", "--quiet", f"{self.branch_ref}^{{commit}}", check=False)
        return out.strip() if code == 0 and out.strip() else None

    def resolve(self, sha):
        """Full commit ID for a (possibly abbreviated) SHA, or None."""
        if not self.exists() or not re.fullmatch(r"[0-9a-fA-F]{4,40}", sha or ""):
            return None
        code, out = self.git("rev-parse", "--verify", "--quiet", f"{sha.lower()}^{{commit}}", check=False)
        return out.strip() if code == 0 and out.strip() else None

    def has_commit(self, sha):
        return self.resolve(sha) is not None

    def is_ancestor(self, sha, of):
        return self.git("merge-base", "--is-ancestor", sha, of, check=False)[0] == 0

    def is_blob(self, sha, path):
        code, out = self.git("cat-file", "-t", f"{sha}:{path}", check=False)
        return code == 0 and out.strip() == "blob"

    def read_blob(self, sha, path):
        return self.git("cat-file", "blob", f"{sha}:{path}", binary=True)[1]

    def changes(self, old, new, paths):
        """How the given paths changed between two commits: modified, deleted or renamed."""
        if old == new:
            return []
        out = self.git("diff", "--name-status", "-M", "-z", old, new)[1]
        tokens = out.split("\0")
        wanted, found, i = set(paths), [], 0
        while i < len(tokens) and tokens[i]:
            status = tokens[i]
            if status[0] in "RC":
                before, after, i = tokens[i + 1], tokens[i + 2], i + 3
            else:
                before, after, i = tokens[i + 1], None, i + 2
            if before in wanted and status[0] != "C":
                entry = {"path": before, "status": {"M": "modified", "D": "deleted", "R": "renamed",
                                                    "T": "type changed"}.get(status[0], status[0])}
                if after:
                    entry["renamed_to"] = after
                found.append(entry)
        return found

    def list_files(self, ref, subpath=""):
        args = ["ls-tree", "-r", "-z", "--name-only", ref]
        if subpath:
            args += ["--", subpath]
        return [p for p in self.git(*args)[1].split("\0") if p]

    def grep(self, ref, term, subpath=""):
        args = ["grep", "-l", "-i", "-F", "-z", "-e", term, ref]
        if subpath:
            args += ["--", subpath]
        code, out = self.git(*args, check=False)
        prefix = f"{ref}:"
        return [p[len(prefix):] if p.startswith(prefix) else p for p in out.split("\0") if p] if code == 0 else []

    # -- snapshots
    def snapshot_dir(self, sha):
        return self.root / "snapshots" / sha[:12]

    def snapshot_path(self, sha, path):
        return self.snapshot_dir(sha).joinpath(*check_doc_path(path).split("/"))

    def snapshot(self, sha, paths):
        """Write read-only copies of the files at a commit, plus files they link to.
        Return (doc paths -> Path, linked asset paths -> Path)."""
        docs, assets = {}, {}
        for path in paths:
            docs[path] = self._write(sha, path)
        for path in paths:
            for target in linked_paths(docs[path].read_bytes(), path):
                if target not in docs and target not in assets and self.is_blob(sha, target):
                    assets[target] = self._write(sha, target)
        return docs, assets

    def _write(self, sha, path):
        dest = self.snapshot_path(sha, path)
        if dest.is_file():
            return dest
        data = self.read_blob(sha, path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + f".{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.chmod(str(tmp), stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
        os.replace(str(tmp), str(dest))
        return dest


def linked_paths(data, doc_path):
    """Repo paths of relative links and images in a Markdown document."""
    if not doc_path.lower().endswith((".md", ".markdown")):
        return []
    text = data.decode("utf-8", "replace")
    found = []
    for match in LINK_RE.finditer(text):
        target = (match.group(1) or match.group(2) or "").split("#")[0].split("?")[0]
        if not target or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("/"):
            continue
        path = posixpath.normpath(posixpath.join(posixpath.dirname(doc_path), unquote(target)))
        if path.startswith("../") or path in (".", "..") or path in found:
            continue
        found.append(path)
    return found[:50]


def remove_tree(path):
    """Delete a cache folder, including its read-only snapshot files."""
    def unlock(func, target, _):
        os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
        func(target)
    if path.exists():
        shutil.rmtree(str(path), onerror=unlock)
