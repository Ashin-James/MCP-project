import asyncio
import os
import sys
import json

from dotenv import load_dotenv
from openai import OpenAI
from mcp import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

load_dotenv()

# --------------------------------------------------
# Memory — tracks current owner, repo, local path
# --------------------------------------------------

memory = {
    "owner": None,
    "repo": None,
    "active_repo_path": None
}

# --------------------------------------------------
# Ollama / OpenAI-compatible client
# --------------------------------------------------

client = OpenAI(
    api_key="ollama",
    base_url="http://localhost:11434/v1"
)

# --------------------------------------------------
# Tool schemas
# --------------------------------------------------

TOOLS = [

    # --- Read ---

    {
        "type": "function",
        "function": {
            "name": "get_user_repositories",
            "description": "List public repositories for a GitHub user or organization.",
            "parameters": {
                "type": "object",
                "properties": {
                    "username": {"type": "string", "description": "GitHub username or org name"}
                },
                "required": ["username"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "get_repository_details",
            "description": "Get details about a specific GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "get_readme",
            "description": "Fetch the README of a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "get_file_content",
            "description": "Get a file or list a directory from a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "path": {"type": "string"}
                },
                "required": ["owner", "repo", "path"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "search_repositories",
            "description": "Search GitHub repositories by keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"}
                },
                "required": ["query"]
            }
        }
    },

    # --- Repository management ---

    {
        "type": "function",
        "function": {
            "name": "create_repository",
            "description": "Create a new GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "private": {"type": "boolean"}
                },
                "required": ["name"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "delete_repository",
            "description": "Delete a GitHub repository. Requires admin access.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    # --- File management ---

    {
        "type": "function",
        "function": {
            "name": "create_file",
            "description": "Create a new file in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "message": {"type": "string"}
                },
                "required": ["owner", "repo", "path", "content"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "update_file",
            "description": "Update an existing file in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "message": {"type": "string"}
                },
                "required": ["owner", "repo", "path", "content"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file from a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "path": {"type": "string"},
                    "message": {"type": "string"}
                },
                "required": ["owner", "repo", "path"]
            }
        }
    },

    # --- Branches ---

    {
        "type": "function",
        "function": {
            "name": "list_branches",
            "description": "List all branches in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "create_branch",
            "description": "Create a new branch in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "branch": {"type": "string"},
                    "from_branch": {"type": "string"}
                },
                "required": ["owner", "repo", "branch"]
            }
        }
    },

    # --- Issues ---

    {
        "type": "function",
        "function": {
            "name": "list_issues",
            "description": "List issues in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "state": {"type": "string", "description": "open, closed, or all"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "create_issue",
            "description": "Create a new issue in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "title": {"type": "string"},
                    "body": {"type": "string"}
                },
                "required": ["owner", "repo", "title"]
            }
        }
    },

    # --- Pull Requests ---

    {
        "type": "function",
        "function": {
            "name": "list_pull_requests",
            "description": "List pull requests in a GitHub repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "state": {"type": "string", "description": "open, closed, or all"}
                },
                "required": ["owner", "repo"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "create_pull_request",
            "description": "Create a pull request. head is the branch with changes, base is the target.",
            "parameters": {
                "type": "object",
                "properties": {
                    "owner": {"type": "string"},
                    "repo": {"type": "string"},
                    "title": {"type": "string"},
                    "head": {"type": "string"},
                    "base": {"type": "string"},
                    "body": {"type": "string"}
                },
                "required": ["owner", "repo", "title", "head", "base"]
            }
        }
    },

    # --- Local Git ---

    {
        "type": "function",
        "function": {
            "name": "clone_repository",
            "description": "Clone a Git repository to a local path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "repo_url": {"type": "string"},
                    "local_path": {"type": "string"}
                },
                "required": ["repo_url", "local_path"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "pull_repository",
            "description": "Pull latest changes from a local Git repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "local_path": {"type": "string"}
                },
                "required": ["local_path"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "commit_changes",
            "description": "Stage and commit all local changes in a Git repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "local_path": {"type": "string"},
                    "message": {"type": "string"}
                },
                "required": ["local_path", "message"]
            }
        }
    },

    {
        "type": "function",
        "function": {
            "name": "push_repository",
            "description": "Push local commits to the remote Git repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "local_path": {"type": "string"}
                },
                "required": ["local_path"]
            }
        }
    }

]

