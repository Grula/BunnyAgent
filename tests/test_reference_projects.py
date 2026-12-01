"""Read-only reference projects attached to a chat (core/agent/reference_projects.py)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import bunnyagent.core  # noqa: F401  (registers the built-in tools)
import bunnyagent.core.database as db
from bunnyagent.core.agent import reference_projects as refs
from bunnyagent.core.agent.capability_manifest import build_runtime_system_prompt
from bunnyagent.core.agent.context import AgentContext
from bunnyagent.core.agent.tools.code_search import code_search
from bunnyagent.core.agent.tools.registry import registry


@pytest.fixture
def projects(tmp_path):
    """A workspace and two reference projects side by side, like ~/projects/*."""
    root = tmp_path / "projects"
    workspace, ref_a, ref_b = root / "app", root / "lib-a", root / "lib-b"
    for folder in (workspace, ref_a, ref_b):
        folder.mkdir(parents=True)
    (ref_a / "auth.py").write_text("def verify_token(token):\n    return token == 'ok'\n", encoding="utf-8")
    (ref_b / "notes.md").write_text("keep me\n", encoding="utf-8")
    return SimpleNamespace(workspace=workspace, a=ref_a, b=ref_b)


def _context(projects, references=None) -> AgentContext:
    context = AgentContext(workspace=projects.workspace, system_prompt="You are an engineer.")
    chosen = [projects.a, projects.b] if references is None else references
    context.metadata["reference_paths"] = [str(p) for p in chosen]
    return context


class TestValidation:
    def test_normalises_and_deduplicates(self, projects):
        paths = refs.validate_reference_paths(
            [str(projects.a), f"{projects.a}/", " ", str(projects.b)], str(projects.workspace)
        )
        assert paths == [str(projects.a.resolve()), str(projects.b.resolve())]

    @pytest.mark.parametrize(
        ("make", "message"),
        [
            (lambda p: "lib-a", "not an absolute path"),
            (lambda p: str(p.a / "missing"), "not an existing folder"),
            (lambda p: str(p.a / "auth.py"), "not an existing folder"),
            (lambda p: str(p.workspace), "is the workspace or contains it"),
            (lambda p: str(p.workspace.parent), "is the workspace or contains it"),
            (lambda p: (p.workspace / "vendor").mkdir() or str(p.workspace / "vendor"), "inside the workspace"),
        ],
    )
    def test_refuses_what_cannot_be_a_reference(self, projects, make, message):
        with pytest.raises(ValueError, match=message):
            refs.validate_reference_paths([make(projects)], str(projects.workspace))

    def test_a_chat_without_a_workspace_is_checked_against_the_server_folder(self, projects, monkeypatch):
        monkeypatch.chdir(projects.workspace)
        with pytest.raises(ValueError, match="is the workspace or contains it"):
            refs.validate_reference_paths([str(projects.workspace.parent)], "")
        assert refs.validate_reference_paths([str(projects.a)], "") == [str(projects.a.resolve())]

    def test_caps_the_number_of_references(self, tmp_path):
        folders = []
        for index in range(refs.MAX_REFERENCES + 1):
            folder = tmp_path / f"p{index}"
            folder.mkdir()
            folders.append(str(folder))
        with pytest.raises(ValueError, match="at most"):
            refs.validate_reference_paths(folders, str(tmp_path / "ws"))

    def test_stored_value_round_trips_and_tolerates_junk(self):
        assert refs.parse_reference_paths(refs.dump_reference_paths(["/a", "/b"])) == ["/a", "/b"]
        assert refs.dump_reference_paths([]) == ""
        assert refs.parse_reference_paths("") == []
        assert refs.parse_reference_paths("not json") == []
        assert refs.parse_reference_paths('{"a": 1}') == []


class TestWriteGuard:
    @pytest.mark.parametrize(
        ("tool", "make_args"),
        [
            ("write", lambda p: {"file_path": str(p.a / "new.py"), "content": "x"}),
            ("edit", lambda p: {"file_path": str(p.b / "notes.md"), "old_string": "keep", "new_string": "drop"}),
            ("write", lambda p: {"file_path": "../lib-a/new.py", "content": "x"}),  # relative to the workspace
            ("bash", lambda p: {"command": "touch new.txt", "workdir": str(p.a)}),
            ("bash", lambda p: {"command": f"python3 -c 'import sys; sys.path.insert(0, \"{p.a}\"); import auth'"}),
            ("bash", lambda p: {"command": f"find {p.a} -name '*.pyc' -delete"}),
            ("bash", lambda p: {"command": f"rm {p.b}/notes.md"}),
            ("bash", lambda p: {"command": "sed -i s/keep/drop/ ../lib-b/notes.md"}),
            ("run_tests", lambda p: {"workdir": str(p.a)}),
            ("spreadsheet_export", lambda p: {"file_path": "data.csv", "output_path": str(p.a / "out.xlsx")}),
        ],
    )
    def test_changes_to_a_reference_are_refused(self, projects, tool, make_args):
        refusal = refs.write_refusal(tool, make_args(projects), _context(projects))
        assert refusal and refusal.startswith("Error:") and "read-only" in refusal

    @pytest.mark.parametrize(
        ("tool", "args"),
        [
            ("write", {"file_path": "src/new.py", "content": "x"}),
            ("edit", {"file_path": "README.md", "old_string": "a", "new_string": "b"}),
            ("bash", {"command": "pytest -q"}),
            ("read", {"file_path": "/anything"}),
        ],
    )
    def test_the_workspace_stays_writable(self, projects, tool, args):
        assert refs.write_refusal(tool, args, _context(projects)) is None

    def test_a_chat_without_references_is_unaffected(self, projects):
        context = _context(projects, references=[])
        assert refs.write_refusal("write", {"file_path": str(projects.a / "x"), "content": "x"}, context) is None

    async def test_refused_before_approval_and_nothing_written(self, projects):
        asked = []

        async def confirm(*args, **kwargs):
            asked.append(args)
            return True

        context = _context(projects)
        context.confirm_callback = confirm
        target = projects.b / "notes.md"

        result = await registry.execute("write", {"file_path": str(target), "content": "gone"}, context=context)

        assert str(result).startswith("Error:") and "reference project" in str(result)
        assert asked == []  # the user is never asked to approve a refused change
        assert target.read_text(encoding="utf-8") == "keep me\n"


class TestReadOnlyShell:
    @pytest.mark.parametrize(
        "command",
        [
            "ls -la {a}",
            "find {a} -name '*.py' -not -path '*/node_modules/*' 2>/dev/null | head -50",
            "cat {a}/auth.py | grep -n verify",
            "git -C {a} log --oneline -5",
            "cd {a} && git show HEAD --stat && git diff HEAD~1 -- auth.py",
            "grep -rn verify_token {a} 2>&1 | sort | uniq -c",
            "wc -l {a}/*.py; tree -L 2 ../lib-a",
            'grep -rnE "verify|token" {a}',
            "grep -n 'import x;' {a}/auth.py",
            'grep -rn "=>" {a}',
            "rg -n verify {a} | sort -n | uniq",
            "git --no-pager -C {a} log -p -- auth.py 2>/dev/null",
        ],
    )
    def test_reading_commands_may_touch_a_reference(self, projects, command):
        text = command.format(a=projects.a)
        assert refs.is_read_only_command(text)
        assert refs.write_refusal("bash", {"command": text}, _context(projects)) is None

    def test_a_read_only_command_may_run_inside_a_reference(self, projects):
        args = {"command": "git log --oneline -3 && ls", "workdir": str(projects.a)}
        assert refs.write_refusal("bash", args, _context(projects)) is None

    @pytest.mark.parametrize(
        "command",
        [
            "echo hi > {a}/x.txt",
            "cat {a}/auth.py >> notes.txt",
            "sed -i s/ok/no/ {a}/auth.py",
            "cp {a}/auth.py {a}/auth2.py",
            "rm -rf {a}",
            "find {a} -name '*.py' -exec rm {{}} +",
            "ls $(touch {a}/x)",
            "ls `touch {a}/x`",
            "sort -o {a}/auth.py {a}/auth.py",
            "git -C {a} commit -am x",
            "git -C {a} checkout .",
            "cat <<EOF > {a}/x\nhi\nEOF",
            "cd {a} && pytest -q",
            "tee {a}/x < /dev/null",
            "cat {a}/auth.py > /dev/null_copy",
            "ls & rm -rf {a}",
            "cat x&rm -rf {a}",
            "sort -uo {a}/auth.py {a}/auth.py",
            "sort -T {a} {a}/auth.py",
            "tree -o {a}/out.txt {a}",
            "uniq {a}/auth.py {a}/copy.py",
            "rg --pre rm verify {a}",
            "git -C {a} diff --output={a}/x.patch",
            'GIT_EXTERNAL_DIFF="rm -rf" git -C {a} diff',
            "git -c core.fsmonitor=touch -C {a} status",
            "git -C {a} grep -Ovim verify",
            "LC_ALL=C ls {a}",
            "ls ({a})",
            "file -C -m {a}/magic",
        ],
    )
    def test_commands_that_could_write_stay_refused(self, projects, command):
        text = command.format(a=projects.a)
        assert not refs.is_read_only_command(text)
        assert refs.write_refusal("bash", {"command": text}, _context(projects))

    def test_tests_never_run_in_a_reference(self, projects):
        context = _context(projects)
        assert refs.write_refusal("run_tests", {"workdir": str(projects.a)}, context)
        assert refs.write_refusal("run_tests", {"target": f"tests/test_x.py {projects.a}/tests"}, context)
        assert refs.write_refusal("run_tests", {"target": "../lib-a/tests::test_one"}, context)
        assert refs.write_refusal("run_tests", {"command": f"cd {projects.a} && python3 -m pytest"}, context)
        assert refs.write_refusal("run_tests", {"target": "tests/test_x.py"}, context) is None

    def test_a_sibling_with_a_longer_name_is_not_the_reference(self, tmp_path):
        # Workspace app-v2 next to reference app: the workspace's own commands must run.
        app, app_v2 = tmp_path / "app", tmp_path / "app-v2"
        app.mkdir()
        app_v2.mkdir()
        context = AgentContext(workspace=app_v2)
        context.metadata["reference_paths"] = [str(app)]
        assert refs.write_refusal("bash", {"command": f"cd {app_v2} && npm install"}, context) is None
        assert refs.write_refusal("bash", {"command": f"rm -rf {app}/node_modules"}, context)
        assert refs.write_refusal("bash", {"command": f"rm -rf '{app}'"}, context)


class TestPromptAndSearch:
    def test_the_system_prompt_lists_the_references_once(self, projects):
        context = _context(projects)
        prompt = build_runtime_system_prompt(context)
        assert refs.SECTION_HEADING in prompt
        assert str(projects.a) in prompt and str(projects.b) in prompt
        assert "code_search(project=" in prompt
        context.system_prompt = prompt
        assert build_runtime_system_prompt(context).count(refs.SECTION_HEADING) == 1

    def test_no_section_without_references(self, projects):
        assert refs.SECTION_HEADING not in build_runtime_system_prompt(_context(projects, references=[]))

    async def test_code_search_reads_a_reference_project(self, projects, tmp_path, monkeypatch):
        monkeypatch.setenv("HOME", str(tmp_path / "home"))  # the index lives in ~/.bunnyagent
        context = _context(projects)

        found = await code_search("verify_token", project=str(projects.a), context=context)

        assert "auth.py" in found
        assert sorted(p.name for p in projects.a.iterdir()) == ["auth.py"]  # nothing written into it

    async def test_code_search_refuses_a_folder_that_is_not_attached(self, projects):
        result = await code_search("anything", project="/etc", context=_context(projects))
        assert result.startswith("Error:") and "not a reference project" in result


@pytest.fixture
async def session_db(monkeypatch, projects):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(db.Conversation(session_id="s1", user_id=1, workspace=str(projects.workspace)))
        await session.commit()
    yield factory
    await engine.dispose()


class TestSessionApi:
    async def test_attach_list_and_clear(self, session_db, projects):
        from bunnyagent.serve.api.session import UpdateSessionRequest, update_session

        user = SimpleNamespace(id=1)
        async with session_db() as session:
            response = await update_session(
                "s1", UpdateSessionRequest(reference_paths=[str(projects.a), str(projects.b)]), user, session
            )
        assert response.reference_paths == [str(projects.a.resolve()), str(projects.b.resolve())]

        async with session_db() as session:
            cleared = await update_session("s1", UpdateSessionRequest(reference_paths=[]), user, session)
        assert cleared.reference_paths == []

    async def test_an_invalid_reference_is_a_400(self, session_db, projects):
        from bunnyagent.serve.api.session import UpdateSessionRequest, update_session

        async with session_db() as session:
            with pytest.raises(HTTPException) as raised:
                await update_session(
                    "s1",
                    UpdateSessionRequest(reference_paths=[str(projects.workspace)]),
                    SimpleNamespace(id=1),
                    session,
                )
        assert raised.value.status_code == 400
        assert "workspace" in raised.value.detail


def test_sub_agents_inherit_the_references():
    source = Path(__file__).resolve().parents[1] / "src" / "bunnyagent" / "core" / "agent" / "agents.py"
    assert 'sub_context.metadata["reference_paths"]' in source.read_text(encoding="utf-8")
