"""ASGI entry point. Domain, authorization, routing and storage live in aibotmanh/."""

from aibotmanh.api import create_app

app = create_app()
