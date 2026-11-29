import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from auth import passwords


def test_hash_and_verify() -> None:
    stored = passwords.hash_password("correct horse")
    assert passwords.verify_password(stored, "correct horse")
    assert not passwords.verify_password(stored, "wrong horse")


def test_hashing_stays_on_two_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    threads: set[int] = set()
    real_hasher = passwords._hasher

    class RecordingHasher:
        def hash(self, password: str) -> str:
            threads.add(threading.get_ident())
            return real_hasher.hash(password)

    monkeypatch.setattr(passwords, "_hasher", RecordingHasher())
    with ThreadPoolExecutor(max_workers=16) as callers:
        list(callers.map(passwords.hash_password, ["correct horse"] * 32))
    assert 1 <= len(threads) <= 2
