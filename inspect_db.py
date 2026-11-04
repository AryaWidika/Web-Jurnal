import sqlite3
p='users.db'
conn=sqlite3.connect(p)
c=conn.cursor()
c.execute("PRAGMA table_info('user')")
rows=c.fetchall()
print('columns:', rows)
conn.close()