"""Compile a Document Body into a deterministic local artifact bundle."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from xml.etree import ElementTree
from pathlib import Path
from typing import Any, Dict, Iterable

from .model import BodyValidationError, validate_body
from .svg_renderer import render_workflow_svg, validate_svg
from .xml_renderer import render_document_xml


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a file without loading it all at once."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _artifact_record(root: Path, path: Path, role: str) -> Dict[str, Any]:
    return {
        "role": role,
        "path": path.relative_to(root).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _workflow_sections(body: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    return (
        section
        for section in body["sections"]
        if section["type"] == "whiteboard_workflow"
    )


def _manifest(root: Path, body: Dict[str, Any]) -> Dict[str, Any]:
    """Derive paths from the validated body, never from a user-supplied manifest."""
    boards = [section["id"] for section in _workflow_sections(body)]
    artifacts = [
        _artifact_record(root, root / "source.body.json", "source_body"),
        _artifact_record(root, root / "document.xml", "feishu_xml"),
    ]
    artifacts.extend(
        _artifact_record(root, root / "boards" / f"{board}.svg", "whiteboard_svg")
        for board in boards
    )
    return {
        "schema_version": body["schema_version"],
        "title": body["meta"]["title"],
        "theme": body.get("theme", "default"),
        "section_ids": [section["id"] for section in body["sections"]],
        "board_ids": boards,
        "asset_count": len(body.get("assets", [])),
        "artifacts": artifacts,
    }


def _require_owned_output(root: Path) -> None:
    """Only replace an empty directory or an intact, self-contained bundle."""
    error = "output is not an intact compiler bundle; choose a new or empty directory"
    if root.is_symlink() or not root.is_dir():
        raise BodyValidationError(f"output path exists and is not a directory: {root}")
    entries = {p.name for p in root.iterdir()}
    if not entries:
        return
    required = {"manifest.json", "source.body.json", "document.xml"}
    if entries not in (required, required | {"boards"}):
        raise BodyValidationError(error)
    for name in required:
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise BodyValidationError(error)
    try:
        source = json.loads((root / "source.body.json").read_text(encoding="utf-8"))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        validate_body(source)
    except (ValueError, RecursionError) as exc:
        raise BodyValidationError(error) from exc
    expected = {section["id"] + ".svg" for section in _workflow_sections(source)}
    if bool(expected) != ("boards" in entries):
        raise BodyValidationError(error)
    if expected:
        boards = root / "boards"
        if boards.is_symlink() or not boards.is_dir():
            raise BodyValidationError(error)
        for board in boards.iterdir():
            if board.name not in expected or board.is_symlink() or not board.is_file():
                raise BodyValidationError(error)
            expected.remove(board.name)
        if expected:
            raise BodyValidationError(error)
    if manifest != _manifest(root, source):
        raise BodyValidationError(error)


def compile_body(body: Dict[str, Any], output_dir: Path) -> Dict[str, Any]:
    """Compile a Body into XML, board SVGs, source JSON, and a manifest."""

    validate_body(body)
    if body.get("assets"):
        raise BodyValidationError(
            "the standard-sample compiler does not ingest assets yet; no asset was dropped"
        )
    output_dir = Path(output_dir)
    target = output_dir.resolve()
    cwd = Path.cwd().resolve()
    if target == cwd or target in cwd.parents:
        raise BodyValidationError("output must not be the working directory or its parent")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}.", dir=str(output_dir.parent))
    )
    try:
        source_path = temporary_dir / "source.body.json"
        document_path = temporary_dir / "document.xml"
        _write_text(
            source_path,
            json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )
        document_xml = render_document_xml(body)
        try:
            # Feishu consumes a fragment with multiple top-level blocks.
            ElementTree.fromstring(f"<root>{document_xml}</root>")
        except (ElementTree.ParseError, UnicodeError) as exc:
            raise BodyValidationError(f"invalid document XML: {exc}") from exc
        _write_text(document_path, document_xml)

        for section in _workflow_sections(body):
            board_id = section["id"]
            board_path = temporary_dir / "boards" / f"{board_id}.svg"
            svg = render_workflow_svg(section)
            report = validate_svg(svg)
            if report.errors:
                raise BodyValidationError(
                    f"invalid SVG for {board_id}: {'; '.join(report.errors)}"
                )
            _write_text(board_path, svg + "\n")

        manifest = _manifest(temporary_dir, body)
        manifest_path = temporary_dir / "manifest.json"
        _write_text(
            manifest_path,
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        )

        _install_bundle(temporary_dir, output_dir)
        return manifest
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def _install_bundle(temporary_dir: Path, output_dir: Path) -> None:
    """Install complete output, preserving a recoverable previous generation.

    Directory replacement uses two renames, not a crash-atomic swap. On a
    caught failure restore the old output; if restoration fails retain its
    backup and report the exact recovery path. Callers must serialize builds
    targeting the same output directory.
    """

    if not output_dir.is_symlink() and not output_dir.exists():
        temporary_dir.replace(output_dir)
        return

    _require_owned_output(output_dir)
    backup_root = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}.backup.", dir=str(output_dir.parent))
    )
    backup = backup_root / "previous"
    preserve_backup = False
    try:
        # Set before rename so an interruption immediately after it cannot
        # cause the previous generation to be removed by finally.
        preserve_backup = True
        output_dir.replace(backup)
        try:
            # A concurrent edit during the rename must not be discarded.
            _require_owned_output(backup)
            temporary_dir.replace(output_dir)
            preserve_backup = False
        except BaseException:
            try:
                backup.replace(output_dir)
                preserve_backup = False
            except OSError as exc:
                raise OSError(
                    f"bundle installation and rollback failed; previous output retained at {backup}"
                ) from exc
            raise
    finally:
        # Never remove a backup if rollback failed. Cleanup after successful
        # installation is best effort: it must not turn success into failure.
        if not preserve_backup or not backup.exists():
            shutil.rmtree(backup_root, ignore_errors=True)
