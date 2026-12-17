# ADR 0024: no persistent database connections

Date: 2026-12-18. Status: accepted. Amends the `CONN_MAX_AGE` values in ADR 0003 and ADR 0008.

## Context
With the API served over ASGI and `CONN_MAX_AGE=60`, two users polling a room used up the
Supabase session pooler's 15 connections and requests failed with 500. Django advises turning
persistent connections off under ASGI.

## Decision
`CONN_MAX_AGE` defaults to 0. The environment variable can still override it.

## Consequences
Each request opens a connection, which adds latency to a distant database. Host the API close to
the database, and revisit connection pooling before load testing.
