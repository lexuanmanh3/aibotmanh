"""PostgreSQL transport for shared, parameterized AIBotManh queries."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import urlsplit


class DatabaseError(RuntimeError):
    pass


class DatabaseBusy(DatabaseError):
    pass


class DatabaseUnavailable(DatabaseError):
    pass


class DatabaseConflict(DatabaseError):
    pass


@dataclass(frozen=True)
class PostgresTarget:
    dsn: str = field(repr=False)

    def __post_init__(self):
        try:
            parts = urlsplit(self.dsn)
            if parts.scheme in ('postgres', 'postgresql') and parts.path.strip('/') and not parts.fragment:
                return
        except ValueError:
            pass
        raise ValueError('AIBOTMANH_DATABASE_URL must be a PostgreSQL URL with a database name')


ORDER_COLUMN = '_storage_order'
WRITE_LOCK = 0x4149424F544D414E


class _Row:
    def __init__(self, names, values):
        self.names = names
        self.values = values

    def __iter__(self):
        return iter(self.values)

    def __getitem__(self, key):
        if isinstance(key, str):
            return self.values[self.names.index(key)]
        return self.values[key]

    def keys(self):
        return self.names


def _rows(cursor):
    names = tuple(item.name for item in cursor.description or ())
    if ORDER_COLUMN in names:
        fields = tuple(i for i, name in enumerate(names) if name != ORDER_COLUMN)
        public = tuple(names[i] for i in fields)
        return lambda data: _Row(public, tuple(data[i] for i in fields))
    return lambda data: _Row(names, data)


class PostgresConnection:
    def __init__(self, raw):
        self.raw = raw
        self.write_locked = False

    def lock_writes(self):
        if not self.write_locked:
            self.raw.execute('SELECT pg_advisory_xact_lock(%s)', (WRITE_LOCK,))
            self.write_locked = True

    def execute(self, query, params=()):
        command = query.lstrip().split(None, 1)[0].upper()
        if query == 'BEGIN IMMEDIATE':
            return self.lock_writes()
        if query == 'BEGIN':
            return self.raw.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        if command in ('INSERT', 'UPDATE', 'DELETE', 'CREATE', 'ALTER'):
            self.lock_writes()
        # Shared statements are authored in this repository. All runtime values use parameters.
        if params:
            query = query.replace('%', '%%').replace('?', '%s')
            params = tuple(int(value) if isinstance(value, bool) else value for value in params)
        return self.raw.execute(query, params or None)


@contextmanager
def connect(target, *, read_only=False):
    try:
        import psycopg
    except ImportError:
        raise DatabaseError('Install the reviewed PostgreSQL dependencies') from None

    timeout = '2000' if read_only else '30000'
    try:
        with psycopg.connect(target.dsn, connect_timeout=5, row_factory=_rows,
                             options=f'-c search_path=public -c timezone=UTC -c statement_timeout={timeout} -c lock_timeout=15000'
                             ) as raw:
            # Each statement after waiting for the write lock must see the prior writer's commit.
            raw.isolation_level = psycopg.IsolationLevel.READ_COMMITTED
            db = PostgresConnection(raw)
            if read_only:
                db.execute('BEGIN')
            yield db
    except psycopg.IntegrityError:
        raise DatabaseConflict('PostgreSQL constraint rejected the operation') from None
    except psycopg.OperationalError as error:
        if error.sqlstate in ('40001', '40P01', '55P03'):
            raise DatabaseBusy('PostgreSQL transaction must be retried') from None
        raise DatabaseUnavailable('PostgreSQL is unavailable') from None
    except psycopg.Error as error:
        code = error.sqlstate or type(error).__name__
        raise DatabaseError(f'PostgreSQL operation failed ({code})') from None
