FROM postgres:16-alpine

LABEL org.opencontainers.image.title="egia-postgres" \
      org.opencontainers.image.description="PostgreSQL 16 image with egIA schema and initial media/topic catalogs"

ENV TZ=Europe/Madrid

COPY storage/postgres/init/01_schema.sql /docker-entrypoint-initdb.d/01_schema.sql
COPY storage/postgres/init/02_seed_catalogs.sql /docker-entrypoint-initdb.d/02_seed_catalogs.sql

EXPOSE 5432
