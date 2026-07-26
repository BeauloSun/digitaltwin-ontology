"""Explicit PostgreSQL schema v6 for authoritative Manju control data."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Final

from manju_backend.ports import (
    PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
)
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction

SCHEMA_VERSION: Final = 6
CORE_SCHEMA: Final = "manju"
TOPIC_DATA_SCHEMA: Final = "topic_data"
_SCHEMA_COMPONENT: Final = "core"

_EXPECTED_TABLE_COLUMNS: Final[dict[str, frozenset[str]]] = {
    "schema_versions": frozenset({"component", "version", "applied_at"}),
    "resources": frozenset(
        {
            "resource_id",
            "resource_type",
            "name",
            "description",
            "status",
            "source_version",
            "created_at",
            "updated_at",
        }
    ),
    "projects": frozenset({"resource_id", "parent_project_resource_id"}),
    "definition_versions": frozenset(
        {"resource_id", "version", "spec", "content_hash", "created_at"}
    ),
    "topics": frozenset(
        {
            "resource_id",
            "parent_topic_resource_id",
            "topic_template_resource_id",
            "topic_template_version",
        }
    ),
    "entities": frozenset({"resource_id", "owning_topic_resource_id"}),
    "topic_storage_bindings": frozenset(
        {
            "topic_resource_id",
            "storage_kind",
            "connection_role",
            "namespace",
            "configuration",
            "created_at",
            "updated_at",
        }
    ),
    "view_bindings": frozenset(
        {
            "target_resource_id",
            "surface",
            "target_kind",
            "view_resource_id",
            "view_version",
            "binding_version",
            "created_at",
            "updated_at",
        }
    ),
    "connections": frozenset(
        {
            "source_resource_id",
            "connection_type_resource_id",
            "target_resource_id",
            "state",
            "authority_revision",
            "provenance_refs",
            "created_at",
            "updated_at",
        }
    ),
    "semantic_card_generator_profile_state": frozenset(
        {
            "singleton",
            "generator_profile_hash",
            "activation_revision",
            "activated_at",
        }
    ),
    "semantic_card_generation_jobs": frozenset(
        {
            "generation_job_id",
            "resource_id",
            "resource_source_version",
            "source_input_hash",
            "generator_profile_hash",
            "activation_revision",
            "available_at",
            "claimed_at",
            "claim_token",
            "lease_expires_at",
            "attempts",
            "completed_at",
            "completion_reason",
            "last_error",
            "created_at",
        }
    ),
    "semantic_card_versions": frozenset(
        {
            "resource_id",
            "card_version",
            "generation_job_id",
            "resource_source_version",
            "resource_type",
            "schema_version",
            "card",
            "source_input_hash",
            "card_content_hash",
            "embedding_content_hash",
            "generator_profile_hash",
            "generator_version",
            "provider",
            "model",
            "prompt_version",
            "created_at",
        }
    ),
    "semantic_card_heads": frozenset(
        {
            "resource_id",
            "card_version",
            "updated_at",
        }
    ),
    "semantic_card_projection_outbox": frozenset(
        {
            "outbox_id",
            "resource_id",
            "card_version",
            "available_at",
            "claimed_at",
            "claim_token",
            "lease_expires_at",
            "attempts",
            "completed_at",
            "last_error",
            "created_at",
        }
    ),
    "resource_projection_outbox": frozenset(
        {
            "outbox_id",
            "resource_id",
            "source_version",
            "event_type",
            "payload",
            "available_at",
            "claimed_at",
            "claim_token",
            "lease_expires_at",
            "attempts",
            "completed_at",
            "last_error",
            "created_at",
        }
    ),
    "connection_projection_outbox": frozenset(
        {
            "outbox_id",
            "source_resource_id",
            "connection_type_resource_id",
            "target_resource_id",
            "authority_revision",
            "available_at",
            "claimed_at",
            "claim_token",
            "lease_expires_at",
            "attempts",
            "completed_at",
            "last_error",
            "created_at",
        }
    ),
}

_EXPECTED_INDEXES: Final = frozenset(
    {
        "resources_type_status_idx",
        "resources_normalized_name_idx",
        "connection_types_normalized_name_unique",
        "projects_parent_idx",
        "definition_versions_resource_version_idx",
        "topics_parent_idx",
        "topics_template_idx",
        "entities_owning_topic_idx",
        "view_bindings_view_idx",
        "connections_active_source_idx",
        "connections_active_target_idx",
        "semantic_card_generation_jobs_unique",
        "semantic_card_generation_jobs_pending_idx",
        "semantic_card_versions_source_idx",
        "semantic_card_projection_outbox_version_unique",
        "semantic_card_projection_outbox_pending_idx",
        "resource_projection_outbox_event_unique",
        "resource_projection_outbox_pending_idx",
        "connection_projection_outbox_revision_unique",
        "connection_projection_outbox_pending_idx",
    }
)

_EXPECTED_CONSTRAINTS: Final = frozenset(
    {
        "resources_concrete_resource_type",
        "topics_template_version_fk",
        "entities_resource_id_fkey",
        "topic_storage_bindings_storage_kind_check",
        "view_bindings_distinct_resources",
        "connections_state_check",
        "connections_provenance_refs_array",
        "semantic_card_generator_profile_state_singleton",
        "semantic_card_generator_profile_state_initialized",
        "semantic_card_generation_jobs_claim_state",
        "semantic_card_generation_jobs_activation_revision_positive",
        "semantic_card_versions_card_object",
        "semantic_card_versions_generation_job_unique",
        "semantic_card_heads_version_fk",
        "semantic_card_projection_outbox_version_fk",
        "semantic_card_projection_outbox_claim_state",
        "connection_projection_outbox_connection_fk",
    }
)


def _system_connection_type_seed_statements() -> tuple[str, ...]:
    """Build deterministic, idempotent bootstrap statements for hierarchy types."""

    rows = (
        (
            str(PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID),
            "Project contains Project",
            "System relationship used for the Project hierarchy.",
            "project",
        ),
        (
            str(TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID),
            "Topic contains Topic",
            "System relationship used for the Topic hierarchy.",
            "topic",
        ),
    )
    statements: list[str] = []
    for resource_id, name, description, domain_type in rows:
        spec_json = json.dumps(
            {
                "directionality": "directed",
                "allowed_source_types": [domain_type],
                "allowed_target_types": [domain_type],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        content_hash = hashlib.sha256(spec_json.encode("utf-8")).hexdigest()
        payload_json = json.dumps(
            {
                "resource_type": "connection_type",
                "name": name,
                "description": description,
                "status": "active",
                "reason": "system_definition_bootstrap",
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        values = {
            "resource_id": _sql_literal(resource_id),
            "name": _sql_literal(name),
            "description": _sql_literal(description),
            "spec": _sql_literal(spec_json),
            "content_hash": _sql_literal(content_hash),
            "payload": _sql_literal(payload_json),
        }
        statements.extend(
            (
                f"""
                INSERT INTO {CORE_SCHEMA}.resources (
                    resource_id, resource_type, name, description, status, source_version
                )
                VALUES (
                    {values["resource_id"]}, 'connection_type', {values["name"]},
                    {values["description"]}, 'active', 1
                )
                ON CONFLICT (resource_id) DO NOTHING
                """,
                f"""
                INSERT INTO {CORE_SCHEMA}.definition_versions (
                    resource_id, version, spec, content_hash
                )
                SELECT resource.resource_id,
                       1,
                       {values["spec"]}::jsonb,
                       {values["content_hash"]}
                FROM {CORE_SCHEMA}.resources AS resource
                WHERE resource.resource_id = {values["resource_id"]}
                  AND resource.resource_type = 'connection_type'
                  AND resource.source_version = 1
                ON CONFLICT (resource_id, version) DO NOTHING
                """,
                f"""
                INSERT INTO {CORE_SCHEMA}.resource_projection_outbox (
                    resource_id, source_version, event_type, payload
                )
                SELECT resource.resource_id,
                       resource.source_version,
                       'upsert',
                       {values["payload"]}::jsonb
                FROM {CORE_SCHEMA}.resources AS resource
                JOIN {CORE_SCHEMA}.definition_versions AS definition
                  ON definition.resource_id = resource.resource_id
                 AND definition.version = resource.source_version
                WHERE resource.resource_id = {values["resource_id"]}
                  AND resource.resource_type = 'connection_type'
                ON CONFLICT (resource_id, source_version, event_type) DO NOTHING
                """,
                f"""
                DO $manju$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM {CORE_SCHEMA}.resources AS resource
                        JOIN {CORE_SCHEMA}.definition_versions AS definition
                          ON definition.resource_id = resource.resource_id
                         AND definition.version = resource.source_version
                        WHERE resource.resource_id = {values["resource_id"]}
                          AND resource.resource_type = 'connection_type'
                          AND resource.source_version = 1
                          AND definition.content_hash = {values["content_hash"]}
                    ) THEN
                        RAISE EXCEPTION
                            'reserved Manju hierarchy ConnectionType conflicts with stored data';
                    END IF;
                END
                $manju$
                """,
            )
        )
    return tuple(statements)


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


_CREATE_STATEMENTS: Final[tuple[str, ...]] = (
    f"CREATE SCHEMA IF NOT EXISTS {CORE_SCHEMA}",
    f"CREATE SCHEMA IF NOT EXISTS {TOPIC_DATA_SCHEMA}",
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.schema_versions (
        component text PRIMARY KEY,
        version integer NOT NULL CHECK (version > 0),
        applied_at timestamptz NOT NULL DEFAULT statement_timestamp()
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.resources (
        resource_id text PRIMARY KEY CHECK (btrim(resource_id) <> ''),
        resource_type text NOT NULL,
        name text NOT NULL CHECK (btrim(name) <> ''),
        description text NOT NULL DEFAULT '',
        status text NOT NULL DEFAULT 'active' CHECK (btrim(status) <> ''),
        source_version bigint NOT NULL DEFAULT 0 CHECK (source_version >= 0),
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT resources_concrete_resource_type CHECK (
            resource_type IN (
                'entity', 'project', 'topic', 'topic_template',
                'connection_type', 'view', 'action', 'calculation'
            )
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.projects (
        resource_id text PRIMARY KEY
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        parent_project_resource_id text
            REFERENCES {CORE_SCHEMA}.projects(resource_id) ON DELETE RESTRICT,
        CHECK (parent_project_resource_id IS NULL OR parent_project_resource_id <> resource_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.definition_versions (
        resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        version bigint NOT NULL CHECK (version > 0),
        spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object'),
        content_hash text NOT NULL CHECK (btrim(content_hash) <> ''),
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        PRIMARY KEY (resource_id, version)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.topics (
        resource_id text PRIMARY KEY
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        parent_topic_resource_id text
            REFERENCES {CORE_SCHEMA}.topics(resource_id) ON DELETE RESTRICT,
        topic_template_resource_id text NOT NULL,
        topic_template_version bigint NOT NULL CHECK (topic_template_version > 0),
        CONSTRAINT topics_template_version_fk
            FOREIGN KEY (topic_template_resource_id, topic_template_version)
            REFERENCES {CORE_SCHEMA}.definition_versions(resource_id, version)
            ON DELETE RESTRICT,
        CHECK (parent_topic_resource_id IS NULL OR parent_topic_resource_id <> resource_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.entities (
        resource_id text PRIMARY KEY
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        owning_topic_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.topics(resource_id) ON DELETE RESTRICT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.topic_storage_bindings (
        topic_resource_id text PRIMARY KEY
            REFERENCES {CORE_SCHEMA}.topics(resource_id) ON DELETE CASCADE,
        storage_kind text NOT NULL CHECK (storage_kind IN ('sql', 'document', 'object')),
        connection_role text NOT NULL CHECK (btrim(connection_role) <> ''),
        namespace text NOT NULL CHECK (btrim(namespace) <> ''),
        configuration jsonb NOT NULL DEFAULT '{{}}'::jsonb
            CHECK (jsonb_typeof(configuration) = 'object'),
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT statement_timestamp()
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.view_bindings (
        target_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        surface text NOT NULL CHECK (surface IN ('detail', 'list')),
        target_kind text NOT NULL CHECK (target_kind IN ('domain', 'topic_template')),
        view_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE CASCADE,
        view_version bigint NOT NULL CHECK (view_version > 0),
        binding_version bigint NOT NULL DEFAULT 0 CHECK (binding_version >= 0),
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        PRIMARY KEY (target_resource_id, surface),
        FOREIGN KEY (view_resource_id, view_version)
            REFERENCES {CORE_SCHEMA}.definition_versions(resource_id, version)
            ON DELETE RESTRICT,
        CONSTRAINT view_bindings_distinct_resources
            CHECK (target_resource_id <> view_resource_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.connections (
        source_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        connection_type_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        target_resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        state text NOT NULL,
        authority_revision bigint NOT NULL CHECK (authority_revision > 0),
        provenance_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        PRIMARY KEY (
            source_resource_id,
            connection_type_resource_id,
            target_resource_id
        ),
        CONSTRAINT connections_state_check CHECK (state IN ('active', 'deleted')),
        CONSTRAINT connections_provenance_refs_array
            CHECK (jsonb_typeof(provenance_refs) = 'array')
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.semantic_card_generator_profile_state (
        singleton boolean PRIMARY KEY DEFAULT TRUE,
        generator_profile_hash text,
        activation_revision bigint NOT NULL DEFAULT 0,
        activated_at timestamptz,
        CONSTRAINT semantic_card_generator_profile_state_singleton CHECK (singleton),
        CONSTRAINT semantic_card_generator_profile_state_initialized CHECK (
            (
                activation_revision = 0
                AND generator_profile_hash IS NULL
                AND activated_at IS NULL
            )
            OR (
                activation_revision > 0
                AND generator_profile_hash IS NOT NULL
                AND btrim(generator_profile_hash) <> ''
                AND activated_at IS NOT NULL
            )
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.semantic_card_generation_jobs (
        generation_job_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        resource_source_version bigint NOT NULL CHECK (resource_source_version >= 0),
        source_input_hash text NOT NULL CHECK (btrim(source_input_hash) <> ''),
        generator_profile_hash text NOT NULL CHECK (btrim(generator_profile_hash) <> ''),
        activation_revision bigint NOT NULL,
        available_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        claimed_at timestamptz,
        claim_token text,
        lease_expires_at timestamptz,
        attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        completed_at timestamptz,
        completion_reason text,
        last_error text,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT semantic_card_generation_jobs_activation_revision_positive
            CHECK (activation_revision > 0),
        CONSTRAINT semantic_card_generation_jobs_claim_state CHECK (
            (claimed_at IS NULL) = (claim_token IS NULL)
            AND (claimed_at IS NULL) = (lease_expires_at IS NULL)
            AND (
                completed_at IS NULL
                OR (
                    claimed_at IS NULL
                    AND completion_reason IS NOT NULL
                    AND btrim(completion_reason) <> ''
                )
            )
        )
    )
    """,
    f"""
    ALTER TABLE {CORE_SCHEMA}.semantic_card_generation_jobs
    ADD COLUMN IF NOT EXISTS activation_revision bigint
    """,
    f"""
    INSERT INTO {CORE_SCHEMA}.semantic_card_generator_profile_state (
        singleton,
        generator_profile_hash,
        activation_revision,
        activated_at
    )
    VALUES (TRUE, NULL, 0, NULL)
    ON CONFLICT (singleton) DO NOTHING
    """,
    f"""
    UPDATE {CORE_SCHEMA}.semantic_card_generator_profile_state AS state
    SET generator_profile_hash = latest.generator_profile_hash,
        activation_revision = 1,
        activated_at = statement_timestamp()
    FROM (
        SELECT job.generator_profile_hash
        FROM {CORE_SCHEMA}.semantic_card_generation_jobs AS job
        ORDER BY job.generation_job_id DESC
        LIMIT 1
    ) AS latest
    WHERE state.singleton
      AND state.activation_revision = 0
    """,
    f"""
    UPDATE {CORE_SCHEMA}.semantic_card_generation_jobs AS job
    SET activation_revision = state.activation_revision
    FROM {CORE_SCHEMA}.semantic_card_generator_profile_state AS state
    WHERE job.activation_revision IS NULL
      AND state.singleton
      AND state.activation_revision > 0
    """,
    f"""
    UPDATE {CORE_SCHEMA}.semantic_card_generation_jobs AS job
    SET completed_at = statement_timestamp(),
        completion_reason = 'profile_deactivated',
        claimed_at = NULL,
        claim_token = NULL,
        lease_expires_at = NULL,
        last_error = NULL
    FROM {CORE_SCHEMA}.semantic_card_generator_profile_state AS state
    WHERE job.completed_at IS NULL
      AND state.singleton
      AND state.activation_revision > 0
      AND (
          job.activation_revision <> state.activation_revision
          OR job.generator_profile_hash <> state.generator_profile_hash
      )
    """,
    f"""
    DO $manju$
    BEGIN
        IF EXISTS (
            SELECT 1
            FROM {CORE_SCHEMA}.semantic_card_generation_jobs
            WHERE activation_revision IS NULL
        ) THEN
            RAISE EXCEPTION
                'cannot migrate Semantic Card jobs without an active generator profile';
        END IF;
    END
    $manju$
    """,
    f"""
    ALTER TABLE {CORE_SCHEMA}.semantic_card_generation_jobs
    ALTER COLUMN activation_revision SET NOT NULL
    """,
    f"""
    DO $manju$
    BEGIN
        IF NOT EXISTS (
            SELECT 1
            FROM pg_catalog.pg_constraint
            WHERE connamespace = '{CORE_SCHEMA}'::regnamespace
              AND conname =
                  'semantic_card_generation_jobs_activation_revision_positive'
        ) THEN
            ALTER TABLE {CORE_SCHEMA}.semantic_card_generation_jobs
            ADD CONSTRAINT semantic_card_generation_jobs_activation_revision_positive
                CHECK (activation_revision > 0);
        END IF;
    END
    $manju$
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.semantic_card_versions (
        resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        card_version bigint NOT NULL CHECK (card_version > 0),
        generation_job_id bigint NOT NULL
            REFERENCES {CORE_SCHEMA}.semantic_card_generation_jobs(generation_job_id)
            ON DELETE RESTRICT,
        resource_source_version bigint NOT NULL CHECK (resource_source_version >= 0),
        resource_type text NOT NULL CHECK (btrim(resource_type) <> ''),
        schema_version integer NOT NULL CHECK (schema_version > 0),
        card jsonb NOT NULL,
        source_input_hash text NOT NULL CHECK (btrim(source_input_hash) <> ''),
        card_content_hash text NOT NULL CHECK (btrim(card_content_hash) <> ''),
        embedding_content_hash text NOT NULL
            CHECK (btrim(embedding_content_hash) <> ''),
        generator_profile_hash text NOT NULL
            CHECK (btrim(generator_profile_hash) <> ''),
        generator_version text NOT NULL CHECK (btrim(generator_version) <> ''),
        provider text NOT NULL CHECK (btrim(provider) <> ''),
        model text NOT NULL CHECK (btrim(model) <> ''),
        prompt_version text NOT NULL CHECK (btrim(prompt_version) <> ''),
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        PRIMARY KEY (resource_id, card_version),
        CONSTRAINT semantic_card_versions_card_object
            CHECK (jsonb_typeof(card) = 'object'),
        CONSTRAINT semantic_card_versions_generation_job_unique
            UNIQUE (generation_job_id)
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.semantic_card_heads (
        resource_id text PRIMARY KEY
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        card_version bigint NOT NULL CHECK (card_version > 0),
        updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT semantic_card_heads_version_fk
            FOREIGN KEY (resource_id, card_version)
            REFERENCES {CORE_SCHEMA}.semantic_card_versions(resource_id, card_version)
            ON DELETE RESTRICT
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.semantic_card_projection_outbox (
        outbox_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        resource_id text NOT NULL,
        card_version bigint NOT NULL CHECK (card_version > 0),
        available_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        claimed_at timestamptz,
        claim_token text,
        lease_expires_at timestamptz,
        attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        completed_at timestamptz,
        last_error text,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT semantic_card_projection_outbox_version_fk
            FOREIGN KEY (resource_id, card_version)
            REFERENCES {CORE_SCHEMA}.semantic_card_versions(resource_id, card_version)
            ON DELETE RESTRICT,
        CONSTRAINT semantic_card_projection_outbox_claim_state CHECK (
            (claimed_at IS NULL) = (claim_token IS NULL)
            AND (claimed_at IS NULL) = (lease_expires_at IS NULL)
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.resource_projection_outbox (
        outbox_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        resource_id text NOT NULL
            REFERENCES {CORE_SCHEMA}.resources(resource_id) ON DELETE RESTRICT,
        source_version bigint NOT NULL CHECK (source_version >= 0),
        event_type text NOT NULL CHECK (btrim(event_type) <> ''),
        payload jsonb NOT NULL DEFAULT '{{}}'::jsonb
            CHECK (jsonb_typeof(payload) = 'object'),
        available_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        claimed_at timestamptz,
        claim_token text,
        lease_expires_at timestamptz,
        attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        completed_at timestamptz,
        last_error text,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CHECK (
            (claimed_at IS NULL) = (claim_token IS NULL)
            AND (claimed_at IS NULL) = (lease_expires_at IS NULL)
        )
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {CORE_SCHEMA}.connection_projection_outbox (
        outbox_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        source_resource_id text NOT NULL,
        connection_type_resource_id text NOT NULL,
        target_resource_id text NOT NULL,
        authority_revision bigint NOT NULL CHECK (authority_revision > 0),
        available_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        claimed_at timestamptz,
        claim_token text,
        lease_expires_at timestamptz,
        attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        completed_at timestamptz,
        last_error text,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        CONSTRAINT connection_projection_outbox_connection_fk
            FOREIGN KEY (
                source_resource_id,
                connection_type_resource_id,
                target_resource_id
            )
            REFERENCES {CORE_SCHEMA}.connections (
                source_resource_id,
                connection_type_resource_id,
                target_resource_id
            )
            ON DELETE RESTRICT,
        CHECK (
            (claimed_at IS NULL) = (claim_token IS NULL)
            AND (claimed_at IS NULL) = (lease_expires_at IS NULL)
        )
    )
    """,
    f"CREATE INDEX IF NOT EXISTS resources_type_status_idx "
    f"ON {CORE_SCHEMA}.resources(resource_type, status)",
    f"CREATE INDEX IF NOT EXISTS resources_normalized_name_idx "
    f"ON {CORE_SCHEMA}.resources((lower(btrim(name))), resource_type, status, resource_id)",
    f"CREATE UNIQUE INDEX IF NOT EXISTS connection_types_normalized_name_unique "
    f"ON {CORE_SCHEMA}.resources "
    "((lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g'))))) "
    "WHERE resource_type = 'connection_type'",
    f"CREATE INDEX IF NOT EXISTS projects_parent_idx "
    f"ON {CORE_SCHEMA}.projects(parent_project_resource_id) "
    "WHERE parent_project_resource_id IS NOT NULL",
    f"CREATE INDEX IF NOT EXISTS definition_versions_resource_version_idx "
    f"ON {CORE_SCHEMA}.definition_versions(resource_id, version DESC)",
    f"CREATE INDEX IF NOT EXISTS topics_parent_idx "
    f"ON {CORE_SCHEMA}.topics(parent_topic_resource_id) "
    "WHERE parent_topic_resource_id IS NOT NULL",
    f"CREATE INDEX IF NOT EXISTS topics_template_idx "
    f"ON {CORE_SCHEMA}.topics(topic_template_resource_id, topic_template_version)",
    f"CREATE INDEX IF NOT EXISTS entities_owning_topic_idx "
    f"ON {CORE_SCHEMA}.entities(owning_topic_resource_id)",
    f"CREATE INDEX IF NOT EXISTS view_bindings_view_idx "
    f"ON {CORE_SCHEMA}.view_bindings(view_resource_id, view_version)",
    f"CREATE INDEX IF NOT EXISTS connections_active_source_idx "
    f"ON {CORE_SCHEMA}.connections("
    "source_resource_id, connection_type_resource_id, target_resource_id"
    ") WHERE state = 'active'",
    f"CREATE INDEX IF NOT EXISTS connections_active_target_idx "
    f"ON {CORE_SCHEMA}.connections("
    "target_resource_id, connection_type_resource_id, source_resource_id"
    ") WHERE state = 'active'",
    f"CREATE UNIQUE INDEX IF NOT EXISTS semantic_card_generation_jobs_unique "
    f"ON {CORE_SCHEMA}.semantic_card_generation_jobs("
    "resource_id, resource_source_version, source_input_hash, "
    "generator_profile_hash, activation_revision"
    ")",
    f"CREATE INDEX IF NOT EXISTS semantic_card_generation_jobs_pending_idx "
    f"ON {CORE_SCHEMA}.semantic_card_generation_jobs("
    "generator_profile_hash, available_at, lease_expires_at, generation_job_id"
    ") WHERE completed_at IS NULL",
    f"CREATE INDEX IF NOT EXISTS semantic_card_versions_source_idx "
    f"ON {CORE_SCHEMA}.semantic_card_versions("
    "resource_id, resource_source_version, card_version DESC"
    ")",
    f"CREATE UNIQUE INDEX IF NOT EXISTS semantic_card_projection_outbox_version_unique "
    f"ON {CORE_SCHEMA}.semantic_card_projection_outbox(resource_id, card_version)",
    f"CREATE INDEX IF NOT EXISTS semantic_card_projection_outbox_pending_idx "
    f"ON {CORE_SCHEMA}.semantic_card_projection_outbox("
    "available_at, lease_expires_at, outbox_id"
    ") WHERE completed_at IS NULL",
    f"CREATE UNIQUE INDEX IF NOT EXISTS resource_projection_outbox_event_unique "
    f"ON {CORE_SCHEMA}.resource_projection_outbox(resource_id, source_version, event_type)",
    f"CREATE INDEX IF NOT EXISTS resource_projection_outbox_pending_idx "
    f"ON {CORE_SCHEMA}.resource_projection_outbox(available_at, lease_expires_at, outbox_id) "
    "WHERE completed_at IS NULL",
    f"CREATE UNIQUE INDEX IF NOT EXISTS connection_projection_outbox_revision_unique "
    f"ON {CORE_SCHEMA}.connection_projection_outbox("
    "source_resource_id, connection_type_resource_id, target_resource_id, authority_revision"
    ")",
    f"CREATE INDEX IF NOT EXISTS connection_projection_outbox_pending_idx "
    f"ON {CORE_SCHEMA}.connection_projection_outbox("
    "available_at, lease_expires_at, outbox_id"
    ") WHERE completed_at IS NULL",
    *_system_connection_type_seed_statements(),
)

