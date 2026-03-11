#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка скачанного бэкапа с Amvera"""

import sqlite3
import os
import sys

print("=" * 60)
print("🔍 ПРОВЕРКА СКАЧАННОГО БЭКАПА С AMVERA")
print("=" * 60)

# Ищем скачанный файл
possible_names = [
    "bot.db",
    "data_bot.db", 
    "backup_bot.db",
    "bot_backup.db",
    "bot_2025-10-21.db",
    "bot_2025-10-20.db"
]

found_files = []

# Ищем в текущей папке
for name in possible_names:
    if os.path.exists(name):
        found_files.append(name)

# Ищем в папке Downloads
downloads_path = os.path.expanduser("~/Downloads")
if os.path.exists(downloads_path):
    for name in possible_names:
        full_path = os.path.join(downloads_path, name)
        if os.path.exists(full_path):
            found_files.append(full_path)

if not found_files:
    print("❌ Не найдено скачанных файлов!")
    print("\n📁 Ищем файлы с названиями:")
    for name in possible_names:
        print(f"   - {name}")
    print("\n💡 Перетащите скачанный файл в папку pybot/ и переименуйте в bot.db")
    input("\nНажмите Enter...")
    sys.exit(1)

print(f"✅ Найдено файлов: {len(found_files)}")
print()

for idx, file_path in enumerate(found_files, 1):
    print(f"\n[{idx}] Проверяю: {file_path}")
    print("-" * 50)
    
    try:
        # Размер файла
        size_bytes = os.path.getsize(file_path)
        size_kb = size_bytes / 1024
        print(f"📦 Размер: {size_kb:.2f} КБ")
        
        # Открываем базу
        conn = sqlite3.connect(file_path)
        cur = conn.cursor()
        
        # Количество пользователей
        cur.execute("SELECT COUNT(*) FROM users")
        user_count = cur.fetchone()[0]
        print(f"👥 Пользователей: {user_count}")
        
        # Даты регистрации
        try:
            cur.execute("SELECT MIN(created_at), MAX(created_at) FROM users WHERE created_at IS NOT NULL")
            dates = cur.fetchone()
            if dates and dates[0]:
                print(f"📅 Первый: {dates[0]}")
                print(f"📅 Последний: {dates[1]}")
        except:
            pass
        
        # Проверяем баланс
        try:
            cur.execute("SELECT SUM(balance) FROM users WHERE balance > 0")
            total_balance = cur.fetchone()[0] or 0
            if total_balance > 0:
                print(f"💰 Общий баланс: {total_balance / 100:.2f} ⭐")
        except:
            pass
        
        conn.close()
        
        # Оценка
        if user_count >= 200:
            print(f"\n🎯 *** ЭТО ТА САМАЯ БАЗА С 250 ПОЛЬЗОВАТЕЛЯМИ! ***")
            print(f"✅ Файл: {file_path}")
            print(f"✅ Пользователей: {user_count}")
            print(f"\n🔧 СЛЕДУЮЩИЙ ШАГ:")
            print(f"   Скопируйте этот файл в pybot/bot.db")
        elif user_count >= 50:
            print(f"\n⚠️  Много пользователей ({user_count}) - проверьте!")
        else:
            print(f"\n❌ Мало пользователей ({user_count}) - не та база")
            
    except Exception as e:
        print(f"❌ Ошибка: {e}")

print("\n" + "=" * 60)
print("✅ ПРОВЕРКА ЗАВЕРШЕНА!")
print("=" * 60)

# Если нашли хорошую базу, предлагаем скопировать
good_files = []
for file_path in found_files:
    try:
        conn = sqlite3.connect(file_path)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        user_count = cur.fetchone()[0]
        conn.close()
        
        if user_count >= 200:
            good_files.append((file_path, user_count))
    except:
        pass

if good_files:
    print(f"\n🎯 НАЙДЕНЫ БАЗЫ С БОЛЬШИМ КОЛИЧЕСТВОМ ПОЛЬЗОВАТЕЛЕЙ:")
    for file_path, count in good_files:
        print(f"   📁 {file_path} - {count} пользователей")
    
    print(f"\n🔧 АВТОМАТИЧЕСКОЕ ВОССТАНОВЛЕНИЕ:")
    best_file = max(good_files, key=lambda x: x[1])
    print(f"   Лучший файл: {best_file[0]} ({best_file[1]} пользователей)")
    
    confirm = input(f"\n   Скопировать в pybot/bot.db? (да/нет): ")
    if confirm.lower() in ['да', 'yes', 'y']:
        import shutil
        try:
            shutil.copy2(best_file[0], "bot.db")
            print(f"✅ Файл скопирован в pybot/bot.db")
            print(f"✅ Восстановлено {best_file[1]} пользователей!")
        except Exception as e:
            print(f"❌ Ошибка копирования: {e}")
    else:
        print("❌ Копирование отменено")

print("\nНажмите Enter для выхода...")
input()





