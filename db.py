import os
import aiosqlite  # pyright: ignore[reportMissingImports]
from typing import Optional
import asyncio


# For local development, use bot.db in current directory
if os.path.exists("/data") and os.path.isdir("/data"):
    # Production mode (Amvera hosting)
    DB_PATH = "/data/bot.db"
    print(f"[DB] Production mode: {DB_PATH}")
else:
    # Development mode (local)
    DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")
    print(f"[DB] Development mode: {DB_PATH}")

# Connection pool for better performance
_connection_pool = None
_pool_size = 5  # Количество соединений в пуле

CREATE_USERS_SQL = (
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        last_name TEXT,
        balance INTEGER NOT NULL DEFAULT 0,
        gems INTEGER NOT NULL DEFAULT 0,
        last_bonus_at TIMESTAMP,
        referrer_id INTEGER,
        is_banned INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """
)


UPDATE_USER_TRIGGER = (
    """
    CREATE TRIGGER IF NOT EXISTS trg_users_updated_at
    AFTER UPDATE ON users
    FOR EACH ROW
    BEGIN
        UPDATE users SET updated_at = CURRENT_TIMESTAMP WHERE user_id = NEW.user_id;
    END;
    """
)


async def init_db() -> None:
    print(f"[DB INIT] Начинаю инициализацию базы: {DB_PATH}")
    
    # Проверяем базу ДО инициализации
    try:
        import sqlite3
        if os.path.exists(DB_PATH):
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM users")
            user_count_before = cur.fetchone()[0]
            conn.close()
            print(f"[DB INIT] Пользователей ДО инициализации: {user_count_before}")
        else:
            print(f"[DB INIT] База НЕ СУЩЕСТВУЕТ, будет создана")
    except Exception as e:
        print(f"[DB INIT] Ошибка проверки базы: {e}")
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(CREATE_USERS_SQL)
        await db.execute(UPDATE_USER_TRIGGER)
        # Try to add new columns if migrating from older schema
        try:
            await db.execute("ALTER TABLE users ADD COLUMN last_bonus_at TIMESTAMP")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN referrer_id INTEGER")
        except Exception:
            pass
        try:
            await db.execute("ALTER TABLE users ADD COLUMN gems INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass
        # Settings table for configurable values
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        # Ensure default referral bonus (in cents) exists: 1.00
        await db.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES('ref_bonus_cents', '100')"
        )
        await db.commit()

        # Lotteries
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS ticket_lotteries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                photo_id TEXT,
                max_participants INTEGER,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                winners_count INTEGER DEFAULT 3
            );
            """
        )
        
        # Add winners_count column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN winners_count INTEGER DEFAULT 3")
        except Exception:
            pass  # Column already exists
        
        # Add description column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN description TEXT")
        except Exception:
            pass  # Column already exists
        
        # Add target_likes column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN target_likes INTEGER")
        except Exception:
            pass  # Column already exists
        
        # Add channel_id column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN channel_id INTEGER")
        except Exception:
            pass  # Column already exists
        
        # Add post_id column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN post_id INTEGER")
        except Exception:
            pass  # Column already exists
        
        # Add prize column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN prize TEXT")
        except Exception:
            pass  # Column already exists
        
        # Add status column if it doesn't exist (migration)
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN status TEXT DEFAULT 'waiting'")
        except Exception:
            pass  # Column already exists
        
        # Events system
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                photo_id TEXT,
                is_active INTEGER DEFAULT 0,
                start_date TIMESTAMP,
                end_date TIMESTAMP,
                topup_bonus_percent INTEGER DEFAULT 0,
                referral_bonus_cents INTEGER DEFAULT 0,
                gem_bonus INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS lottery_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lottery_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.commit()

        # Mandatory channels table (for subscribe gate)
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS mandatory_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL,
                title TEXT
            );
            """
        )
        await db.commit()

        # Inventory for crafting/cases
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS inventory (
                user_id INTEGER NOT NULL,
                item TEXT NOT NULL,
                qty INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, item)
            );
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS cases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                photo_id TEXT,
                price_cents INTEGER NOT NULL DEFAULT 0,
                price_gems INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS case_rewards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                case_id INTEGER NOT NULL,
                kind TEXT NOT NULL, -- 'stars' | 'gems' | 'nothing' | 'jackpot'
                min_cents INTEGER,
                max_cents INTEGER,
                gems_value INTEGER,
                weight REAL DEFAULT 1.0
            );
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS case_opens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                case_id INTEGER NOT NULL,
                reward_type TEXT,
                amount_cents INTEGER,
                amount_gems INTEGER,
                proof_hash TEXT,
                roll REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.commit()

        # Actions log for admin insights
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                kind TEXT,
                payload TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.commit()

        # Withdrawals table
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS withdraws (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                method TEXT NOT NULL DEFAULT 'stars',
                review TEXT,
                status TEXT NOT NULL DEFAULT 'pending', -- pending|approved|rejected|cancelled
                approver_id INTEGER,
                rejection_reason TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        
        # Migration: Add rejection_reason column if it doesn't exist
        try:
            await db.execute("ALTER TABLE withdraws ADD COLUMN rejection_reason TEXT;")
        except Exception:
            # Column already exists, ignore
            pass
        
        # Create lotteries table
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS lotteries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                target_likes INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                post_id INTEGER NOT NULL,
                prize TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'waiting',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        
        # Create lottery_participants table
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS lottery_participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lottery_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                game_result TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (lottery_id) REFERENCES lotteries (id),
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            );
            """
        )
        await db.execute(
            """
            CREATE TRIGGER IF NOT EXISTS trg_withdraws_updated_at
            AFTER UPDATE ON withdraws
            FOR EACH ROW
            BEGIN
                UPDATE withdraws SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
            END;
            """
        )
        await db.commit()


# ---- Mandatory channels (subscription gate) ----
async def add_mandatory_channel(channel_id: int, title: str | None = None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO mandatory_channels(channel_id, title) VALUES(?, ?)",
            (int(channel_id), title),
        )
        await db.commit()


async def delete_mandatory_channel(channel_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM mandatory_channels WHERE channel_id=?",
            (int(channel_id),),
        )
        await db.commit()