_SCHEMA_V6_MIGRATION_STATEMENTS: Final[tuple[str, ...]] = (
    f"DROP INDEX IF EXISTS {CORE_SCHEMA}.semantic_card_generation_jobs_unique",
    f"CREATE UNIQUE INDEX semantic_card_generation_jobs_unique "
    f"ON {CORE_SCHEMA}.semantic_card_generation_jobs("
    "resource_id, resource_source_version, source_input_hash, "
    "generator_profile_hash, activation_revision"
    ")",
)

_HIERARCHY_BACKFILL_OUTBOX = f"""
INSERT INTO {CORE_SCHEMA}.resource_projection_outbox (
    resource_id,
    source_version,
    event_type,
    payload
)
SELECT resource.resource_id,
       resource.source_version,
       'upsert',
       jsonb_build_object(
           'resource_type', resource.resource_type,
           'name', resource.name,
           'description', resource.description,
           'status', resource.status,
           'reason', 'schema_v2_hierarchy_backfill'
       )
FROM {CORE_SCHEMA}.resources AS resource
WHERE EXISTS (
    SELECT 1
    FROM {CORE_SCHEMA}.projects AS project
    WHERE project.resource_id = resource.resource_id
      AND project.parent_project_resource_id IS NOT NULL
)
OR EXISTS (
    SELECT 1
    FROM {CORE_SCHEMA}.topics AS topic
    WHERE topic.resource_id = resource.resource_id
      AND topic.parent_topic_resource_id IS NOT NULL
)
ON CONFLICT (resource_id, source_version, event_type) DO UPDATE
SET available_at = statement_timestamp(),
    claimed_at = NULL,
    claim_token = NULL,
    lease_expires_at = NULL,
    attempts = 0,
    completed_at = NULL,
    last_error = NULL
"""

