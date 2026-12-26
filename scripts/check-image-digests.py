#!/usr/bin/env python3
"""Verify that every container image in the Mattermost role is pinned by digest.

Checks both the role defaults and the rendered Docker Compose definition (with
optional services enabled) so mutable tag-only references cannot slip through
pre-commit or CI.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

IMAGE_REPO_RE = re.compile(r"^[^@\s]+\Z")
TAG_DIGEST_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}@sha256:[0-9a-f]{64}\Z")
FULL_IMAGE_RE = re.compile(
    r"^[^@\s]+:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}@sha256:[0-9a-f]{64}\Z"
)
JINJA_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
JINJA_EXPR_RE = re.compile(r"\{\{[^}]*\}\}")
JINJA_STMT_LINE_RE = re.compile(r"^\s*\{%.*%\}\s*$")
COMPOSE_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

REQUIRED_TAG_VARS = (
    "mattermost_image_tag",
    "mattermost_postgres_image_tag",
    "mattermost_caddy_image_tag",
)


def _render_env(env_template: str, defaults: dict[str, object]) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw_line in env_template.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)

        def _replace(match: re.Match[str]) -> str:
            var = match.group(1)
            val = defaults.get(var)
            return str(val) if val is not None else match.group(0)

        env[key.strip()] = JINJA_VAR_RE.sub(_replace, value.strip())
    return env


def _render_compose(compose_template: str, env: dict[str, str]) -> str:
    kept_lines = [
        line for line in compose_template.splitlines() if not JINJA_STMT_LINE_RE.match(line)
    ]
    text = "\n".join(kept_lines)

    def _sub_env(match: re.Match[str]) -> str:
        name = match.group(1)
        return env.get(name, match.group(0))

    text = COMPOSE_VAR_RE.sub(_sub_env, text)
    return JINJA_EXPR_RE.sub("placeholder", text)


def check_repo(root: Path) -> list[str]:
    """Return a list of digest-pinning errors for the repository at ``root``."""
    errors: list[str] = []
    defaults_path = root / "roles/mattermost/defaults/main.yml"
    env_path = root / "roles/mattermost/templates/env.j2"
    compose_path = root / "roles/mattermost/templates/docker-compose.yml.j2"

    for path in (defaults_path, env_path, compose_path):
        if not path.is_file():
            errors.append(f"missing required file: {path.relative_to(root)}")
    if errors:
        return errors

    defaults = yaml.safe_load(defaults_path.read_text(encoding="utf-8"))
    if not isinstance(defaults, dict):
        return [f"{defaults_path.relative_to(root)}: expected a YAML mapping"]

    repo_val = defaults.get("mattermost_image")
    if not isinstance(repo_val, str) or not IMAGE_REPO_RE.match(repo_val):
        errors.append(
            "roles/mattermost/defaults/main.yml: mattermost_image must be a "
            f"non-empty image name without '@' or whitespace (got {repo_val!r})"
        )

    for var in REQUIRED_TAG_VARS:
        val = defaults.get(var)
        if not isinstance(val, str) or not TAG_DIGEST_RE.match(val):
            errors.append(
                f"roles/mattermost/defaults/main.yml: {var} must match "
                f"<tag>@sha256:<64-hex> (got {val!r})"
            )

    env = _render_env(env_path.read_text(encoding="utf-8"), defaults)
    rendered_compose = _render_compose(compose_path.read_text(encoding="utf-8"), env)

    try:
        compose = yaml.safe_load(rendered_compose)
    except yaml.YAMLError as exc:
        errors.append(f"roles/mattermost/templates/docker-compose.yml.j2: invalid YAML: {exc}")
        return errors

    services = compose.get("services") if isinstance(compose, dict) else None
    if not isinstance(services, dict) or not services:
        errors.append("roles/mattermost/templates/docker-compose.yml.j2: no services defined")
        return errors

    for svc_name, svc in services.items():
        if not isinstance(svc, dict):
            errors.append(f"service {svc_name!r}: expected a mapping")
            continue
        image = svc.get("image")
        if not isinstance(image, str) or not FULL_IMAGE_RE.match(image):
            errors.append(
                f"roles/mattermost/templates/docker-compose.yml.j2: service {svc_name!r} "
                f"image must resolve to <image>:<tag>@sha256:<64-hex> (got {image!r})"
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root to validate (defaults to the script's repository)",
    )
    args = parser.parse_args(argv)
    errors = check_repo(args.root)
    for err in errors:
        print(f"error: {err}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
