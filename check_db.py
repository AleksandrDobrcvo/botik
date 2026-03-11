#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Скрипт для проверки базы данных"""

import sqlite3
import os

# Путь к базе данных
db_path = os.path.join(os.path.dirname(__file__), "bot.db")

print("=" * 60)
print("🔍 ПРОВЕРКА БАЗЫ ДАННЫХ")
print("=" * 60)
print(f"📁 Файл: {db_path}")
print(f"📦 Размер: {os.path.getsize(db_path) / 1024:.2f} КБ")
print("=" * 60)

try:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # Количество пользователей
    cur.execute("SELECT COUNT(*) FROM users")
    total_users = cur.fetchone()[0]
    print(f"👥 Всего пользователей: {total_users}")
    
    # Даты регистрации
    cur.execute("SELECT MIN(created_at), MAX(created_at) FROM users")
    dates = cur.fetchone()
    if dates[0] and dates[1]:
        print(f"📅 Первый пользователь: {dates[0]}")
        print(f"📅 Последний пользователь: {dates[1]}")
    
    # Проверяем наличие колонок
    cur.execute("PRAGMA table_info(users)")
    columns = cur.fetchall()
    print(f"\n📋 Колонки в таблице users ({len(columns)}):")
    for col in columns:
        print(f"   - {col[1]} ({col[2]})")
    
    # Последние 5 пользователей
    cur.execute("SELECT user_id, username, first_name, created_at FROM users ORDER BY created_at DESC LIMIT 5")
    recent = cur.fetchall()
    if recent:
        print(f"\n👤 Последние 5 пользователей:")
        for user in recent:
            username = user[1] or "—"
            name = user[2] or "—"
            date = user[3]
            print(f"   ID: {user[0]}, @{username}, {name}, {date}")
    
    # Проверяем другие таблицы
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cur.fetchall()
    print(f"\n📊 Таблицы в базе данных ({len(tables)}):")
    for table in tables:
        cur.execute(f"SELECT COUNT(*) FROM {table[0]}")
        count = cur.fetchone()[0]
        print(f"   - {table[0]}: {count} записей")
    
    conn.close()
    
    print("=" * 60)
    print("✅ База данных проверена успешно!")
    print("=" * 60)
    
except Exception as e:
    print(f"\n❌ Ошибка: {e}")
    print("=" * 60)