async def list_mandatory_channels() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT channel_id, title FROM mandatory_channels ORDER BY id ASC") as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


# ---- Withdraw helpers ----
async def create_withdraw(user_id: int, amount_cents: int, method: str, review: str | None) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO withdraws(user_id, amount_cents, method, review, status) VALUES(?,?,?,?, 'pending')",
            (int(user_id), int(amount_cents), method, review or None),
        )
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def get_withdraw(withdraw_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM withdraws WHERE id=?", (withdraw_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

async def update_withdraw_review(wid: int, review: str) -> None:
    """Update withdrawal review"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE withdraws SET details=? WHERE id=?", (review, wid))
        await db.commit()

async def get_user_withdraw_stats(user_id: int) -> dict:
    """Get user withdrawal statistics"""
    async with aiosqlite.connect(DB_PATH) as db:
        # Общая сумма выводов
        async with db.execute("SELECT SUM(amount_cents) FROM withdraws WHERE user_id=? AND status='approved'", (user_id,)) as cur:
            total_cents = await cur.fetchone()
            total_withdrawn = int(total_cents[0] or 0)
        
        # Количество успешных выводов
        async with db.execute("SELECT COUNT(*) FROM withdraws WHERE user_id=? AND status='approved'", (user_id,)) as cur:
            count_row = await cur.fetchone()
            successful_count = int(count_row[0] or 0)
        
        # Последний вывод
        async with db.execute("SELECT amount_cents, created_at FROM withdraws WHERE user_id=? AND status='approved' ORDER BY created_at DESC LIMIT 1", (user_id,)) as cur:
            last_row = await cur.fetchone()
            last_amount = int(last_row[0] or 0) if last_row else 0
            last_date = last_row[1] if last_row else None
        
        return {
            'total_withdrawn': total_withdrawn,
            'successful_count': successful_count,
            'last_amount': last_amount,
            'last_date': last_date
        }


# ===== СИСТЕМА РОЗЫГРЫШЕЙ =====

async def create_lottery(title: str, description: str, target_likes: int, channel_id: int, post_id: int, prize: str) -> int:
    """Создать розыгрыш"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO lotteries (title, description, target_likes, channel_id, post_id, prize, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'waiting', datetime('now'))
        """, (title, description, target_likes, channel_id, post_id, prize))
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])

async def get_active_lottery() -> dict | None:
    """Получить активный розыгрыш"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM lotteries WHERE status='active' ORDER BY created_at DESC LIMIT 1") as cur:
            row = await cur.fetchone()
            if row:
                columns = [desc[0] for desc in cur.description]
                return dict(zip(columns, row))
    return None

async def get_waiting_lottery() -> dict | None:
    """Получить розыгрыш в статусе waiting"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM lotteries WHERE status='waiting' ORDER BY created_at DESC LIMIT 1") as cur:
            row = await cur.fetchone()
            if row:
                columns = [desc[0] for desc in cur.description]
                return dict(zip(columns, row))
    return None

async def get_all_lotteries() -> list[dict]:
    """Получить все розыгрыши"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM lotteries ORDER BY created_at DESC") as cur:
            rows = await cur.fetchall()
            if rows:
                columns = [desc[0] for desc in cur.description]
                return [dict(zip(columns, row)) for row in rows]
    return []

async def update_lottery_status(lottery_id: int, status: str) -> None:
    """Обновить статус розыгрыша"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE lotteries SET status=? WHERE id=?", (status, lottery_id))
        await db.commit()

async def add_lottery_participant(lottery_id: int, user_id: int, game_result: str) -> None:
    """Добавить участника розыгрыша"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO lottery_participants (lottery_id, user_id, game_result, created_at)
            VALUES (?, ?, ?, datetime('now'))
        """, (lottery_id, user_id, game_result))
        await db.commit()

async def get_lottery_participants(lottery_id: int) -> list:
    """Получить участников розыгрыша"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT lp.*, u.first_name, u.username 
            FROM lottery_participants lp
            LEFT JOIN users u ON lp.user_id = u.user_id
            WHERE lp.lottery_id = ?
            ORDER BY lp.created_at
        """, (lottery_id,)) as cur:
            rows = await cur.fetchall()
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in rows]

async def check_777_winner(lottery_id: int) -> dict | None:
    """Проверить, есть ли победитель с 777"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT lp.*, u.first_name, u.username 
            FROM lottery_participants lp
            LEFT JOIN users u ON lp.user_id = u.user_id
            WHERE lp.lottery_id = ? AND lp.game_result = '777'
            ORDER BY lp.created_at
            LIMIT 1
        """, (lottery_id,)) as cur:
            row = await cur.fetchone()
            if row:
                columns = [desc[0] for desc in cur.description]
                return dict(zip(columns, row))
    return None

async def update_lottery_post_id(lottery_id: int, post_id: int) -> None:
    """Обновить ID поста розыгрыша"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE lotteries SET post_id=? WHERE id=?", (post_id, lottery_id))
        await db.commit()

async def update_lottery_status(lottery_id: int, status: str) -> None:
    """Обновить статус розыгрыша"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE lotteries SET status=? WHERE id=?", (status, lottery_id))
        await db.commit()

async def get_lottery_by_id(lottery_id: int) -> Optional[dict]:
    """Получить розыгрыш по ID"""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM lotteries WHERE id=?", (lottery_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def set_withdraw_status(withdraw_id: int, status: str, approver_id: Optional[int] = None, rejection_reason: Optional[str] = None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        if approver_id is None and rejection_reason is None:
            await db.execute("UPDATE withdraws SET status=? WHERE id=?", (status, withdraw_id))
        elif approver_id is not None and rejection_reason is None:
            await db.execute("UPDATE withdraws SET status=?, approver_id=? WHERE id=?", (status, approver_id, withdraw_id))
        elif approver_id is None and rejection_reason is not None:
            await db.execute("UPDATE withdraws SET status=?, rejection_reason=? WHERE id=?", (status, rejection_reason, withdraw_id))
        else:
            await db.execute("UPDATE withdraws SET status=?, approver_id=?, rejection_reason=? WHERE id=?", (status, approver_id, rejection_reason, withdraw_id))
        await db.commit()


async def cancel_withdraw(withdraw_id: int, user_id: int) -> bool:
    """Cancel a withdrawal request by user. Returns True if successful."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Check if withdrawal exists, is pending, and belongs to user
        async with db.execute("SELECT amount_cents FROM withdraws WHERE id=? AND user_id=? AND status='pending'", (withdraw_id, user_id)) as cur:
            row = await cur.fetchone()
            if not row:
                return False
            
            amount_cents = int(row[0])
            
            # Update status to cancelled
            await db.execute("UPDATE withdraws SET status='cancelled' WHERE id=?", (withdraw_id,))
            await db.commit()
            
            # Return funds to user
            await add_balance_cents(user_id, amount_cents)
            return True


