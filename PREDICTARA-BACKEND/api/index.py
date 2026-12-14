"""Entry point for Vercel: serves the FastAPI app as one serverless function."""
from app.main import app

__all__ = ["app"]
