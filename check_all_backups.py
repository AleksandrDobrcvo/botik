#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка ВСЕХ возможных бэкапов базы данных"""

import sqlite3
import os
import glob

print("=" * 80)
print("🔍 ПОИСК ВСЕХ БЭКАПОВ БАЗЫ ДАННЫХ")
print("=" * 80)
print()

# Возможные пути к бэкапам
backup_paths = [
    r"C:\Users\fxcze\Documents\Downloads\bot.db",
    r"C:\Users\fxcze\Documents\Downloads\botwexx-master (1)\bot.db",
    r"C:\Users\fxcze\OneDrive\Pulpit\бот типа с телеги\pybot\bot.db",
    r"C:\Users\fxcze\OneDrive\Pulpit\бот типа с телеги\pybot2\bot.db",
    r"C:\Users\fxcze\OneDrive\Pulpit\bot\tg_backup.db",
]

# Добавим поиск по всем дискам
print("🔎 Ищу все файлы bot.db на компьютере...")
print("   (это может занять несколько минут)")
print()

# Поиск во всех стандартных местах
search_paths = [
    os.path.expanduser("~"),  # Домашняя папка
    r"C:\Users\fxcze\Downloads",
    r"C:\Users\fxcze\Documents",
    r"C:\Users\fxcze\OneDrive",
    r"C:\Users\fxcze\Desktop",
]

found_files = []

for search_path in search_paths:
    if os.path.exists(search_path):
        try:
            for root, dirs, files in os.walk(search_path):
                for file in files:
                    if file == "bot.db" or file.endswith("_backup.db") or file == "tg_backup.db":
                        full_path = os.path.join(root, file)
                        if full_path not in found_files:
                            found_files.append(full_path)
        except Exception as e:
            pass

# Объединяем с заранее известными путями
all_paths = list(set(backup_paths + found_files))

print(f"✅ Найдено файлов для проверки: {len(all_paths)}")
print()
print("=" * 80)

results = []

for idx, db_path in enumerate(all_paths, 1):
    print(f"\n[{idx}/{len(all_paths)}] Проверяю: {db_path}")
    print("-" * 80)
    
    if not os.path.exists(db_path):
        print("   ❌ Файл не найден")
        continue
    
    try:
        # Размер файла
        size_bytes = os.path.getsize(db_path)
        size_kb = size_bytes / 1024
        print(f"   📦 Размер: {size_kb:.2f} КБ ({size_bytes} байт)")
        
        # Дата изменения
        mtime = os.path.getmtime(db_path)
        from datetime import datetime
        mod_date = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
        print(f"   📅 Изменен: {mod_date}")
        
        # Открываем базу
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        
        # Проверяем таблицы
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cur.fetchall()]
        
        if 'users' not in tables:
            print(f"   ⚠️  Нет таблицы users (таблицы: {', '.join(tables)})")
            conn.close()
            continue
        
        # Количество пользователей
        cur.execute("SELECT COUNT(*) FROM users")
        user_count = cur.fetchone()[0]
        print(f"   👥 Пользователей: {user_count}")
        
        # Даты регистрации
        try:
            cur.execute("SELECT MIN(created_at), MAX(created_at) FROM users WHERE created_at IS NOT NULL")
            dates = cur.fetchone()
            if dates and dates[0]:
                print(f"   📅 Первый: {dates[0]}")
                print(f"   📅 Последний: {dates[1]}")
        except:
            pass
        
        # Проверяем баланс (если есть)
        try:
            cur.execute("SELECT SUM(balance) FROM users WHERE balance > 0")
            total_balance = cur.fetchone()[0] or 0
            if total_balance > 0:
                print(f"   💰 Общий баланс: {total_balance / 100:.2f} ⭐")
        except:
            pass
        
        conn.close()
        
        # Сохраняем результат
        results.append({
            'path': db_path,
            'users': user_count,
            'size_kb': size_kb,
            'modified': mod_date
        })
        
        # Выделяем потенциальные кандидаты
        if user_count >= 200:
            print(f"\n   🎯 *** ВОЗМОЖНО ЭТО ТА САМАЯ БАЗА С 250 ПОЛЬЗОВАТЕЛЯМИ! ***")
        elif user_count >= 50:
            print(f"\n   ⚠️  Подозрительно много пользователей - проверьте!")
        
    except Exception as e:
        print(f"   ❌ Ошибка: {e}")

# Итоговая таблица
print("\n\n")
print("=" * 80)
print("📊 СВОДНАЯ ТАБЛИЦА")
print("=" * 80)

if not results:
    print("❌ Не найдено ни одной рабочей базы данных!")
else:
    # Сортируем по количеству пользователей
    results.sort(key=lambda x: x['users'], reverse=True)
    
    print(f"\n{'№':<4} {'Пользователей':<15} {'Размер (КБ)':<15} {'Изменен':<20} {'Путь':<50}")
    print("-" * 80)
    
    for idx, res in enumerate(results, 1):
        marker = "🎯" if res['users'] >= 200 else "⚠️ " if res['users'] >= 50 else "  "
        print(f"{marker} {idx:<2} {res['users']:<15} {res['size_kb']:<15.2f} {res['modified']:<20} {res['path']}")

print("\n" + "=" * 80)
print("🔍 РЕКОМЕНДАЦИИ:")
print("=" * 80)

max_users = max([r['users'] for r in results]) if results else 0

if max_users >= 200:
    print("\n✅ НАЙДЕНА база с большим количеством пользователей!")
    best = [r for r in results if r['users'] == max_users][0]
    print(f"\n   📁 Файл: {best['path']}")
    print(f"   👥 Пользователей: {best['users']}")
    print(f"\n   🔧 ИСПОЛЬЗУЙТЕ ЭТОТ ФАЙЛ для восстановления!")
    print(f"\n   Скопируйте его в:")
    print(f"   {os.path.join(os.path.dirname(__file__), 'bot.db')}")
elif max_users >= 50:
    print("\n⚠️  Найдена база с ~{max_users} пользователями")
    print("   Проверьте - возможно это нужная база")
else:
    print("\n❌ НЕ НАЙДЕНА база с 250 пользователями!")
    print("\n   Возможные причины:")
    print("   1. База была только на хостинге Amvera (/data/bot.db)")
    print("   2. Файл был удален или перезаписан")
    print("   3. База находится в другом месте")
    print("\n   🆘 ЧТО ДЕЛАТЬ:")
    print("   1. Проверьте хостинг Amvera - может база еще там")
    print("   2. Проверьте корзину Windows")
    print("   3. Проверьте историю версий OneDrive (онлайн)")
    print("   4. Обратитесь в поддержку Amvera - возможно есть бэкапы")

print("\n" + "=" * 80)
print("Нажмите Enter для выхода...")
input()






