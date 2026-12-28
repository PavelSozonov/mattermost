#!/usr/bin/env python3
"""Unit tests for scripts/check-image-digests.py."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/check-image-digests.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_image_digests", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mod = _load_module()
VALID_DIGEST = "a" * 64


def _write_fixture(
    root: Path,
    *,
    defaults: str | None = None,
    env: str | None = None,
    compose: str | None = None,
) -> None:
    (root / "roles/mattermost/defaults").mkdir(parents=True, exist_ok=True)
    (root / "roles/mattermost/templates").mkdir(parents=True, exist_ok=True)
    (root / "roles/mattermost/defaults/main.yml").write_text(
        defaults
        if defaults is not None
        else (
            "mattermost_image: mattermost/mattermost-team-edition\n"
            f'mattermost_image_tag: "11.7.15@sha256:{VALID_DIGEST}"\n'
            f'mattermost_postgres_image_tag: "16-alpine@sha256:{VALID_DIGEST}"\n'
            f'mattermost_caddy_image_tag: "2-alpine@sha256:{VALID_DIGEST}"\n'
        ),
        encoding="utf-8",
    )
    (root / "roles/mattermost/templates/env.j2").write_text(
        env
        if env is not None
        else (
            "MATTERMOST_IMAGE={{ mattermost_image }}\n"
            "MATTERMOST_IMAGE_TAG={{ mattermost_image_tag }}\n"
            "POSTGRES_IMAGE_TAG={{ mattermost_postgres_image_tag }}\n"
            "CADDY_IMAGE_TAG={{ mattermost_caddy_image_tag }}\n"
        ),
        encoding="utf-8",
    )
    (root / "roles/mattermost/templates/docker-compose.yml.j2").write_text(
        compose
        if compose is not None
        else (
            "services:\n"
            "  postgres:\n"
            "    image: postgres:${POSTGRES_IMAGE_TAG}\n"
            "  mattermost:\n"
            "    image: ${MATTERMOST_IMAGE}:${MATTERMOST_IMAGE_TAG}\n"
            "{% if mattermost_edge_enabled %}\n"
            "  caddy:\n"
            "    image: caddy:${CADDY_IMAGE_TAG}\n"
            "{% endif %}\n"
        ),
        encoding="utf-8",
    )


class CheckImageDigestsTests(unittest.TestCase):
    def test_real_repository_passes(self) -> None:
        self.assertEqual(mod.check_repo(ROOT), [])

    def test_unpinned_tag_in_defaults_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                defaults=(
                    "mattermost_image: mattermost/mattermost-team-edition\n"
                    'mattermost_image_tag: "11.7.15"\n'
                    f'mattermost_postgres_image_tag: "16-alpine@sha256:{VALID_DIGEST}"\n'
                    f'mattermost_caddy_image_tag: "2-alpine@sha256:{VALID_DIGEST}"\n'
                ),
            )
            errors = mod.check_repo(root)
            self.assertTrue(any("mattermost_image_tag" in e for e in errors), errors)
            self.assertTrue(any("service 'mattermost'" in e for e in errors), errors)

    def test_uppercase_or_short_digest_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                defaults=(
                    "mattermost_image: mattermost/mattermost-team-edition\n"
                    f'mattermost_image_tag: "11.7.15@sha256:{"A" * 64}"\n'
                    'mattermost_postgres_image_tag: "16-alpine@sha256:deadbeef"\n'
                    f'mattermost_caddy_image_tag: "2-alpine@sha256:{VALID_DIGEST}"\n'
                ),
            )
            errors = mod.check_repo(root)
            self.assertTrue(any("mattermost_image_tag" in e for e in errors), errors)
            self.assertTrue(any("mattermost_postgres_image_tag" in e for e in errors), errors)

    def test_unpinned_optional_caddy_service_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                defaults=(
                    "mattermost_image: mattermost/mattermost-team-edition\n"
                    f'mattermost_image_tag: "11.7.15@sha256:{VALID_DIGEST}"\n'
                    f'mattermost_postgres_image_tag: "16-alpine@sha256:{VALID_DIGEST}"\n'
                    'mattermost_caddy_image_tag: "2-alpine"\n'
                ),
            )
            errors = mod.check_repo(root)
            self.assertTrue(any("mattermost_caddy_image_tag" in e for e in errors), errors)
            self.assertTrue(any("service 'caddy'" in e for e in errors), errors)

    def test_unpinned_extra_compose_service_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                compose=(
                    "services:\n"
                    "  postgres:\n"
                    "    image: postgres:${POSTGRES_IMAGE_TAG}\n"
                    "  mattermost:\n"
                    "    image: ${MATTERMOST_IMAGE}:${MATTERMOST_IMAGE_TAG}\n"
                    "  sidecar:\n"
                    "    image: busybox:1.36\n"
                ),
            )
            errors = mod.check_repo(root)
            self.assertTrue(any("service 'sidecar'" in e for e in errors), errors)

    def test_missing_env_wiring_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                env=(
                    "MATTERMOST_IMAGE={{ mattermost_image }}\n"
                    "MATTERMOST_IMAGE_TAG={{ mattermost_image_tag }}\n"
                    "CADDY_IMAGE_TAG={{ mattermost_caddy_image_tag }}\n"
                ),
            )
            errors = mod.check_repo(root)
            self.assertTrue(any("service 'postgres'" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
