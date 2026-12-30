from app.db.session import engine
from sqlalchemy import inspect

insp = inspect(engine)
print('Tables:', insp.get_table_names())
for t in insp.get_table_names():
    print(f'  {t}:')
    for c in insp.get_columns(t):
        print(f'    {c["name"]}: {c["type"]}')
    for fk in insp.get_foreign_keys(t):
        print(f'    FK: {fk["constrained_columns"]} -> {fk["referred_table"]}.{fk["referred_columns"]}')