_UPDATE_SCHEMA_VERSION = f"""
UPDATE {CORE_SCHEMA}.schema_versions
SET version = %(version)s,
    applied_at = statement_timestamp()
WHERE component = %(component)s
"""

_READ_TABLES = """
SELECT table_name
FROM information_schema.tables
WHERE table_schema = %(schema)s AND table_type = 'BASE TABLE'
ORDER BY table_name
"""

_READ_COLUMNS = """
SELECT table_name, column_name
FROM information_schema.columns
WHERE table_schema = %(schema)s
ORDER BY table_name, ordinal_position
"""

_READ_INDEXES = """
SELECT indexname AS name
FROM pg_catalog.pg_indexes
WHERE schemaname = %(schema)s
ORDER BY indexname
"""

_READ_CONSTRAINTS = """
SELECT constraint_name AS name
FROM information_schema.table_constraints
WHERE constraint_schema = %(schema)s
ORDER BY constraint_name
"""

_READ_SCHEMA_VERSION = f"""
SELECT version
FROM {CORE_SCHEMA}.schema_versions
WHERE component = %(component)s
"""


class PostgresqlSchemaError(RuntimeError):
    """Raised when PostgreSQL schema v6 is missing or has detectable drift."""


@dataclass(frozen=True, slots=True)
class PostgresqlSchemaInspection:
    schema_version: int | None
    tables: tuple[str, ...]
    indexes: tuple[str, ...]
    constraints: tuple[str, ...]
    missing_tables: tuple[str, ...]
    missing_columns: tuple[str, ...]
    missing_indexes: tuple[str, ...]
    missing_constraints: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return self.schema_version == SCHEMA_VERSION and not (
            self.missing_tables
            or self.missing_columns
            or self.missing_indexes
            or self.missing_constraints
        )


