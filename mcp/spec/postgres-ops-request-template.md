# MCP-PostgreSQL-Ops request template

Use this form to describe a PostgreSQL operations request. Omit sections that do
not apply. Do not include passwords, tokens, private keys, or connection strings
that contain credentials.

## Objective

What outcome do you want? Is this a diagnosis, a proposal, or a request to make
a specific change?

## Target and scope

Name the environment, instance, database, and primary or replica as relevant.
Include the PostgreSQL version and the time window, with its time zone.

## Evidence

Describe the symptoms and when they started. Include relevant sanitized error
messages, query IDs, metrics, or incident references. Note what you already
tried and what happened.

## Constraints and approval

State whether work must be read-only, what downtime is acceptable, and what is
outside scope. Identify any change window and actions that require approval.

## Success and rollback

State what should be measured or returned to show success. If a change is
requested, describe how to back it out and how to verify recovery.
