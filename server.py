import os
import sys
import base64
import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from git import Repo
from git.exc import GitCommandError, InvalidGitRepositoryError

load_dotenv()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

HEADERS = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json"
}

mcp = FastMCP("github-server")


# --------------------------------------------------
# GitHub HTTP helper
# --------------------------------------------------

def github(url, params=None, method="GET", json=None):
    with httpx.Client(timeout=30) as client:
        r = client.request(method, url, headers=HEADERS, params=params, json=json)

        if r.status_code == 204:
            return {"status": "success"}

        if r.status_code >= 400:
            try:
                detail = r.json().get("message", r.text)
            except Exception:
                detail = r.text
            return {"status": "error", "code": r.status_code, "message": detail}

        return r.json()


def is_error(data):
    """Check if a github() response is an error dict."""
    return isinstance(data, dict) and data.get("status") == "error"


def get_default_branch(owner: str, repo: str) -> str:
    data = github(f"https://api.github.com/repos/{owner}/{repo}")
    if is_error(data):
        return "main"
    return data.get("default_branch", "main")


# --------------------------------------------------
# Read Tools
# --------------------------------------------------

@mcp.tool()
def get_user_repositories(username: str) -> dict:
    """List public repositories for a GitHub user or organization."""
    data = github(
        f"https://api.github.com/users/{username}/repos",
        params={"per_page": 30, "sort": "updated"}
    )
    if is_error(data):
        return data
    return [
        {
            "name": r["name"],
            "description": r.get("description"),
            "stars": r["stargazers_count"],
            "forks": r["forks_count"],
            "language": r.get("language"),
        }
        for r in data
    ]


@mcp.tool()
def get_repository_details(owner: str, repo: str) -> dict:
    """Get details about a specific GitHub repository."""
    r = github(f"https://api.github.com/repos/{owner}/{repo}")
    if is_error(r):
        return r
    return {
        "name": r["name"],
        "description": r.get("description"),
        "stars": r["stargazers_count"],
        "forks": r["forks_count"],
        "language": r.get("language"),
        "topics": r.get("topics", []),
        "license": r["license"]["name"] if r.get("license") else None,
    }


@mcp.tool()
def get_readme(owner: str, repo: str) -> str:
    """Fetch the README of a GitHub repository."""
    data = github(f"https://api.github.com/repos/{owner}/{repo}/readme")
    if is_error(data):
        return str(data)
    return base64.b64decode(data["content"]).decode("utf-8", errors="replace")


@mcp.tool()
def get_file_content(owner: str, repo: str, path: str) -> str:
    """Fetch a specific file or list a directory from a GitHub repository."""
    data = github(f"https://api.github.com/repos/{owner}/{repo}/contents/{path}")
    if is_error(data):
        return str(data)
    if isinstance(data, list):
        return "\n".join(
            f"[{'DIR' if i['type'] == 'dir' else 'FILE'}] {i['name']}"
            for i in data
        )
    if "content" in data:
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    return str(data)


@mcp.tool()
def search_repositories(query: str) -> list:
    """Search GitHub repositories by keyword."""
    data = github(
        "https://api.github.com/search/repositories",
        params={"q": query, "per_page": 10, "sort": "stars"}
    )
    if is_error(data):
        return [data]
    return [
        {
            "name": r["full_name"],
            "description": r.get("description"),
            "stars": r["stargazers_count"],
            "language": r.get("language"),
        }
        for r in data.get("items", [])
    ]


# --------------------------------------------------
# Repository Management
# --------------------------------------------------

@mcp.tool()
def create_repository(name: str, description: str = "", private: bool = False) -> dict:
    """Create a new GitHub repository for the authenticated user."""
    data = github(
        "https://api.github.com/user/repos",
        method="POST",
        json={"name": name, "description": description, "private": private, "auto_init": True}
    )
    if is_error(data):
        return data
    return {
        "name": data["full_name"],
        "url": data["html_url"],
        "private": data["private"],
        "description": data.get("description"),
    }


@mcp.tool()
def delete_repository(owner: str, repo: str) -> dict:
    """Delete a GitHub repository. Requires admin access."""
    return github(f"https://api.github.com/repos/{owner}/{repo}", method="DELETE")


@mcp.tool()
def create_file(owner: str, repo: str, path: str, content: str, message: str = "") -> dict:
    """Create a new file in a GitHub repository."""
    existing = github(f"https://api.github.com/repos/{owner}/{repo}/contents/{path}")
    if not is_error(existing):
        return {"status": "error", "message": f"File '{path}' already exists. Use update_file instead."}

    commit_message = message or f"Create {path}"
    encoded = base64.b64encode(content.encode()).decode()
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/contents/{path}",
        method="PUT",
        json={"message": commit_message, "content": encoded}
    )
    if is_error(data):
        return data
    return {
        "status": "success",
        "path": data["content"]["path"],
        "url": data["content"]["html_url"],
        "commit": data["commit"]["sha"]
    }


@mcp.tool()
def update_file(owner: str, repo: str, path: str, content: str, message: str = "") -> dict:
    """Update an existing file in a GitHub repository."""
    existing = github(f"https://api.github.com/repos/{owner}/{repo}/contents/{path}")
    if is_error(existing):
        return {"status": "error", "message": f"File not found: {path}"}

    sha = existing["sha"]
    commit_message = message or f"Update {path}"
    encoded = base64.b64encode(content.encode()).decode()
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/contents/{path}",
        method="PUT",
        json={"message": commit_message, "content": encoded, "sha": sha}
    )
    if is_error(data):
        return data
    return {
        "status": "success",
        "path": data["content"]["path"],
        "url": data["content"]["html_url"],
        "commit": data["commit"]["sha"]
    }