async def get_user_pending_withdrawals(user_id: int) -> list:
    """Get all pending withdrawal requests for a user."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM withdraws WHERE user_id=? AND status='pending' ORDER BY created_at DESC", (user_id,)) as cur:
            rows = await cur.fetchall()
            withdrawals = []
            for row in rows:
                withdrawals.append({
                    'id': row[0],
                    'user_id': row[1],
                    'amount_cents': row[2],
                    'method': row[3],
                    'review': row[4],
                    'status': row[5],
                    'approver_id': row[6],
                    'rejection_reason': row[7],
                    'created_at': row[8],
                    'updated_at': row[9]
                })
            return withdrawals


async def get_user_withdrawal_history(user_id: int, limit: int = 20) -> list:
    """Get user's withdrawal history with all statuses."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM withdraws WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)) as cur:
            rows = await cur.fetchall()
            withdrawals = []
            for row in rows:
                withdrawals.append({
                    'id': row[0],
                    'user_id': row[1],
                    'amount_cents': row[2],
                    'method': row[3],
                    'review': row[4],
                    'status': row[5],
                    'approver_id': row[6],
                    'rejection_reason': row[7],
                    'created_at': row[8],
                    'updated_at': row[9]
                })
            return withdrawals


async def get_withdraw_fee_percent() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='withdraw_fee_percent'") as cur:
            row = await cur.fetchone()
            try:
                return int(row[0]) if row and row[0] is not None else 0
            except Exception:
                return 0


async def set_withdraw_fee_percent(percent: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('withdraw_fee_percent', ?)",
            (str(int(percent)),),
        )
        await db.commit()


async def set_withdraw_channel_id(chat_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('withdraw_channel_id', ?)",
            (str(int(chat_id)),),
        )
        await db.commit()


