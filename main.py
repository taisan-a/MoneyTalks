
import html
import sys, os, re, csv, sqlite3, hashlib, secrets, uuid, smtplib, ssl, json, urllib.request
from pathlib import Path
from datetime import datetime, date, timedelta
from PySide6.QtCore import Qt, QDate, QTime, QDateTime, QTimer, QSize, QRectF, QPointF, QThread, Signal
from PySide6.QtGui import QFont, QPixmap, QPainter, QPen, QBrush, QColor, QPolygonF, QPainterPath, QIcon, QImage
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QBoxLayout,
    QHBoxLayout, QGridLayout, QStackedWidget, QDialog, QLineEdit, QComboBox,
    QDoubleSpinBox, QMessageBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QProgressBar, QFormLayout, QDateEdit, QScrollArea, QCalendarWidget,
    QInputDialog, QFileDialog, QTextEdit, QRadioButton, QButtonGroup, QCheckBox,
    QTabWidget, QTimeEdit, QDateTimeEdit, QSystemTrayIcon, QColorDialog, QScrollBar, QMenu, QSizePolicy, QStyle
)
from PySide6.QtGui import QAction, QTextCharFormat

APP_DIR = Path(__file__).resolve().parent

def load_local_env():
    """Load simple KEY=VALUE settings from the project .env without extra packages."""
    env_file=APP_DIR / ".env"
    if not env_file.exists(): return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line=line.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key,value=line.split("=",1); key=key.strip(); value=value.strip().strip('\"').strip("'")
        if key and key not in os.environ: os.environ[key]=value

load_local_env()
DATA_DIR = APP_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
AUTH_DB = DATA_DIR / "accounts.sqlite"

# MTA brand palette. Light mode is the default; dark mode is optional.
THEMES = {
    "light": {
        "MILK":"#F4FAF5", "LILAC":"#E6F0EA", "NAVY":"#25483F", "EMERALD":"#4D9A78",
        "SILVER":"#D8E7DE", "GOLD":"#F2C94C", "WHITE":"#FFFFFF", "MUTED":"#71877D",
        "RED":"#D96C70", "BLUE":"#5B9ED6", "PURPLE":"#9A83C7", "DEEP_GREEN":"#28634F",
        "PANEL":"#FFFFFF", "PANEL_ALT":"#EFF6F0", "BORDER":"#C9DED1",
        "FG":"#29483E", "FG_MUTED":"#6D8278", "BUTTON_TEXT":"#FFFFFF", "DARK_BUTTON":"#34785D", "INPUT_TEXT":"#29483E", "CALENDAR_TEXT":"#29483E"
    },
    "dark": {
        "MILK":"#171D27", "LILAC":"#303846", "NAVY":"#F4F1E9", "EMERALD":"#35B99A",
        "SILVER":"#C4CCD5", "GOLD":"#C9B27D", "WHITE":"#222B38", "MUTED":"#B1BBC7",
        "RED":"#EF858B", "BLUE":"#75A9D5", "PURPLE":"#B09ADB", "DEEP_GREEN":"#173F3B",
        "PANEL":"#222B38", "PANEL_ALT":"#2B3543", "BORDER":"#485463",
        "FG":"#F4F1E9", "FG_MUTED":"#B8C2CE", "BUTTON_TEXT":"#FFFFFF", "DARK_BUTTON":"#101923", "INPUT_TEXT":"#F4F1E9", "CALENDAR_TEXT":"#F4F1E9"
    }
}

def set_palette(theme):
    values = THEMES.get(theme, THEMES["light"])
    globals().update(values)

set_palette("light")
APP_WINDOWS = []


import currency_service

CURRENCY_CODE = "KZT"
CURRENCY_SYMBOLS = currency_service.CURRENCY_SYMBOLS
convert_from_kzt = currency_service.convert_from_kzt
convert_to_kzt = currency_service.convert_to_kzt
money = currency_service.money
load_currency_rates = currency_service.load_currency_rates


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()
    return salt, digest


def create_logo(path):
    """Create a clear Money Talks brand mark: wallet + coin, not an abstract ring."""
    from PIL import Image, ImageDraw
    size = 512
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 10, 502, 502), radius=118, fill="#28634F", outline="#F2C94C", width=12)
    # Wallet body
    d.rounded_rectangle((92, 168, 420, 365), radius=42, fill="#F4FAF5", outline="#D8E7DE", width=12)
    d.rounded_rectangle((280, 215, 442, 320), radius=30, fill="#4D9A78", outline="#F4FAF5", width=10)
    d.ellipse((335, 252, 375, 292), fill="#F2C94C")
    # Small rising line above the wallet
    d.line((112, 132, 195, 82, 267, 112, 376, 62), fill="#F2C94C", width=18, joint="curve")
    d.polygon([(376, 62), (342, 67), (365, 96)], fill="#F2C94C")
    im.save(path)


LOGO_PATH = APP_DIR / "mta_logo.png"
if not LOGO_PATH.exists():
    try: create_logo(LOGO_PATH)
    except Exception: pass


