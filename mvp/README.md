# Manju MVP

## Overview

Manju is a data and decision-intelligence platform that represents an organization's projects, people, assets, and operations as a digital twin.

The MVP enables decision makers to onboard organizational data, explore it through interactive visualizations, obtain AI-generated insights, and initiate actions based on operational requirements. Employees receive role-based access to an authorized subset of the same data and capabilities.

## Core Information Hierarchy

Manju organizes information into the following hierarchy:

| Level | Definition | Example |
| --- | --- | --- |
| **Project** | A top-level initiative within an organization. | Build an Artificial Sun |
| **Subproject**\* | A workstream, team, or subgroup that contributes to a Project. | Team 1 — Subtask 1; Team 2; Team 3 |
| **Topic** | A broad group of Entities that share similar characteristics. | Employees, machinery, storage |
| **Subtopic** | A more specific category within a Topic. | Employees → mechanics, HR staff, sales staff |
| **Entity** | An individual person, asset, or item that belongs to a Topic or Subtopic. | A specific employee, machine, or storage unit |

The resulting hierarchy is:

`Project → Subproject* → Topic → Subtopic → Entity`

## Users and Product Goals

### Decision Makers

Decision makers use Manju to:

1. Onboard and connect organizational datasets.
2. Explore the digital twin through sphere, card, and other modular visualizations.
3. Obtain AI-generated insights from connected data and organizational context.
4. Initiate actions based on business and operational requirements.

### Employees

Employees have limited, role-based access to the data, features, visualizations, insights, and actions available to decision makers. Access is governed by organizational roles and resource-level permissions.

## MVP Components

### 1. Frontend Applications

The frontend supports both web and desktop applications.

- Digital-twin visualization based on the Manju information hierarchy.
- An agentic chat interface that generates modular views and visualizations in response to user requests.
- A marketplace for reusable modules or integrations.\*\*
- A dataset onboarding interface, including the provisioning of required cloud resources.
- A startup animation and loading experience.
- Identity and resource access management controls (IAM/RAM).\*\*

### 2. Database Compatibility Layer

The data layer supports:

- PostgreSQL.
- MongoDB.
- S3/OSS-style object storage, including MinIO.

### 3. Support for AI-Unfriendly Data Formats

Manju provides ingestion or preprocessing support for data that cannot be consumed directly by AI workflows:

- Optical character recognition (OCR) for images.\*\*
- Microsoft Excel workbooks.\*\*
- CSV and Parquet files through Model Context Protocol (MCP) integrations.

### 4. Backend Services

The backend provides:

- A generalized data-retrieval API for any connected dataset, including datasets with varying schemas and large numbers of columns or rows.
- Knowledge graph, ontology, and retrieval-augmented generation (RAG) infrastructure for fast, context-rich AI retrieval.
- A scalable Model Context Protocol (MCP) server.
- Identity and resource access management (IAM/RAM), together with Infrastructure as Code (IaC).\*\*
- A Calculation Engine.\*\*
- An Action Engine for IoT operations and organizational workflows.\*\*

### 5. Cross-Cutting Requirement

- Trusted operational audit logging across the platform.\*\*

## Scope Markers

The `*` and `**` markers are preserved from the source requirements. Their exact meaning, priority, and delivery phase remain to be defined.