async def get_withdraw_channel_id() -> Optional[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='withdraw_channel_id'") as cur:
            row = await cur.fetchone()
            try:
                return int(row[0]) if row and row[0] is not None else None
            except Exception:
                return None


async def set_withdraw_success_channel_id(chat_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('withdraw_success_channel_id', ?)",
            (str(int(chat_id)),),
        )
        await db.commit()


async def get_withdraw_success_channel_id() -> Optional[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='withdraw_success_channel_id'") as cur:
            row = await cur.fetchone()
            try:
                return int(row[0]) if row and row[0] is not None else None
            except Exception:
                return None
        # Migrations of new columns
        try:
            await db.execute("ALTER TABLE lotteries ADD COLUMN max_participants INTEGER")
        except Exception:
            pass

        # Referral awards history: one-time reward per Telegram account
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS referral_awards (
                joined_user_id INTEGER PRIMARY KEY,
                referrer_id INTEGER,
                awarded_cents INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.commit()

        # Support sessions table
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS support_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                admin_id INTEGER,
                status TEXT NOT NULL DEFAULT 'open', -- open|assigned|closed
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP,
                last_message_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                user_messages INTEGER NOT NULL DEFAULT 0,
                admin_messages INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        await db.commit()

        # Tasks (join channel/group)
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL, -- 'join_chat'
                title TEXT NOT NULL,
                description TEXT,
                chat_id INTEGER, -- channel/group id to join
                link TEXT, -- invite link/show url
                reward_cents INTEGER NOT NULL DEFAULT 0,
                reward_gems INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_tasks (
                user_id INTEGER NOT NULL,
                task_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', -- pending|done|rejected
                proof TEXT,
                done_at TIMESTAMP,
                PRIMARY KEY (user_id, task_id)
            );
            """
        )
        await db.commit()

        # Topups (manual gem purchases)
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                gems INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', -- pending|approved|rejected|cancelled|expired
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP,
                approver_id INTEGER
            );
            """
        )
        # Default gem price: 1💎 = 1.00 (100 cents)
        await db.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES('gem_price_cents', '100')"
        )
        await db.commit()
        
        # Проверяем базу ПОСЛЕ инициализации
        try:
            import sqlite3
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM users")
            user_count_after = cur.fetchone()[0]
            conn.close()
            print(f"[DB INIT] Пользователей ПОСЛЕ инициализации: {user_count_after}")
        except Exception as e:
            print(f"[DB INIT] Ошибка проверки базы после инициализации: {e}")
        
        print("[DB INIT] Инициализация базы завершена")


async def upsert_user(user_id: int, username: Optional[str], first_name: Optional[str], last_name: Optional[str]) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO users (user_id, username, first_name, last_name)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_name=excluded.last_name
            """,
            (user_id, username, first_name, last_name),
        )
        await db.commit()


async def get_online_users(minutes: int = 5) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT user_id, username, first_name, last_name, updated_at FROM users WHERE updated_at >= datetime('now', ?) ORDER BY updated_at DESC",
            (f'-{int(minutes)} minutes',),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def log_action(user_id: Optional[int], kind: str, payload: str | None) -> None:
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO actions(user_id, kind, payload) VALUES(?,?,?)",
                (user_id, kind, payload or None),
            )
            await db.commit()
    except Exception:
        pass


async def get_recent_actions(limit: int = 50) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM actions ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def get_user(user_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def get_total_users() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM users") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_total_banned() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM users WHERE IFNULL(is_banned,0)=1") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_total_with_referrer() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM users WHERE referrer_id IS NOT NULL") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_first_join_date() -> str | None:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT MIN(created_at) FROM users") as cur:
            row = await cur.fetchone()
            return row[0] if row else None


async def get_daily_joins(days: int = 7) -> list[tuple[str, int]]:
    async with aiosqlite.connect(DB_PATH) as db:
        sql = (
            "SELECT strftime('%Y-%m-%d', created_at) AS d, COUNT(1)\n"
            "FROM users\n"
            "WHERE created_at >= date('now', ?)\n"
            "GROUP BY d ORDER BY d DESC"
        )
        async with db.execute(sql, (f'-{days} day',)) as cur:
            rows = await cur.fetchall()
            return [(r[0], int(r[1])) for r in rows]


async def touch_user(user_id: int) -> None:
    """Update user's updated_at to now without changing other fields."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Directly updating updated_at is simpler than relying on trigger
        await db.execute(
            "UPDATE users SET updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
            (user_id,),
        )
        await db.commit()


async def get_last_bonus_at(user_id: int) -> Optional[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT last_bonus_at FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return row[0]


async def set_last_bonus_now(user_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET last_bonus_at = CURRENT_TIMESTAMP WHERE user_id = ?",
            (user_id,),
        )
        await db.commit()


async def add_balance_cents(user_id: int, delta_cents: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (int(delta_cents), user_id),
        )
        await db.commit()


async def set_balance_cents(user_id: int, new_balance_cents: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = ? WHERE user_id = ?",
            (int(new_balance_cents), user_id),
        )
        await db.commit()


async def set_ban(user_id: int, banned: bool) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET is_banned = ? WHERE user_id = ?",
            (1 if banned else 0, user_id),
        )
        await db.commit()


async def add_gems(user_id: int, delta: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET gems = gems + ? WHERE user_id = ?",
            (int(delta), user_id),
        )
        await db.commit()


async def get_gems(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT gems FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_active_lottery() -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM ticket_lotteries WHERE is_active=1 ORDER BY id DESC LIMIT 1") as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def create_ticket_lottery(title: str, photo_id: Optional[str], max_participants: Optional[int] = None, winners_count: int = 3) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO ticket_lotteries(title, photo_id, max_participants, is_active, winners_count) VALUES(?, ?, ?, 1, ?)", (title, photo_id, max_participants, winners_count))
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def deactivate_lottery(lottery_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE ticket_lotteries SET is_active=0 WHERE id=?", (lottery_id,))
        await db.commit()


async def delete_lottery(lottery_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("DELETE FROM lottery_tickets WHERE lottery_id=?", (lottery_id,))
        except Exception:
            pass
        try:
            await db.execute("DELETE FROM ticket_lotteries WHERE id=?", (lottery_id,))
        except Exception:
            pass
        await db.commit()


async def get_user_ticket_count(lottery_id: int, user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM lottery_tickets WHERE lottery_id=? AND user_id=?", (lottery_id, user_id)) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def add_ticket(lottery_id: int, user_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO lottery_tickets(lottery_id, user_id) VALUES(?, ?)", (lottery_id, user_id))
        await db.commit()


async def get_total_tickets(lottery_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM lottery_tickets WHERE lottery_id=?", (lottery_id,)) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_total_participants(lottery_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(DISTINCT user_id) FROM lottery_tickets WHERE lottery_id=?",
            (lottery_id,),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_lottery(lottery_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM ticket_lotteries WHERE id=?", (lottery_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))

async def pick_random_winner(lottery_id: int) -> Optional[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT user_id FROM lottery_tickets WHERE lottery_id=? ORDER BY RANDOM() LIMIT 1",
            (lottery_id,),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else None


async def pick_multiple_winners(lottery_id: int, count: Optional[int] = None) -> list[int]:
    """Pick multiple random winners from lottery - each user can win only once, but more tickets = higher chance"""
    async with aiosqlite.connect(DB_PATH) as db:
        # Get winners count from lottery if not specified
        if count is None:
            async with db.execute("SELECT winners_count FROM ticket_lotteries WHERE id=?", (lottery_id,)) as cur:
                row = await cur.fetchone()
                count = int(row[0]) if row and row[0] else 3
        
        # Get all tickets (including duplicates for users with multiple tickets)
        async with db.execute(
            "SELECT user_id FROM lottery_tickets WHERE lottery_id=? ORDER BY RANDOM()",
            (lottery_id,),
        ) as cur:
            all_tickets = [int(row[0]) for row in await cur.fetchall()]
        
        if not all_tickets:
            return []
        
        # Pick winners ensuring each user can only win once
        winners = []
        used_users = set()
        
        # Shuffle all tickets to give fair chance based on ticket count
        import random
        random.shuffle(all_tickets)
        
        for ticket_user_id in all_tickets:
            if ticket_user_id not in used_users:
                winners.append(ticket_user_id)
                used_users.add(ticket_user_id)
                if len(winners) >= count:
                    break
        
        return winners


async def get_all_user_ids(include_banned: bool = False) -> list[int]:
    query = "SELECT user_id FROM users" + ("" if include_banned else " WHERE IFNULL(is_banned,0)=0")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(query) as cur:
            rows = await cur.fetchall()
            return [int(r[0]) for r in rows] if rows else []


# Events system functions
async def create_event(title: str, description: str, photo_id: Optional[str], 
                      start_date: Optional[str], end_date: Optional[str],
                      topup_bonus_percent: int = 0, referral_bonus_cents: int = 0, 
                      gem_bonus: int = 0) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO events(title, description, photo_id, start_date, end_date, 
                            topup_bonus_percent, referral_bonus_cents, gem_bonus, is_active)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0)
        """, (title, description, photo_id, start_date, end_date, 
              topup_bonus_percent, referral_bonus_cents, gem_bonus))
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def get_active_event() -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT * FROM events 
            WHERE is_active=1 
            ORDER BY created_at DESC LIMIT 1
        """) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def activate_event(event_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        # Deactivate all other events first
        await db.execute("UPDATE events SET is_active=0")
        # Activate the selected event
        await db.execute("UPDATE events SET is_active=1 WHERE id=?", (event_id,))
        await db.commit()


async def deactivate_event(event_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE events SET is_active=0 WHERE id=?", (event_id,))
        await db.commit()


async def get_all_events() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM events ORDER BY created_at DESC") as cur:
            rows = await cur.fetchall()
            if not rows:
                return []
            # Get column names
            columns = [description[0] for description in cur.description]
            # Convert rows to dictionaries
            return [dict(zip(columns, row)) for row in rows]


async def delete_event(event_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM events WHERE id=?", (event_id,))
        await db.commit()


async def delete_user_full(user_id: int) -> None:
    """Hard-delete user and related data so they can rejoin as new."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM lottery_tickets WHERE user_id=?", (user_id,))
        await db.execute("DELETE FROM support_sessions WHERE user_id=?", (user_id,))
        await db.execute("DELETE FROM users WHERE user_id=?", (user_id,))
        await db.commit()


# ---- Tasks helpers ----
async def create_join_task(title: str, description: str | None, chat_id: int | None, link: str | None, reward_cents: int, reward_gems: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        # ensure only one active at a time
        await db.execute("UPDATE tasks SET is_active=0 WHERE is_active=1")
        await db.execute(
            "INSERT INTO tasks(type, title, description, chat_id, link, reward_cents, reward_gems, is_active) VALUES('join_chat',?,?,?,?,?, ?,1)",
            (title, description, chat_id, link, int(reward_cents), int(reward_gems)),
        )
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def get_active_tasks() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM tasks WHERE is_active=1 ORDER BY id DESC") as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_all_tasks() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM tasks ORDER BY created_at DESC") as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def get_task_by_id(task_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def deactivate_all_tasks() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE tasks SET is_active=0 WHERE is_active=1")
        await db.commit()


async def activate_last_task() -> Optional[int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT id FROM tasks ORDER BY id DESC LIMIT 1") as cur:
            row = await cur.fetchone()
            if not row:
                return None
            tid = int(row[0])
        await db.execute("UPDATE tasks SET is_active=0")
        await db.execute("UPDATE tasks SET is_active=1 WHERE id=?", (tid,))
        await db.commit()
        return tid


async def get_tasks_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM tasks") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def mark_task_done(user_id: int, task_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO user_tasks(user_id, task_id, status, done_at) VALUES(?, ?, 'done', CURRENT_TIMESTAMP)",
            (user_id, task_id),
        )
        await db.commit()


async def is_task_done(user_id: int, task_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT status FROM user_tasks WHERE user_id=? AND task_id=?", (user_id, task_id)) as cur:
            row = await cur.fetchone()
            return bool(row and row[0] == 'done')

async def set_referrer_if_empty(user_id: int, referrer_id: int) -> bool:
    if user_id == referrer_id:
        return False
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET referrer_id = ? WHERE user_id = ? AND referrer_id IS NULL",
            (referrer_id, user_id),
        )
        await db.commit()
        async with db.execute("SELECT referrer_id FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return bool(row and row[0] == referrer_id)


# ---- Settings helpers for gem purchase ----
async def get_gem_price_cents() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='gem_price_cents'") as cur:
            row = await cur.fetchone()
            try:
                return int(row[0]) if row and row[0] is not None else 100
            except Exception:
                return 100


async def set_gem_price_cents(cents: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('gem_price_cents', ?)",
            (str(int(cents)),),
        )
        await db.commit()


async def set_bank_requisites(text: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bank_requisites', ?)",
            (text,),
        )
        await db.commit()


async def get_bank_requisites() -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='bank_requisites'") as cur:
            row = await cur.fetchone()
            return row[0] if row and row[0] is not None else "—"


# Generic settings helpers used across features
async def get_setting(key: str) -> Optional[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row and row[0] is not None else None


async def set_setting(key: str, value: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)",
            (key, value),
        )
        await db.commit()


async def get_feature_flag(flag_name: str) -> bool:
    """Get feature flag value from database"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (f"feature_{flag_name}",)) as cur:
            row = await cur.fetchone()
            if row and row[0] is not None:
                return row[0] == "1"
            # Если флаг не найден, создаём его как включённый по умолчанию
            await set_feature_flag(flag_name, True)
            return True


async def set_feature_flag(flag_name: str, enabled: bool) -> None:
    """Set feature flag value in database"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (f"feature_{flag_name}", "1" if enabled else "0")
        )
        await db.commit()
        print(f"[DB] Set feature flag {flag_name} = {enabled}")


# ---- Topup helpers ----
async def create_topup(user_id: int, gems: int, amount_cents: int, minutes_expire: int = 30) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO topups(user_id, gems, amount_cents, status, expires_at) VALUES(?, ?, ?, 'pending', datetime('now', ?))",
            (user_id, int(gems), int(amount_cents), f'+{minutes_expire} minutes'),
        )
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def get_topup(topup_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM topups WHERE id=?", (topup_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def set_topup_status(topup_id: int, status: str, approver_id: Optional[int] = None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        if approver_id is None:
            await db.execute("UPDATE topups SET status=? WHERE id=?", (status, topup_id))
        else:
            await db.execute("UPDATE topups SET status=?, approver_id=? WHERE id=?", (status, approver_id, topup_id))
        await db.commit()


async def has_referral_award(joined_user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM referral_awards WHERE joined_user_id=?", (joined_user_id,)) as cur:
            return bool(await cur.fetchone())


async def save_referral_award(joined_user_id: int, referrer_id: int, cents: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO referral_awards(joined_user_id, referrer_id, awarded_cents) VALUES(?,?,?)",
            (joined_user_id, referrer_id, int(cents)),
        )
        await db.commit()


async def get_ref_bonus_cents() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='ref_bonus_cents'") as cur:
            row = await cur.fetchone()
            if row and row[0] is not None:
                try:
                    return int(row[0])
                except Exception:
                    return 100
            await db.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES('ref_bonus_cents', '100')"
            )
            await db.commit()
            return 100


async def set_ref_bonus_cents(cents: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('ref_bonus_cents', ?)",
            (str(int(cents)),),
        )
        await db.commit()


# ---- Services template and CTA helpers ----
async def get_template_services_text() -> str:
    val = await get_setting('template_services_text')
    return val or "—"


async def set_template_services_text(text: str) -> None:
    await set_setting('template_services_text', text)


async def get_success_feed_cta_link() -> str | None:
    return await get_setting('success_feed_cta')


async def set_success_feed_cta_link(url: str) -> None:
    await set_setting('success_feed_cta', url)


# ---- Crypto invoices (MVP local storage) ----
async def _ensure_crypto_tables(db: aiosqlite.Connection) -> None:
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS crypto_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            asset TEXT,
            amount TEXT,
            invoice_id INTEGER,
            hash TEXT,
            grams INTEGER,
            status TEXT NOT NULL DEFAULT 'new',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    await db.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_crypto_invoices_upd
        AFTER UPDATE ON crypto_invoices
        FOR EACH ROW BEGIN
            UPDATE crypto_invoices SET updated_at=CURRENT_TIMESTAMP WHERE id=NEW.id;
        END;
        """
    )


async def create_crypto_invoice(user_id: int, asset: str, amount_text: str, invoice_id: int | None, hash_value: str | None, grams: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        await db.execute(
            "INSERT INTO crypto_invoices(user_id, asset, amount, invoice_id, hash, grams, status) VALUES(?,?,?,?,?,?, 'new')",
            (int(user_id), asset, amount_text, invoice_id, hash_value, int(grams)),
        )
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def update_crypto_invoice_identifiers(local_id: int, invoice_id: int | None, hash_value: str | None) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        await db.execute(
            "UPDATE crypto_invoices SET invoice_id=?, hash=? WHERE id=?",
            (invoice_id, hash_value, int(local_id)),
        )
        await db.commit()


async def set_crypto_invoice_status(local_id: int, status: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        await db.execute(
            "UPDATE crypto_invoices SET status=? WHERE id=?",
            (status, int(local_id)),
        )
        await db.commit()


async def get_crypto_invoice(local_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM crypto_invoices WHERE id=?", (int(local_id),)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_crypto_invoice_by_invoice_id(invoice_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM crypto_invoices WHERE invoice_id=?", (int(invoice_id),)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_recent_crypto_invoices(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        await _ensure_crypto_tables(db)
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM crypto_invoices ORDER BY id DESC LIMIT ?", (int(limit),)) as cur:
            return [dict(r) for r in await cur.fetchall()]


# ---- Payments log channel setting ----
async def get_payments_log_channel_id() -> Optional[int]:
    val = await get_setting('payments_log_channel_id')
    try:
        return int(val) if val is not None else None
    except Exception:
        return None


async def set_payments_log_channel_id(chat_id: int) -> None:
    await set_setting('payments_log_channel_id', str(int(chat_id)))


# ---- Topups/Withdrawals lists for admin quick view ----
async def get_recent_topups(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM topups ORDER BY id DESC LIMIT ?", (int(limit),)) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def get_recent_withdrawals(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM withdraws ORDER BY id DESC LIMIT ?", (int(limit),)) as cur:
            return [dict(r) for r in await cur.fetchall()]


# ---- Cases/inventory helpers used by bot.py ----
async def get_item_qty(user_id: int, item: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT qty FROM inventory WHERE user_id=? AND item=?", (int(user_id), item)) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def add_item(user_id: int, item: str, delta: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO inventory(user_id, item, qty) VALUES(?,?,?) ON CONFLICT(user_id, item) DO UPDATE SET qty = qty + excluded.qty",
            (int(user_id), item, int(delta)),
        )
        await db.commit()


async def craft_make_key(user_id: int) -> bool:
    need_raw = await get_setting('craft_fragments_per_key')
    try:
        need = int(need_raw or '5')
    except Exception:
        need = 5
    cur = await get_item_qty(user_id, 'fragment')
    if cur < need:
        return False
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE inventory SET qty = qty - ? WHERE user_id=? AND item='fragment' AND qty >= ?", (need, int(user_id), need))
        await db.execute(
            "INSERT INTO inventory(user_id, item, qty) VALUES(?,?,1) ON CONFLICT(user_id, item) DO UPDATE SET qty = qty + 1",
            (int(user_id), 'key'),
        )
        await db.commit()
    return True


async def get_active_cases() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows: list[aiosqlite.Row] = []  # type: ignore
        # Try strict query first; fallback to flexible
        try:
            async with db.execute("SELECT * FROM cases WHERE IFNULL(is_active,1)=1 ORDER BY id ASC") as cur:
                rows = await cur.fetchall()
        except Exception:
            try:
                async with db.execute("SELECT * FROM cases ORDER BY id ASC") as cur:
                    rows = await cur.fetchall()
            except Exception:
                rows = []
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            out.append({
                "id": d.get("id"),
                "name": d.get("name") or d.get("title") or d.get("case_name") or "Case",
                "description": d.get("description") or d.get("desc") or "",
                "photo_id": d.get("photo_id") or d.get("photo"),
                "cost_cents": d.get("cost_cents") if d.get("cost_cents") is not None else d.get("price_cents"),
                "cost_gems": d.get("cost_gems") if d.get("cost_gems") is not None else d.get("price_gems"),
                "is_active": d.get("is_active", 1),
            })
        return out


async def get_case_rewards(case_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows: list[aiosqlite.Row] = []  # type: ignore
        try:
            async with db.execute("SELECT * FROM case_rewards WHERE case_id=? ORDER BY id ASC", (int(case_id),)) as cur:
                rows = await cur.fetchall()
        except Exception:
            rows = []
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            out.append({
                "id": d.get("id"),
                "case_id": d.get("case_id"),
                "reward_type": d.get("reward_type") or d.get("kind") or d.get("type") or "stars",
                "amount_cents_min": d.get("amount_cents_min") if d.get("amount_cents_min") is not None else d.get("min_cents"),
                "amount_cents_max": d.get("amount_cents_max") if d.get("amount_cents_max") is not None else d.get("max_cents"),
                "amount_gems": d.get("amount_gems") if d.get("amount_gems") is not None else d.get("gems_value"),
                "weight": float(d.get("weight") or 1.0),
            })
        return out


async def get_case_count(active_only: bool = True) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        if active_only:
            async with db.execute("SELECT COUNT(1) FROM cases WHERE is_active=1") as cur:
                row = await cur.fetchone()
        else:
            async with db.execute("SELECT COUNT(1) FROM cases") as cur:
                row = await cur.fetchone()
        return int(row[0]) if row else 0


async def seed_default_cases() -> None:
    """Create a minimal set of demo cases and rewards if there are no active cases."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Check active cases
        async with db.execute("SELECT COUNT(1) FROM cases WHERE is_active=1") as cur:
            row = await cur.fetchone()
            if row and int(row[0]) > 0:
                return
        # Insert 3 demo cases
        cases = [
            ("Classic Case", "Базовый кейс", None, 0, 1, 1),
            ("Premium Case", "Повышенные награды", None, 0, 5, 1),
            ("VIP Case", "Редкие призы", None, 0, 10, 1),
        ]
        await db.executemany(
            "INSERT INTO cases(title, description, photo_id, price_cents, price_gems, is_active) VALUES(?,?,?,?,?,?)",
            cases,
        )
        # Fetch ids
        ids = []
        async with db.execute("SELECT id, price_gems FROM cases ORDER BY id ASC") as cur:
            for r in await cur.fetchall():
                ids.append((int(r[0]), int(r[1] or 0)))
        # Insert rewards per case id
        rewards_rows = []
        for cid, gems in ids:
            # Stars ranges scale with price
            mn = 30 * gems if gems > 0 else 10
            mx = 200 * gems if gems > 0 else 50
            rewards_rows.extend([
                (cid, 'stars', mn, mx, None, 5.0),
                (cid, 'gems', None, None, max(1, gems//2 or 1), 1.5),
                (cid, 'nothing', None, None, None, 1.0),
            ])
        await db.executemany(
            "INSERT INTO case_rewards(case_id, kind, min_cents, max_cents, gems_value, weight) VALUES(?,?,?,?,?,?)",
            rewards_rows,
        )
        await db.commit()


# ---- Cases admin helpers ----
async def get_all_cases() -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        try:
            async with db.execute("SELECT * FROM cases ORDER BY id ASC") as cur:
                rows = await cur.fetchall()
        except Exception:
            rows = []
        out: list[dict] = []
        for r in rows:
            d = dict(r)
            out.append({
                "id": d.get("id"),
                "name": d.get("name") or d.get("title") or d.get("case_name") or "Case",
                "is_active": int(d.get("is_active") or 1),
                "cost_gems": d.get("cost_gems") if d.get("cost_gems") is not None else d.get("price_gems"),
                "cost_cents": d.get("cost_cents") if d.get("cost_cents") is not None else d.get("price_cents"),
            })
        return out


async def set_case_active(case_id: int, active: bool) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("UPDATE cases SET is_active=? WHERE id=?", (1 if active else 0, int(case_id)))
            await db.commit()
        except Exception:
            pass


async def activate_all_cases() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("UPDATE cases SET is_active=1")
            await db.commit()
        except Exception:
            pass


async def deactivate_all_cases() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("UPDATE cases SET is_active=0")
            await db.commit()
        except Exception:
            pass


async def delete_case(case_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute("DELETE FROM case_rewards WHERE case_id=?", (int(case_id),))
        except Exception:
            pass
        try:
            await db.execute("DELETE FROM case_opens WHERE case_id=?", (int(case_id),))
        except Exception:
            pass
        try:
            await db.execute("DELETE FROM cases WHERE id=?", (int(case_id),))
        except Exception:
            pass
        await db.commit()


async def save_case_open(user_id: int, case_id: int, reward_type: str, amount_cents: int, amount_gems: int, proof_hash: str, roll: float) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO case_opens(user_id, case_id, reward_type, amount_cents, amount_gems, proof_hash, roll) VALUES(?,?,?,?,?,?,?)",
            (int(user_id), int(case_id), reward_type, int(amount_cents), int(amount_gems), proof_hash, float(roll)),
        )
        await db.commit()


async def get_case_rtp_percent() -> int:
    val = await get_setting('case_rtp_percent')
    try:
        return int(val) if val is not None else 90
    except Exception:
        return 90


async def get_case_min_pct() -> int:
    val = await get_setting('case_min_pct')
    try:
        return int(val) if val is not None else 30
    except Exception:
        return 30


async def get_case_max_pct() -> int:
    val = await get_setting('case_max_pct')
    try:
        return int(val) if val is not None else 150
    except Exception:
        return 150


async def get_case_pool_percent() -> int:
    val = await get_setting('case_pool_percent')
    try:
        return int(val) if val is not None else 10
    except Exception:
        return 10


async def set_case_pool_cents(value: int) -> None:
    await set_setting('case_pool_cents', str(int(value)))


async def get_case_pool_cents() -> int:
    val = await get_setting('case_pool_cents')
    try:
        return int(val) if val is not None else 0
    except Exception:
        return 0


async def get_case_jackpot_chance_pct() -> int:
    val = await get_setting('case_jackpot_chance_pct')
    try:
        return int(val) if val is not None else 1
    except Exception:
        return 1


async def get_case_jackpot_multiplier() -> int:
    val = await get_setting('case_jackpot_multiplier')
    try:
        return int(val) if val is not None else 5
    except Exception:
        return 5


async def get_bonus_range_cents() -> tuple[int, int]:
    """Return (min_cents, max_cents) for daily bonus. Defaults to 30–150."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='bonus_min_cents'") as cur:
            row_min = await cur.fetchone()
        async with db.execute("SELECT value FROM settings WHERE key='bonus_max_cents'") as cur:
            row_max = await cur.fetchone()
        try:
            min_c = int(row_min[0]) if row_min and row_min[0] is not None else 30
        except Exception:
            min_c = 30
        try:
            max_c = int(row_max[0]) if row_max and row_max[0] is not None else 150
        except Exception:
            max_c = 150
        if min_c <= 0 or max_c <= 0 or min_c >= max_c:
            min_c, max_c = 30, 150
        # ensure settings exist
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_min_cents', ?)",
            (str(min_c),),
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_max_cents', ?)",
            (str(max_c),),
        )
        await db.commit()
        return min_c, max_c


async def set_bonus_range_cents(min_cents: int, max_cents: int) -> None:
    if min_cents <= 0 or max_cents <= 0 or min_cents >= max_cents:
        raise ValueError("invalid bonus range")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_min_cents', ?)",
            (str(int(min_cents)),),
        )
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_max_cents', ?)",
            (str(int(max_cents)),),
        )
        await db.commit()


async def get_bonus_cooldown_minutes() -> int:
    """Return cooldown in minutes for daily bonus. Default 1440 (24h)."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key='bonus_cooldown_minutes'") as cur:
            row = await cur.fetchone()
        try:
            minutes = int(row[0]) if row and row[0] is not None else 1440
        except Exception:
            minutes = 1440
        if minutes <= 0:
            minutes = 1440
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_cooldown_minutes', ?)",
            (str(minutes),),
        )
        await db.commit()
        return minutes


async def set_bonus_cooldown_minutes(minutes: int) -> None:
    if minutes <= 0:
        raise ValueError("invalid cooldown")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('bonus_cooldown_minutes', ?)",
            (str(int(minutes)),),
        )
        await db.commit()


async def get_referral_count(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM users WHERE referrer_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_top_referrals(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT u.user_id, u.username, u.first_name, u.last_name, COUNT(r.user_id) AS refs
            FROM users u
            LEFT JOIN users r ON r.referrer_id = u.user_id
            GROUP BY u.user_id
            ORDER BY refs DESC, u.user_id ASC
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
            if not rows:
                return []
            columns = [description[0] for description in cur.description]
            return [dict(zip(columns, row)) for row in rows]


async def get_top_balances(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT user_id, username, first_name, last_name, balance
            FROM users
            ORDER BY balance DESC, user_id ASC
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
            if not rows:
                return []
            columns = [description[0] for description in cur.description]
            return [dict(zip(columns, row)) for row in rows]


# ---- Support queue stats ----
async def get_support_open_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM support_sessions WHERE status='open'") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def get_support_assigned_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(1) FROM support_sessions WHERE status='assigned'") as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


# ---- Support helpers ----
async def create_support_session(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO support_sessions(user_id, status) VALUES(?, 'open')",
            (user_id,),
        )
        await db.commit()
        async with db.execute("SELECT last_insert_rowid()") as cur:
            row = await cur.fetchone()
            return int(row[0])


async def find_open_session(user_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM support_sessions WHERE user_id=? AND status IN ('open','assigned') ORDER BY id DESC LIMIT 1",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def assign_session(session_id: int, admin_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE support_sessions SET admin_id=?, status='assigned', last_message_at=CURRENT_TIMESTAMP WHERE id=?",
            (admin_id, session_id),
        )
        await db.commit()


async def close_session(session_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE support_sessions SET status='closed', closed_at=CURRENT_TIMESTAMP WHERE id=?",
            (session_id,),
        )
        await db.commit()


async def bump_user_message(session_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE support_sessions SET user_messages = user_messages + 1, last_message_at=CURRENT_TIMESTAMP WHERE id=?",
            (session_id,),
        )
        await db.commit()


async def bump_admin_message(session_id: int) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE support_sessions SET admin_messages = admin_messages + 1, last_message_at=CURRENT_TIMESTAMP WHERE id=?",
            (session_id,),
        )
        await db.commit()


async def get_session(session_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM support_sessions WHERE id=?", (session_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            columns = [description[0] for description in cur.description]
            return dict(zip(columns, row))


async def award_referrer_on_subscription(user_id: int) -> tuple[bool, int | None, int]:
    """Award referrer when user subscribes to a channel. Returns (success, referrer_id, bonus_cents)."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Get user's referrer
        async with db.execute("SELECT referrer_id FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            if not row or not row[0]:
                return False, None, 0
            
            referrer_id = row[0]
            
            # Check if already awarded
            async with db.execute("SELECT 1 FROM referral_awards WHERE joined_user_id=?", (user_id,)) as cur:
                if await cur.fetchone():
                    return False, None, 0  # Already awarded
            
            # Get bonus amount
            async with db.execute("SELECT value FROM settings WHERE key='ref_bonus_cents'") as cur:
                row = await cur.fetchone()
                bonus_cents = int(row[0]) if row else 100  # Default 1.00
            
            # Award referrer
            await add_balance_cents(referrer_id, bonus_cents)
            await save_referral_award(user_id, referrer_id, bonus_cents)
            
            return True, referrer_id, bonus_cents


async def revoke_referrer_on_unsubscribe(user_id: int) -> bool:
    """Revoke referrer bonus when user unsubscribes. Returns success."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Get referral award info
        async with db.execute("SELECT referrer_id, awarded_cents FROM referral_awards WHERE joined_user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return False  # No award to revoke
            
            referrer_id, bonus_cents = row
            
            # Revoke bonus
            await add_balance_cents(referrer_id, -bonus_cents)
            await db.execute("DELETE FROM referral_awards WHERE joined_user_id=?", (user_id,))
            await db.commit()
            
            return True


async def get_all_support_sessions(status: str = "all", limit: int = 50) -> list:
    """Get all support sessions with optional status filter."""
    async with aiosqlite.connect(DB_PATH) as db:
        if status == "all":
            query = "SELECT * FROM support_sessions ORDER BY created_at DESC LIMIT ?"
            params = (limit,)
        else:
            query = "SELECT * FROM support_sessions WHERE status=? ORDER BY created_at DESC LIMIT ?"
            params = (status, limit)
        
        async with db.execute(query, params) as cur:
            rows = await cur.fetchall()
            sessions = []
            for row in rows:
                sessions.append({
                    'id': row[0],
                    'user_id': row[1],
                    'admin_id': row[2],
                    'status': row[3],
                    'created_at': row[4],
                    'updated_at': row[5]
                })
            return sessions


async def get_pending_withdrawals() -> list:
    """Get all pending withdrawal requests."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM withdraws WHERE status='pending' ORDER BY created_at DESC") as cur:
            rows = await cur.fetchall()
            withdrawals = []
            for row in rows:
                withdrawals.append({
                    'id': row[0],
                    'user_id': row[1],
                    'amount_cents': row[2],
                    'method': row[3],
                    'review': row[4],
                    'status': row[5],
                    'approver_id': row[6],
                    'created_at': row[7]
                })
            return withdrawals


async def get_withdrawals_by_status(status: str, limit: int = 50) -> list:
    """Get withdrawals by status."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM withdraws WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)) as cur:
            rows = await cur.fetchall()
            withdrawals = []
            for row in rows:
                withdrawals.append({
                    'id': row[0],
                    'user_id': row[1],
                    'amount_cents': row[2],
                    'method': row[3],
                    'review': row[4],
                    'status': row[5],
                    'approver_id': row[6],
                    'created_at': row[7]
                })
            return withdrawals


