"""Доступ к git-репозиториям схем и плат (REQ-NF-08, REQ-IMP-09): релиз по тегу через git по HTTPS.

Единый механизм для GitHub, GitLab и self-hosted: `git clone --depth 1 --branch <tag>`.
Для приватных репозиториев в URL подставляется read-only токен хоста (`GIT_TOKENS_JSON`);
публичные читаются без токена.
Тот же коммит можно загрузить архивом (REQ-IMP-09) — :class:`ArchiveReleaseFetcher`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from hdms.core.config import Settings
from hdms.core.errors import ApiError

TAG_RE = re.compile(r"^v\.?\d+\.\d+\.\d+$")  # v0.1.2 или v.0.1.2
COMMIT_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
CLONE_TIMEOUT_SECONDS = 180
MAX_FILE_BYTES = 200 * 1024 * 1024


@dataclass
class ReleaseFile:
    path: str  # относительный путь внутри репозитория: doc/parts list_x.csv
    data: bytes


@dataclass
class Release:
    repo_url: str
    tag: str
    commit: str
    files: list[ReleaseFile] = field(default_factory=list)  # только файлы под doc/

    def find(self, pattern: str) -> ReleaseFile | None:
        regex = re.compile(pattern)
        for f in self.files:
            if regex.search(f.path):
                return f
        return None


def validate_tag(tag: str) -> str:
    if not TAG_RE.match(tag):
        raise ApiError(
            422, "VALIDATION_ERROR", f"Тег {tag!r} должен иметь формат vX.Y.Z (REQ-IMP-10)", [tag]
        )
    return tag


def validate_commit(sha: str) -> str:
    if not COMMIT_RE.match(sha):
        raise ApiError(422, "VALIDATION_ERROR", f"commit_sha {sha!r} не похож на хеш git (40 hex)")
    return sha


def repo_host(repo_url: str) -> str:
    parsed = urlparse(repo_url)
    if parsed.scheme not in ("https", "http", "file", "ssh", "") or (
        not parsed.netloc and parsed.scheme != "file" and not parsed.path
    ):
        raise ApiError(422, "VALIDATION_ERROR", f"repo_url {repo_url!r} не распознан")
    return parsed.netloc.split("@")[-1].split(":")[0].lower()


def authenticated_url(repo_url: str, settings: Settings) -> str:
    """HTTPS-URL с токеном хоста, если он задан; ssh/file/локальные пути — без изменений."""
    parsed = urlparse(repo_url)
    if parsed.scheme != "https":
        return repo_url
    host = repo_host(repo_url)
    secret = settings.git_tokens_json.get(host)
    if not secret:
        return repo_url
    # "токен" — PAT (oauth2 для GitLab, x-access-token для GitHub); "user:токен" — deploy/project-токен
    user, sep, token = secret.partition(":")
    if not sep:
        token = secret
        user = "oauth2" if "gitlab" in host else "x-access-token"
    netloc = f"{user}:{token}@{parsed.netloc}"
    return urlunparse(
        (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
    )


class ReleaseFetcher:
    """Читает файлы коммита, отмеченного тегом. Реализации: git CLI и архив."""

    def fetch(self, repo_url: str, tag: str, settings: Settings) -> Release:
        validate_tag(tag)
        url = authenticated_url(repo_url, settings)
        workdir = Path(tempfile.mkdtemp(prefix="hdms-release-"))
        try:
            self._clone(url, tag, workdir)
            commit = self._git(workdir, "rev-parse", "HEAD").strip()
            files = self._read_doc(workdir)
            return Release(repo_url=repo_url, tag=tag, commit=commit, files=files)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    def _clone(self, url: str, tag: str, workdir: Path) -> None:
        cmd = [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "clone",
            "--quiet",
            "--depth",
            "1",
            "--branch",
            tag,
            "--single-branch",
            "--no-tags",
            url,
            str(workdir),
        ]
        self._run(cmd, workdir.parent)

    def _git(self, workdir: Path, *args: str) -> str:
        return self._run(["git", "-C", str(workdir), *args], workdir)

    @staticmethod
    def _run(cmd: list[str], cwd: Path) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["LC_ALL"] = "C"
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=CLONE_TIMEOUT_SECONDS,
                env=env,
            )
        except FileNotFoundError as exc:
            raise ApiError(503, "UNAVAILABLE", "git не установлен на сервере") from exc
        except subprocess.TimeoutExpired as exc:
            raise ApiError(
                504, "UNAVAILABLE", f"Таймаут обращения к репозиторию ({CLONE_TIMEOUT_SECONDS} с)"
            ) from exc
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip().splitlines()
            detail = err[-1] if err else f"git exit {proc.returncode}"
            tag = cmd[cmd.index("--branch") + 1] if "--branch" in cmd else ""
            raise ApiError(502, "UNAVAILABLE", f"Не удалось получить тег {tag}: {detail}", [detail])
        return proc.stdout

    @staticmethod
    def _read_doc(root: Path) -> list[ReleaseFile]:
        doc = root / "doc"
        if not doc.is_dir():
            raise ApiError(422, "VALIDATION_ERROR", "В релизе нет папки doc/")
        files: list[ReleaseFile] = []
        for path in sorted(doc.rglob("*")):
            if not path.is_file() or any(
                part.startswith(".") for part in path.relative_to(root).parts
            ):
                continue
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    f"Файл {path.relative_to(root)} больше {MAX_FILE_BYTES // (1024 * 1024)} МБ",
                )
            files.append(
                ReleaseFile(path=path.relative_to(root).as_posix(), data=path.read_bytes())
            )
        return files


class ArchiveReleaseFetcher(ReleaseFetcher):
    """Тот же коммит архивом (zip / tar.gz / tar), SHA указывается вручную (REQ-IMP-09)."""

    def fetch(
        self, repo_url: str, tag: str, settings: Settings
    ) -> Release:  # pragma: no cover - переопределено
        return super().fetch(repo_url, tag, settings)

    def from_upload(
        self, repo_url: str, tag: str, commit: str, data: bytes, filename: str
    ) -> Release:
        validate_tag(tag)
        validate_commit(commit)
        workdir = Path(tempfile.mkdtemp(prefix="hdms-archive-"))
        try:
            archive = workdir / "archive"
            archive.write_bytes(data)
            out = workdir / "src"
            out.mkdir()
            name = filename.lower()
            if name.endswith(".zip"):
                with zipfile.ZipFile(archive) as zf:
                    _safe_extract_zip(zf, out)
            elif name.endswith((".tar.gz", ".tgz", ".tar")):
                with tarfile.open(archive) as tf:
                    _safe_extract_tar(tf, out)
            else:
                raise ApiError(422, "VALIDATION_ERROR", "Архив должен быть .zip, .tar.gz или .tar")
            root = _single_root(out)
            files = self._read_doc(root)
            return Release(repo_url=repo_url, tag=tag, commit=commit, files=files)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)


def _safe_extract_zip(zf: zipfile.ZipFile, out: Path) -> None:
    for member in zf.infolist():
        target = (out / member.filename).resolve()
        if out.resolve() not in target.parents:
            raise ApiError(
                422, "VALIDATION_ERROR", f"Недопустимый путь в архиве: {member.filename}"
            )
    zf.extractall(out)


def _safe_extract_tar(tf: tarfile.TarFile, out: Path) -> None:
    for member in tf.getmembers():
        if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
            raise ApiError(422, "VALIDATION_ERROR", f"Недопустимый элемент архива: {member.name}")
        target = (out / member.name).resolve()
        if out.resolve() not in target.parents and target != out.resolve():
            raise ApiError(422, "VALIDATION_ERROR", f"Недопустимый путь в архиве: {member.name}")
    tf.extractall(out, filter="data")


def _single_root(out: Path) -> Path:
    """Архивы GitHub/GitLab имеют корневую папку repo-tag/; `git archive` — без неё."""
    entries = [p for p in out.iterdir() if not p.name.startswith(".")]
    if len(entries) == 1 and entries[0].is_dir() and (entries[0] / "doc").is_dir():
        return entries[0]
    return out
