"""A refused publish says why, in the message a fleet builder logs.

The builder streams only the ClickException that ``_publish_to_server`` raises
into the job log (cli/_builder.py, "Publish FAILED: ..."); the per-archive
``ERROR:`` lines go to the builder's own stderr.  So a dev-cluster check whose
publish was refused showed nothing but "publish completed with 1 error(s)"
(cy-pca/cvcpkg#695, jobs 25831 and 25833, 2026-12-22), with the server's answer
lost.  The reason now travels in the exception.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import click
import pytest

from cvcpkg.cli import _publish

MANIFEST = {
    "bundle": {
        "name": "opnsense-nano",
        "version": "26.7+cvc.1",
        "platform": "any",
        "arch": "noarch",
        "build_type": "none",
        "link": "none",
    },
    "meta": {},
}


def _refused(tmp_path: Path, failure: click.ClickException, *, size: int = 32) -> str:
    archive = tmp_path / "opnsense-nano-26.7+cvc.1-any-noarch-none-none.tar.gz"
    archive.write_bytes(b"\0" * size)
    with (
        mock.patch.object(_publish, "_extract_manifest", return_value=MANIFEST),
        mock.patch.object(_publish, "_find_variant", return_value=None),
        mock.patch.object(_publish, "_publish_simple", side_effect=failure),
        mock.patch.object(_publish, "_publish_chunked", side_effect=failure),
        pytest.raises(click.ClickException) as raised,
    ):
        _publish._publish_to_server(
            server="https://dev.example.invalid",
            token="t",
            archive_paths=[archive],
            release_tag="",
            chunked_threshold=16,
            org="",
        )
    return raised.value.format_message()


def test_the_servers_answer_is_in_the_message(tmp_path):
    reason = 'upload init failed (413): {"detail":"global cache storage limit exceeded"}'
    message = _refused(tmp_path, click.ClickException(reason))
    assert message.startswith("publish completed with 1 error(s): ")
    assert "opnsense-nano==26.7+cvc.1 (any/noarch/none/none)" in message
    assert "global cache storage limit exceeded" in message


def test_a_small_bundle_reports_its_reason_too(tmp_path):
    message = _refused(tmp_path, click.ClickException("publish failed (500): boom"), size=8)
    assert message.endswith("publish failed (500): boom")
