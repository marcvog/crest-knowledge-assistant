from pathlib import Path

from git import Repo


def get_git_state(
    project_root: Path,
    *,
    ignore_submodules: bool = False,
) -> tuple[str, bool]:
    repo = Repo(project_root)

    return (
        repo.head.commit.hexsha,
        repo.is_dirty(
            untracked_files=True,
            submodules=not ignore_submodules,
        ),
    )