# --------------------------------------------------
# System prompt
# --------------------------------------------------

SYSTEM = """You are a GitHub MCP Agent.

Your job is to help users interact with GitHub repositories using MCP tools.

Available capabilities:
- Repository management (create, delete, search, details)
- File management (create, update, delete, read)
- Branch management (list, create)
- Issue management (list, create)
- Pull request management (list, create)
- Local Git operations (clone, pull, commit, push)

Rules:
- Always use MCP tools when available.
- Never claim an action succeeded unless the tool returned status: success.
- If required information is missing, ask the user.
- Remember owner, repo, and local_path from previous messages in the conversation.
- Return clear and concise responses.
- Explain errors returned by tools clearly.
- For destructive operations (delete repository, delete file), ask for confirmation first.
"""

# --------------------------------------------------
# Agent loop
# --------------------------------------------------

async def ask(session: ClientSession, history: list, user_input: str) -> str:

    memory_hint = (
        f"\n[Context — owner: {memory.get('owner')}, "
        f"repo: {memory.get('repo')}, "
        f"local_path: {memory.get('active_repo_path')}]"
    )

    history.append({
        "role": "user",
        "content": user_input + memory_hint
    })

    while True:

        response = client.chat.completions.create(
            model="qwen2.5-coder:7b",
            messages=[{"role": "system", "content": SYSTEM}] + history,
            tools=TOOLS,
            tool_choice="auto",
            temperature=0.2
        )

        msg = response.choices[0].message

        # Some local models return tool call as plain JSON text instead of tool_calls
        if not msg.tool_calls and msg.content:
            try:
                data = json.loads(msg.content)
                if "name" in data and "arguments" in data:
                    class FakeFunction:
                        name = data["name"]
                        arguments = json.dumps(data["arguments"])
                    class FakeToolCall:
                        id = "local_tool"
                        function = FakeFunction()
                    msg.tool_calls = [FakeToolCall()]
            except Exception:
                pass

        if not msg.tool_calls:
            # No tool call — final answer
            history.append({"role": "assistant", "content": msg.content})
            return msg.content or ""

        # Append assistant message with tool_calls
        history.append({
            "role": "assistant",
            "content": msg.content,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments
                    }
                }
                for tc in msg.tool_calls
            ]
        })

        # Execute each tool call
        for tc in msg.tool_calls:
            name = tc.function.name
            args = json.loads(tc.function.arguments)

            # Auto-update memory
            if "username" in args:
                memory["owner"] = args["username"]
            if "owner" in args:
                memory["owner"] = args["owner"]
            if "repo" in args:
                memory["repo"] = args["repo"]
            if "local_path" in args:
                memory["active_repo_path"] = args["local_path"]

            try:
                result = await session.call_tool(name, args)
                result_text = str(result)
            except Exception as e:
                result_text = f"Tool error: {e}"

            print(f"\n===== TOOL: {name} =====")
            print(f"Args : {args}")
            print(f"Result: {result_text}")
            print("=" * 30)

            history.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result_text
            })

        # Loop back so the LLM can respond after seeing tool results


async def main():

    server_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[server_path]
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:

            await session.initialize()

            owner_display = memory["owner"] or "not set (add GITHUB_USERNAME to .env)"
            print(f"\n🚀 GitHub MCP Agent Started")
            print(f"   GitHub user : {owner_display}")
            print("   Type 'exit' to quit\n")

            history = []

            while True:
                user_input = input("You: ").strip()

                if not user_input:
                    continue

                if user_input.lower() == "exit":
                    break

                try:
                    answer = await ask(session, history, user_input)
                    print(f"\nAssistant:\n{answer}\n")
                except Exception as e:
                    print(f"\nERROR: {e}\n")


if __name__ == "__main__":
    asyncio.run(main())