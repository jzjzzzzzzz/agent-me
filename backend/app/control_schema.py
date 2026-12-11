"""Static owner-control schema extension, applied in the migration transaction."""


def extend_control(db):
    db.execute("INSERT OR IGNORE INTO workspace VALUES ('learning_policy','{}')")
    db.execute("INSERT OR IGNORE INTO workspace VALUES ('learning_revision','1')")
    db.execute("INSERT OR IGNORE INTO workspace VALUES ('disclosure_policy','{}')")
    db.execute("INSERT OR IGNORE INTO workspace VALUES ('disclosure_revision','1')")
    db.execute(
        "CREATE TABLE IF NOT EXISTS consolidation_plans "
        "(id TEXT PRIMARY KEY,data_json TEXT NOT NULL)"
    )
    # Which sources a restored copy descends from, kept by id when its original is deleted.
    db.execute(
        "CREATE TABLE IF NOT EXISTS source_lineage "
        "(memory_id TEXT NOT NULL,source_id TEXT NOT NULL,PRIMARY KEY (memory_id,source_id))"
    )
    for table in ("audit_events", "import_archives"):
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY,data_json TEXT NOT NULL)"
        )
