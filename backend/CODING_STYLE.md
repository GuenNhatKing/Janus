# Backend Coding Style

This document defines the coding conventions for the Janus Backend. Follow the existing project patterns first; do not introduce a different architecture or conventions without a concrete requirement.

## Stack

- Python 3.11+
- FastAPI
- SQLAlchemy 2.x typed declarative ORM
- Pydantic v2
- PostgreSQL
- Async SQLAlchemy sessions and `async/await`
- Alembic migrations
- Pytest and HTTPX
- Ruff

## General formatting

- Use 4 spaces; never tabs.
- Use double quotes for strings.
- Follow PEP 8.
- Add trailing commas to multiline calls, collections, and definitions where appropriate.
- Prefer modern Python type syntax such as `str | None`, `list[str]`, and `dict[str, Any]`.
- Add complete type annotations to every function parameter and return type, including API endpoints and test helpers where practical.
- Group imports in this order, separated by blank lines: standard library, third-party packages, application imports.
- Prefer absolute imports from `app.*`.
- Keep comments minimal. Add a comment only when it explains a non-obvious reason, business rule, or technical constraint. Do not narrate obvious code.

## Naming

- Modules, functions, and variables: `snake_case`.
- Classes: `PascalCase`.
- Constants: `UPPER_SNAKE_CASE`.
- Database tables: plural `snake_case`.
- Foreign-key fields: `*_id`.
- Boolean fields: `is_*` or another clear predicate.
- Timestamp fields: `*_at`.
- Count fields: `*_count`.

## Architecture

Keep the current layered architecture:

`API -> Service -> Repository -> Model`

- API: HTTP routing, request/response schemas, dependency injection, and HTTP status codes only.
- Service: business rules, authorization decisions, orchestration, and transaction commit/rollback.
- Repository: database queries and persistence operations.
- Model: SQLAlchemy table mappings and relationships.

Do not add layers, abstractions, or dependencies without a real need. Do not place business logic in API handlers or HTTP response handling in repositories.

## SQLAlchemy models

- Use SQLAlchemy 2.x typed mappings: `Mapped`, `mapped_column`, and typed `relationship`.
- Always import SQLAlchemy Enum using the alias `SAEnum`:
  `from sqlalchemy import Enum as SAEnum`.
- Use `SAEnum` for every SQLAlchemy enum column.
- Use `TYPE_CHECKING` for relationship-only imports where appropriate.
- Keep relationship pairs consistent with `back_populates`.
- Reuse existing `TimestampMixin` and `SoftDeleteMixin` when appropriate.
- Use UUID primary keys following existing models.
- Choose FK `ondelete`, `nullable`, and indexes according to actual business rules.
- Keep timestamps timezone-aware; use `DateTime(timezone=True)` for database timestamps.

## Repository

- Repositories inherit from `BaseRepository[Model]`.
- Reuse base CRUD, `exists`, `count`, and `get_with_pagination` before adding custom methods.
- Use SQLAlchemy 2.x statement APIs such as `select()`, `update()`, and `execute()`; do not use legacy ORM query APIs.
- Repositories may `flush()`, but must not call `commit()` or own transaction boundaries.
- Add custom repository methods only when the query is genuinely specific to that entity.

## Service

- Initialize and reuse repositories in the service constructor, following existing services.
- Use `async def` for methods that perform async I/O.
- Keep business rules and authorization checks in the service.
- The service owns transaction boundaries and calls `commit()` / `rollback()` as appropriate.
- Reuse existing enums, constants, validators, exceptions, and services.
- Avoid overengineering and do not silently change business behavior.

## Schemas and validation

- Use Pydantic v2.
- Keep request and response schemas separate when their purpose or exposed fields differ.
- Use `ConfigDict(from_attributes=True)` for ORM-backed response schemas.
- Reuse custom annotated validators from `app.core.validator` where applicable.
- Do not expose password hashes, token internals, or other private fields in API responses.
- Define explicit response models for API endpoints.
- For PATCH schemas, preserve the distinction between an omitted field and an explicitly supplied `null`.

## Exceptions and messages

- Custom application exceptions inherit from `AppException`.
- Register and handle application exceptions through `core/exception_handlers.py`.
- Keep user-facing messages in the relevant enum in `core/messages.py`.
- Do not raise FastAPI `HTTPException` from Service or Repository.
- Use an appropriate HTTP status code and preserve the existing exception conventions.

## API

- Use `APIRouter`.
- Use `Annotated[..., Depends(...)]` for dependency injection.
- Use `status.HTTP_*` constants for status codes.
- Use `status.HTTP_422_UNPROCESSABLE_CONTENT` instead of the deprecated `status.HTTP_422_UNPROCESSABLE_ENTITY`.
- Provide complete parameter and return type annotations.
- Use request and response schemas.
- API handlers call services and return their results; they do not query the database directly.
- Keep API summaries and user-facing messages in Vietnamese; identifiers remain English.

## Async database and transactions

- Use `AsyncSession`, async engines, and async session factories.
- Await database I/O.
- The service layer owns commits and rollbacks; repositories only flush.
- Use UTC-aware datetimes, for example `datetime.now(timezone.utc)`.
- Keep database timestamp columns timezone-aware.

## Testing

- Use Pytest and HTTPX `AsyncClient` with `ASGITransport` for API tests.
- Put shared fixtures in `tests/conftest.py`.
- Override application dependencies for isolated tests; mock external services such as Object Storage.
- Name test files `test_<module>.py`.
- Name test functions `test_<behavior>`.
- Test success, validation failures, authorization, missing records, filtering, pagination, and relevant edge cases.
- Run the focused tests first, then the full test suite and Ruff.

## Task workflow

1. Read the current implementation and its related models, schemas, repositories, services, routes, and tests before changing code.
2. Confirm the requirement and resolve only genuinely ambiguous business rules before implementation.
3. Follow the established architecture and coding style; reuse existing components.
4. Check cross-module effects, relationships, authorization, transactions, migrations, and downgrade behavior when relevant.
5. Add or update tests for the changed behavior.
6. Report changed file paths, what changed, and the actual test/lint results. Never claim a check passed unless it was run successfully.

## Explicit project decisions

- Always use `SAEnum` for SQLAlchemy enum columns.
- Always annotate every function parameter and return type.
- Write comments only when they explain something that is not clear from the code itself.
- Prefer simple, direct implementations over unnecessary abstractions.
