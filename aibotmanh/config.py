"""Validated local runtime configuration; never returns credential values."""

from dataclasses import dataclass
import os
import re


@dataclass(frozen=True)
class RuntimeSettings:
    max_body_bytes: int = 1048576
    worker_lease_seconds: int = 180
    run_mode: str = 'workspace'
    instance_id: str = ''

    @classmethod
    def from_env(cls):
        def number(name, default, minimum, maximum):
            try:
                value = int(os.getenv(name, str(default)))
                if not minimum <= value <= maximum:
                    raise ValueError()
                return value
            except ValueError as error:
                raise ValueError(f"Invalid {name}; expected {minimum}..{maximum}") from error
        mode = os.getenv('AIBOTMANH_RUN_MODE', 'workspace')
        instance = os.getenv('AIBOTMANH_INSTANCE_ID', '')
        if mode not in ('workspace', 'local-test') or (
            (mode == 'local-test' or instance) and not re.fullmatch(r'[a-f0-9]{32}', instance)
        ):
            raise ValueError('Invalid runtime mode or instance identifier')
        return cls(number('AIBOTMANH_MAX_BODY_BYTES', 1048576, 1024, 8388608),
                   number('AIBOTMANH_WORKER_LEASE_SECONDS', 180, 30, 3600), mode, instance)
