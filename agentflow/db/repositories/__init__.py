"""One module per collection. Every write is a single-document atomic
operation, because the deployment target is a standalone mongod with no
multi-document transactions available.
"""
