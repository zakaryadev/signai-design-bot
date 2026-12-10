"""Buyurtmalar va eslatmalar bazasi (SQLite)."""
import json
import sqlite3
import time
from pathlib import Path

DB_FILE = Path(__file__).with_name("togo.db")

_conn = sqlite3.connect(DB_FILE, check_same_thread=False)
_conn.row_factory = sqlite3.Row
_conn.executescript(
    """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, username TEXT, name TEXT, phone TEXT,
    params TEXT, total REAL, quote TEXT, image_id TEXT,
    status TEXT DEFAULT 'yangi',
    install_date TEXT, install_reminded INTEGER DEFAULT 0,
    created_at INTEGER
);
CREATE TABLE IF NOT EXISTS leads (
    user_id INTEGER PRIMARY KEY,
    sent_at INTEGER, followed_up INTEGER DEFAULT 0, ordered INTEGER DEFAULT 0
);
"""
)


def add_order(user_id, username, name, phone, params: dict, total, quote, image_id) -> int:
    cur = _conn.execute(
        "INSERT INTO orders(user_id,username,name,phone,params,total,quote,image_id,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (user_id, username, name, phone, json.dumps(params, ensure_ascii=False), total, quote, image_id,
         int(time.time())),
    )
    _conn.execute("UPDATE leads SET ordered=1 WHERE user_id=?", (user_id,))
    _conn.commit()
    return cur.lastrowid


def get_order(oid: int):
    return _conn.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()


def last_orders(n=15):
    return _conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (n,)).fetchall()


def set_status(oid: int, status: str):
    _conn.execute("UPDATE orders SET status=? WHERE id=?", (status, oid))
    _conn.commit()


def set_install_date(oid: int, date_iso: str):
    _conn.execute("UPDATE orders SET install_date=?, install_reminded=0 WHERE id=?", (date_iso, oid))
    _conn.commit()


def orders_install_on(date_iso: str):
    return _conn.execute(
        "SELECT * FROM orders WHERE install_date=? AND install_reminded=0", (date_iso,)
    ).fetchall()


def mark_install_reminded(oid: int):
    _conn.execute("UPDATE orders SET install_reminded=1 WHERE id=?", (oid,))
    _conn.commit()


def lead_sent(user_id: int):
    _conn.execute(
        "INSERT INTO leads(user_id,sent_at) VALUES(?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET sent_at=excluded.sent_at, followed_up=0, ordered=0",
        (user_id, int(time.time())),
    )
    _conn.commit()


def leads_for_followup(older_than_sec=24 * 3600):
    border = int(time.time()) - older_than_sec
    return _conn.execute(
        "SELECT user_id FROM leads WHERE sent_at<? AND followed_up=0 AND ordered=0", (border,)
    ).fetchall()


def mark_followed(user_id: int):
    _conn.execute("UPDATE leads SET followed_up=1 WHERE user_id=?", (user_id,))
    _conn.commit()