class AuthStore:
    def __init__(self):
        self.db = sqlite3.connect(AUTH_DB)
        self.db.execute("""CREATE TABLE IF NOT EXISTS users(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS password_resets(
            email TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        self.db.commit()

    def register(self, name, email, password):
        name, email = name.strip(), email.strip().lower()
        if len(name) < 2: raise ValueError("Укажите имя (не менее 2 символов).")
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            raise ValueError("Проверьте адрес электронной почты.")
        if len(password) < 8: raise ValueError("Пароль должен содержать минимум 8 символов.")
        salt, digest = password_hash(password)
        user_id = uuid.uuid4().hex
        try:
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)",
                (user_id,name,email,salt,digest,datetime.now().isoformat(timespec="seconds")))
            self.db.commit()
        except sqlite3.IntegrityError:
            raise ValueError("Аккаунт с такой почтой уже существует.")
        return {"id":user_id,"name":name,"email":email}

    def login(self, email, password):
        row = self.db.execute("SELECT id,name,email,salt,password_hash FROM users WHERE email=?",
                              (email.strip().lower(),)).fetchone()
        if not row: raise ValueError("Аккаунт с такой почтой не найден.")
        _, digest = password_hash(password, row[3])
        if not secrets.compare_digest(digest,row[4]):
            raise ValueError("Неверный пароль.")
        return {"id":row[0],"name":row[1],"email":row[2]}

    def get_or_create_firebase_user(self, firebase_user, name=""):
        """Keep existing finance data keyed by Firebase UID; never touch finance databases."""
        user_id = firebase_user.get("localId", "")
        email = firebase_user.get("email", "").strip().lower()
        if not user_id or not email:
            raise ValueError("Firebase не вернул UID или адрес электронной почты.")
        row = self.db.execute(
            "SELECT id,name,email FROM users WHERE id=? OR email=?",
            (user_id, email)
        ).fetchone()
        if row:
            # If this email already belongs to a local account, retain its local ID
            # so the existing finance_<id>.sqlite remains connected.
            return {"id": row[0], "name": row[1], "email": row[2]}
        display_name = (name or email.split("@")[0] or "Пользователь").strip()
        salt, digest = password_hash(secrets.token_urlsafe(32))
        try:
            self.db.execute(
                "INSERT INTO users VALUES(?,?,?,?,?,?)",
                (user_id, display_name, email, salt, digest,
                 datetime.now().isoformat(timespec="seconds"))
            )
            self.db.commit()
        except sqlite3.IntegrityError:
            row = self.db.execute(
                "SELECT id,name,email FROM users WHERE email=?", (email,)
            ).fetchone()
            if not row:
                raise ValueError("Не удалось создать локальный профиль пользователя.")
            return {"id": row[0], "name": row[1], "email": row[2]}
        return {"id": user_id, "name": display_name, "email": email}

    def send_reset_code(self, email):
        email=email.strip().lower()
        row=self.db.execute("SELECT id FROM users WHERE email=?",(email,)).fetchone()
        if not row:
            # Do not reveal whether an account exists.
            return False
        host=os.getenv("SMTP_HOST","").strip(); user=os.getenv("SMTP_USER","").strip()
        password=os.getenv("SMTP_PASSWORD",""); sender=os.getenv("SMTP_FROM",user).strip()
        if not all([host,user,password,sender]):
            raise ValueError("Отправка писем ещё не настроена. Заполните SMTP_HOST, SMTP_USER, SMTP_PASSWORD и SMTP_FROM в файле .env (инструкция в README).")
        port=int(os.getenv("SMTP_PORT","587")); code=f"{secrets.randbelow(1000000):06d}"
        salt,digest=password_hash(code)
        expires=(datetime.now()+timedelta(minutes=15)).isoformat(timespec="seconds")
        self.db.execute("INSERT INTO password_resets(email,code_hash,expires_at,created_at) VALUES(?,?,?,?) ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash,expires_at=excluded.expires_at,created_at=excluded.created_at",
                        (email,salt+":"+digest,expires,datetime.now().isoformat(timespec="seconds")))
        self.db.commit()
        from email.message import EmailMessage
        msg=EmailMessage(); msg["Subject"]="Money Talks AI — сброс пароля"; msg["From"]=sender; msg["To"]=email
        msg.set_content(f"Здравствуйте!\n\nКод для сброса пароля Money Talks AI: {code}\n\nКод действует 15 минут. Если вы не запрашивали сброс, просто проигнорируйте это письмо.")
        context=ssl.create_default_context()
        if os.getenv("SMTP_USE_SSL","0")=="1":
            with smtplib.SMTP_SSL(host,port,context=context,timeout=20) as server:
                server.login(user,password); server.send_message(msg)
        else:
            with smtplib.SMTP(host,port,timeout=20) as server:
                server.ehlo(); server.starttls(context=context); server.ehlo()
                server.login(user,password); server.send_message(msg)
        return True

    def send_welcome_email(self,email,name):
        host=os.getenv("SMTP_HOST","").strip(); user=os.getenv("SMTP_USER","").strip()
        password=os.getenv("SMTP_PASSWORD",""); sender=os.getenv("SMTP_FROM",user).strip()
        if not all([host,user,password,sender]): return False
        from email.message import EmailMessage
        msg=EmailMessage(); msg["Subject"]="Добро пожаловать в Money Talks AI"; msg["From"]=sender; msg["To"]=email
        msg.set_content(f"Здравствуйте, {name}!\n\nВаш аккаунт Money Talks AI создан. Теперь вы можете вести бюджет, распределять деньги по конвертам и получать подсказки от Кэша.\n\nЕсли вы не регистрировались, проигнорируйте это письмо.")
        context=ssl.create_default_context(); port=int(os.getenv("SMTP_PORT","587"))
        if os.getenv("SMTP_USE_SSL","0")=="1":
            with smtplib.SMTP_SSL(host,port,context=context,timeout=20) as server:
                server.login(user,password); server.send_message(msg)
        else:
            with smtplib.SMTP(host,port,timeout=20) as server:
                server.ehlo(); server.starttls(context=context); server.ehlo()
                server.login(user,password); server.send_message(msg)
        return True

    def reset_password(self,email,code,new_password):
        email=email.strip().lower()
        if len(new_password)<8: raise ValueError("Новый пароль должен содержать минимум 8 символов.")
        row=self.db.execute("SELECT code_hash,expires_at FROM password_resets WHERE email=?",(email,)).fetchone()
        if not row: raise ValueError("Сначала запросите код сброса пароля.")
        if datetime.fromisoformat(row[1])<datetime.now():
            self.db.execute("DELETE FROM password_resets WHERE email=?",(email,)); self.db.commit()
            raise ValueError("Срок действия кода истёк. Запросите новый код.")
        salt,digest=row[0].split(":",1)
        if not secrets.compare_digest(password_hash(code.strip(),salt)[1],digest):
            raise ValueError("Неверный код подтверждения.")
        salt,digest=password_hash(new_password)
        self.db.execute("UPDATE users SET salt=?,password_hash=? WHERE email=?",(salt,digest,email))
        self.db.execute("DELETE FROM password_resets WHERE email=?",(email,)); self.db.commit()


class FinanceDB:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS wallet(id INTEGER PRIMARY KEY CHECK(id=1), balance REAL NOT NULL DEFAULT 0);
        INSERT OR IGNORE INTO wallet(id,balance) VALUES(1,0);
        CREATE TABLE IF NOT EXISTS envelopes(
          id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL UNIQUE,
          balance REAL NOT NULL DEFAULT 0,color TEXT NOT NULL DEFAULT '#315B59');
        CREATE TABLE IF NOT EXISTS transactions(
          id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,category TEXT NOT NULL,
          amount REAL NOT NULL,note TEXT,operation_date TEXT NOT NULL,source_key TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,target REAL,saved REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS profile(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS chat_conversations(
          id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS chat_messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
          role TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL,
          FOREIGN KEY(conversation_id) REFERENCES chat_conversations(id) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS calendar_events(
          id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,event_type TEXT NOT NULL,
          amount REAL NOT NULL DEFAULT 0,event_at TEXT NOT NULL,note TEXT DEFAULT '',notified INTEGER NOT NULL DEFAULT 0);
        """)
        env_cols=[r[1] for r in self.db.execute("PRAGMA table_info(envelopes)").fetchall()]
        if "icon_key" not in env_cols:
            self.db.execute("ALTER TABLE envelopes ADD COLUMN icon_key TEXT NOT NULL DEFAULT 'auto'")
        if "budget_limit" not in env_cols:
            self.db.execute("ALTER TABLE envelopes ADD COLUMN budget_limit REAL NOT NULL DEFAULT 0")
        for k,v in {"weekday_limit":"10000","weekend_limit":"15000","pin_hash":""}.items():
            self.db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)",(k,v))
        if self.db.execute("SELECT COUNT(*) FROM envelopes").fetchone()[0] == 0:
            self.db.executemany("INSERT INTO envelopes(name,balance,color) VALUES(?,0,?)",[
                ("Продукты",EMERALD),("Жильё",NAVY),("Коммунальные услуги",BLUE),
                ("Транспорт",PURPLE),("Кафе и развлечения",GOLD),
                ("Покупки","#9A6C62"),("Здоровье","#547F72"),("Накопления",NAVY),
                ("Подписки и связь","#477F9E"),("Образование","#8B6BB0"),
                ("Путешествия","#4F9B91"),("Подарки","#B77B91"),("Спорт","#6D8C55"),("Прочее","#7B8492")])
        # Add the expanded icon categories to existing profiles without deleting or resetting balances.
        defaults=[("Подписки и связь","#477F9E"),("Образование","#8B6BB0"),("Путешествия","#4F9B91"),
                  ("Подарки","#B77B91"),("Спорт","#6D8C55"),("Прочее","#7B8492")]
        for name,color in defaults:
            self.db.execute("INSERT OR IGNORE INTO envelopes(name,balance,color) VALUES(?,0,?)",(name,color))
        self.db.commit()

    def setting(self,k):
        r=self.db.execute("SELECT value FROM settings WHERE key=?",(k,)).fetchone()
        return r[0] if r else ""
    def set_setting(self,k,v):
        self.db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v))); self.db.commit()
    def profile(self,k,default=""):
        r=self.db.execute("SELECT value FROM profile WHERE key=?",(k,)).fetchone()
        return r[0] if r else default
    def set_profile(self,k,v):
        self.db.execute("INSERT INTO profile VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v))); self.db.commit()
    def wallet(self): return self.db.execute("SELECT balance FROM wallet WHERE id=1").fetchone()[0]
    def change_wallet(self,a): self.db.execute("UPDATE wallet SET balance=balance+? WHERE id=1",(a,)); self.db.commit()
    def envelopes(self): return self.db.execute("SELECT id,name,balance,color FROM envelopes ORDER BY id").fetchall()
    def envelope_icon(self,eid):
        r=self.db.execute("SELECT icon_key FROM envelopes WHERE id=?",(eid,)).fetchone()
        return r[0] if r else "auto"
    def add_envelope(self,n,color=EMERALD,icon_key="auto"):
        self.db.execute("INSERT INTO envelopes(name,balance,color,icon_key) VALUES(?,0,?,?)",(n,color,icon_key)); self.db.commit()
    def update_envelope(self,eid,name,color,icon_key,budget_limit=0):
        old=self.db.execute("SELECT name FROM envelopes WHERE id=?",(eid,)).fetchone()
        if not old: raise ValueError("Конверт не найден.")
        try:
            self.db.execute("UPDATE envelopes SET name=?,color=?,icon_key=?,budget_limit=? WHERE id=?",(name,color,icon_key,float(budget_limit),eid))
            self.db.execute("UPDATE transactions SET category=? WHERE category=?",(name,old[0]))
            self.db.commit()
        except sqlite3.IntegrityError:
            self.db.rollback(); raise
    def delete_envelope(self,eid):
        row=self.db.execute("SELECT name,balance FROM envelopes WHERE id=?",(eid,)).fetchone()
        if not row: raise ValueError("Конверт не найден.")
        name,balance=row
        if balance:
            self.change_wallet(balance)
            self.add_transaction("Возврат из конверта",name,balance,"Остаток возвращён в свободные средства при удалении конверта",date.today().isoformat())
        self.db.execute("DELETE FROM envelopes WHERE id=?",(eid,)); self.db.commit()
    def add_calendar_event(self,title,event_type,amount,event_at,note=""):
        self.db.execute("INSERT INTO calendar_events(title,event_type,amount,event_at,note,notified) VALUES(?,?,?,?,?,0)",
                        (title,event_type,float(amount or 0),event_at,note)); self.db.commit()
    def update_calendar_event(self,event_id,title,event_type,amount,event_at,note=""):
        self.db.execute("UPDATE calendar_events SET title=?,event_type=?,amount=?,event_at=?,note=?,notified=0 WHERE id=?",
                        (title,event_type,float(amount or 0),event_at,note,event_id)); self.db.commit()
    def delete_calendar_event(self,event_id):
        self.db.execute("DELETE FROM calendar_events WHERE id=?",(event_id,)); self.db.commit()
    def calendar_events(self,day=None):
        if day:
            return self.db.execute("SELECT id,title,event_type,amount,event_at,note,notified FROM calendar_events WHERE substr(event_at,1,10)=? ORDER BY event_at",(day,)).fetchall()
        return self.db.execute("SELECT id,title,event_type,amount,event_at,note,notified FROM calendar_events ORDER BY event_at").fetchall()
    def due_events(self,now_text):
        return self.db.execute("SELECT id,title,event_type,amount,event_at,note FROM calendar_events WHERE notified=0 AND event_at<=? ORDER BY event_at",(now_text,)).fetchall()
    def mark_event_notified(self,event_id):
        self.db.execute("UPDATE calendar_events SET notified=1 WHERE id=?",(event_id,)); self.db.commit()
    def add_transaction(self,kind,cat,amt,note,day,key=None):
        self.db.execute("INSERT OR IGNORE INTO transactions(kind,category,amount,note,operation_date,source_key) VALUES(?,?,?,?,?,?)",
                        (kind,cat,amt,note,day,key)); self.db.commit()
    def add_income(self,amt,note,day,key=None):
        if key and self.db.execute("SELECT 1 FROM transactions WHERE source_key=?",(key,)).fetchone(): return False
        self.change_wallet(amt); self.add_transaction("Доход","Свободные средства",amt,note,day,key); return True
    def allocate(self,eid,amt,day):
        if amt<=0: raise ValueError("Сумма должна быть больше нуля.")
        if amt>self.wallet(): raise ValueError("Недостаточно свободных средств. Сначала внесите доход.")
        name=self.db.execute("SELECT name FROM envelopes WHERE id=?",(eid,)).fetchone()[0]
        self.change_wallet(-amt); self.db.execute("UPDATE envelopes SET balance=balance+? WHERE id=?",(amt,eid)); self.db.commit()
        self.add_transaction("Пополнение конверта",name,amt,"Перевод из свободных средств",day)
    def spend(self,eid,amt,note,day,key=None):
        if key and self.db.execute("SELECT 1 FROM transactions WHERE source_key=?",(key,)).fetchone(): return False
        row=self.db.execute("SELECT name,balance FROM envelopes WHERE id=?",(eid,)).fetchone()
        if not row: raise ValueError("Конверт не найден.")
        if amt<=0: raise ValueError("Сумма должна быть больше нуля.")
        if amt>row[1]: raise ValueError(f"В конверте «{row[0]}» недостаточно денег. Доступно: {money(row[1])}.")
        self.db.execute("UPDATE envelopes SET balance=balance-? WHERE id=?",(amt,eid)); self.db.commit()
        self.add_transaction("Расход",row[0],amt,note,day,key); return True
    def transactions(self):
        return self.db.execute("SELECT kind,category,amount,note,operation_date FROM transactions ORDER BY operation_date DESC,id DESC LIMIT 1000").fetchall()
    def spent_on(self,day):
        return self.db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE kind='Расход' AND operation_date=?",(day,)).fetchone()[0]
    def envelope_month_spent(self,name):
        month=date.today().strftime("%Y-%m")
        return self.db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE kind='Расход' AND category=? AND substr(operation_date,1,7)=?",(name,month)).fetchone()[0]
    def totals(self):
        reserved=sum(x[2] for x in self.envelopes())
        spent=self.db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE kind='Расход'").fetchone()[0]
        income=self.db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE kind='Доход'").fetchone()[0]
        return self.wallet(),reserved,spent,income
    def goals(self): return self.db.execute("SELECT id,name,target,saved FROM goals ORDER BY id DESC").fetchall()
    def add_goal(self,n,t): self.db.execute("INSERT INTO goals(name,target,saved) VALUES(?,?,0)",(n,t)); self.db.commit()


    def create_chat(self, title="Новый диалог"):
        chat_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        self.db.execute("INSERT INTO chat_conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)", (chat_id,title[:60],now,now))
        self.db.commit()
        return chat_id

    def chat_list(self):
        return self.db.execute("SELECT id,title,updated_at FROM chat_conversations ORDER BY updated_at DESC").fetchall()

    def chat_messages(self, chat_id):
        return self.db.execute("SELECT role,message,created_at FROM chat_messages WHERE conversation_id=? ORDER BY id",(chat_id,)).fetchall()

    def save_chat_message(self, chat_id, role, message):
        now = datetime.now().isoformat(timespec="seconds")
        self.db.execute("INSERT INTO chat_messages(conversation_id,role,message,created_at) VALUES(?,?,?,?)",(chat_id,role,message,now))
        first = self.db.execute("SELECT message FROM chat_messages WHERE conversation_id=? AND role='user' ORDER BY id LIMIT 1",(chat_id,)).fetchone()
        if first:
            title = first[0].strip().replace("\\n"," ")[:52] or "Новый диалог"
            self.db.execute("UPDATE chat_conversations SET title=?,updated_at=? WHERE id=?",(title,now,chat_id))
        else:
            self.db.execute("UPDATE chat_conversations SET updated_at=? WHERE id=?",(now,chat_id))
        self.db.commit()

    def delete_chat(self, chat_id):
        self.db.execute("DELETE FROM chat_messages WHERE conversation_id=?",(chat_id,))
        self.db.execute("DELETE FROM chat_conversations WHERE id=?",(chat_id,))
        self.db.commit()


class CashReplyWorker(QThread):
    succeeded = Signal(str, str)
    failed = Signal(str, str)
    def __init__(self, chat_id, question, history, context_data):
        super().__init__()
        self.chat_id, self.question = chat_id, question
        self.history, self.context_data = history, context_data
    def run(self):
        try:
            from ai_assistant import GeminiAssistant
            answer = GeminiAssistant().ask(self.question, history=self.history, context_data=self.context_data)
            self.succeeded.emit(self.chat_id, answer)
        except Exception as exc:
            self.failed.emit(self.chat_id, str(exc))


class AuthWindow(QDialog):
    def __init__(self, auth):
        super().__init__()
        self.auth=auth; self.user=None
        self.setWindowTitle("Money Talks AI — вход")
        self.resize(900,570); self.setMinimumSize(760,520)
        self.setStyleSheet(self.styles())
        root=QHBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(0)
        left=QFrame(); left.setObjectName("welcomePanel")
        ll=QVBoxLayout(left); ll.setContentsMargins(24,24,24,24); ll.setSpacing(10)
        title=QLabel("Money Talks AI"); title.setObjectName("welcomeTitle")
        tagline=QLabel("ТВОИ ДЕНЬГИ. ТВОИ ПРАВИЛА."); tagline.setObjectName("welcomeSub")
        ll.addWidget(title); ll.addWidget(tagline)
        hero=QLabel(); hero.setAlignment(Qt.AlignCenter); hero.setMinimumHeight(360); hero.setMinimumWidth(260)
        hero_path=APP_DIR / "cash_hero.webp"
        if hero_path.exists():
            pix=QPixmap(str(hero_path))
            hero.setPixmap(pix.scaled(520,620,Qt.KeepAspectRatioByExpanding,Qt.SmoothTransformation))
        ll.addWidget(hero,1)
        descr=QLabel("Управляй бюджетом, распределяй деньги по конвертам и принимай финансовые решения увереннее.")
        descr.setWordWrap(True); descr.setObjectName("welcomeText"); ll.addWidget(descr)
        root.addWidget(left,1)

        right=QWidget(); rl=QVBoxLayout(right); rl.setContentsMargins(54,44,54,34); rl.setSpacing(14)
        self.tabs=QTabWidget(); self.tabs.setDocumentMode(True); self.tabs.setUsesScrollButtons(False); self.tabs.setElideMode(Qt.ElideNone); self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.login_page=QWidget(); self.register_page=QWidget()
        self.tabs.addTab(self.login_page,"Вход")
        self.tabs.addTab(self.register_page,"Регистрация")
        self.build_login(); self.build_register()
        rl.addWidget(self.tabs,1)
        currency_title=QLabel("Валюта по умолчанию")
        currency_title.setObjectName("formSub")
        self.currency_choice=QComboBox()
        self.currency_choice.addItem("Казахстанский тенге (₸)", "KZT")
        self.currency_choice.addItem("Доллар США ($)", "USD")
        self.currency_choice.addItem("Российский рубль (₽)", "RUB")
        rl.addWidget(currency_title)
        rl.addWidget(self.currency_choice)
        guest=QPushButton("Продолжить без создания аккаунта")
        guest.setObjectName("linkButton")
        guest.clicked.connect(self.continue_as_guest)
        rl.addWidget(guest,0,Qt.AlignCenter)
        foot=QLabel("Ваши данные хранятся локально на этом компьютере.")
        foot.setObjectName("muted"); foot.setAlignment(Qt.AlignCenter); rl.addWidget(foot)
        root.addWidget(right,1)

    def styles(self):
        return f"""
        QDialog{{background:{MILK};}}
        QFrame#welcomePanel{{background:{DEEP_GREEN};border-right:1px solid {GOLD};}}
        QLabel#welcomeTitle{{font-size:31px;font-weight:900;color:{MILK};}}
        QLabel#welcomeSub{{font-size:11px;letter-spacing:2px;color:{GOLD};font-weight:900;}}
        QLabel#moneyArt{{font-size:52px;color:{GOLD};font-weight:900;}}
        QLabel#welcomeText{{font-size:14px;color:{SILVER};}}
        QLabel#muted{{color:{MUTED};font-size:11px;}}
        QLabel#formTitle{{font-size:26px;font-weight:900;color:{NAVY};}}
        QLabel#formSub{{font-size:13px;color:{MUTED};}}
        QLineEdit{{background:{PANEL_ALT};border:1px solid {BORDER};border-bottom:2px solid {GOLD};padding:12px;border-radius:8px;color:{NAVY};}}
        QPushButton#authButton{{background:{EMERALD};color:{MILK};border:1px solid {GOLD};border-radius:11px;padding:13px;font-size:14px;font-weight:900;}}
        QPushButton#authButton:hover{{background:{DEEP_GREEN};}}
        QPushButton#linkButton{{background:transparent;color:{FG};border:0;text-decoration:underline;font-weight:800;padding:6px;}}
        QTabWidget::pane{{border:1px solid {BORDER};border-radius:12px;background:{PANEL};}}
        QTabBar::tab{{padding:12px 28px;min-width:140px;color:{MUTED};font-weight:800;background:{PANEL_ALT};}}
        QTabBar::tab:selected{{color:{MILK};background:{DEEP_GREEN};border-bottom:3px solid {GOLD};}}
        """

    def build_login(self):
        l=QVBoxLayout(self.login_page); l.setContentsMargins(8,25,8,10); l.setSpacing(15)
        title=QLabel("С возвращением!"); title.setObjectName("formTitle")
        sub=QLabel("Войдите, чтобы продолжить управлять финансами."); sub.setObjectName("formSub")
        self.login_email=QLineEdit(); self.login_email.setPlaceholderText("Email")
        self.login_password=QLineEdit(); self.login_password.setPlaceholderText("Пароль"); self.login_password.setEchoMode(QLineEdit.Password)
        btn=QPushButton("Войти в Money Talks AI"); btn.setObjectName("authButton"); btn.clicked.connect(self.do_login)
        forgot=QPushButton("Забыли пароль?"); forgot.setObjectName("linkButton"); forgot.setMinimumHeight(36); forgot.setMinimumWidth(180); forgot.setStyleSheet("text-align:left; font-size:13px; padding:4px 0px;"); forgot.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed); forgot.clicked.connect(self.forgot_password)
        l.addWidget(title); l.addWidget(sub); l.addSpacing(18); l.addWidget(self.login_email); l.addWidget(self.login_password); l.addWidget(btn); l.addWidget(forgot,0,Qt.AlignLeft); l.addStretch()
        hint=QLabel("Нет аккаунта? Откройте вкладку «Регистрация»."); hint.setObjectName("formSub"); l.addWidget(hint)

    def build_register(self):
        l=QVBoxLayout(self.register_page); l.setContentsMargins(8,25,8,10); l.setSpacing(13)
        title=QLabel("Создать аккаунт"); title.setObjectName("formTitle")
        sub=QLabel("Персональный профиль для ваших финансов."); sub.setObjectName("formSub")
        self.reg_name=QLineEdit(); self.reg_name.setPlaceholderText("Как к вам обращаться?")
        self.reg_email=QLineEdit(); self.reg_email.setPlaceholderText("Email")
        self.reg_password=QLineEdit(); self.reg_password.setPlaceholderText("Пароль (от 8 символов)"); self.reg_password.setEchoMode(QLineEdit.Password)
        self.reg_confirm=QLineEdit(); self.reg_confirm.setPlaceholderText("Подтвердить"); self.reg_confirm.setEchoMode(QLineEdit.Password)
        btn=QPushButton("Создать аккаунт"); btn.setObjectName("authButton"); btn.clicked.connect(self.do_register)
        l.addWidget(title); l.addWidget(sub); l.addSpacing(8)
        for w in [self.reg_name,self.reg_email,self.reg_password,self.reg_confirm,btn]: l.addWidget(w)
        l.addStretch()

    def social_login_info(self, provider):
        QMessageBox.information(
            self, "Вход через " + provider,
            "Кнопка интерфейса добавлена. Для настоящего входа через " + provider +
            " нужно зарегистрировать OAuth-приложение и указать Client ID/Secret. "
            "Без этих данных сервис не может безопасно подтвердить личность."
        )

    def continue_as_guest(self):
        self.user = {
            "id": "guest-" + uuid.uuid4().hex,
            "name": "Гость",
            "email": "",
            "currency": self.currency_choice.currentData(),
            "is_guest": True
        }
        self.accept()

    def open_api_key_dialog(self):
        d=QDialog(self); d.setWindowTitle("Ключ API Gemini"); d.setMinimumWidth(460)
        d.setStyleSheet(f"QDialog{{background:{MILK};}} QLabel{{color:{FG};}}")
        layout=QVBoxLayout(d); layout.setSpacing(12)
        title=QLabel("Подключение Gemini для помощника Кэша")
        title.setStyleSheet("font-size:17px;font-weight:800;")
        hint=QLabel("Вставьте API-ключ из Google AI Studio. Ключ сохранится локально в .env.")
        hint.setWordWrap(True)
        key=QLineEdit(os.getenv("GEMINI_API_KEY","")); key.setPlaceholderText("Вставьте Gemini API Key"); key.setEchoMode(QLineEdit.Password)
        show=QCheckBox("Показать ключ")
        show.toggled.connect(lambda checked:key.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password))
        model=QLineEdit(os.getenv("GEMINI_MODEL","gemini-2.5-flash"))
        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(QLabel("Gemini API Key:")); layout.addWidget(key)
        layout.addWidget(show); layout.addWidget(QLabel("Модель:")); layout.addWidget(model)
        buttons=QHBoxLayout()
        save=QPushButton("СОХРАНИТЬ"); save.setObjectName("authButton")
        cancel=QPushButton("Отмена")
        buttons.addWidget(cancel); buttons.addWidget(save); layout.addLayout(buttons)
        def do_save():
            value=key.text().strip()
            if not value:
                QMessageBox.warning(d,"Ошибка","Вставьте API-ключ Gemini."); return
            env_path=APP_DIR/".env"; lines=[]
            if env_path.exists():
                lines=[x for x in env_path.read_text(encoding="utf-8").splitlines()
                       if not x.strip().startswith("GEMINI_API_KEY=") and not x.strip().startswith("GEMINI_MODEL=")]
            lines.extend(["GEMINI_API_KEY="+value,"GEMINI_MODEL="+(model.text().strip() or "gemini-2.5-flash")])
            env_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
            os.environ["GEMINI_API_KEY"]=value
            os.environ["GEMINI_MODEL"]=model.text().strip() or "gemini-2.5-flash"
            QMessageBox.information(d,"Gemini","API-ключ сохранён.")
            d.accept()
        save.clicked.connect(do_save); cancel.clicked.connect(d.reject)
        d.exec()

    def forgot_password(self):
        email = self.login_email.text().strip()
        if not email:
            email, ok = QInputDialog.getText(
                self, "Сброс пароля", "Введите почту, указанную при регистрации:"
            )
            if not ok:
                return
        try:
            from firebase_auth import FirebaseAuth
            firebase = FirebaseAuth()
            if firebase.configured:
                firebase.send_password_reset(email)
                QMessageBox.information(
                    self, "Письмо отправлено",
                    "Firebase отправил ссылку для сброса пароля на вашу почту. "
                    "Проверьте входящие и папку «Спам»."
                )
                return
            sent = self.auth.send_reset_code(email)
            if sent:
                QMessageBox.information(
                    self, "Письмо отправлено",
                    "Код подтверждения отправлен на почту. Проверьте также папку «Спам»."
                )
            else:
                QMessageBox.information(
                    self, "Сброс пароля",
                    "Если аккаунт с такой почтой существует, код будет отправлен."
                )
        except Exception as e:
            QMessageBox.warning(self, "Не удалось сбросить пароль", str(e))

    def do_login(self):
        email = self.login_email.text().strip()
        password = self.login_password.text()
        try:
            from firebase_auth import FirebaseAuth
            firebase = FirebaseAuth()
            if firebase.configured:
                result = firebase.login(email, password)
                self.user = self.auth.get_or_create_firebase_user(result)
            else:
                self.user = self.auth.login(email, password)
            existing_db = DATA_DIR / f"finance_{self.user['id']}.sqlite"
            if existing_db.exists():
                try:
                    saved = sqlite3.connect(existing_db)
                    cur = saved.execute("SELECT value FROM settings WHERE key='currency'").fetchone()
                    saved.close()
                    if cur and self.currency_choice.findData(cur[0]) >= 0:
                        self.currency_choice.setCurrentIndex(self.currency_choice.findData(cur[0]))
                except sqlite3.Error:
                    pass
            self.user["currency"] = self.currency_choice.currentData()
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "Не удалось войти", str(e))

    def do_register(self):
        name = self.reg_name.text().strip()
        email = self.reg_email.text().strip().lower()
        password = self.reg_password.text()
        try:
            if len(name) < 2:
                raise ValueError("Укажите имя (не менее 2 символов).")
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                raise ValueError("Проверьте адрес электронной почты.")
            if len(password) < 8:
                raise ValueError("Пароль должен содержать минимум 8 символов.")
            if password != self.reg_confirm.text():
                raise ValueError("Пароли не совпадают.")
            from firebase_auth import FirebaseAuth
            firebase = FirebaseAuth()
            if firebase.configured:
                result = firebase.register(email, password)
                self.user = self.auth.get_or_create_firebase_user(result, name)
                # Save the chosen display name in the local account record.
                self.auth.db.execute("UPDATE users SET name=? WHERE id=?", (name, self.user["id"]))
                self.auth.db.commit()
                self.user["name"] = name
                QMessageBox.information(
                    self, "Регистрация завершена",
                    "Аккаунт создан в Firebase. Теперь можно войти с этой почтой и паролем."
                )
            else:
                self.user = self.auth.register(name, email, password)
                try:
                    mailed = self.auth.send_welcome_email(self.user["email"], self.user["name"])
                    if mailed:
                        QMessageBox.information(self, "Регистрация завершена", "Аккаунт создан. Приветственное письмо отправлено.")
                    else:
                        QMessageBox.information(self, "Регистрация завершена", "Аккаунт создан. Для отправки писем настройте SMTP в .env.")
                except Exception as mail_error:
                    QMessageBox.warning(self, "Аккаунт создан", "Регистрация завершена, но письмо отправить не удалось.\n" + str(mail_error))
            self.user["currency"] = self.currency_choice.currentData()
            self.accept()
        except Exception as e:
            QMessageBox.warning(self, "Не удалось зарегистрироваться", str(e))


