"""The glue between a stored sync and what the student sees (task S1).

`app.workers.jobs.process_sync` calls into this package. Nothing here calls a model SDK: the
extractor and the planning agent are reached through `app.ai` and `app.agents`.
"""
