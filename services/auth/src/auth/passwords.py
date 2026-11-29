from concurrent.futures import ThreadPoolExecutor

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# argon2id with the OWASP minimum (19 MiB, 2 passes, 1 lane). The library
# default (RFC 9106 low memory) needs 64 MiB per hash, too much for a pod
# limited to 256 Mi.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

# Every hash runs on one of these two threads. Capping concurrent hashes is
# not enough: glibc gives each thread its own malloc arena, which keeps the
# 19 MiB after the hash, so hashing on the 40 threads of the request
# threadpool grew the pod past its limit (measured at step 9).
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="argon2")


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_password(password: str) -> str:
    return _pool.submit(_hasher.hash, password).result()


def verify_password(password_hash: str, password: str) -> bool:
    return _pool.submit(_verify, password_hash, password).result()
