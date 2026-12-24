import sqlite3
import hashlib
import secrets
import hmac
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent / 'money_talks.db'


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    with get_connection() as conn:
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            note TEXT,
            operation_date TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            UNIQUE(user_id, category),
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            target REAL NOT NULL,
            saved REAL NOT NULL DEFAULT 0,
            deadline TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS money_calendar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            kind TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            event_date TEXT NOT NULL,
            note TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS ai_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS criteria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            weight REAL NOT NULL CHECK(weight >= 0)
        );
        CREATE TABLE IF NOT EXISTS alternatives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS experts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS expert_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            expert_id INTEGER NOT NULL,
            alternative_id INTEGER NOT NULL,
            criterion_id INTEGER NOT NULL,
            score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 10),
            FOREIGN KEY(expert_id) REFERENCES experts(id),
            FOREIGN KEY(alternative_id) REFERENCES alternatives(id),
            FOREIGN KEY(criterion_id) REFERENCES criteria(id)
        );
        CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            monthly_income REAL NOT NULL,
            essential_expenses REAL NOT NULL,
            optional_expenses REAL NOT NULL,
            stable_income INTEGER NOT NULL,
            goal_amount REAL NOT NULL,
            recommendation TEXT NOT NULL,
            explanation TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evaluation_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            alternative_id INTEGER NOT NULL,
            total_score REAL NOT NULL,
            rank_position INTEGER NOT NULL,
            FOREIGN KEY(evaluation_id) REFERENCES evaluations(id) ON DELETE CASCADE,
            FOREIGN KEY(alternative_id) REFERENCES alternatives(id)
        );
        CREATE TABLE IF NOT EXISTS rule_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            rule_code TEXT NOT NULL,
            rule_text TEXT NOT NULL,
            FOREIGN KEY(evaluation_id) REFERENCES evaluations(id) ON DELETE CASCADE
        );
        ''')
        criteria = [
            ('K1', 'Эффективность накопления', 'Способность увеличивать сумму накоплений.', 0.30),
            ('K2', 'Простота выполнения', 'Насколько легко регулярно соблюдать стратегию.', 0.15),
            ('K3', 'Финансовая безопасность', 'Сохранение средств на обязательные расходы.', 0.20),
            ('K4', 'Скорость достижения цели', 'Ожидаемая скорость достижения финансовой цели.', 0.20),
            ('K5', 'Гибкость', 'Возможность менять сумму накоплений.', 0.15),
        ]
        alternatives = [
            ('A1', 'Экономия на повседневных расходах', 'Сокращение необязательных покупок и повседневных расходов.'),
            ('A2', 'Фиксированные накопления', 'Откладывание заранее установленной суммы каждый месяц.'),
            ('A3', 'Комбинированная стратегия', 'Сокращение необязательных расходов и регулярные накопления одновременно.'),
        ]
        columns = conn.execute('PRAGMA table_info(evaluations)').fetchall()
        has_user_id = False
        for column in columns:
            if column['name'] == 'user_id':
                has_user_id = True
        if not has_user_id:
            conn.execute('ALTER TABLE evaluations ADD COLUMN user_id INTEGER')

        conn.executemany('INSERT OR IGNORE INTO criteria(code,name,description,weight) VALUES(?,?,?,?)', criteria)
        conn.executemany('INSERT OR IGNORE INTO alternatives(code,name,description) VALUES(?,?,?)', alternatives)


def get_criteria():
    with get_connection() as conn:
        return conn.execute('SELECT * FROM criteria ORDER BY id').fetchall()


def get_alternatives():
    with get_connection() as conn:
        return conn.execute('SELECT * FROM alternatives ORDER BY id').fetchall()


def save_evaluation(user_id, finance, experts, scores, results, recommendation, explanation, rules):
    """Сохраняет один запуск оценки, оценки экспертов, рейтинг и сработавшие правила."""
    with get_connection() as conn:
        cur = conn.execute('''INSERT INTO evaluations
            (created_at, monthly_income, essential_expenses, optional_expenses,
             stable_income, goal_amount, recommendation, explanation, user_id)
             VALUES(?,?,?,?,?,?,?,?,?)''', (
                datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                finance['income'], finance['essential'], finance['optional'],
                1 if finance['stable'] else 0, finance['goal'], recommendation, explanation, user_id
            ))
        evaluation_id = cur.lastrowid
        expert_ids = []
        for expert_name in experts:
            cur = conn.execute('INSERT INTO experts(name) VALUES(?)', (expert_name,))
            expert_ids.append(cur.lastrowid)
        alternatives = conn.execute('SELECT id, code FROM alternatives').fetchall()
        criteria = conn.execute('SELECT id, code FROM criteria').fetchall()
        alt_ids = {}
        crit_ids = {}
        for row in alternatives:
            alt_ids[row['code']] = row['id']
        for row in criteria:
            crit_ids[row['code']] = row['id']
        expert_index = 0
        for expert_name in experts:
            for alt_code in scores:
                criterion_scores = scores[alt_code]
                for criterion_code, score_list in criterion_scores.items():
                    conn.execute('''INSERT INTO expert_scores
                        (evaluation_id, expert_id, alternative_id, criterion_id, score)
                        VALUES(?,?,?,?,?)''', (
                            evaluation_id, expert_ids[expert_index], alt_ids[alt_code],
                            crit_ids[criterion_code], int(score_list[expert_index])
                        ))
            expert_index = expert_index + 1
        position = 1
        for item in results:
            conn.execute('''INSERT INTO evaluation_results
                (evaluation_id, alternative_id, total_score, rank_position)
                VALUES(?,?,?,?)''', (evaluation_id, alt_ids[item['code']], item['score'], position))
            position = position + 1
        for rule in rules:
            conn.execute('INSERT INTO rule_history(evaluation_id,rule_code,rule_text) VALUES(?,?,?)',
                         (evaluation_id, rule['code'], rule['text']))
        return evaluation_id


def get_history(user_id):
    with get_connection() as conn:
        rows = conn.execute('''SELECT id, created_at, recommendation, explanation
                               FROM evaluations WHERE user_id=? ORDER BY id DESC''', (user_id,)).fetchall()
        result = []
        for row in rows:
            result.append(dict(row))
        return result


def get_evaluation_details(evaluation_id, user_id):
    with get_connection() as conn:
        owner = conn.execute('SELECT id FROM evaluations WHERE id=? AND user_id=?', (evaluation_id, user_id)).fetchone()
        if owner is None:
            return [], []
        results = conn.execute('''SELECT a.name, er.total_score, er.rank_position
            FROM evaluation_results er JOIN alternatives a ON a.id=er.alternative_id
            WHERE er.evaluation_id=? ORDER BY er.rank_position''', (evaluation_id,)).fetchall()
        rules = conn.execute('SELECT rule_code, rule_text FROM rule_history WHERE evaluation_id=?',
                             (evaluation_id,)).fetchall()
        result_list = []
        rule_list = []
        for row in results:
            result_list.append(dict(row))
        for row in rules:
            rule_list.append(dict(row))
        return result_list, rule_list



def hash_password(password):
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), bytes.fromhex(salt), 200000
    ).hex()
    return salt + ':' + password_hash


def check_password(password, saved_password):
    parts = saved_password.split(':')
    if len(parts) != 2:
        return False
    salt = parts[0]
    old_hash = parts[1]
    new_hash = hashlib.pbkdf2_hmac(
        'sha256', password.encode('utf-8'), bytes.fromhex(salt), 200000
    ).hex()
    return hmac.compare_digest(new_hash, old_hash)


def register_user(name, email, password):
    with get_connection() as conn:
        try:
            conn.execute(
                'INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)',
                (name, email, hash_password(password),
                 datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            )
            return True, 'Аккаунт успешно создан.'
        except sqlite3.IntegrityError:
            return False, 'Пользователь с такой почтой уже зарегистрирован.'


def login_user(email, password):
    with get_connection() as conn:
        user = conn.execute(
            'SELECT id,name,email,password_hash FROM users WHERE email=?',
            (email,)
        ).fetchone()

    if user is None:
        return None

    if check_password(password, user['password_hash']):
        return dict(user)

    return None


def update_user_profile(user_id, name, email):
    with get_connection() as conn:
        try:
            conn.execute(
                'UPDATE users SET name=?, email=? WHERE id=?',
                (name, email, user_id)
            )
            return True
        except sqlite3.IntegrityError:
            return False


def update_user_password(user_id, new_password):
    with get_connection() as conn:
        conn.execute(
            'UPDATE users SET password_hash=? WHERE id=?',
            (hash_password(new_password), user_id)
        )


def get_user_by_id(user_id):
    with get_connection() as conn:
        row = conn.execute(
            'SELECT id,name,email FROM users WHERE id=?', (user_id,)
        ).fetchone()
        if row is None:
            return None
        return dict(row)
