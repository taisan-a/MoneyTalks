
import database
from datetime import datetime


def add_transaction(user_id, kind, category, amount, note, operation_date):
    with database.get_connection() as conn:
        conn.execute(
            'INSERT INTO transactions(user_id,kind,category,amount,note,operation_date) VALUES(?,?,?,?,?,?)',
            (user_id, kind, category, amount, note, operation_date)
        )


def get_transactions(user_id, search_text=''):
    with database.get_connection() as conn:
        if search_text:
            rows = conn.execute(
                'SELECT * FROM transactions WHERE user_id=? AND (category LIKE ? OR note LIKE ? OR kind LIKE ?) ORDER BY operation_date DESC, id DESC',
                (user_id, '%' + search_text + '%', '%' + search_text + '%', '%' + search_text + '%')
            ).fetchall()
        else:
            rows = conn.execute(
                'SELECT * FROM transactions WHERE user_id=? ORDER BY operation_date DESC, id DESC',
                (user_id,)
            ).fetchall()
        return [dict(row) for row in rows]


def delete_transaction(transaction_id, user_id):
    with database.get_connection() as conn:
        conn.execute('DELETE FROM transactions WHERE id=? AND user_id=?', (transaction_id, user_id))


def get_finance_summary(user_id):
    with database.get_connection() as conn:
        rows = conn.execute(
            'SELECT kind, SUM(amount) AS total FROM transactions WHERE user_id=? GROUP BY kind',
            (user_id,)
        ).fetchall()
        income = 0
        expenses = 0
        for row in rows:
            if row['kind'] == 'Доход':
                income = row['total'] or 0
            elif row['kind'] == 'Расход':
                expenses = row['total'] or 0
        return income, expenses


def get_category_summary(user_id):
    with database.get_connection() as conn:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM transactions WHERE user_id=? AND kind='Расход' GROUP BY category ORDER BY total DESC",
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]


def save_budget(user_id, category, amount):
    with database.get_connection() as conn:
        conn.execute(
            'INSERT INTO budgets(user_id,category,amount) VALUES(?,?,?) ON CONFLICT(user_id,category) DO UPDATE SET amount=excluded.amount',
            (user_id, category, amount)
        )


def get_budgets(user_id):
    with database.get_connection() as conn:
        rows = conn.execute('SELECT * FROM budgets WHERE user_id=? ORDER BY category', (user_id,)).fetchall()
        return [dict(row) for row in rows]


def add_goal(user_id, title, target, saved, deadline):
    with database.get_connection() as conn:
        conn.execute(
            'INSERT INTO goals(user_id,title,target,saved,deadline) VALUES(?,?,?,?,?)',
            (user_id, title, target, saved, deadline)
        )


def get_goals(user_id):
    with database.get_connection() as conn:
        rows = conn.execute('SELECT * FROM goals WHERE user_id=? ORDER BY id DESC', (user_id,)).fetchall()
        return [dict(row) for row in rows]


def save_ai_history(user_id, question, answer):
    with database.get_connection() as conn:
        conn.execute(
            'INSERT INTO ai_history(user_id,question,answer,created_at) VALUES(?,?,?,?)',
            (user_id, question, answer, datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        )


def get_ai_history(user_id):
    with database.get_connection() as conn:
        rows = conn.execute(
            'SELECT * FROM ai_history WHERE user_id=? ORDER BY id DESC LIMIT 30',
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]


def add_calendar_event(user_id, title, kind, amount, event_date, note):
    with database.get_connection() as conn:
        conn.execute(
            'INSERT INTO money_calendar(user_id,title,kind,amount,event_date,note) VALUES(?,?,?,?,?,?)',
            (user_id, title, kind, amount, event_date, note)
        )


def get_calendar_events(user_id):
    with database.get_connection() as conn:
        rows = conn.execute(
            'SELECT * FROM money_calendar WHERE user_id=? ORDER BY event_date, id',
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]


def delete_calendar_event(event_id, user_id):
    with database.get_connection() as conn:
        conn.execute(
            'DELETE FROM money_calendar WHERE id=? AND user_id=?',
            (event_id, user_id)
        )
