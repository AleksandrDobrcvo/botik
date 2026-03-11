#!/usr/bin/env python3
"""
Скрипт для диагностики проблем с базой данных
"""
import sqlite3
import os
from datetime import datetime

# Определяем путь к базе
if os.path.exists("/data") and os.path.isdir("/data"):
    DB_PATH = "/data/bot.db"
    print("🔍 Режим: Production (Amvera)")
else:
    DB_PATH = os.path.join(os.path.dirname(__file__), "bot.db")
    print("🔍 Режим: Development (Local)")

print(f"📁 Путь к базе: {DB_PATH}")
print(f"📊 Существует: {os.path.exists(DB_PATH)}")

if os.path.exists(DB_PATH):
    print(f"📏 Размер: {os.path.getsize(DB_PATH)} байт")
    print(f"🕐 Модификация: {datetime.fromtimestamp(os.path.getmtime(DB_PATH))}")

try:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    
    # Проверяем пользователей
    cur.execute("SELECT COUNT(*) FROM users")
    user_count = cur.fetchone()[0]
    print(f"👥 Пользователей: {user_count}")
    
    if user_count > 0:
        # Показываем последних пользователей
        cur.execute("SELECT user_id, username, first_name, created_at FROM users ORDER BY created_at DESC LIMIT 5")
        users = cur.fetchall()
        print("📋 Последние пользователи:")
        for user in users:
            print(f"  - ID: {user[0]}, Username: {user[1]}, Name: {user[2]}, Дата: {user[3]}")
    
    # Проверяем кейсы
    cur.execute("SELECT COUNT(*) FROM cases")
    case_count = cur.fetchone()[0]
    print(f"📦 Кейсов: {case_count}")
    
    # Проверяем настройки
    cur.execute("SELECT key, value FROM settings")
    settings = cur.fetchall()
    print("⚙️ Настройки:")
    for key, value in settings:
        print(f"  - {key}: {value}")
    
    conn.close()
    print("✅ Диагностика завершена")
    
except Exception as e:
    print(f"❌ Ошибка: {e}")





