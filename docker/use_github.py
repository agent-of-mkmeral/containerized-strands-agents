"""GitHub GraphQL tool for Strands Agents.

A universal interface to GitHub's v4 GraphQL API. Allows agents to execute any
query or mutation, with consistent error handling and response formatting.

This is the same API surface as the `use_github` tool used by the strands-coder
agent and the skills in `skills/`, so SOPs that expect GraphQL semantics work
out of the box inside containerized agents.

Authentication:
    Uses CONTAINERIZED_AGENTS_GITHUB_TOKEN by default. Falls back to GITHUB_TOKEN.
    Set `use_pat_token=True` to prefer PAT_TOKEN (useful when the default token
    has limited scope).

Examples:
    Query repository:
        use_github(
            query_type="query",
            query='''query($owner: String!, $name: String!) {
              repository(owner: $owner, name: $name) {
                name
                description
                pullRequests(states: OPEN) { totalCount }
              }
            }''',
            variables={"owner": "strands-agents", "name": "sdk-python"},
            label="Get SDK info",
        )

    Create an issue (mutation):
        use_github(
            query_type="mutation",
            query='''mutation($repoId: ID!, $title: String!, $body: String) {
              createIssue(input: {repositoryId: $repoId, title: $title, body: $body}) {
                issue { number url }
              }
            }''',
            variables={"repoId": "...", "title": "Bug", "body": "..."},
            label="Open bug report",
        )
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import requests
from strands import tool

logger = logging.getLogger(__name__)

GITHUB_GRAPHQL_URL = "https://api.github.com/graphql"
DEFAULT_TIMEOUT = 30


def _get_token(use_pat_token: bool = False) -> str:
    """Resolve a GitHub token from the environment.

    Resolution order (when use_pat_token=False):
      1. CONTAINERIZED_AGENTS_GITHUB_TOKEN  (preferred — what the container ships with)
      2. GITHUB_TOKEN                       (Actions / generic fallback)
      3. PAT_TOKEN                          (last-resort fallback)

    When use_pat_token=True, PAT_TOKEN is tried first.
    """
    if use_pat_token:
        order = ("PAT_TOKEN", "CONTAINERIZED_AGENTS_GITHUB_TOKEN", "GITHUB_TOKEN")
    else:
        order = ("CONTAINERIZED_AGENTS_GITHUB_TOKEN", "GITHUB_TOKEN", "PAT_TOKEN")

    for var in order:
        token = os.environ.get(var)
        if token:
            return token
    return ""


@tool
def use_github(
    query_type: str,
    query: str,
    label: str,
    variables: dict[str, Any] | None = None,
    use_pat_token: bool = False,
) -> dict[str, Any]:
    """Execute a GitHub GraphQL query or mutation.

    Args:
        query_type: "query" or "mutation".
        query: The GraphQL document to execute.
        label: Human-readable description of the operation (used for logs).
        variables: Optional GraphQL variables.
        use_pat_token: Prefer PAT_TOKEN over the default token.

    Returns:
        Dict with:
          - status: "success" | "error"
          - content: list of {"text": "..."} blocks (success → JSON of `data`,
                     error → human-readable error message)

    Notes:
        - Requires a GitHub token in the environment
          (CONTAINERIZED_AGENTS_GITHUB_TOKEN, GITHUB_TOKEN, or PAT_TOKEN).
        - For mutations, the caller is responsible for verifying the target —
          there is no built-in throttle or repo-allowlist in the container tool.
    """
    if query_type not in ("query", "mutation"):
        return {
            "status": "error",
            "content": [
                {
                    "text": f"Invalid query_type '{query_type}'. Must be 'query' or 'mutation'."
                }
            ],
        }

    token = _get_token(use_pat_token=use_pat_token)
    if not token:
        return {
            "status": "error",
            "content": [
                {
                    "text": (
                        "No GitHub token found. Set CONTAINERIZED_AGENTS_GITHUB_TOKEN "
                        "(or GITHUB_TOKEN / PAT_TOKEN) to enable GitHub access."
                    )
                }
            ],
        }

    payload: dict[str, Any] = {"query": query}
    if variables:
        payload["variables"] = variables

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/vnd.github+json",
        "User-Agent": "containerized-strands-agents",
    }

    logger.info(f"use_github [{query_type}] {label}")

    try:
        resp = requests.post(
            GITHUB_GRAPHQL_URL,
            headers=headers,
            json=payload,
            timeout=DEFAULT_TIMEOUT,
        )
    except requests.RequestException as e:
        return {
            "status": "error",
            "content": [{"text": f"GitHub request failed: {e}"}],
        }

    if resp.status_code >= 400:
        return {
            "status": "error",
            "content": [
                {
                    "text": (
                        f"GitHub HTTP {resp.status_code}: {resp.text[:1000]}"
                    )
                }
            ],
        }

    try:
        body = resp.json()
    except ValueError:
        return {
            "status": "error",
            "content": [{"text": f"Invalid JSON response: {resp.text[:500]}"}],
        }

    if "errors" in body and body["errors"]:
        return {
            "status": "error",
            "content": [
                {
                    "text": "GraphQL errors:\n"
                    + json.dumps(body["errors"], indent=2)
                }
            ],
        }

    data = body.get("data")
    return {
        "status": "success",
        "content": [{"text": json.dumps(data, indent=2)}],
    }