class MoneyDialog(QDialog):
    def __init__(self, main, mode, selected=None):
        super().__init__(main); self.main=main; self.mode=mode; self.setWindowTitle("Финансовая операция")
        self.setMinimumWidth(430); self.setStyleSheet(f"QDialog{{background:{MILK};}}")
        l=QVBoxLayout(self); title=QLabel({"income":"Добавить доход","allocate":"Пополнить конверт","spend":"Записать расход","new":"Создать конверт","goal":"Новая цель"}[mode]); title.setStyleSheet(f"font-size:22px;font-weight:900;color:{NAVY};")
        l.addWidget(title); f=QFormLayout()
        self.amount=QDoubleSpinBox(); self.amount.setRange(.01,999999999); self.amount.setDecimals(2); self.amount.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); self.amount.setValue(convert_from_kzt(50000))
        self.category=QComboBox()
        for row in main.db.envelopes(): self.category.addItem(row[1],row[0])
        if selected is not None:
            i=self.category.findData(selected)
            if i>=0:self.category.setCurrentIndex(i)
        self.name=QLineEdit(); self.name.setPlaceholderText("Название")
        self.icon_choice=QComboBox()
        for label,key in [("Авто","auto"),("Кредит","credit"),("Красота","beauty"),("Кафе","cafe"),("Автомобиль","car"),("Сбережения","savings"),("Семья","family"),("Подарки","gift"),("Здоровье","health"),("Дом","home"),("Прочее","other"),("Животные","pets"),("Продукты","products"),("Закупки","shopping"),("Спорт","sport"),("Транспорт","transport"),("Путешествия","travel")]:
            self.icon_choice.addItem(label,key)
        self.envelope_color=EMERALD
        self.color_button=QPushButton("Выбрать цвет"); self.color_button.clicked.connect(self.pick_envelope_color)
        self.note=QLineEdit(); self.note.setPlaceholderText("Комментарий (необязательно)")
        self.day=QDateEdit(); self.day.setCalendarPopup(True); self.day.setDate(QDate.currentDate())
        if mode in ("income","allocate","spend","goal"): f.addRow("Сумма:",self.amount)
        if mode in ("allocate","spend"): f.addRow("Категория:",self.category)
        if mode in ("new","goal"): f.addRow("Название:",self.name)
        if mode=="new": f.addRow("Иконка:",self.icon_choice); f.addRow("Цвет:",self.color_button)
        if mode in ("income","spend"): f.addRow("Комментарий:",self.note)
        f.addRow("Дата:",self.day); l.addLayout(f)
        row=QHBoxLayout(); cancel=QPushButton("Отмена"); save=QPushButton("Сохранить"); save.setObjectName("primaryButton")
        cancel.clicked.connect(self.reject); save.clicked.connect(self.save); row.addWidget(cancel); row.addWidget(save); l.addLayout(row)
    def pick_envelope_color(self):
        color=QColorDialog.getColor(QColor(self.envelope_color),self,"Цвет конверта")
        if color.isValid():
            self.envelope_color=color.name(); self.color_button.setStyleSheet(f"background:{self.envelope_color};color:white;padding:8px;border-radius:8px;")
    def save(self):
        try:
            a=convert_to_kzt(self.amount.value()); day=self.day.date().toString("yyyy-MM-dd")
            if self.mode=="income": self.main.db.add_income(a,self.note.text(),day)
            elif self.mode=="allocate": self.main.db.allocate(self.category.currentData(),a,day)
            elif self.mode=="spend":
                self.main.check_limit(day,a); self.main.db.spend(self.category.currentData(),a,self.note.text(),day)
            elif self.mode=="new":
                if not self.name.text().strip(): raise ValueError("Введите название.")
                icon_map={"Авто":"auto","Кредит":"credit","Красота":"beauty","Кафе":"cafe","Автомобиль":"car","Сбережения":"savings","Семья":"family","Подарки":"gift","Здоровье":"health","Дом":"home","Прочее":"other","Животные":"pets","Продукты":"products","Закупки":"shopping","Спорт":"sport","Транспорт":"transport","Путешествия":"travel"}
                self.main.db.add_envelope(self.name.text().strip(),self.envelope_color,icon_map[self.icon_choice.currentText()])
            elif self.mode=="goal":
                if not self.name.text().strip(): raise ValueError("Введите название цели.")
                self.main.db.add_goal(self.name.text().strip(),a)
            self.accept()
        except (ValueError,sqlite3.IntegrityError) as e: QMessageBox.warning(self,"Операция не выполнена",str(e))