class PostgresqlSchemaManager:
    """Install and verify core control tables without creating Topic data tables."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def inspect(self) -> PostgresqlSchemaInspection:
        table_records = await self._runtime.execute_read(_READ_TABLES, {"schema": CORE_SCHEMA})
        tables = tuple(str(record["table_name"]) for record in table_records)
        table_set = set(tables)

        column_records = await self._runtime.execute_read(_READ_COLUMNS, {"schema": CORE_SCHEMA})
        columns_by_table: dict[str, set[str]] = {}
        for record in column_records:
            columns_by_table.setdefault(str(record["table_name"]), set()).add(
                str(record["column_name"])
            )

        index_records = await self._runtime.execute_read(_READ_INDEXES, {"schema": CORE_SCHEMA})
        indexes = tuple(str(record["name"]) for record in index_records)
        constraint_records = await self._runtime.execute_read(
            _READ_CONSTRAINTS,
            {"schema": CORE_SCHEMA},
        )
        constraints = tuple(str(record["name"]) for record in constraint_records)

        schema_version: int | None = None
        if "schema_versions" in table_set:
            version_records = await self._runtime.execute_read(
                _READ_SCHEMA_VERSION,
                {"component": _SCHEMA_COMPONENT},
            )
            if version_records:
                schema_version = int(version_records[0]["version"])

        missing_tables = tuple(sorted(_EXPECTED_TABLE_COLUMNS.keys() - table_set))
        missing_columns = tuple(
            sorted(
                f"{table}.{column}"
                for table, expected_columns in _EXPECTED_TABLE_COLUMNS.items()
                for column in expected_columns - columns_by_table.get(table, set())
            )
        )
        return PostgresqlSchemaInspection(
            schema_version=schema_version,
            tables=tables,
            indexes=indexes,
            constraints=constraints,
            missing_tables=missing_tables,
            missing_columns=missing_columns,
            missing_indexes=tuple(sorted(_EXPECTED_INDEXES - set(indexes))),
            missing_constraints=tuple(sorted(_EXPECTED_CONSTRAINTS - set(constraints))),
        )

    async def migrate(self) -> PostgresqlSchemaInspection:
        """Create or upgrade schema v6 atomically, including one-time graph replay."""

        async def apply(transaction: PostgresqlTransaction) -> None:
            for statement in _CREATE_STATEMENTS:
                await transaction.execute(statement)
            current = await transaction.fetch_one(
                f"""
                SELECT version
                FROM {CORE_SCHEMA}.schema_versions
                WHERE component = %(component)s
                FOR UPDATE
                """,
                {"component": _SCHEMA_COMPONENT},
            )
            if current is None:
                await transaction.execute(
                    f"""
                    INSERT INTO {CORE_SCHEMA}.schema_versions(component, version)
                    VALUES (%(component)s, %(version)s)
                    """,
                    {"component": _SCHEMA_COMPONENT, "version": SCHEMA_VERSION},
                )
                return

            current_version = int(current["version"])
            if current_version > SCHEMA_VERSION:
                raise PostgresqlSchemaError(
                    "PostgreSQL schema is newer than this Manju build: "
                    f"{current_version} > {SCHEMA_VERSION}"
                )
            if current_version < 2:
                # Existing v1 parent fields are replayed exactly once. The Resource
                # worker turns these authoritative values into system Connections.
                await transaction.execute(_HIERARCHY_BACKFILL_OUTBOX)
            if current_version < 6:
                for statement in _SCHEMA_V6_MIGRATION_STATEMENTS:
                    await transaction.execute(statement)
            if current_version < SCHEMA_VERSION:
                await transaction.execute(
                    _UPDATE_SCHEMA_VERSION,
                    {"component": _SCHEMA_COMPONENT, "version": SCHEMA_VERSION},
                )

        await self._runtime.run_write(apply)
        return await self.inspect()

    async def verify(self) -> PostgresqlSchemaInspection:
        inspection = await self.inspect()
        if inspection.ready:
            return inspection

        details: list[str] = []
        if inspection.schema_version != SCHEMA_VERSION:
            details.append(f"version={inspection.schema_version!r} expected={SCHEMA_VERSION}")
        if inspection.missing_tables:
            details.append("missing_tables=" + ",".join(inspection.missing_tables))
        if inspection.missing_columns:
            details.append("missing_columns=" + ",".join(inspection.missing_columns))
        if inspection.missing_indexes:
            details.append("missing_indexes=" + ",".join(inspection.missing_indexes))
        if inspection.missing_constraints:
            details.append("missing_constraints=" + ",".join(inspection.missing_constraints))
        raise PostgresqlSchemaError("PostgreSQL schema v6 is not ready: " + " | ".join(details))
