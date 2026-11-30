def insert_server_usage(db, usage):
    db.add(usage)
    db.commit()
