from app.db.models import Base

with open("alembic/versions/9b1fce25bc37_initial_schema.py", "r") as f:
    content = f.read()

upgrade_stmts = ["    op.execute('CREATE EXTENSION IF NOT EXISTS vector;')"]
downgrade_stmts = []

for table in Base.metadata.sorted_tables:
    cols = []
    for c in table.columns:
        ctype = repr(c.type)
        if "Vector" in ctype:
            ctype = "Vector(dim=384)"
        if "JSONB" in ctype:
            ctype = "postgresql.JSONB(astext_type=sa.Text())"

        args = [f"'{c.name}'", f"sa.{ctype}" if not ctype.startswith("postgresql") and not ctype.startswith("Vector") else ("pgvector.sqlalchemy." + ctype if "Vector" in ctype else ctype)]
        if c.primary_key:
            args.append("primary_key=True")
        if not c.nullable:
            args.append("nullable=False")

        cols.append("sa.Column(" + ", ".join(args) + ")")

    fk_stmts = []
    for fk in table.foreign_keys:
        fk_stmts.append(f"sa.ForeignKeyConstraint(['{fk.parent.name}'], ['{fk.column.table.name}.{fk.column.name}'])")

    cols.extend(fk_stmts)

    t_str = f"    op.create_table('{table.name}',\n        " + ",\n        ".join(cols) + "\n    )"
    upgrade_stmts.append(t_str)
    downgrade_stmts.insert(0, f"    op.drop_table('{table.name}')")

for table in Base.metadata.sorted_tables:
    if "embedding" in table.columns:
        upgrade_stmts.append(f"    op.execute(\"CREATE INDEX IF NOT EXISTS ix_{table.name}_embedding ON {table.name} USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);\")")
        downgrade_stmts.insert(0, f"    op.execute('DROP INDEX IF EXISTS ix_{table.name}_embedding;')")

upgrade_stmts.append("    op.execute(\"CREATE INDEX IF NOT EXISTS ix_taste_tags_tag ON taste_tags USING gin (tag gin_trgm_ops);\")")
downgrade_stmts.insert(0, "    op.execute('DROP INDEX IF EXISTS ix_taste_tags_tag;')")


content = content.replace("    pass", "\n".join(upgrade_stmts), 1)
content = content.replace("    pass", "\n".join(downgrade_stmts), 1)

content = "import pgvector.sqlalchemy\nfrom sqlalchemy.dialects import postgresql\n" + content

with open("alembic/versions/9b1fce25bc37_initial_schema.py", "w") as f:
    f.write(content)
