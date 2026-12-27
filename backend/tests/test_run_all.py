"""The suite runner must never drop a test file on the way to a process."""
import pytest

from tests.run_all import TESTS, shards


@pytest.mark.parametrize("jobs", range(1, 9))
def test_every_file_runs_exactly_once(jobs):
    files = [path.name for path in TESTS.glob("test_*.py")]
    parts = shards(files, jobs)
    assert len(parts) == jobs and all(parts)
    assert sorted(name for part in parts for name in part) == sorted(files)


def test_more_processes_than_files_starts_no_empty_process():
    # pytest without arguments would run the whole suite again.
    assert shards(["a", "b"], 4) == [["a"], ["b"]]
