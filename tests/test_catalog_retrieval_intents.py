from backend.catalog_retrieval import retrieve_catalog_context


def github_tools():
    names_and_descriptions = [
        ("list_commits", "Get list of commits of a branch in a GitHub repository."),
        ("search_commits", "Search for commits across GitHub repositories using commit search syntax."),
        ("search_repositories", "Find GitHub repositories by name, description, readme, topics, or metadata."),
        ("list_branches", "List branches in a GitHub repository."),
        ("search_issues", "Search issues using natural-language semantic matching for conceptual or paraphrased queries, for example login fails after password reset."),
        ("issue_read", "Get information about a specific issue in a GitHub repository."),
        ("list_issues", "List issues in a GitHub repository."),
        ("list_issue_fields", "List issue fields for a repository or organization."),
        ("list_issue_types", "List supported issue types for a repository or its owner organization."),
        ("pull_request_read", "Get information on a specific pull request in a GitHub repository."),
        ("list_pull_requests", "List pull requests in a GitHub repository."),
        ("search_pull_requests", "Search for pull requests in GitHub repositories using issues search syntax."),
        ("search_code", "Fast code search for finding exact symbols, functions, classes, or code patterns."),
        ("get_file_contents", "Get the contents of a file or directory from a GitHub repository."),
    ]
    return [{"key": f"github-readonly.github.{name}", "catalog": "github-readonly",
        "name": name, "description": description, "server": "github"}
        for name, description in names_and_descriptions]


def retrieve(task):
    return retrieve_catalog_context(catalog="github-readonly", task=task,
        tools=github_tools(), dependencies=[], servers=[], max_tools=8)


def selected(task):
    result = retrieve(task)
    return [node["id"].rsplit(".", 1)[-1] for node in result["nodes"] if node["type"] == "Tool"]


def test_recent_change_paraphrase_routes_to_commit_activity_not_empty_or_search():
    result = retrieve("What’s changed around here lately?")
    assert [node["id"].rsplit(".", 1)[-1] for node in result["nodes"] if node["type"] == "Tool"] == ["list_commits"]
    reason = result["nodes"][1]["metadata"]["why"]
    assert any(item.startswith("Intent expansion matches") for item in reason)
    assert not any("Task terms match tool name/ID: list, commit" in item for item in reason)


def test_temporal_event_wording_routes_to_commit_activity():
    assert selected("What landed most recently?") == ["list_commits"]


def test_explicit_pr_number_routes_to_direct_read_not_search_or_list():
    assert selected("What’s happening with PR 1?") == ["pull_request_read"]
    assert selected("Show the current status of pull request 1.") == ["pull_request_read"]


def test_repository_overview_does_not_route_to_commit_or_branch_tools():
    assert selected("Show the repository overview and its default branch.") == ["search_repositories"]


def test_repository_default_branch_attribute_paraphrase_routes_to_metadata_search():
    task = "For octocat/Hello-World, tell me what this repository is and which branch is its default."
    assert selected(task) == ["search_repositories"]
    result = retrieve(task)
    repo_tool = next(node for node in result["nodes"] if node["type"] == "Tool")
    assert any("minimal_output defaults to true" in reason for reason in repo_tool["metadata"]["why"])
    # Repository identity changes the query arguments, not the required tool capability.
    assert selected(
        "For encode/starlette, tell me what this repository is and which branch is its default."
    ) == ["search_repositories"]


def test_code_location_paraphrase_routes_to_code_search_without_generic_tool_match():
    assert selected("Where does the app decide which tools to show?") == ["search_code"]


def test_issue_search_and_explicit_issue_read_remain_distinct():
    assert selected("Did we sort out that login problem?") == ["search_issues"]
    assert selected("Get details for issue #42.") == ["issue_read"]
    assert set(selected("Find open issues about login and summarize the most relevant issue.")) == {
        "search_issues", "issue_read"}
    assert selected(
        "Locate the most relevant open issue about authentication, then read its details."
    ) == ["search_issues", "issue_read"]
    assert selected("List open issues.") == ["list_issues"]


def test_generic_about_word_does_not_add_unrelated_tools_to_vague_login_search():
    assert selected("Anything about login?") == ["search_issues"]


def test_issue_field_capability_survives_type_vocabulary_in_its_description():
    assert "list_issue_fields" in selected("Which fields are defined on issues for this repository?")


def test_explicit_list_and_search_intents_are_preserved():
    assert selected("List open pull requests.") == ["list_pull_requests"]
    assert selected("Search for pull requests mentioning login.") == ["search_pull_requests"]