class DonutChart(QWidget):
    """Compact segmented spending ring for the finance dashboard."""
    PALETTE = ["#168A68", "#C5A568", "#9164D4", "#6C9BC5", "#D47A78", "#A7A8AD", "#4C9B79"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values=[]
        self.total=0.0
        self.setMinimumSize(250,230)

    def set_data(self, rows):
        self.values=[(str(name),float(value),self.PALETTE[i % len(self.PALETTE)]) for i,(name,value) in enumerate(rows) if value and value>0]
        self.total=sum(x[1] for x in self.values)
        self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect=self.rect()
        side=min(rect.height()-28,205)
        ring=QRectF(12,(rect.height()-side)/2,side,side)
        pen=QPen(QColor(BORDER),22); pen.setCapStyle(Qt.RoundCap); painter.setPen(pen)
        painter.drawArc(ring,0,360*16)
        if self.total>0:
            start=90*16
            for _,value,color in self.values:
                span=max(1,int(value/self.total*360*16))
                pen=QPen(QColor(color),22); pen.setCapStyle(Qt.RoundCap); painter.setPen(pen)
                painter.drawArc(ring,start,-span)
                start-=span
        painter.setPen(QColor(FG))
        font=painter.font(); font.setBold(True); font.setPointSize(18); painter.setFont(font)
        painter.drawText(ring,Qt.AlignCenter,money(self.total) if self.total else "0 ₸")
        painter.end()


ICON_ASSET_DIR = APP_DIR / "assets" / "category_icons"
# Fallback to a sibling assets folder if the app is launched from a copied main.py.
if not ICON_ASSET_DIR.exists():
    ICON_ASSET_DIR = Path(__file__).resolve().parent / "assets" / "category_icons"
ICON_FILE_BY_KEY = {
    "credit": "bank.png", "bank": "bank.png",
    "beauty": "beauty.png", "cafe": "cafe.png", "car": "car.png",
    "savings": "energy.png", "energy": "energy.png",
    "family": "family.png", "gift": "gifts.png", "gifts": "gifts.png",
    "health": "health.png", "home": "home.png", "other": "other.png",
    "pets": "pets.png", "products": "products.png",
    "shopping": "shopping_cart.png", "shopping_cart": "shopping_cart.png",
    "sport": "sport.png", "transport": "transport.png", "travel": "travel.png",
}
_ICON_PIXMAP_CACHE = {}

def category_icon_key(category, icon_key="auto"):
    key = (icon_key or "auto").lower()
    if key != "auto" and key in ICON_FILE_BY_KEY:
        return key
    name = (category or "").lower()
    rules = [
        (("кредит", "банк", "займ"), "credit"),
        (("красот", "космет", "салон"), "beauty"),
        (("кафе", "еда", "ресторан"), "cafe"),
        (("авто", "машин"), "car"),
        (("сбереж", "накоп", "энерг"), "savings"),
        (("семь", "дет"), "family"),
        (("подар",), "gift"),
        (("здоров", "медицин"), "health"),
        (("дом", "жиль", "коммун"), "home"),
        (("проч", "друг"), "other"),
        (("живот", "питом"), "pets"),
        (("продукт",), "products"),
        (("закуп", "покуп", "шопинг"), "shopping"),
        (("спорт", "фитнес"), "sport"),
        (("транспорт", "автобус", "такси"), "transport"),
        (("путеше", "тур", "авиа"), "travel"),
    ]
    for words, result in rules:
        if any(word in name for word in words):
            return result
    return "other"

def tinted_category_pixmap(category, color, icon_key="auto"):
    key = category_icon_key(category, icon_key)
    color = QColor(color)
    cache_key = (key, color.name())
    if cache_key in _ICON_PIXMAP_CACHE:
        return _ICON_PIXMAP_CACHE[cache_key]
    path = ICON_ASSET_DIR / ICON_FILE_BY_KEY.get(key, "other.png")
    image = QImage(str(path))
    if image.isNull():
        return QPixmap()
    target = color
    # Keep the original white line drawing untouched; recolor only the circular fill.
    for y in range(image.height()):
        for x in range(image.width()):
            px = image.pixelColor(x, y)
            if px.alpha() == 0:
                continue
            luminance = (px.red() * 299 + px.green() * 587 + px.blue() * 114) // 1000
            if luminance < 205:
                shade = max(0.78, min(1.08, luminance / 132.0))
                px.setRed(max(0, min(255, int(target.red() * shade))))
                px.setGreen(max(0, min(255, int(target.green() * shade))))
                px.setBlue(max(0, min(255, int(target.blue() * shade))))
                image.setPixelColor(x, y, px)
    pixmap = QPixmap.fromImage(image)
    _ICON_PIXMAP_CACHE[cache_key] = pixmap
    return pixmap


class CategoryIcon(QWidget):
    """User-supplied category pictogram: colored disk with the original white line art."""
    def __init__(self, category, color, parent=None, icon_key="auto"):
        super().__init__(parent)
        self.category = category
        self.icon_key = icon_key
        self.color = QColor(color)
        self.setFixedSize(54, 54)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pixmap = tinted_category_pixmap(self.category, self.color, self.icon_key)
        if not pixmap.isNull():
            painter.drawPixmap(self.rect(), pixmap)
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self,user):
        super().__init__(); self._allow_close=False; self.user=user; self.is_guest=bool(user.get("is_guest", False))
        dbfile=DATA_DIR / f"finance_{user['id']}.sqlite"
        self.db=FinanceDB(dbfile)
        global CURRENCY_CODE
        load_currency_rates()
        saved_currency = user.get("currency") or self.db.setting("currency") or "KZT"
        if saved_currency not in CURRENCY_SYMBOLS:
            saved_currency = "KZT"
        CURRENCY_CODE = saved_currency
        currency_service.set_currency_code(saved_currency)
        self.db.set_setting("currency", saved_currency)
        set_palette(self.db.setting("theme") or "light")
        self.tray=QSystemTrayIcon(self)
        self.tray.setIcon(QIcon(str(LOGO_PATH)) if LOGO_PATH.exists() else QIcon())
        self.tray.setToolTip("Money Talks AI — напоминания бюджета")
        tray_menu=QMenu()
        open_action=QAction("Открыть Money Talks AI",self); open_action.triggered.connect(self.showNormal)
        exit_action=QAction("Выход",self); exit_action.triggered.connect(QApplication.quit)
        tray_menu.addAction(open_action); tray_menu.addSeparator(); tray_menu.addAction(exit_action)
        self.tray.setContextMenu(tray_menu); self.tray.activated.connect(lambda reason:self.showNormal() if reason==QSystemTrayIcon.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable(): self.tray.show()
        self.reminder_timer=QTimer(self); self.reminder_timer.timeout.connect(self.check_calendar_reminders)
        self.reminder_timer.start(30000)
        self.setWindowTitle("Money Talks AI — личный финансовый помощник")
        self.resize(1360,860); self.setMinimumSize(760,560)
        self.setStyleSheet(self.styles())
        root=QWidget(); root.setObjectName("root"); self.setCentralWidget(root)
        outer=QHBoxLayout(root); outer.setContentsMargins(16,16,16,16); outer.setSpacing(14)
        self.sidebar=self.make_sidebar(); outer.addWidget(self.sidebar)
        self.content_shell=QWidget(); shell=QVBoxLayout(self.content_shell); shell.setContentsMargins(0,0,0,0); shell.setSpacing(12)
        self.topbar=QFrame(); self.topbar.setObjectName("topbar"); top=QHBoxLayout(self.topbar); top.setContentsMargins(18,10,18,10); top.setSpacing(12)
        top_logo=QLabel(); top_logo.setFixedSize(42,42)
        if LOGO_PATH.exists(): top_logo.setPixmap(QPixmap(str(LOGO_PATH)).scaled(42,42,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        top.addWidget(top_logo)
        top_brand=QLabel("Money Talks AI"); top_brand.setObjectName("topBrand"); top.addWidget(top_brand)
        top_tag=QLabel("PERSONAL FINANCE  •  SMART BUDGETING"); top_tag.setObjectName("topTag"); top.addWidget(top_tag,1)
        self.top_user=QLabel("◉  Гость • гостевой режим" if self.is_guest else f"◉  {self.user['name']}"); self.top_user.setObjectName("topUser"); top.addWidget(self.top_user)
        shell.addWidget(self.topbar)
        self.stack=QStackedWidget(); self.stack.setObjectName("pageStack"); shell.addWidget(self.stack,1)
        outer.addWidget(self.content_shell,1)
        self.pages={}
        for name, maker in [
            ("Главная",self.make_home),("Движение средств",self.make_history),
            ("Конверты и бюджеты",self.make_envelopes),("Финансовые цели",self.make_goals),
            ("Календарь бюджета",self.make_calendar),("Аналитика",self.make_analytics),
            ("Импорт выписки",self.make_import),
            ("Ассистент Кэш",self.make_cash),("Настройки",self.make_settings)]:
            self.pages[name]=maker(); self.stack.addWidget(self.pages[name])
        self.refresh()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"calendar_row"):
            direction=QBoxLayout.TopToBottom if self.width()<1050 else QBoxLayout.LeftToRight
            if self.calendar_row.direction()!=direction:
                self.calendar_row.setDirection(direction)
                self.cal.setMinimumWidth(0 if direction==QBoxLayout.TopToBottom else 330)
        if hasattr(self,"homeenv") or hasattr(self,"envlayout"):
            # Rebuild only the visible page's envelope grid when crossing the responsive breakpoint.
            if not hasattr(self,"_last_env_columns"):
                self._last_env_columns=2 if self.width()>=1050 else 1
            columns=2 if self.width()>=1050 else 1
            if columns!=self._last_env_columns:
                self._last_env_columns=columns
                self.refresh()

    def closeEvent(self,event):
        if self._allow_close:
            event.accept(); return
        if QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore(); self.hide()
            self.tray.showMessage("Money Talks AI","Приложение продолжает работать в фоне. Напоминания календаря активны.",QSystemTrayIcon.Information,5000)
        else:
            event.accept()

    def styles(self):
        return f"""
        QWidget{{font-family:Arial;font-size:13px;color:{FG};}}
        QWidget#root{{background:{MILK};}}
        QFrame#sidebar{{background:{DEEP_GREEN};border:1px solid {GOLD};border-radius:22px;}}
        QLabel#brand{{font-size:22px;font-weight:900;color:{MILK};}}
        QLabel#brandSub{{font-size:10px;letter-spacing:2px;color:{GOLD};}}
        QLabel#userTag{{color:{SILVER};font-size:12px;}}
        QFrame#topbar{{background:{PANEL};border:1px solid {BORDER};border-bottom:2px solid {GOLD};border-radius:16px;}}
        QLabel#topBrand{{font-size:21px;font-weight:900;color:{FG};}}
        QLabel#topTag{{font-size:10px;letter-spacing:2px;color:{FG_MUTED};font-weight:800;}}
        QLabel#topUser{{color:{FG};font-size:12px;font-weight:800;}}
        QStackedWidget#pageStack{{background:transparent;}}
        QPushButton#navButton{{background:transparent;color:{MILK};border:1px solid transparent;border-radius:15px;text-align:left;padding:10px 10px;font-size:13px;font-weight:700;}}
        QPushButton#navButton:hover{{background:#24665A;border:1px solid {GOLD};}}
        QPushButton#navButton[active="true"]{{background:{GOLD};color:#191A1D;border:1px solid #E3C98F;border-radius:15px;font-weight:900;}}
        QLabel#navIcon{{background:transparent;border:0;min-width:34px;max-width:34px;min-height:34px;max-height:34px;qproperty-alignment:AlignCenter;}}
        QLabel#pageTitle{{font-size:29px;font-weight:900;color:{FG};}}
        QLabel#subtitle{{font-size:13px;color:{MUTED};}}
        QFrame#card{{background:{PANEL};border:1px solid {BORDER};border-top:2px solid {GOLD};border-radius:18px;}}
        QLabel#cardLabel{{color:{FG_MUTED};font-size:11px;font-weight:900;}}
        QLabel#cardValue{{font-size:25px;font-weight:900;color:{FG};}}
        QLabel#sectionTitle{{font-size:19px;font-weight:900;color:{FG};}}
        QLabel#muted{{color:{MUTED};font-size:11px;}}
        QPushButton#primaryButton{{background:{DARK_BUTTON};color:{BUTTON_TEXT};border:1px solid #43B18E;border-radius:12px;padding:11px 16px;font-weight:900;min-height:22px;}}
        QPushButton#primaryButton:hover{{background:{EMERALD};border:1px solid {GOLD};}}
        QPushButton#goldButton{{background:{GOLD};color:#191A1D;border:1px solid #E5D1A4;border-radius:12px;padding:11px 16px;font-weight:900;min-height:22px;}}
        QPushButton#goldButton:hover{{background:#D6B979;}}
        QPushButton#dangerButton{{background:#572F35;color:#FFE5E5;border:1px solid #A85B65;border-radius:12px;padding:11px 16px;font-weight:900;min-height:22px;}}
        QPushButton#secondaryButton{{background:{DARK_BUTTON};color:{BUTTON_TEXT};border:1px solid {BORDER};border-radius:11px;padding:9px 13px;font-weight:800;}}
        QPushButton#secondaryButton:hover{{border:1px solid {GOLD};background:#34383E;}}
        QLineEdit,QComboBox,QDoubleSpinBox,QDateEdit{{background:{PANEL_ALT};border:1px solid {BORDER};border-radius:9px;padding:9px;color:{INPUT_TEXT};selection-background-color:{EMERALD};}}
        QLineEdit:focus,QComboBox:focus,QDoubleSpinBox:focus,QDateEdit:focus{{border:2px solid {GOLD};}}
        QComboBox QAbstractItemView{{background:{PANEL_ALT};color:{INPUT_TEXT};selection-background-color:{EMERALD};}}
        QTableWidget{{background:{PANEL};alternate-background-color:{PANEL_ALT};color:{FG};border:1px solid {BORDER};border-radius:12px;gridline-color:{BORDER};selection-background-color:{DEEP_GREEN};selection-color:#FFFFFF;}}
        QHeaderView::section{{background:{DEEP_GREEN};color:{MILK};padding:10px;border:0;border-bottom:1px solid {GOLD};font-weight:900;}}
        QProgressBar{{background:{BORDER};color:{FG};border:0;border-radius:6px;height:12px;text-align:center;}}
        QProgressBar::chunk{{background:{EMERALD};border-radius:6px;}}
        QTextEdit{{background:{PANEL_ALT};color:{INPUT_TEXT};border:1px solid {BORDER};border-radius:10px;padding:10px;}}
        QCalendarWidget QWidget{{background:{PANEL};color:{CALENDAR_TEXT};}}
        QCalendarWidget QToolButton{{background:{DEEP_GREEN};color:#FFFFFF;padding:7px;border-radius:6px;font-weight:800;}}
        QCalendarWidget QSpinBox{{background:{PANEL_ALT};color:{INPUT_TEXT};border:1px solid {BORDER};padding:4px;border-radius:5px;}}
        QCalendarWidget QAbstractItemView{{background:{PANEL};color:{CALENDAR_TEXT};selection-background-color:{EMERALD};selection-color:#FFFFFF;font-size:13px;}}
        QCalendarWidget QAbstractItemView:enabled{{color:{CALENDAR_TEXT};}}
        QCalendarWidget QAbstractItemView:disabled{{color:{BORDER};}}
        QScrollArea{{border:0;background:transparent;}}
        QScrollArea QWidget#pageContent{{background:transparent;}}
        QScrollBar:vertical{{background:{LILAC};width:13px;margin:2px;border-radius:6px;}}
        QScrollBar::handle:vertical{{background:{GOLD};min-height:36px;border-radius:6px;border:2px solid {PANEL};}}
        QScrollBar::handle:vertical:hover{{background:{EMERALD};}}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{{height:0;background:transparent;}}
        QScrollBar:horizontal{{background:{LILAC};height:12px;margin:2px;border-radius:6px;}}
        QScrollBar::handle:horizontal{{background:{GOLD};min-width:36px;border-radius:6px;border:2px solid {PANEL};}}
        QScrollBar::handle:horizontal:hover{{background:{EMERALD};}}
        QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{{width:0;background:transparent;}}
        QToolTip{{background:{DARK_BUTTON};color:#FFFFFF;border:1px solid {GOLD};padding:5px;}}
                QPushButton#envelopeAction{{background:#E7F1EB;color:#28634F;border:1px solid #C9DED1;border-radius:9px;padding:4px;}}
        QPushButton#envelopeAction:hover{{background:#D7E9DE;}}
        QPushButton#envelopeDelete{{background:#F8EEEE;color:#B85B62;border:1px solid #E8CBCD;border-radius:9px;padding:4px;}}
        QPushButton#envelopeDelete:hover{{background:#F1DCDD;}}
QPushButton#calendarAction{{background:#E7F1EC;color:#28634F;border:1px solid #C9DED1;border-radius:9px;padding:4px;}}
QPushButton#calendarAction:hover{{background:#D6E9DE;}}
QPushButton#calendarDelete{{background:#F8EEEE;color:#B85B62;border:1px solid #E8CBCD;border-radius:9px;padding:4px;}}
QPushButton#calendarDelete:hover{{background:#F1DCDD;}}
"""

    def page_base(self,title,sub):
        content=QWidget(); content.setObjectName("pageContent")
        l=QVBoxLayout(content); l.setContentsMargins(12,8,18,18); l.setSpacing(13)
        t=QLabel(title); t.setObjectName("pageTitle"); s=QLabel(sub); s.setObjectName("subtitle")
        l.addWidget(t); l.addWidget(s)
        scroll=QScrollArea(); scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setWidget(content)
        return scroll,l

    def make_sidebar(self):
        panel=QFrame(); panel.setObjectName("sidebar"); panel.setMinimumWidth(278); panel.setMaximumWidth(278); panel.setFixedWidth(278)
        main=QVBoxLayout(panel); main.setContentsMargins(13,16,13,13); main.setSpacing(8)
        brandrow=QHBoxLayout()
        logo=QLabel(); logo.setFixedSize(58,58)
        if LOGO_PATH.exists(): logo.setPixmap(QPixmap(str(LOGO_PATH)).scaled(58,58,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        brand=QLabel("Money Talks AI"); brand.setObjectName("brand"); brand.setWordWrap(True)
        brandrow.addWidget(logo); brandrow.addWidget(brand,1); main.addLayout(brandrow)
        sub=QLabel("PERSONAL FINANCE"); sub.setObjectName("brandSub"); main.addWidget(sub)
        user=QLabel(f"Пользователь: {self.user['name']}"); user.setObjectName("userTag"); main.addWidget(user)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:0;} QWidget{background:transparent;}")
        content=QWidget(); nav=QVBoxLayout(content); nav.setContentsMargins(0,8,0,8); nav.setSpacing(5)
        self.nav_buttons=[]
        items=[("home","Главная"),("transfer","Движение средств"),("wallet","Конверты и бюджеты"),
               ("goals","Финансовые цели"),("calendar","Календарь бюджета"),("analytics","Аналитика"),
               ("import","Импорт выписки"),("assistant","Ассистент Кэш"),("settings","Настройки")]
        nav_icon_dir = APP_DIR / "assets" / "navigation_icons"
        for icon_name,name in items:
            roww=QWidget(); row=QHBoxLayout(roww); row.setContentsMargins(0,0,0,0); row.setSpacing(8)
            icon=QLabel(); icon.setObjectName("navIcon"); icon.setAlignment(Qt.AlignCenter); icon.setFixedSize(34,34)
            icon_path = nav_icon_dir / f"{icon_name}.png"
            if icon_path.exists():
                icon.setPixmap(QPixmap(str(icon_path)).scaled(32,32,Qt.KeepAspectRatio,Qt.SmoothTransformation))
            btn=QPushButton(name); btn.setObjectName("navButton"); btn.setMinimumHeight(43); btn.setMinimumWidth(0); btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed); btn.setProperty("active",name=="Главная")
            btn.clicked.connect(lambda checked=False,n=name:self.open_page(n))
            row.addWidget(icon); row.addWidget(btn,1); nav.addWidget(roww); self.nav_buttons.append((name,btn))
        nav.addStretch(); scroll.setWidget(content); main.addWidget(scroll,1)
        if self.is_guest:
            create_account=QPushButton("＋  Создать аккаунт")
            create_account.setObjectName("primaryButton")
            create_account.setMinimumHeight(40)
            create_account.clicked.connect(self.create_account_from_guest)
            main.addWidget(create_account)
            logout=QPushButton("↪  Выйти из режима гостя")
        else:
            logout=QPushButton("↪  Выйти из аккаунта")
        logout.setObjectName("secondaryButton")
        logout.setMinimumHeight(40)
        logout.clicked.connect(self.logout)
        main.addWidget(logout)
        return panel

    def open_page(self,name):
        self.stack.setCurrentIndex(list(self.pages.keys()).index(name))
        self.setWindowTitle(f"Money Talks AI — {name}")
        for n,b in self.nav_buttons:
            b.setProperty("active",n==name); b.style().unpolish(b); b.style().polish(b)
        self.refresh()

    def create_account_from_guest(self):
        global CURRENCY_CODE
        auth = AuthStore()
        dialog = AuthWindow(auth)
        dialog.tabs.setCurrentIndex(1)
        if dialog.exec() != QDialog.Accepted or not dialog.user:
            return
        new_user = dialog.user
        new_user["is_guest"] = False
        new_user["currency"] = dialog.user.get("currency") or CURRENCY_CODE
        new_db_path = DATA_DIR / f"finance_{new_user['id']}.sqlite"
        try:
            # Preserve the guest's finance data when converting the guest session to an account.
            self.db.db.commit()
            if not new_db_path.exists():
                backup = sqlite3.connect(new_db_path)
                self.db.db.backup(backup)
                backup.close()
            self.db.db.close()
            self.user = new_user
            self.is_guest = False
            CURRENCY_CODE = new_user["currency"]
            self.db = FinanceDB(new_db_path)
            self.db.set_setting("currency", CURRENCY_CODE)
            self.top_user.setText(f"◉  {self.user['name']}")
            old_sidebar = self.sidebar
            new_sidebar = self.make_sidebar()
            self.centralWidget().layout().replaceWidget(old_sidebar, new_sidebar)
            old_sidebar.deleteLater()
            self.sidebar = new_sidebar
            QMessageBox.information(self, "Аккаунт создан", "Регистрация завершена. Ваши данные гостевого режима сохранены в новом аккаунте.")
            self.refresh()
        except Exception as e:
            QMessageBox.warning(self, "Не удалось создать аккаунт", f"Аккаунт создан, но перенести гостевые данные не удалось.\n{e}")

    def logout(self):
        if self.is_guest:
            answer = QMessageBox.question(
                self, "Выйти из гостевого режима",
                "Вы уверены, что хотите выйти из гостевого режима?",
                QMessageBox.Yes | QMessageBox.No
            )
            if answer != QMessageBox.Yes:
                return
        self.close()

    def card(self):
        c=QFrame(); c.setObjectName("card"); return c

    def stat(self,label,value,color):
        c=self.card(); l=QVBoxLayout(c); l.setContentsMargins(16,14,16,14)
        a=QLabel(label.upper()); a.setObjectName("cardLabel")
        v=QLabel(value); v.setObjectName("cardValue"); v.setStyleSheet(f"color:{color};")
        l.addWidget(a); l.addWidget(v); return c,v

    def make_home(self):
        p,l=self.page_base("Обзор финансов",f"Добро пожаловать, {self.user['name']}! Здесь видны ваши деньги, лимиты и движение бюджета.")
        actions=QHBoxLayout()
        for text,style,mode in [("＋ Добавить доход","primaryButton","income"),("− Записать расход","dangerButton","spend"),("⇄ Распределить по конвертам","goldButton","allocate")]:
            b=QPushButton(text); b.setObjectName(style); b.clicked.connect(lambda checked=False,m=mode:self.money_dialog(m)); actions.addWidget(b)
        actions.addStretch(); l.addLayout(actions)
        grid=QGridLayout(); self.homevals={}
        for i,(k,title,color) in enumerate([("available","Свободные средства",EMERALD),("reserved","В конвертах",NAVY),("spent","Потрачено",GOLD),("income","Доходы",BLUE)]):
            c,v=self.stat(title,"0 ₸",color); self.homevals[k]=v; grid.addWidget(c,0,i)
        l.addLayout(grid)
        safe=self.card(); sl=QHBoxLayout(safe); sl.setContentsMargins(18,15,18,15)
        sv=QVBoxLayout(); x=QLabel("SAFE TO SPEND"); x.setStyleSheet(f"font-weight:900;color:{EMERALD};letter-spacing:2px;")
        self.safeval=QLabel("0 ₸"); self.safeval.setStyleSheet(f"font-size:30px;font-weight:900;color:{NAVY};")
        hint=QLabel("Свободный остаток, которым можно распоряжаться без нарушения лимитов конвертов."); hint.setObjectName("muted")
        sv.addWidget(x); sv.addWidget(self.safeval); sv.addWidget(hint); sl.addLayout(sv,1)
        badge=QLabel("СОХРАНИТЬ"); badge.setAlignment(Qt.AlignCenter); badge.setFixedSize(112,56); badge.setStyleSheet(f"background:{GOLD};color:{DARK_BUTTON};font-size:12px;font-weight:900;border-radius:16px;"); sl.addWidget(badge)
        l.addWidget(safe)
        chartcard=self.card(); chartrow=QHBoxLayout(chartcard); chartrow.setContentsMargins(18,14,18,14); chartrow.setSpacing(18)
        self.homechart=DonutChart(); chartrow.addWidget(self.homechart,0)
        legendcol=QVBoxLayout(); charttitle=QLabel("Структура расходов"); charttitle.setObjectName("sectionTitle"); legendcol.addWidget(charttitle)
        chartnote=QLabel("Распределение фактических расходов по категориям"); chartnote.setObjectName("muted"); legendcol.addWidget(chartnote)
        self.homelegend=QVBoxLayout(); self.homelegend.setSpacing(7); legendcol.addLayout(self.homelegend); legendcol.addStretch()
        chartrow.addLayout(legendcol,1); l.addWidget(chartcard)
        h=QLabel("Мои конверты"); h.setObjectName("sectionTitle"); l.addWidget(h)
        self.homeenv=QGridLayout(); self.homeenv.setSpacing(10); l.addLayout(self.homeenv); l.addStretch()
        return p

    def make_history(self):
        p,l=self.page_base("Движение средств","Полная история поступлений, распределений и расходов.")
        self.table=QTableWidget(0,5); self.table.setHorizontalHeaderLabels(["Тип операции","Категория","Сумма","Комментарий","Дата"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.table.setAlternatingRowColors(True); self.table.setSelectionBehavior(QTableWidget.SelectRows); self.table.verticalHeader().setDefaultSectionSize(38); l.addWidget(self.table); return p

    def make_envelopes(self):
        p,l=self.page_base("Конверты и бюджеты","Настраивай категории под себя: название, цвет и иконку можно изменить в любой момент.")
        row=QHBoxLayout()
        for text,style,mode in [("＋ Новый конверт","primaryButton","new"),("Пополнить","goldButton","allocate"),("− Списать","dangerButton","spend")]:
            b=QPushButton(text); b.setObjectName(style); b.clicked.connect(lambda checked=False,m=mode:self.money_dialog(m)); row.addWidget(b)
        row.addStretch(); l.addLayout(row)
        tip=QLabel("Нажми ✎ на карточке, чтобы изменить конверт, или ×, чтобы удалить его. Остаток удаляемого конверта вернётся в свободные средства.")
        tip.setWordWrap(True); tip.setObjectName("muted"); l.addWidget(tip)
        self.envlayout=QGridLayout(); self.envlayout.setHorizontalSpacing(12); self.envlayout.setVerticalSpacing(12); l.addLayout(self.envlayout); l.addStretch(); return p

    def make_goals(self):
        p,l=self.page_base("Финансовые цели","Создавайте цели и следите за накоплениями.")
        b=QPushButton("＋ Создать цель"); b.setObjectName("goldButton"); b.clicked.connect(lambda:self.money_dialog("goal")); l.addWidget(b,0,Qt.AlignLeft)
        self.goallayout=QVBoxLayout(); l.addLayout(self.goallayout); l.addStretch(); return p

    def make_calendar(self):
        p,l=self.page_base("Календарь бюджета","Зарплата, платежи и личные заметки. Дни с событиями отмечаются цветом.")
        row=QHBoxLayout(); row.setSpacing(14); self.calendar_row=row
        self.cal=QCalendarWidget(); self.cal.setGridVisible(True); self.cal.setMinimumHeight(390); self.cal.setMinimumWidth(330)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.cal.selectionChanged.connect(self.update_calendar); self.cal.currentPageChanged.connect(lambda *_:self.update_calendar())
        self.cal.setStyleSheet(f"QCalendarWidget QWidget{{background:{PANEL};color:{CALENDAR_TEXT};}} QCalendarWidget QToolButton{{background:{DARK_BUTTON};color:white;border-radius:7px;padding:7px;font-weight:800;}} QCalendarWidget QSpinBox{{background:{PANEL_ALT};color:{INPUT_TEXT};}} QCalendarWidget QAbstractItemView{{background:{PANEL};color:{CALENDAR_TEXT};selection-background-color:{BLUE};selection-color:white;gridline-color:{BORDER};font-size:15px;font-weight:700;}}")
        row.addWidget(self.cal,3)
        c=self.card(); cl=QVBoxLayout(c); cl.setContentsMargins(16,16,16,16); cl.setSpacing(10)
        self.caldate=QLabel(); self.caldate.setStyleSheet("font-size:20px;font-weight:900;")
        self.calspent=QLabel(); self.callimit=QLabel(); self.calremain=QLabel()
        for w in [self.caldate,self.calspent,self.callimit,self.calremain]: cl.addWidget(w)
        legend=QLabel("🟢 Зарплата   🔴 Платёж   🟡 Заметка / напоминание\nУведомления показываются, пока Money Talks AI запущено (можно свернуть в трей).")
        legend.setWordWrap(True); legend.setObjectName("muted"); cl.addWidget(legend)
        add=QPushButton("＋ Добавить заметку / напоминание"); add.setObjectName("primaryButton"); add.clicked.connect(self.add_calendar_event_dialog); cl.addWidget(add)
        self.event_list=QVBoxLayout(); self.event_list.setSpacing(8); cl.addLayout(self.event_list); cl.addStretch()
        row.addWidget(c,2); l.addLayout(row); self.update_calendar(); return p

    def add_calendar_event_dialog(self,event=None):
        d=QDialog(self); d.setWindowTitle("Изменить событие" if event else "Новое событие календаря"); d.setMinimumWidth(430); d.setStyleSheet(f"QDialog{{background:{MILK};}} QLabel{{color:{FG};}}")
        form=QFormLayout(); title=QLineEdit(event[1] if event else ""); title.setPlaceholderText("Например: зарплата или оплата аренды")
        kind=QComboBox(); kind.addItems(["Зарплата","Списание / платёж","Напоминание","Личная заметка"])
        if event: kind.setCurrentText(event[2])
        when=QDateTimeEdit(); when.setCalendarPopup(True); when.setDisplayFormat("dd.MM.yyyy HH:mm")
        when.setDateTime(QDateTime.fromString(event[4],"yyyy-MM-dd HH:mm:ss") if event else QDateTime(self.cal.selectedDate(),QTime(9,0)))
        amount=QDoubleSpinBox(); amount.setRange(0,999999999); amount.setDecimals(2); amount.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); amount.setValue(float(event[3]) if event else 0)
        note=QLineEdit(event[5] if event else ""); note.setPlaceholderText("Комментарий (необязательно)")
        form.addRow("Название:",title); form.addRow("Тип события:",kind); form.addRow("Дата и время:",when); form.addRow("Сумма:",amount); form.addRow("Заметка:",note)
        layout=QVBoxLayout(d); layout.addLayout(form); buttons=QHBoxLayout(); save=QPushButton("Сохранить"); save.setObjectName("primaryButton"); cancel=QPushButton("Отмена"); cancel.clicked.connect(d.reject); save.clicked.connect(d.accept); buttons.addWidget(cancel); buttons.addWidget(save); layout.addLayout(buttons)
        if d.exec()!=QDialog.Accepted:return
        if not title.text().strip(): QMessageBox.warning(self,"Нужно название","Введите название события."); return
        stamp=when.dateTime().toString("yyyy-MM-dd HH:mm:ss")
        if event: self.db.update_calendar_event(event[0],title.text().strip(),kind.currentText(),amount.value(),stamp,note.text().strip())
        else: self.db.add_calendar_event(title.text().strip(),kind.currentText(),amount.value(),stamp,note.text().strip())
        self.update_calendar(); QMessageBox.information(self,"Сохранено","Изменения сохранены. Напоминание появится в назначенное время, пока приложение запущено.")

    def delete_calendar_event(self,event_id):
        answer=QMessageBox.question(self,"Удалить событие?","Удалить эту заметку или напоминание?",QMessageBox.Yes|QMessageBox.No)
        if answer==QMessageBox.Yes:
            self.db.delete_calendar_event(event_id); self.update_calendar()

    def check_calendar_reminders(self):
        now=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for event in self.db.due_events(now):
            eid,title,kind,amount,event_at,note=event
            message=f"{kind}: {title}" + (f" — {money(amount)}" if amount else "")
            if note: message += "\n"+note
            if QSystemTrayIcon.isSystemTrayAvailable(): self.tray.showMessage("Money Talks AI",message,QSystemTrayIcon.Information,10000)
            else: QMessageBox.information(self,"Напоминание Money Talks AI",message)
            self.db.mark_event_notified(eid)
            if hasattr(self,"cal"): self.update_calendar()

    def make_analytics(self):
        p,l=self.page_base("Аналитика","Расходы по категориям на основе внесённых и импортированных операций.")
        self.analytics=QVBoxLayout(); l.addLayout(self.analytics); l.addStretch(); return p

    def make_questionnaire(self):
        p,l=self.page_base("Блиц-анкета","Ответьте на короткие вопросы. Кэш рассчитает ориентировочный бюджет и предложит конверты.")
        form=self.card(); f=QFormLayout(form); f.setContentsMargins(18,18,18,18)
        self.salary=QDoubleSpinBox(); self.salary.setRange(0,100000000); self.salary.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); self.salary.setValue(float(self.db.profile("salary","250000")))
        self.housing=QComboBox(); self.housing.addItems(["Собственное жильё","Арендую жильё","Живу с родителями / бесплатно"])
        self.housing.setCurrentText(self.db.profile("housing","Собственное жильё"))
        self.rent=QDoubleSpinBox(); self.rent.setRange(0,10000000); self.rent.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.utilities=QDoubleSpinBox(); self.utilities.setRange(0,10000000); self.utilities.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.groceries=QDoubleSpinBox(); self.groceries.setRange(0,10000000); self.groceries.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.cafes=QDoubleSpinBox(); self.cafes.setRange(0,10000000); self.cafes.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.transport=QDoubleSpinBox(); self.transport.setRange(0,10000000); self.transport.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.shopping=QDoubleSpinBox(); self.shopping.setRange(0,10000000); self.shopping.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.subscriptions=QDoubleSpinBox(); self.subscriptions.setRange(0,10000000); self.subscriptions.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.debts=QDoubleSpinBox(); self.debts.setRange(0,10000000); self.debts.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        self.savings=QDoubleSpinBox(); self.savings.setRange(0,10000000); self.savings.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}")
        saved_values = [
            (self.rent, "Жильё"), (self.utilities, "Коммунальные услуги"),
            (self.groceries, "Продукты"), (self.cafes, "Кафе и развлечения"),
            (self.transport, "Транспорт"), (self.shopping, "Покупки"),
            (self.subscriptions, "Подписки и связь"), (self.debts, "Кредиты и долги")
        ]
        for widget, key in saved_values:
            widget.setValue(float(self.db.profile("quiz_" + key, "0") or 0))
        self.savings.setValue(float(self.db.profile("savings_goal", "0") or 0))
        f.addRow("Средний доход в месяц:",self.salary); f.addRow("Жилищная ситуация:",self.housing)
        f.addRow("Аренда жилья в месяц:",self.rent); f.addRow("Коммунальные услуги:",self.utilities)
        f.addRow("Продукты и бытовые товары:",self.groceries); f.addRow("Кафе, рестораны, доставка:",self.cafes)
        f.addRow("Транспорт:",self.transport); f.addRow("Покупки и одежда:",self.shopping)
        f.addRow("Подписки и связь:",self.subscriptions); f.addRow("Кредиты и долги:",self.debts)
        f.addRow("Желаемое накопление в месяц:",self.savings)
        l.addWidget(form)
        b=QPushButton("Рассчитать мой бюджет"); b.setObjectName("primaryButton"); b.clicked.connect(self.calculate_questionnaire); l.addWidget(b,0,Qt.AlignLeft)
        self.quiz_result=QTextEdit(); self.quiz_result.setReadOnly(True); self.quiz_result.setMinimumHeight(150); l.addWidget(self.quiz_result)
        return p

    def make_import(self):
        p,l=self.page_base("Импорт банковской выписки","Загрузите CSV, Excel или текстовую PDF-выписку. MTA определит тип операции и предложит категорию перед импортом.")
        c=self.card(); cl=QVBoxLayout(c); cl.setContentsMargins(18,18,18,18)
        info=QLabel("Поддерживаются CSV, XLSX и PDF. Для PDF используется извлечение текста; для сканов предусмотрен OCR (нужно отдельно установить Tesseract). Перед импортом проверьте распознанные операции в таблице. Отрицательная сумма считается расходом, положительная — поступлением.")
        info.setWordWrap(True); cl.addWidget(info)
        row=QHBoxLayout(); self.import_path=QLineEdit(); self.import_path.setReadOnly(True); self.import_path.setPlaceholderText("Файл не выбран")
        browse=QPushButton("Выбрать выписку"); browse.setObjectName("secondaryButton"); browse.clicked.connect(self.choose_statement)
        row.addWidget(self.import_path,1); row.addWidget(browse); cl.addLayout(row)
        self.import_table=QTableWidget(0,5); self.import_table.setHorizontalHeaderLabels(["Дата","Описание операции","Сумма","Тип","Категория"])
        self.import_table.setMinimumHeight(260); self.import_table.setAlternatingRowColors(True)
        self.import_table.setWordWrap(True); self.import_table.verticalHeader().setDefaultSectionSize(42)
        self.import_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        for col in (0,2,3,4): self.import_table.horizontalHeader().setSectionResizeMode(col,QHeaderView.ResizeToContents)
        cl.addWidget(self.import_table)
        actions=QHBoxLayout(); self.import_btn=QPushButton("Импортировать выбранные операции"); self.import_btn.setObjectName("primaryButton"); self.import_btn.setEnabled(False); self.import_btn.clicked.connect(self.commit_import)
        actions.addWidget(self.import_btn); actions.addStretch(); cl.addLayout(actions)
        l.addWidget(c); l.addStretch(); self.pending_import=[]; return p

    def make_cash(self):
        page, outer = self.page_base("Ассистент Кэш", "Общайся с Кэшем и возвращайся к любому прошлому диалогу.")
        shell=QFrame(); shell.setObjectName("card")
        root=QHBoxLayout(shell); root.setContentsMargins(12,12,12,12); root.setSpacing(12)
        history=QFrame(); history.setMinimumWidth(205); history.setMaximumWidth(245)
        history.setStyleSheet(f"QFrame{{background:{PANEL_ALT};border:1px solid {BORDER};border-radius:14px;}}")
        hl=QVBoxLayout(history); hl.setContentsMargins(10,12,10,12); hl.setSpacing(8)
        label=QLabel("История чатов"); label.setStyleSheet(f"font-size:16px;font-weight:800;color:{NAVY};"); hl.addWidget(label)
        self.new_chat_button=QPushButton("＋  Новый диалог"); self.new_chat_button.setObjectName("primaryButton")
        self.new_chat_button.clicked.connect(self.new_cash_chat); hl.addWidget(self.new_chat_button)
        self.chat_history_scroll=QScrollArea(); self.chat_history_scroll.setWidgetResizable(True); self.chat_history_scroll.setFrameShape(QFrame.NoFrame)
        self.chat_history_content=QWidget(); self.chat_history_layout=QVBoxLayout(self.chat_history_content)
        self.chat_history_layout.setContentsMargins(0,0,0,0); self.chat_history_layout.setSpacing(5)
        self.chat_history_scroll.setWidget(self.chat_history_content); hl.addWidget(self.chat_history_scroll,1); root.addWidget(history)
        panel=QFrame(); panel.setStyleSheet(f"QFrame{{background:{PANEL};border:1px solid {BORDER};border-radius:14px;}}")
        cl=QVBoxLayout(panel); cl.setContentsMargins(18,16,18,14); cl.setSpacing(10)
        head=QHBoxLayout(); titles=QVBoxLayout()
        title=QLabel("Кэш"); title.setStyleSheet(f"font-size:25px;font-weight:900;color:{NAVY};")
        subtitle=QLabel("Личный помощник • финансы и любые вопросы"); subtitle.setStyleSheet(f"color:{MUTED};font-size:12px;")
        titles.addWidget(title); titles.addWidget(subtitle); head.addLayout(titles,1)
        self.cash_status=QLabel("● Готов к общению"); self.cash_status.setStyleSheet(f"color:{EMERALD};font-weight:700;")
        head.addWidget(self.cash_status,0,Qt.AlignRight|Qt.AlignVCenter); cl.addLayout(head)
        self.cash_scroll=QScrollArea(); self.cash_scroll.setWidgetResizable(True); self.cash_scroll.setFrameShape(QFrame.NoFrame)
        self.cash_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cash_messages_widget=QWidget(); self.cash_messages_layout=QVBoxLayout(self.cash_messages_widget)
        self.cash_messages_layout.setContentsMargins(8,8,8,8); self.cash_messages_layout.setSpacing(12)
        self.cash_scroll.setWidget(self.cash_messages_widget); cl.addWidget(self.cash_scroll,1)
        row=QHBoxLayout(); self.cashinput=QLineEdit(); self.cashinput.setMinimumHeight(46)
        self.cashinput.setPlaceholderText("Напиши Кэшу сообщение…"); self.cashinput.returnPressed.connect(self.ask_cash)
        self.cash_send_button=QPushButton("Отправить  ➤"); self.cash_send_button.setObjectName("primaryButton")
        self.cash_send_button.setMinimumHeight(46); self.cash_send_button.clicked.connect(self.ask_cash)
        row.addWidget(self.cashinput,1); row.addWidget(self.cash_send_button); cl.addLayout(row)
        hint=QLabel("Финансовые ответы используют данные твоего локального профиля. Обычные вопросы обрабатывает Gemini.")
        hint.setWordWrap(True); hint.setStyleSheet(f"color:{MUTED};font-size:10px;"); cl.addWidget(hint)
        root.addWidget(panel,1); outer.addWidget(shell,1)
        self.cash_chat_id=None; self.cash_worker=None
        self.refresh_cash_history()
        chats=self.db.chat_list()
        if chats: self.open_cash_chat(chats[0][0])
        else: self.new_cash_chat()
        return page

    def make_settings(self):
        p,l=self.page_base("Настройки","Персонализируйте Money Talks AI, настройте защиту бюджета и заполните финансовый профиль.")

        appearance=self.card(); af=QFormLayout(appearance); af.setContentsMargins(18,18,18,18); af.setSpacing(12)
        self.theme_choice=QComboBox(); self.theme_choice.addItems(["Светлая","Тёмная"])
        self.theme_choice.setCurrentText("Тёмная" if self.db.setting("theme")=="dark" else "Светлая")
        af.addRow("Оформление приложения:",self.theme_choice)
        self.currency_setting=QComboBox()
        self.currency_setting.addItem("Казахстанский тенге (₸)", "KZT")
        self.currency_setting.addItem("Доллар США ($)", "USD")
        self.currency_setting.addItem("Российский рубль (₽)", "RUB")
        self.currency_setting.setCurrentIndex(max(0,self.currency_setting.findData(self.db.setting("currency") or "KZT")))
        af.addRow("Валюта:", self.currency_setting)
        currency_btn=QPushButton("Сохранить валюту"); currency_btn.setObjectName("goldButton")
        currency_btn.clicked.connect(self.save_currency)
        af.addRow("", currency_btn)
        rate_info=QLabel(f"Курс обновляется автоматически при запуске. Последнее обновление: {currency_service.CURRENCY_RATE_DATE}.")
        rate_info.setObjectName("muted"); rate_info.setWordWrap(True)
        rate_source=QLabel('<a href="https://www.exchangerate-api.com">Источник курсов валют: ExchangeRate-API</a>')
        rate_source.setOpenExternalLinks(True); rate_source.setObjectName("muted")
        af.addRow("", rate_info); af.addRow("", rate_source)
        theme_btn=QPushButton("Применить тему"); theme_btn.setObjectName("primaryButton"); theme_btn.clicked.connect(self.save_theme)
        af.addRow("",theme_btn); l.addWidget(appearance)

        limits=self.card(); f=QFormLayout(limits); f.setContentsMargins(18,18,18,18); f.setSpacing(12)
        self.weekday=QDoubleSpinBox(); self.weekday.setRange(0,100000000); self.weekday.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); self.weekday.setValue(convert_from_kzt(float(self.db.setting("weekday_limit"))))
        self.weekend=QDoubleSpinBox(); self.weekend.setRange(0,100000000); self.weekend.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); self.weekend.setValue(convert_from_kzt(float(self.db.setting("weekend_limit"))))
        f.addRow("Лимит на будний день:",self.weekday); f.addRow("Лимит на субботу и воскресенье:",self.weekend); l.addWidget(limits)
        row=QHBoxLayout()
        for text,style,fn in [("Сохранить лимиты","primaryButton",self.save_limits),("Установить / изменить PIN","goldButton",self.set_pin),("Удалить PIN","secondaryButton",self.remove_pin),("Изменить пароль","secondaryButton",self.change_password),("Настроить почту","secondaryButton",self.configure_email),("Ключ API Gemini","goldButton",self.configure_gemini_api)]:
            b=QPushButton(text); b.setObjectName(style); b.clicked.connect(fn); row.addWidget(b)
        row.addStretch(); l.addLayout(row)
        manage_env=QPushButton("Настроить конверты и бюджеты"); manage_env.setObjectName("secondaryButton")
        manage_env.clicked.connect(lambda:self.open_page("Конверты и бюджеты")); l.addWidget(manage_env,0,Qt.AlignLeft)
        note=QLabel("Защита бюджета: при превышении дневного лимита Кэш запросит PIN. Даже после подтверждения нельзя списать больше остатка выбранного конверта.")
        note.setWordWrap(True); note.setStyleSheet(f"background:{LILAC};color:{NAVY};padding:14px;border-radius:12px;"); l.addWidget(note)

        qtitle=QLabel("Блиц-анкета Кэша"); qtitle.setObjectName("sectionTitle"); l.addWidget(qtitle)
        qhint=QLabel("Заполните примерные ежемесячные суммы. Ответы сохраняются в вашем профиле и используются для персональных рекомендаций.")
        qhint.setWordWrap(True); qhint.setObjectName("muted"); l.addWidget(qhint)
        form=self.card(); qf=QFormLayout(form); qf.setContentsMargins(18,18,18,18); qf.setSpacing(10)
        def spin(key, default=0):
            w=QDoubleSpinBox(); w.setRange(0,100000000); w.setDecimals(0); w.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))}"); w.setGroupSeparatorShown(True)
            w.setValue(float(self.db.profile("quiz_"+key,str(default)))); return w
        self.salary=spin("salary",float(self.db.profile("salary","250000")))
        self.housing=QComboBox(); self.housing.addItems(["Собственное жильё","Арендую жильё","Живу с родителями / бесплатно"])
        self.housing.setCurrentText(self.db.profile("housing","Собственное жильё"))
        self.rent=spin("Жильё"); self.utilities=spin("Коммунальные услуги"); self.groceries=spin("Продукты")
        self.cafes=spin("Кафе и развлечения"); self.transport=spin("Транспорт"); self.shopping=spin("Покупки")
        self.subscriptions=spin("Подписки и связь"); self.debts=spin("Кредиты и долги"); self.savings=spin("savings_goal")
        qf.addRow("Средний доход в месяц:",self.salary); qf.addRow("Жилищная ситуация:",self.housing)
        qf.addRow("Аренда жилья:",self.rent); qf.addRow("Коммунальные услуги:",self.utilities)
        qf.addRow("Продукты и бытовые товары:",self.groceries); qf.addRow("Кафе, рестораны, доставка:",self.cafes)
        qf.addRow("Транспорт:",self.transport); qf.addRow("Покупки и одежда:",self.shopping)
        qf.addRow("Подписки и связь:",self.subscriptions); qf.addRow("Кредиты и долги:",self.debts)
        qf.addRow("Желаемое накопление:",self.savings); l.addWidget(form)
        calc=QPushButton("Сохранить ответы и рассчитать мой бюджет"); calc.setObjectName("primaryButton"); calc.clicked.connect(self.calculate_questionnaire); l.addWidget(calc,0,Qt.AlignLeft)
        self.quiz_result=QTextEdit(); self.quiz_result.setReadOnly(True); self.quiz_result.setMinimumHeight(170)
        self.quiz_result.setPlaceholderText("Здесь появится персональный финансовый план Кэша.")
        saved_result=self.db.profile("quiz_result","")
        if saved_result:self.quiz_result.setPlainText(saved_result)
        l.addWidget(self.quiz_result)
        l.addStretch(); return p

    def configure_gemini_api(self):
        d=QDialog(self); d.setWindowTitle("Ключ API Gemini"); d.setMinimumWidth(500)
        d.setStyleSheet(f"QDialog{{background:{MILK};}} QLabel{{color:{FG};}}")
        layout=QVBoxLayout(d); layout.setSpacing(12)
        title=QLabel("Подключение Gemini для помощника Кэша")
        title.setStyleSheet("font-size:18px;font-weight:800;")
        hint=QLabel("Вставьте API-ключ из Google AI Studio. Ключ сохранится локально в .env и не будет показываться полностью.")
        hint.setWordWrap(True)
        key=QLineEdit(os.getenv("GEMINI_API_KEY","")); key.setPlaceholderText("Вставьте Gemini API Key"); key.setEchoMode(QLineEdit.Password)
        show=QCheckBox("Показать ключ")
        show.toggled.connect(lambda checked:key.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password))
        model=QLineEdit(os.getenv("GEMINI_MODEL","gemini-2.5-flash"))
        status=QLabel("Ключ не проверен.")
        status.setWordWrap(True)
        layout.addWidget(title); layout.addWidget(hint); layout.addWidget(QLabel("Gemini API Key:")); layout.addWidget(key)
        layout.addWidget(show); layout.addWidget(QLabel("Модель:")); layout.addWidget(model); layout.addWidget(status)
        buttons=QHBoxLayout()
        check=QPushButton("Проверить подключение"); check.setObjectName("secondaryButton")
        save=QPushButton("СОХРАНИТЬ"); save.setObjectName("primaryButton")
        cancel=QPushButton("Отмена")
        buttons.addWidget(check); buttons.addWidget(save); buttons.addWidget(cancel); layout.addLayout(buttons)
        def write_key():
            value=key.text().strip()
            if not value: raise ValueError("Вставьте API-ключ Gemini.")
            env_path=APP_DIR/".env"; lines=[]
            if env_path.exists():
                lines=[x for x in env_path.read_text(encoding="utf-8").splitlines()
                       if not x.strip().startswith("GEMINI_API_KEY=") and not x.strip().startswith("GEMINI_MODEL=")]
            lines.extend(["GEMINI_API_KEY="+value,"GEMINI_MODEL="+(model.text().strip() or "gemini-2.5-flash")])
            env_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
            os.environ["GEMINI_API_KEY"]=value
            os.environ["GEMINI_MODEL"]=model.text().strip() or "gemini-2.5-flash"
        def do_check():
            try:
                write_key()
                from ai_assistant import GeminiAssistant
                answer=GeminiAssistant().ask("Ответь одним словом: подключение работает?")
                status.setText("Подключено: Gemini ответил. "+answer[:120])
            except Exception as e:
                status.setText("Не удалось подключиться: "+str(e))
        def do_save():
            try:
                write_key()
                status.setText("Ключ сохранён локально. Нажмите «Проверить подключение» для проверки.")
                QMessageBox.information(d,"Gemini","API-ключ сохранён.")
            except Exception as e:
                QMessageBox.warning(d,"Ошибка",str(e))
        check.clicked.connect(do_check); save.clicked.connect(do_save); cancel.clicked.connect(d.reject)
        d.exec()

    def configure_email(self):
        d=QDialog(self); d.setWindowTitle("Настройка отправки писем"); d.setMinimumWidth(480)
        d.setStyleSheet(f"QDialog{{background:{MILK};}} QLabel{{color:{FG};}}")
        form=QFormLayout(); host=QLineEdit(os.getenv("SMTP_HOST","smtp.gmail.com")); port=QLineEdit(os.getenv("SMTP_PORT","587"))
        user=QLineEdit(os.getenv("SMTP_USER","")); password=QLineEdit(os.getenv("SMTP_PASSWORD","")); password.setEchoMode(QLineEdit.Password)
        sender=QLineEdit(os.getenv("SMTP_FROM",os.getenv("SMTP_USER","")))
        ssl_box=QComboBox(); ssl_box.addItems(["STARTTLS (обычно порт 587)","SSL (обычно порт 465)"])
        ssl_box.setCurrentIndex(1 if os.getenv("SMTP_USE_SSL","0")=="1" else 0)
        form.addRow("SMTP-сервер:",host); form.addRow("Порт:",port); form.addRow("Почта отправителя:",user)
        form.addRow("Пароль приложения:",password); form.addRow("Адрес отправителя:",sender); form.addRow("Защищённое соединение:",ssl_box)
        hint=QLabel("Для Gmail включите двухэтапную проверку и создайте пароль приложения. Обычный пароль от почты не используйте. Данные сохраняются локально в .env рядом с main.py.")
        hint.setWordWrap(True)
        layout=QVBoxLayout(d); layout.addLayout(form); layout.addWidget(hint)
        buttons=QHBoxLayout(); save=QPushButton("Сохранить и проверить письмом"); save.setObjectName("primaryButton"); cancel=QPushButton("Отмена"); cancel.clicked.connect(d.reject); save.clicked.connect(d.accept); buttons.addWidget(cancel); buttons.addWidget(save); layout.addLayout(buttons)
        if d.exec()!=QDialog.Accepted:return
        try:
            if not all(x.text().strip() for x in [host,port,user,password,sender]): raise ValueError("Заполните все поля SMTP.")
            port_value=int(port.text().strip())
            if not 1<=port_value<=65535: raise ValueError("Порт должен быть от 1 до 65535.")
            values={"SMTP_HOST":host.text().strip(),"SMTP_PORT":str(port_value),"SMTP_USER":user.text().strip(),
                    "SMTP_PASSWORD":password.text().strip().replace(" ",""),"SMTP_FROM":sender.text().strip(),
                    "SMTP_USE_SSL":"1" if ssl_box.currentIndex()==1 else "0"}
            env_path=APP_DIR/".env"
            existing={}
            if env_path.exists():
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        k,v=line.split("=",1); existing[k.strip()]=v.strip()
            existing.update(values)
            env_path.write_text("# Локальные настройки почты Money Talks AI\n"+"\n".join(f"{k}={v}" for k,v in existing.items())+"\n",encoding="utf-8")
            os.environ.update(values)
            auth=AuthStore()
            sent=auth.send_welcome_email(self.user["email"],self.user["name"])
            if sent: QMessageBox.information(self,"Почта подключена","Тестовое письмо действительно отправлено на "+self.user["email"]+". Проверьте входящие и папку «Спам».")
            else: QMessageBox.warning(self,"Не удалось проверить","Почтовый аккаунт не найден. Проверьте адрес текущего профиля.")
        except Exception as e:
            QMessageBox.warning(self,"Ошибка настройки почты","Не удалось отправить письмо. Проверьте SMTP-сервер, порт и пароль приложения.\n\n"+str(e))

    def save_currency(self):
        global CURRENCY_CODE
        code=self.currency_setting.currentData()
        if code not in CURRENCY_SYMBOLS:
            QMessageBox.warning(self,"Ошибка","Выберите одну из доступных валют.")
            return
        self.db.set_setting("currency",code)
        CURRENCY_CODE=code
        currency_service.set_currency_code(code)
        # Refresh editable limit fields using the same KZT base as stored values.
        if hasattr(self, "weekday"):
            self.weekday.setValue(convert_from_kzt(float(self.db.setting("weekday_limit")), code))
            self.weekend.setValue(convert_from_kzt(float(self.db.setting("weekend_limit")), code))
            suffix = f" {CURRENCY_SYMBOLS[code]}"
            self.weekday.setSuffix(suffix); self.weekend.setSuffix(suffix)
        self.refresh()
        QMessageBox.information(self,"Валюта сохранена",
            f"Суммы отображаются в выбранной валюте по курсу на {currency_service.CURRENCY_RATE_DATE}. "
            "Исторические значения в базе сохранены в тенге.")

    def save_theme(self):
        selected="dark" if self.theme_choice.currentText()=="Тёмная" else "light"
        current=self.db.setting("theme") or "light"
        self.db.set_setting("theme",selected)
        if selected==current:
            QMessageBox.information(self,"Оформление","Эта тема уже включена.")
            return
        # Rebuild the window so inline icon/card styles are also recolored consistently.
        replacement=MainWindow(self.user)
        APP_WINDOWS.append(replacement)
        replacement.show()
        self.reminder_timer.stop(); self.tray.hide()
        self._allow_close=True
        self.close()

    def money_dialog(self,mode,eid=None):
        d=MoneyDialog(self,mode,eid)
        if d.exec(): self.refresh()

    def check_limit(self,day,amount):
        dt=datetime.strptime(day,"%Y-%m-%d").date(); weekend=dt.weekday()>=5
        limit=float(self.db.setting("weekend_limit" if weekend else "weekday_limit"))
        spent=self.db.spent_on(day)
        if limit and spent+amount>limit:
            stored=self.db.setting("pin_hash")
            if not stored: raise ValueError(f"Превышение дневного лимита. Лимит: {money(limit)}, уже потрачено: {money(spent)}. Установите PIN в настройках, чтобы подтверждать такие операции.")
            pin,ok=QInputDialog.getText(self,"Подтверждение лимита","Дневной лимит будет превышен. Введите PIN:",QLineEdit.Password)
            if not ok: raise ValueError("Операция отменена.")
            salt,digest=stored.split(":")
            if password_hash(pin,salt)[1]!=digest: raise ValueError("Неверный PIN. Расход не записан.")

    def save_limits(self):
        self.db.set_setting("weekday_limit",convert_to_kzt(self.weekday.value())); self.db.set_setting("weekend_limit",convert_to_kzt(self.weekend.value()))
        QMessageBox.information(self,"Сохранено","Лимиты будней и выходных обновлены."); self.refresh()
    def set_pin(self):
        pin,ok=QInputDialog.getText(self,"Установить PIN","Введите 4–8 цифр:",QLineEdit.Password)
        if not ok:return
        if not pin.isdigit() or not 4<=len(pin)<=8: QMessageBox.warning(self,"Ошибка","PIN должен содержать 4–8 цифр."); return
        salt,digest=password_hash(pin); self.db.set_setting("pin_hash",salt+":"+digest)
        QMessageBox.information(self,"Готово","PIN установлен.")
    def remove_pin(self):
        self.db.set_setting("pin_hash",""); QMessageBox.information(self,"Готово","PIN удалён.")
    def change_password(self):
        old,ok=QInputDialog.getText(self,"Изменение пароля","Введите текущий пароль:",QLineEdit.Password)
        if not ok:return
        auth=AuthStore()
        try: auth.login(self.user["email"],old)
        except ValueError as e: QMessageBox.warning(self,"Ошибка",str(e)); return
        new,ok=QInputDialog.getText(self,"Новый пароль","Введите новый пароль (от 8 символов):",QLineEdit.Password)
        if not ok:return
        if len(new)<8: QMessageBox.warning(self,"Ошибка","Минимум 8 символов."); return
        salt,digest=password_hash(new)
        auth.db.execute("UPDATE users SET salt=?,password_hash=? WHERE id=?",(salt,digest,self.user["id"])); auth.db.commit()
        QMessageBox.information(self,"Готово","Пароль изменён.")

    def choose_statement(self):
        path,_=QFileDialog.getOpenFileName(self,"Выберите банковскую выписку","","Выписки (*.csv *.xlsx *.pdf)")
        if not path:return
        self.import_path.setText(path)
        try:
            rows=self.read_statement(path); self.pending_import=rows
            self.import_table.setRowCount(len(rows))
            for i,r in enumerate(rows):
                vals=[r["date"],r["description"],money(r["amount"]),r["kind"],r["category"]]
                for j,v in enumerate(vals): self.import_table.setItem(i,j,QTableWidgetItem(str(v)))
            self.import_btn.setEnabled(bool(rows))
        except Exception as e:
            self.pending_import=[]; self.import_table.setRowCount(0); self.import_btn.setEnabled(False)
            QMessageBox.warning(self,"Не удалось прочитать выписку",str(e))

    def read_statement(self,path):
        ext=Path(path).suffix.lower()
        data=[]
        if ext==".csv":
            last_error=None
            for encoding in ("utf-8-sig","cp1251","utf-16"):
                try:
                    with open(path,"r",encoding=encoding,newline="") as f:
                        sample=f.read(4096); f.seek(0)
                        try: dialect=csv.Sniffer().sniff(sample,delimiters=";,\t")
                        except csv.Error: dialect=csv.excel
                        data=list(csv.DictReader(f,dialect=dialect))
                    break
                except UnicodeError as error: last_error=error
            if not data and last_error: raise ValueError("Не удалось прочитать кодировку CSV. Сохраните выписку в UTF-8.")
        elif ext==".xlsx":
            try: import openpyxl
            except ImportError: raise ValueError("Для XLSX установите openpyxl: python -m pip install openpyxl")
            wb=openpyxl.load_workbook(path,data_only=True,read_only=True)
            ws=wb.active; iterator=ws.iter_rows(values_only=True)
            headers=next(iterator,None)
            if not headers: raise ValueError("В Excel-файле нет таблицы с операциями.")
            headers=[str(x or "").strip().lower() for x in headers]
            data=[dict(zip(headers,row)) for row in iterator if any(x is not None for x in row)]
            wb.close()
        elif ext==".pdf":
            lines=[]; table_rows=[]
            try:
                import fitz
                doc=fitz.open(path)
                for page in doc:
                    # Table extraction preserves columns in bank-generated PDF statements.
                    try:
                        finder=page.find_tables()
                        for table in finder.tables:
                            rows=table.extract()
                            if rows and len(rows)>1:
                                headers=[str(x or "").strip().lower() for x in rows[0]]
                                if any(any(token in h for token in ("дата","date")) for h in headers) and any(any(token in h for token in ("сумма","amount","оборот")) for h in headers):
                                    for row in rows[1:]:
                                        if any(x not in (None,"") for x in row):
                                            table_rows.append(dict(zip(headers,row)))
                    except Exception:
                        pass
                    lines.extend((page.get_text("text",sort=True) or "").splitlines())
                doc.close()
            except ImportError:
                try:
                    from pypdf import PdfReader
                    reader=PdfReader(path)
                    for page in reader.pages: lines.extend((page.extract_text() or "").splitlines())
                except ImportError:
                    raise ValueError("Для PDF установите PyMuPDF: python -m pip install pymupdf")
            # Use extracted tables only when their header row actually contains date and amount columns.
            # Some bank PDFs contain decorative/account-summary tables before the transaction table.
            valid_table_rows=[]
            for table_row in table_rows:
                keys=[str(k).strip().lower() for k in table_row.keys()]
                has_date=any(any(token in key for token in ("дата","date","время операции")) for key in keys)
                has_amount=any(any(token in key for token in ("сумма","amount","оборот","сум.операции")) for key in keys)
                if has_date and has_amount:
                    valid_table_rows.append(table_row)
            data=valid_table_rows
            if not data:
                date_re=re.compile(r"(?<!\d)(\d{2}[./-]\d{2}[./-](?:\d{2}|\d{4})|\d{4}-\d{2}-\d{2})(?!\d)")
                amount_re=re.compile(r"(?<![\w/])[-+]?\s*\d[\d\s\u00a0]*(?:[.,]\d{2})?\s*(?:₸|KZT|тг)(?!\w)|(?<![\w/])[-+]\s*\d[\d\s\u00a0]*(?:[.,]\d{2})?(?!\w)|(?<![\w/])[-+]?\s*\d[\d\s\u00a0]*[.,]\d{2}(?!\w)",re.I)
                seen=set()
                for original in lines:
                    line=" ".join(original.replace("\u00a0"," ").split())
                    if not line: continue
                    dm=date_re.search(line)
                    if not dm: continue
                    raw_date=dm.group(1); day=None
                    for fmt in ("%d.%m.%Y","%d/%m/%Y","%d-%m-%Y","%d.%m.%y","%d/%m/%y","%Y-%m-%d"):
                        try: day=datetime.strptime(raw_date,fmt).strftime("%Y-%m-%d"); break
                        except ValueError: pass
                    if not day: continue
                    tail=line[dm.end():]
                    matches=list(amount_re.finditer(tail))
                    if not matches: continue
                    # Ignore short account/card fragments and prefer the last monetary value.
                    amount_match=None
                    for candidate in reversed(matches):
                        token=candidate.group(0).replace("₸","").replace("тг","").replace("KZT","").replace(" ","").strip()
                        token=token.replace("−","-")
                        if token in ("","+","-"): continue
                        if token.count(",")==1 and token.count(".")==0: token=token.replace(",",".")
                        elif token.count(",")>0 and token.count(".")==1: token=token.replace(",","")
                        elif token.count(",")>1: token=token.replace(",","")
                        try:
                            val=float(token)
                            if abs(val)>=0.01:
                                amount_match=(candidate,val); break
                        except ValueError: continue
                    if not amount_match: continue
                    match,amount=amount_match
                    before=line[:dm.start()].strip(" -|;:")
                    between=tail[:match.start()].strip(" -|;:")
                    desc=(before+" "+between).strip()
                    desc=re.sub(r"\s+"," ",desc)
                    if len(desc)<2: desc="Операция из банковской выписки"
                    lower=(line+" "+desc).lower()
                    if amount>0 and any(word in lower for word in ("списание","покупка","оплата","расход","перевод на","оплачено")):
                        amount=-amount
                    elif amount<0 and any(word in lower for word in ("зачисление","поступление","зарплата","возврат")):
                        amount=abs(amount)
                    key=(day,round(amount,2),desc.lower())
                    if key in seen: continue
                    seen.add(key); data.append({"дата":day,"описание":desc,"сумма":amount})
            if not data:
                # OCR is attempted only for scanned PDFs with no extractable text.
                try:
                    import fitz,pytesseract,io
                    from PIL import Image
                    doc=fitz.open(path); ocr_lines=[]
                    for page in doc:
                        pix=page.get_pixmap(matrix=fitz.Matrix(2.5,2.5),alpha=False)
                        img=Image.open(io.BytesIO(pix.tobytes("png")))
                        ocr_lines.extend(pytesseract.image_to_string(img,lang="rus+eng").splitlines())
                    doc.close()
                    date_re=re.compile(r"(?<!\d)(\d{2}[./-]\d{2}[./-](?:\d{2}|\d{4})|\d{4}-\d{2}-\d{2})(?!\d)")
                    amount_re=re.compile(r"[-+]?\s*\d[\d\s\u00a0]*(?:[.,]\d{2})?\s*(?:₸|KZT|тг)",re.I)
                    for line in ocr_lines:
                        dm=date_re.search(line)
                        if not dm: continue
                        ams=list(amount_re.finditer(line[dm.end():]))
                        if not ams: continue
                        am=ams[-1]; raw=am.group(0).replace("₸","").replace("тг","").replace("KZT","").replace(" ","").replace(",",".")
                        try: amount=float(raw)
                        except ValueError: continue
                        day=None
                        for fmt in ("%d.%m.%Y","%d/%m/%Y","%d-%m-%Y","%d.%m.%y","%Y-%m-%d"):
                            try: day=datetime.strptime(dm.group(1),fmt).strftime("%Y-%m-%d"); break
                            except ValueError: pass
                        if day and amount: data.append({"дата":day,"описание":line[:dm.start()].strip() or "Операция из PDF (OCR)","сумма":amount})
                except Exception as error:
                    raise ValueError("PDF не содержит читаемого текста. Для сканированной выписки установите Tesseract OCR и русский языковой пакет. Для обычного PDF сохраните выписку из банка с текстовым слоем.") from error
            if not data: raise ValueError("Не удалось найти операции в PDF. Нужен PDF с текстовым слоем или скан с установленным Tesseract OCR.")
        else:
            raise ValueError("Поддерживаются CSV, XLSX и PDF.")
        if not data: raise ValueError("В файле нет операций.")

        def normalized(raw):
            return {str(k).strip().lower():v for k,v in raw.items() if k is not None}
        result=[]; seen=set()
        for raw in data:
            d=normalized(raw)
            dateval=next((v for k,v in d.items() if any(x in k for x in ("дата","date","operation date"))),None)
            amountval=next((v for k,v in d.items() if any(x in k for x in ("сумма","amount","сум","оборот"))),None)
            desc=next((v for k,v in d.items() if any(x in k for x in ("описание","назначение","description","details","merchant","контрагент","операция"))),"Операция из выписки")
            typeval=next((str(v) for k,v in d.items() if any(x in k for x in ("тип","type","операция","вид")) and v not in (None,"")),"")
            if dateval is None or amountval is None: continue
            try:
                if isinstance(dateval,(datetime,date)): day=dateval.strftime("%Y-%m-%d")
                else:
                    textdate=str(dateval).strip(); day=None
                    for fmt in ("%d.%m.%Y","%Y-%m-%d","%d/%m/%Y","%d-%m-%Y","%d.%m.%y"):
                        try: day=datetime.strptime(textdate[:10],fmt).strftime("%Y-%m-%d"); break
                        except ValueError: pass
                    if day is None: continue
                if isinstance(amountval,(int,float)): amount=float(amountval)
                else:
                    amount_text=str(amountval).replace("\u00a0","").replace(" ","").replace("₸","").replace("тг","").replace("KZT","").replace("−","-").strip()
                    if amount_text.count(",")==1 and amount_text.count(".")==0: amount_text=amount_text.replace(",",".")
                    elif amount_text.count(",")>0 and amount_text.count(".")==1: amount_text=amount_text.replace(",","")
                    amount=float(amount_text)
                if amount==0: continue
            except (ValueError,TypeError): continue
            lowered=(typeval+" "+str(desc)).lower()
            if amount>0 and any(word in lowered for word in ("расход","списание","покупка","оплата")): amount=-amount
            elif amount<0 and any(word in lowered for word in ("доход","зачисление","поступление","зарплата")): amount=abs(amount)
            kind="Доход" if amount>0 else "Расход"
            category=self.guess_category(str(desc),kind)
            key=(day,kind,round(abs(amount),2),str(desc).strip().lower())
            if key in seen: continue
            seen.add(key)
            result.append({"date":day,"description":str(desc).strip() or "Операция из выписки","amount":abs(amount),"kind":kind,"category":category})
        if not result: raise ValueError("Не найдены строки с датой и суммой. Проверьте заголовки таблицы или формат PDF.")
        return result

    def guess_category(self,desc,kind):
        if kind=="Доход": return "Свободные средства"
        t=desc.lower()
        rules=[
            (["кафе","ресторан","кофе","coffee","бар","доставка еды","wolt","glovo"],"Кафе и развлечения"),
            (["супермаркет","магазин","продукт","магнум","small","гипер","food"],"Продукты"),
            (["коммун","электр","вода","газ","отоплен"],"Коммунальные услуги"),
            (["аренда","квартира","жиль"],"Жильё"),
            (["такси","яндекс","автобус","бензин","транспорт"],"Транспорт"),
            (["аптека","мед","клиника","здоров"],"Здоровье"),
            (["одежда","обувь","маркетплейс","wildberries","kaspi магазин"],"Покупки"),
            (["интернет","связь","подписк","netflix","spotify"],"Подписки и связь"),
            (["университет","курс","обучен","учебник"],"Образование"),
            (["отель","авиабилет","поездка","билет"],"Путешествия"),
            (["подарок","цветы"],"Подарки"),(["спортзал","фитнес","трениров"],"Спорт")]
        for words,cat in rules:
            if any(w in t for w in words): return cat
        return "Прочее"

    def commit_import(self):
        if not self.pending_import:return
        imported=0
        skipped=0
        for r in self.pending_import:
            raw_key="|".join([r["date"],r["kind"],r["category"],str(round(r["amount"],2)),r["description"].strip().lower()])
            key=hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
            exists=self.db.db.execute("SELECT 1 FROM transactions WHERE source_key=?",(key,)).fetchone()
            if exists: skipped+=1; continue
            if r["kind"]=="Доход":
                if self.db.add_income(r["amount"],"Импорт: "+r["description"],r["date"],key): imported+=1
            else:
                match=self.db.db.execute("SELECT id,balance FROM envelopes WHERE name=?",(r["category"],)).fetchone()
                if match and match[1]>=r["amount"]:
                    self.db.spend(match[0],r["amount"],"Импорт: "+r["description"],r["date"],key); imported+=1
                else:
                    self.db.add_transaction("Расход",r["category"],r["amount"],"Импорт выписки; требуется распределение по конверту",r["date"],key)
                    imported+=1
        QMessageBox.information(self,"Импорт завершён",f"Добавлено операций: {imported}. Пропущено повторов: {skipped}. Расходы, для которых не хватило денег в конверте, записаны в историю без изменения баланса конверта.")
        self.pending_import=[]; self.import_table.setRowCount(0); self.import_btn.setEnabled(False); self.refresh()

    def calculate_questionnaire(self):
        salary=self.salary.value()
        if salary<=0: QMessageBox.warning(self,"Нужен доход","Укажите примерный ежемесячный доход."); return
        values={"Жильё":self.rent.value(),"Коммунальные услуги":self.utilities.value(),"Продукты":self.groceries.value(),
                "Кафе и развлечения":self.cafes.value(),"Транспорт":self.transport.value(),"Покупки":self.shopping.value(),
                "Подписки и связь":self.subscriptions.value(),"Кредиты и долги":self.debts.value()}
        self.db.set_profile("salary",salary); self.db.set_profile("housing",self.housing.currentText())
        self.db.set_profile("quiz_salary",salary)
        for k,v in values.items(): self.db.set_profile("quiz_"+k,v)
        self.db.set_profile("savings_goal",self.savings.value())
        total=sum(values.values()); savings=self.savings.value(); remainder=salary-total-savings
        lines=[f"Доход: {money(salary)}",f"Указанные расходы: {money(total)}",f"План накоплений: {money(savings)}",f"Остаток после указанных расходов и накоплений: {money(remainder)}",""]
        if total>salary: lines.append("Внимание: расходы превышают доход. Сначала пересмотрите необязательные категории.")
        else:
            if self.cafes.value()>salary*.15: lines.append("Кафе и развлечения занимают более 15% дохода. Можно установить недельный лимит и сократить эту категорию.")
            if self.shopping.value()>salary*.15: lines.append("Покупки занимают заметную долю дохода. Попробуйте правило 24 часов перед необязательной покупкой.")
            if savings<salary*.1: lines.append("Накопления меньше 10% дохода. Если обязательные расходы позволяют, постепенно увеличьте резерв.")
            lines.append("Ориентир: сначала обязательные платежи, затем продукты и транспорт, далее накопления и лимиты на развлечения.")
        self.quiz_result.setPlainText("\\n".join(lines))
        self.db.set_profile("quiz_result", "\n".join(lines))
        # Questionnaire answers are stored in the existing profile table.
        # Do not change wallet/envelope balances: these are planned monthly amounts,
        # not real transactions.
        self.refresh_all()

    def clear_cash_messages(self):
        while self.cash_messages_layout.count():
            item=self.cash_messages_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()

    def add_cash_message(self, role, message):
        roww=QWidget(); row=QHBoxLayout(roww); row.setContentsMargins(0,0,0,0)
        bubble=QFrame(); bubble.setMaximumWidth(720); user=(role=="user")
        bubble.setStyleSheet(f"QFrame{{background:{LILAC if user else PANEL_ALT};border:1px solid {BORDER};border-radius:14px;}}")
        bl=QVBoxLayout(bubble); bl.setContentsMargins(14,10,14,10); bl.setSpacing(4)
        who=QLabel("Ты" if user else "Кэш"); who.setStyleSheet(f"font-size:11px;font-weight:800;color:{EMERALD if user else GOLD};border:0;")
        body=QLabel(str(message)); body.setTextFormat(Qt.PlainText); body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse); body.setStyleSheet(f"font-size:14px;color:{FG};border:0;")
        bl.addWidget(who); bl.addWidget(body)
        if user: row.addStretch(1); row.addWidget(bubble,0,Qt.AlignRight)
        else: row.addWidget(bubble,0,Qt.AlignLeft); row.addStretch(1)
        self.cash_messages_layout.addWidget(roww)
        QTimer.singleShot(60,lambda:self.cash_scroll.verticalScrollBar().setValue(self.cash_scroll.verticalScrollBar().maximum()))

    def refresh_cash_history(self):
        while self.chat_history_layout.count():
            item=self.chat_history_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        for cid,title,updated in self.db.chat_list():
            b=QPushButton(title or "Новый диалог"); b.setObjectName("secondaryButton"); b.setMinimumHeight(38); b.setToolTip(updated)
            b.setStyleSheet(f"QPushButton{{text-align:left;padding:8px;border:0;border-radius:8px;background:{LILAC if cid==self.cash_chat_id else 'transparent'};color:{FG};}} QPushButton:hover{{background:{LILAC};}}")
            b.clicked.connect(lambda checked=False,chat_id=cid:self.open_cash_chat(chat_id))
            self.chat_history_layout.addWidget(b)
        self.chat_history_layout.addStretch()

    def new_cash_chat(self):
        self.cash_chat_id=self.db.create_chat(); self.clear_cash_messages()
        self.add_cash_message("assistant",f"Привет, {self.user['name']}! Я Кэш. Можешь спрашивать меня о чём угодно — от обычных вопросов до анализа финансов.")
        self.refresh_cash_history()

    def open_cash_chat(self, chat_id):
        self.cash_chat_id=chat_id; self.clear_cash_messages()
        messages=self.db.chat_messages(chat_id)
        if not messages: self.add_cash_message("assistant",f"Привет, {self.user['name']}! Я Кэш. Чем могу помочь?")
        else:
            for role,message,created in messages: self.add_cash_message(role,message)
        self.refresh_cash_history()

    def cash_financial_context(self):
        wallet,reserved,spent,income=self.db.totals()
        envelopes=[{"name":r[1],"balance":round(float(r[2]),2)} for r in self.db.envelopes()]
        categories=self.db.db.execute("SELECT category,COALESCE(SUM(amount),0) FROM transactions WHERE kind='Расход' GROUP BY category ORDER BY 2 DESC").fetchall()
        month=self.db.db.execute("SELECT kind,COALESCE(SUM(amount),0) FROM transactions WHERE substr(operation_date,1,7)=? GROUP BY kind",(date.today().strftime("%Y-%m"),)).fetchall()
        quiz_fields = {
            "housing": self.db.profile("housing", ""),
            "rent": float(self.db.profile("quiz_Жильё", "0") or 0),
            "utilities": float(self.db.profile("quiz_Коммунальные услуги", "0") or 0),
            "groceries_and_household": float(self.db.profile("quiz_Продукты", "0") or 0),
            "cafes_delivery": float(self.db.profile("quiz_Кафе и развлечения", "0") or 0),
            "transport": float(self.db.profile("quiz_Транспорт", "0") or 0),
            "shopping_clothing": float(self.db.profile("quiz_Покупки", "0") or 0),
            "subscriptions_communications": float(self.db.profile("quiz_Подписки и связь", "0") or 0),
            "loans_debts": float(self.db.profile("quiz_Кредиты и долги", "0") or 0),
            "desired_monthly_savings": float(self.db.profile("savings_goal", "0") or 0),
            "calculated_summary": self.db.profile("quiz_result", "")
        }
        quiz_fields["questionnaire_completed"] = bool(self.db.profile("quiz_salary", ""))
        quiz_fields["questionnaire_monthly_expenses_total"] = round(sum(
            quiz_fields[key] for key in (
                "rent", "utilities", "groceries_and_household", "cafes_delivery",
                "transport", "shopping_clothing", "subscriptions_communications", "loans_debts"
            )), 2)
        return {"currency":CURRENCY_CODE,"free_balance":round(float(wallet),2),"envelopes_total":round(float(reserved),2),
          "total_income_in_history":round(float(income),2),"total_expenses_in_history":round(float(spent),2),
          "income_and_expenses_this_month":{r[0]:round(float(r[1]),2) for r in month},"envelopes":envelopes,
          "expenses_by_category_all_time":[{"category":r[0],"amount":round(float(r[1]),2)} for r in categories],
          "monthly_profile_income":float(self.db.profile("salary","0") or 0),
          "blitz_questionnaire":quiz_fields,
          "weekday_limit":float(self.db.setting("weekday_limit") or 0),"weekend_limit":float(self.db.setting("weekend_limit") or 0)}

    def ask_cash(self):
        question=self.cashinput.text().strip()
        if not question or (self.cash_worker and self.cash_worker.isRunning()): return
        if not self.cash_chat_id: self.new_cash_chat()
        cid=self.cash_chat_id; self.db.save_chat_message(cid,"user",question); self.add_cash_message("user",question)
        self.cashinput.clear(); self.cashinput.setEnabled(False); self.cash_send_button.setEnabled(False)
        self.cash_status.setText("● Кэш печатает…"); self.cash_status.setStyleSheet(f"color:{GOLD};font-weight:700;")
        rows=self.db.chat_messages(cid)
        history=[{"role":"model" if r[0]=="assistant" else "user","text":r[1]} for r in rows[-21:-1]]
        self.cash_worker=CashReplyWorker(cid,question,history,self.cash_financial_context())
        self.cash_worker.succeeded.connect(self.cash_reply_ready); self.cash_worker.failed.connect(self.cash_reply_failed)
        self.cash_worker.start(); self.refresh_cash_history()

    def cash_reply_ready(self,cid,answer):
        self.db.save_chat_message(cid,"assistant",answer)
        if cid==self.cash_chat_id: self.add_cash_message("assistant",answer)
        self.cash_status.setText("● Готов к общению"); self.cash_status.setStyleSheet(f"color:{EMERALD};font-weight:700;")
        self.cashinput.setEnabled(True); self.cash_send_button.setEnabled(True); self.cashinput.setFocus(); self.refresh_cash_history()

    def cash_reply_failed(self,cid,error):
        answer="Не удалось получить ответ от Gemini. "+error
        self.db.save_chat_message(cid,"assistant",answer)
        if cid==self.cash_chat_id: self.add_cash_message("assistant",answer)
        self.cash_status.setText("● Нет ответа"); self.cash_status.setStyleSheet(f"color:{RED};font-weight:700;")
        self.cashinput.setEnabled(True); self.cash_send_button.setEnabled(True); self.cashinput.setFocus(); self.refresh_cash_history()

    def update_calendar(self):
        if not hasattr(self,"cal"): return
        d=self.cal.selectedDate(); ds=d.toString("yyyy-MM-dd"); weekend=d.toPython().weekday()>=5
        limit=float(self.db.setting("weekend_limit" if weekend else "weekday_limit")); spent=self.db.spent_on(ds)
        self.caldate.setText(d.toString("dd.MM.yyyy")); self.calspent.setText("Потрачено: "+money(spent))
        self.callimit.setText(("Лимит выходного дня: " if weekend else "Лимит буднего дня: ")+money(limit))
        self.calremain.setText("Остаток лимита: "+money(max(0,limit-spent)))
        self.calremain.setStyleSheet(f"font-weight:900;color:{RED if limit and spent>limit else EMERALD};")
        # Highlight every day with an event. Different event types have distinct colors.
        page_year,page_month=self.cal.yearShown(),self.cal.monthShown()
        first=QDate(page_year,page_month,1)
        clear=QTextCharFormat(); grid_start=first.addDays(1-first.dayOfWeek())
        for offset in range(42): self.cal.setDateTextFormat(grid_start.addDays(offset),clear)
        all_events=self.db.calendar_events()
        by_day={}
        for event in all_events: by_day.setdefault(event[4][:10],[]).append(event)
        for day,events in by_day.items():
            qd=QDate.fromString(day,"yyyy-MM-dd")
            if not qd.isValid(): continue
            types={e[2] for e in events}
            if self.db.setting("theme")=="dark":
                if "Зарплата" in types: bg="#245B49"; fg="#E5FFF1"
                elif "Списание / платёж" in types: bg="#66343C"; fg="#FFE5E8"
                else: bg="#655326"; fg="#FFF3C4"
            else:
                if "Зарплата" in types: bg="#D9F1E5"; fg="#145C3D"
                elif "Списание / платёж" in types: bg="#F8DDE0"; fg="#9E2636"
                else: bg="#FFF0C2"; fg="#805A00"
            fmt=QTextCharFormat(); fmt.setBackground(QColor(bg)); fmt.setForeground(QColor(fg)); fmt.setFontWeight( QFont.Bold )
            fmt.setToolTip("★ " + " • ".join(e[1] for e in events))
            self.cal.setDateTextFormat(qd,fmt)
        if hasattr(self,"event_list"):
            self.clear_layout(self.event_list)
            events=self.db.calendar_events(ds)
            if not events:
                empty=QLabel("На эту дату пока нет заметок и напоминаний."); empty.setWordWrap(True); empty.setStyleSheet(f"color:{FG_MUTED};"); self.event_list.addWidget(empty)
            for event in events:
                eid,title,kind,amount,event_at,note,notified=event
                color={"Зарплата":"#25845B","Списание / платёж":"#B83D4B","Напоминание":"#A87916","Личная заметка":"#A87916"}.get(kind,EMERALD)
                card=self.card(); row=QHBoxLayout(card); row.setContentsMargins(10,8,10,8)
                text=QLabel(f"{event_at[11:16]}  •  {kind}\n{title}"+(f" — {money(amount)}" if amount else "")+(f"\n{note}" if note else "")+("\n✓ Уведомление показано" if notified else "\n◷ Напоминание ожидает"))
                text.setWordWrap(True); text.setStyleSheet(f"color:{FG};font-weight:700;border-left:4px solid {color};padding-left:8px;")
                edit=QPushButton(); edit.setToolTip("Изменить событие"); edit.setAccessibleName("Изменить событие")
                edit.setFixedSize(36,34); edit.setIcon(QIcon.fromTheme("document-edit", self.style().standardIcon(QStyle.SP_FileDialogDetailedView)))
                edit.setIconSize(QSize(17,17)); edit.setObjectName("calendarAction")
                edit.clicked.connect(lambda checked=False,e=event:self.add_calendar_event_dialog(e))
                delete=QPushButton(); delete.setToolTip("Удалить событие"); delete.setAccessibleName("Удалить событие")
                delete.setFixedSize(36,34); delete.setIcon(self.style().standardIcon(QStyle.SP_TrashIcon))
                delete.setIconSize(QSize(17,17)); delete.setObjectName("calendarDelete")
                delete.clicked.connect(lambda checked=False,x=eid:self.delete_calendar_event(x))
                row.addWidget(text,1); row.addWidget(edit); row.addWidget(delete); self.event_list.addWidget(card)

    def clear_layout(self,l):
        while l.count():
            item=l.takeAt(0); w=item.widget()
            if w:w.deleteLater()
            elif item.layout():self.clear_layout(item.layout())

    def edit_envelope_dialog(self,eid):
        row=self.db.db.execute("SELECT name,color,icon_key,budget_limit FROM envelopes WHERE id=?",(eid,)).fetchone()
        if not row:return
        old_name,color,icon_key,budget_limit=row
        d=QDialog(self); d.setWindowTitle("Настроить конверт"); d.setMinimumWidth(420); d.setStyleSheet(f"QDialog{{background:{MILK};}} QLabel{{color:{FG};}}")
        form=QFormLayout(); name=QLineEdit(old_name)
        icon=QComboBox(); labels=[("Авто","auto"),("Кредит","credit"),("Красота","beauty"),("Кафе","cafe"),("Автомобиль","car"),("Сбережения","savings"),("Семья","family"),("Подарки","gift"),("Здоровье","health"),("Дом","home"),("Прочее","other"),("Животные","pets"),("Продукты","products"),("Закупки","shopping"),("Спорт","sport"),("Транспорт","transport"),("Путешествия","travel")]
        for label,key in labels: icon.addItem(label,key)
        idx=icon.findData(icon_key); icon.setCurrentIndex(max(0,idx))
        chosen={"color":color}; color_btn=QPushButton("Выбрать цвет"); color_btn.setStyleSheet(f"background:{color};color:white;padding:8px;border-radius:8px;")
        def choose_color():
            c=QColorDialog.getColor(QColor(chosen["color"]),d,"Цвет конверта")
            if c.isValid(): chosen["color"]=c.name(); color_btn.setStyleSheet(f"background:{c.name()};color:white;padding:8px;border-radius:8px;")
        color_btn.clicked.connect(choose_color)
        limit=QDoubleSpinBox(); limit.setRange(0,999999999); limit.setDecimals(0); limit.setGroupSeparatorShown(True); limit.setSuffix(f" {CURRENCY_SYMBOLS.get(CURRENCY_CODE, chr(0x20B8))} / месяц"); limit.setValue(float(budget_limit or 0))
        form.addRow("Название:",name); form.addRow("Иконка:",icon); form.addRow("Цвет:",color_btn); form.addRow("Месячный лимит:",limit)
        layout=QVBoxLayout(d); layout.addLayout(form); buttons=QHBoxLayout(); save=QPushButton("Сохранить"); save.setObjectName("primaryButton"); cancel=QPushButton("Отмена"); cancel.clicked.connect(d.reject); buttons.addWidget(cancel); buttons.addWidget(save); layout.addLayout(buttons)
        save.clicked.connect(d.accept)
        if d.exec()!=QDialog.Accepted:return
        if not name.text().strip(): QMessageBox.warning(self,"Ошибка","Введите название конверта."); return
        try: self.db.update_envelope(eid,name.text().strip(),chosen["color"],icon.currentData(),limit.value()); self.refresh()
        except sqlite3.IntegrityError: QMessageBox.warning(self,"Ошибка","Конверт с таким названием уже существует.")

    def remove_envelope(self,eid):
        row=self.db.db.execute("SELECT name,balance FROM envelopes WHERE id=?",(eid,)).fetchone()
        if not row:return
        answer=QMessageBox.question(self,"Удалить конверт?",f"Удалить «{row[0]}»? Остаток {money(row[1])} вернётся в свободные средства. История операций сохранится.",QMessageBox.Yes|QMessageBox.No)
        if answer==QMessageBox.Yes:
            self.db.delete_envelope(eid); self.refresh()

    def envelope_widget(self,row):
        eid,name,balance,color=row; c=self.card(); l=QVBoxLayout(c); l.setContentsMargins(14,12,14,12)
        top=QHBoxLayout(); ic=CategoryIcon(name,color,icon_key=self.db.envelope_icon(eid))
        title=QLabel(name); title.setWordWrap(True); title.setStyleSheet(f"font-size:15px;font-weight:900;color:{FG};")
        top.addWidget(ic); top.addWidget(title,1)
        edit=QPushButton()
        edit.setToolTip("Изменить конверт")
        edit.setAccessibleName("Изменить конверт")
        edit.setFixedSize(34,32)
        edit.setIcon(QIcon.fromTheme("document-edit", self.style().standardIcon(QStyle.SP_FileDialogDetailedView)))
        edit.setIconSize(QSize(17,17))
        edit.setObjectName("envelopeAction")
        edit.clicked.connect(lambda checked=False,x=eid:self.edit_envelope_dialog(x))
        delete=QPushButton()
        delete.setToolTip("Удалить конверт")
        delete.setAccessibleName("Удалить конверт")
        delete.setFixedSize(34,32)
        delete.setIcon(self.style().standardIcon(QStyle.SP_TrashIcon))
        delete.setIconSize(QSize(17,17))
        delete.setObjectName("envelopeDelete")
        delete.clicked.connect(lambda checked=False,x=eid:self.remove_envelope(x))
        top.addWidget(edit); top.addWidget(delete); l.addLayout(top)
        val=QLabel(money(balance)); val.setStyleSheet(f"font-size:21px;font-weight:900;color:{FG};"); l.addWidget(val)
        budget=float(self.db.db.execute("SELECT budget_limit FROM envelopes WHERE id=?",(eid,)).fetchone()[0] or 0)
        if budget>0:
            used=float(self.db.envelope_month_spent(name)); info=QLabel(f"За месяц: {money(used)} из {money(budget)}"); info.setObjectName("muted"); l.addWidget(info)
            bar=QProgressBar(); bar.setRange(0,100); bar.setValue(min(100,int(used/budget*100))); bar.setFormat("%p% лимита"); l.addWidget(bar)
        rowb=QHBoxLayout(); a=QPushButton("＋ Пополнить"); a.setObjectName("secondaryButton"); a.clicked.connect(lambda checked=False,x=eid:self.money_dialog("allocate",x))
        spend=QPushButton("− Списать"); spend.setObjectName("primaryButton"); spend.clicked.connect(lambda checked=False,x=eid:self.money_dialog("spend",x))
        rowb.addWidget(a); rowb.addWidget(spend); l.addLayout(rowb); return c

    def refresh(self):
        w,r,s,i=self.db.totals()
        if hasattr(self,"homevals"):
            for k,v in {"available":w,"reserved":r,"spent":s,"income":i}.items():self.homevals[k].setText(money(v))
            self.safeval.setText(money(w))
            self.clear_layout(self.homeenv)
            columns=2 if self.width()>=1050 else 1
            for idx,row in enumerate(self.db.envelopes()):self.homeenv.addWidget(self.envelope_widget(row),idx//columns,idx%columns)
            if hasattr(self,"homechart"):
                chartrows=self.db.db.execute("SELECT category,SUM(amount) FROM transactions WHERE kind='Расход' GROUP BY category ORDER BY 2 DESC LIMIT 7").fetchall()
                self.homechart.set_data(chartrows)
                self.clear_layout(self.homelegend)
                if not chartrows:
                    empty=QLabel("Добавьте расходы или импортируйте банковскую выписку — здесь появится диаграмма."); empty.setWordWrap(True); empty.setObjectName("muted"); self.homelegend.addWidget(empty)
                else:
                    for idx,(cat,amount) in enumerate(chartrows):
                        line=QHBoxLayout(); dot=QLabel("●"); dot.setStyleSheet(f"color:{DonutChart.PALETTE[idx % len(DonutChart.PALETTE)]};font-size:17px;")
                        label=QLabel(str(cat)); label.setStyleSheet(f"color:{FG};font-weight:700;")
                        val=QLabel(money(amount)); val.setStyleSheet(f"color:{GOLD};font-weight:900;")
                        line.addWidget(dot); line.addWidget(label,1); line.addWidget(val); self.homelegend.addLayout(line)
        if hasattr(self,"envlayout"):
            self.clear_layout(self.envlayout)
            columns=2 if self.width()>=1050 else 1
            for idx,row in enumerate(self.db.envelopes()): self.envlayout.addWidget(self.envelope_widget(row),idx//columns,idx%columns)
        if hasattr(self,"table"):
            rows=self.db.transactions(); self.table.setRowCount(len(rows))
            for i,row in enumerate(rows):
                for j,val in enumerate([row[0],row[1],money(row[2]),row[3] or "",row[4]]):self.table.setItem(i,j,QTableWidgetItem(str(val)))
        if hasattr(self,"goallayout"):
            self.clear_layout(self.goallayout)
            for _,name,target,saved in self.db.goals():
                c=self.card(); ll=QVBoxLayout(c); ll.addWidget(QLabel(name)); ll.addWidget(QLabel(f"{money(saved)} / {money(target)}"))
                bar=QProgressBar(); bar.setRange(0,100); bar.setValue(min(100,int(saved/target*100)) if target else 0); ll.addWidget(bar); self.goallayout.addWidget(c)
        if hasattr(self,"analytics"):
            self.clear_layout(self.analytics)
            rows=self.db.db.execute("SELECT category,SUM(amount) FROM transactions WHERE kind='Расход' GROUP BY category ORDER BY 2 DESC").fetchall()
            if not rows:self.analytics.addWidget(QLabel("Пока нет расходов для анализа. Добавьте операции или импортируйте выписку."))
            else:
                total=sum(float(x[1]) for x in rows) or 1
                for cat,amt in rows:
                    pct=int(float(amt)/total*100)
                    line=QHBoxLayout(); label=QLabel(f"{cat} — {money(amt)}"); label.setStyleSheet(f"font-weight:800;color:{FG};")
                    percent=QLabel(f"{pct}%"); percent.setMinimumWidth(48); percent.setAlignment(Qt.AlignRight|Qt.AlignVCenter); percent.setStyleSheet(f"font-size:15px;font-weight:900;color:{EMERALD};")
                    line.addWidget(label,1); line.addWidget(percent); self.analytics.addLayout(line)
                    bar=QProgressBar(); bar.setRange(0,100); bar.setValue(pct); bar.setTextVisible(False); bar.setFixedHeight(16); self.analytics.addWidget(bar)
        if hasattr(self,"cal"):self.update_calendar()

def main():
    app=QApplication(sys.argv); app.setFont(QFont("Arial",10))
    auth=AuthStore(); login=AuthWindow(auth)
    if login.exec()!=QDialog.Accepted or not login.user:return
    window=MainWindow(login.user); APP_WINDOWS.append(window); window.show()
    sys.exit(app.exec())

if __name__=="__main__": main()
