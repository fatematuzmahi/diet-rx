import os
import threading

import oracledb
from dotenv import load_dotenv

# Load variables from .env
load_dotenv()

DB_HOST = os.getenv("DB_HOST")
DB_PORT = int(os.getenv("DB_PORT", "2484"))
DB_SERVICE_NAME = os.getenv("DB_SERVICE_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")

# Speed: opening a new encrypted (TCPS) connection to the cloud database takes
# about a second, and every page makes several API calls. A small pool keeps a
# few connections open and lends them out, so most requests skip that wait.
# connection.close() on a pooled connection returns it to the pool.
# DB_POOL=0 turns the pool off (one new connection per request, as before).
_pool = None
_pool_failed = False
_pool_lock = threading.Lock()


def _pool_enabled() -> bool:
    return os.getenv("DB_POOL", "1").strip().lower() not in {"0", "false", "no", "off"}


def _create_pool():
    return oracledb.create_pool(
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
        service_name=DB_SERVICE_NAME,
        protocol="tcps",
        min=1,
        max=int(os.getenv("DB_POOL_MAX", "4")),
        increment=1,
        getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
        wait_timeout=10000,  # ms to wait for a free connection before opening a direct one
        ping_interval=60,    # check idle connections, the cloud database drops them
    )


def _pooled_connection():
    """Return a connection from the pool, or None when the pool can't be used."""
    global _pool, _pool_failed
    if _pool_failed or not _pool_enabled():
        return None
    try:
        if _pool is None:
            with _pool_lock:
                if _pool is None:
                    _pool = _create_pool()
                    print("================================")
                    print("Database Connection Pool Ready!")
                    print("================================")
        return _pool.acquire()
    except oracledb.Error as e:
        if _pool is None:
            _pool_failed = True  # don't retry the pool on every request
        print("Database pool unavailable, opening a direct connection:", e)
        return None


def get_connection():
    pooled = _pooled_connection()
    if pooled is not None:
        return pooled

    try:
        connection = oracledb.connect(
            user=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            port=DB_PORT,
            service_name=DB_SERVICE_NAME,
            protocol="tcps"
        )

        print("================================")
        print("Database Connected Successfully!")
        print("================================")

        return connection

    except oracledb.Error as e:
        print("================================")
        print("Database Connection Failed!")
        print("================================")
        print("Error:", e)

        return None


if __name__ == "__main__":
    connection = get_connection()

    if connection:
        try:
            cursor = connection.cursor()

            cursor.execute("SELECT SYSDATE FROM DUAL")
            result = cursor.fetchone()

            print("Database Time:", result[0])

            cursor.close()

        finally:
            connection.close()
            print("Database Connection Closed.")
