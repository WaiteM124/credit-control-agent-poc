"""Domain adapters. The active adapter is named in config/domain.yaml."""

from app.domains.protocol import DomainAdapter, load_adapter

__all__ = ["DomainAdapter", "load_adapter"]
