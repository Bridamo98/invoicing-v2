"""Crea una base de la v1 mínima y ficticia (3 facturas) para la prueba de instalación limpia.

Uso: python v1_mini.py destino.db
"""

import sqlite3
import sys

SCHEMA = """
CREATE TABLE Clients (phone INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE Bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT, phone INTEGER, total_articles INTEGER, total INTEGER,
    deposit INTEGER, deposit_for_cancelation INTEGER, balance INTEGER, state TEXT DEFAULT 'Sin entregar',
    generation_date TEXT, cancelation_date TEXT);
CREATE TABLE Articles (
    id INTEGER PRIMARY KEY, bill_code INTEGER REFERENCES Bills(id) ON DELETE CASCADE, number INTEGER,
    service TEXT, description TEXT, total_value INTEGER, state TEXT DEFAULT 'NE');
"""

con = sqlite3.connect(sys.argv[1])
con.executescript(SCHEMA)
con.executemany("INSERT INTO Clients VALUES (?, ?)", [(3001111111, "CLIENTE UNO"), (3002222222, "CLIENTE DOS")])
con.executemany("INSERT INTO Bills VALUES (?,?,?,?,?,?,?,?,?,?)", [
    (100, 3001111111, 2, 30000, 10000, 10000, 20000, "Sin entregar", "28/08/2024 21:35", None),
    (101, 3002222222, 1, 15000, 5000, 5000, 10000, "Entregado", "01/09/2024 10:00", "05/09/2024 16:20"),
    (102, 3001111111, 1, 8000, 0, 0, 8000, "Sin entregar", "03/09/2024 12:00", None),
])
con.executemany("INSERT INTO Articles VALUES (?,?,?,?,?,?,?)", [
    (1, 100, 1, "Lavado", "Chaqueta", 20000, "NE"), (2, 100, 1, "Tintura", "Bota", 10000, "NE"),
    (3, 101, 1, "Lavado", "Sofa", 15000, "E"), (4, 102, 1, "Lavado", "Tapete", 8000, "NE"),
])
con.commit()
con.close()