@mcp.tool()
def delete_file(owner: str, repo: str, path: str, message: str = "") -> dict:
    """Delete a file from a GitHub repository."""
    existing = github(f"https://api.github.com/repos/{owner}/{repo}/contents/{path}")
    if is_error(existing):
        return {"status": "error", "message": f"File not found: {path}"}

    sha = existing["sha"]
    commit_message = message or f"Delete {path}"
    return github(
        f"https://api.github.com/repos/{owner}/{repo}/contents/{path}",
        method="DELETE",
        json={"message": commit_message, "sha": sha}
    )


# --------------------------------------------------
# Branch Management
# --------------------------------------------------

@mcp.tool()
def list_branches(owner: str, repo: str) -> list:
    """List all branches in a GitHub repository."""
    data = github(f"https://api.github.com/repos/{owner}/{repo}/branches")
    if is_error(data):
        return [data]
    return [{"name": b["name"], "sha": b["commit"]["sha"]} for b in data]


@mcp.tool()
def create_branch(owner: str, repo: str, branch: str, from_branch: str = "") -> dict:
    """Create a new branch in a GitHub repository from an existing branch."""
    source = from_branch if from_branch else get_default_branch(owner, repo)
    ref_data = github(f"https://api.github.com/repos/{owner}/{repo}/git/ref/heads/{source}")
    if is_error(ref_data):
        return {"status": "error", "message": f"Source branch '{source}' not found."}

    sha = ref_data["object"]["sha"]
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/git/refs",
        method="POST",
        json={"ref": f"refs/heads/{branch}", "sha": sha}
    )
    if is_error(data):
        return data
    return {"status": "success", "branch": branch, "from": source, "sha": sha}


# --------------------------------------------------
# Issues
# --------------------------------------------------

@mcp.tool()
def list_issues(owner: str, repo: str, state: str = "open") -> list:
    """List issues in a GitHub repository. State: open, closed, or all."""
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/issues",
        params={"state": state, "per_page": 20}
    )
    if is_error(data):
        return [data]
    return [
        {
            "number": i["number"],
            "title": i["title"],
            "state": i["state"],
            "author": i["user"]["login"],
            "url": i["html_url"]
        }
        for i in data
        if "pull_request" not in i
    ]


@mcp.tool()
def create_issue(owner: str, repo: str, title: str, body: str = "") -> dict:
    """Create a new issue in a GitHub repository."""
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/issues",
        method="POST",
        json={"title": title, "body": body}
    )
    if is_error(data):
        return data
    return {
        "status": "success",
        "number": data["number"],
        "title": data["title"],
        "url": data["html_url"]
    }


# --------------------------------------------------
# Pull Requests
# --------------------------------------------------

@mcp.tool()
def list_pull_requests(owner: str, repo: str, state: str = "open") -> list:
    """List pull requests in a GitHub repository. State: open, closed, or all."""
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/pulls",
        params={"state": state, "per_page": 20}
    )
    if is_error(data):
        return [data]
    return [
        {
            "number": pr["number"],
            "title": pr["title"],
            "state": pr["state"],
            "author": pr["user"]["login"],
            "head": pr["head"]["ref"],
            "base": pr["base"]["ref"],
            "url": pr["html_url"]
        }
        for pr in data
    ]


@mcp.tool()
def create_pull_request(owner: str, repo: str, title: str, head: str, base: str, body: str = "") -> dict:
    """Create a pull request. head is the branch with changes, base is the target branch."""
    data = github(
        f"https://api.github.com/repos/{owner}/{repo}/pulls",
        method="POST",
        json={"title": title, "head": head, "base": base, "body": body}
    )
    if is_error(data):
        return data
    return {
        "status": "success",
        "number": data["number"],
        "title": data["title"],
        "url": data["html_url"],
        "head": data["head"]["ref"],
        "base": data["base"]["ref"]
    }


# --------------------------------------------------
# Local Git Operations
# --------------------------------------------------

@mcp.tool()
def clone_repository(repo_url: str, local_path: str) -> dict:
    """Clone a Git repository to a local path."""
    try:
        if os.path.exists(local_path):
            return {"status": "error", "message": f"Path already exists: {local_path}"}
        Repo.clone_from(repo_url, local_path)
        return {"status": "success", "message": "Repository cloned successfully", "local_path": local_path}
    except GitCommandError as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def pull_repository(local_path: str) -> dict:
    """Pull latest changes from a local Git repository."""
    try:
        repo = Repo(local_path)
        result = repo.remotes.origin.pull()
        return {"status": "success", "message": "Pull completed", "result": [str(i) for i in result]}
    except InvalidGitRepositoryError:
        return {"status": "error", "message": f"Invalid Git repository: {local_path}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def commit_changes(local_path: str, message: str) -> dict:
    """Stage and commit all local changes in a Git repository."""
    try:
        repo = Repo(local_path)
        if not repo.is_dirty(untracked_files=True):
            return {"status": "error", "message": "No changes to commit"}
        repo.git.add(A=True)
        commit = repo.index.commit(message)
        return {"status": "success", "commit_hash": commit.hexsha, "message": commit.message.strip()}
    except InvalidGitRepositoryError:
        return {"status": "error", "message": f"Invalid Git repository: {local_path}"}
    except GitCommandError as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@mcp.tool()
def push_repository(local_path: str) -> dict:
    """Push local commits to the remote Git repository."""
    try:
        repo = Repo(local_path)
        result = repo.remotes.origin.push()
        return {"status": "success", "message": "Push completed", "result": [str(i) for i in result]}
    except InvalidGitRepositoryError:
        return {"status": "error", "message": f"Invalid Git repository: {local_path}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


if __name__ == "__main__":
    print("GitHub MCP server starting...", file=sys.stderr)
    mcp.run(transport="stdio")