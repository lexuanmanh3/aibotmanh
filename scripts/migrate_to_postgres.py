"""Copy an offline AIBotManh SQLite workspace into a fresh PostgreSQL database."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aibotmanh.knowledge import index_version
from aibotmanh.postgres import ORDER_COLUMN
from aibotmanh.storage import (DATABASE_ERRORS, IDENTITY_TABLES, ORDERED_TABLES, SCHEMA_VERSION,
                               TABLES, PostgresTarget, connect, initialize, initialize_postgres, schema_version)
from scripts.backup_database import backup

TABLE_NAMES = tuple(statement.split('(')[0].split()[-1] for statement in TABLES
                    if not statement.startswith('CREATE VIRTUAL TABLE'))
ACTIVE = {
    'jobs': "status='running'",
    'tasks': "status IN ('running','executing')",
    'chat_usage': "state='reserved'",
    'usage_reservations': "state='reserved'",
    'openclaw_runs': "status IN ('preparing','dispatched','cancel_requested')",
    'openclaw_managed_agents': "status='pending'",
    'research_runs': "status='running'",
    'coding_runs': "status IN ('preparing','dispatching')",
    'ai_oauth_tokens': 'refresh_claim IS NOT NULL',
    'ai_oauth_attempts': 'claimed=1',
}


def validate_source(source):
    if schema_version(source) != SCHEMA_VERSION:
        raise ValueError('SQLite must use the current AIBotManh schema before import')
    tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    allowed = set(TABLE_NAMES) | {'knowledge_fts', 'knowledge_fts_data', 'knowledge_fts_idx',
                                  'knowledge_fts_content', 'knowledge_fts_docsize', 'knowledge_fts_config',
                                  'sqlite_sequence', 'sqlite_stat1', 'sqlite_stat4'}
    if not set(TABLE_NAMES).issubset(tables) or tables - allowed:
        raise ValueError('SQLite contains missing or unsupported tables')
    for table, predicate in ACTIVE.items():
        if source.execute(f'SELECT 1 FROM {table} WHERE {predicate} LIMIT 1').fetchone():
            raise ValueError(f'Stop writers and resolve active runs in {table} before import')


def copy_table(source, dest, table):
    columns = [row[1] for row in source.execute(f'PRAGMA table_info({table})')]
    expected = [row[0] for row in dest.execute(
        """SELECT column_name FROM information_schema.columns WHERE table_schema='public'
           AND table_name=? AND column_name<>? ORDER BY ordinal_position""", (table, ORDER_COLUMN))]
    if columns != expected:
        raise ValueError(f'Schema columns differ in {table}')
    ordered = table in ORDERED_TABLES
    fields = ','.join(columns)
    selected = 'rowid,' + fields if ordered else fields
    inserted = ORDER_COLUMN + ',' + fields if ordered else fields
    returned = ORDER_COLUMN + ' AS imported_order,' + fields if ordered else fields
    placeholders = ','.join('?' for _ in range(len(columns) + ordered))
    count = 0
    for row in source.execute(f'SELECT {selected} FROM {table} ORDER BY rowid'):
        values = tuple(row)
        if any(isinstance(value, str) and '\x00' in value for value in values):
            raise ValueError(f'SQLite text with a null character cannot be imported from {table}')
        written = dest.execute(f'INSERT INTO {table}({inserted}) VALUES({placeholders}) RETURNING {returned}',
                               values).fetchone()
        if tuple(written) != values:
            raise ValueError(f'Imported values differ in {table}')
        if table == 'knowledge_versions':
            index_version(dest, row['id'], row['content'])
        count += 1
    if dest.execute(f'SELECT count(*) FROM {table}').fetchone()[0] != count:
        raise ValueError(f'Imported row count differs in {table}')
    if table in IDENTITY_TABLES or ordered:
        column = ORDER_COLUMN if ordered else 'id'
        last = dest.execute(f'SELECT COALESCE(max({column}),0) FROM {table}').fetchone()[0]
        # RESTART is transactional. Explicit IDs do not advance identity sequences on import.
        next_id = max(1, last + 1)
        dest.execute(f'ALTER TABLE {table} ALTER COLUMN {column} RESTART WITH {next_id}')
    return count


def migrate(source_path, target):
    with tempfile.TemporaryDirectory(prefix='aibotmanh-pg-import-') as temporary:
        snapshot = Path(temporary) / 'source.sqlite'
        backup(source_path, snapshot)
        with connect(snapshot, read_only=True) as source:
            version = schema_version(source)
            core = {row[0] for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('projects','tasks','memory')")}
            if version > SCHEMA_VERSION or core != {'projects', 'tasks', 'memory'}:
                raise ValueError('Unsupported AIBotManh SQLite source')
        if version < SCHEMA_VERSION:
            initialize(snapshot)
        with connect(snapshot, read_only=True) as source, connect(target) as dest:
            validate_source(source)
            initialize_postgres(dest, importing=True)
            return {name: copy_table(source, dest, name) for name in TABLE_NAMES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path, help='SQLite file with all app writers stopped')
    args = parser.parse_args()
    supplied = os.getenv('AIBOTMANH_POSTGRES_IMPORT_URL', '')
    if not supplied:
        parser.error('Set AIBOTMANH_POSTGRES_IMPORT_URL for the dedicated empty target')
    try:
        summary = migrate(args.source, PostgresTarget(supplied))
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f'Import stopped: {error}\n')
    except (*DATABASE_ERRORS, OSError):
        parser.exit(1, 'Import stopped: database or file operation failed\n')
    print(json.dumps({'status': 'imported', 'verified_rows': summary}, indent=2))


if __name__ == '__main__':
    main()
