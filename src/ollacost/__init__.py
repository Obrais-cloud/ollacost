"""ollacost — cost attribution for an Ollama fleet.

Reads an ollachronicle SQLite log and a pricing config and computes:
- cloud_equivalent_usd: what the same tokens would have cost on Claude/OpenAI/etc.
- local_power_usd: estimated electricity to serve those requests locally.
- savings_usd: cloud_equivalent - local_power.

Breakdowns by cell, task, model, and time period.
"""

__version__ = "0.1.0"
