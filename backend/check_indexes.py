from app.db.session import engine
from sqlalchemy import inspect

insp = inspect(engine)
for t in insp.get_table_names():
    idx = insp.get_indexes(t)
    if idx:
        print(f'{t}:')
        for i in idx:
            print(f'  {i["name"]}: {i["column_names"]} unique={i["unique"]}')
