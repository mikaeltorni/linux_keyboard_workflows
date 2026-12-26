"""Check which source text a code question may send."""

import os
import subprocess

import pytest

from src.code_review.source_context import lookup_source, project_context, repository_batches

PRIVATE = [".env", ".env.local", "keys/id_rsa", "auth.json", "my-tokens.v2.yaml", "notes.txt", "x.PEM", "run.log",
           "node_modules/a.js"]


@pytest.fixture
def repo(tmp_path):
    """Create a checkout with public, private and unusual files.
    Parameters: tmp_path - private folder.
    Returns: checkout.
    """
    print(f"{tmp_path=}")
    root = tmp_path.resolve() / "repo"
    root.mkdir()
    for name in PRIVATE:
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text("FORBIDDEN\n")
    (root / "key.py").write_text("FORBIDDEN\n-----BEGIN RSA PRIVATE KEY-----\n")
    (root / "data.bin").write_bytes(b"FORBIDDEN\0")
    (root / "link.py").symlink_to(".env")
    (root / "authors.json").write_text("one\npassword = 'FORBIDDEN'\nStraße\n")
    (root / os.fsdecode(b"caf\xe9.py")).write_text("odd = 1\n")
    subprocess.run(["git", "init", "-b", "master"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    print(f"{root=}")
    return root


def test_private_text_is_never_collected(repo):
    """Leave private files out and hide passwords in every kind of answer.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "chore: start"],
                   cwd=repo, check=True)
    for name in [*PRIVATE, "authors.json", "key.py"]:
        with (repo / name).open("a") as stream:
            stream.write("token: FORBIDDEN\n")
    project = project_context(repo)
    assert not set(PRIVATE) & set(project.files) and "link.py" not in project.files
    assert "authors.json" in project.delta and "[redacted]" in project.delta
    found = [project.delta, project.nearby, list(repository_batches(project, lambda *step: None)),
             lookup_source(project, ("read", (*PRIVATE, "../repo/.env", "link.py", *project.files))),
             lookup_source(project, ("find", "forbidden"))]
    assert "FORBIDDEN" not in str(found)
    assert lookup_source(project, ("find", "strasse"))["authors.json"].splitlines()[1:3] == ["2:[redacted]", "3:Straße"]
    print(None)


def test_unusual_name_keeps_the_others(repo):
    """Read a checkout without commits that contains a name that is not UTF-8.
    Parameters: repo - checkout.
    Returns: None.
    """
    print(f"{repo=}")
    project = project_context(repo)
    assert project.nearby == {"authors.json": "1:one\n2:[redacted]\n3:Straße"}
    print(None)
