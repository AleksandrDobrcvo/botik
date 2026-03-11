#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка базы данных после деплоя"""

import sqlite3
import os
import sys
from datetime import datetime

def check_database_after_deploy():
    """Проверяет базу данных после деплоя"""
    
    db_path = "/data/bot.db"
    
    print("=" * 60)
    print("🔍 ПРОВЕРКА БАЗЫ ДАННЫХ ПОСЛЕ ДЕПЛОЯ")
    print("=" * 60)
    print(f"📅 Время проверки: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    if not os.path.exists(db_path):
        print("❌ КРИТИЧЕСКАЯ ОШИБКА: База данных не найдена!")
        print(f"   Ожидаемый путь: {db_path}")
        return False
    
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        
        # Проверяем количество пользователей
        cur.execute("SELECT COUNT(*) FROM users")
        user_count = cur.fetchone()[0]
        
        # Проверяем последних пользователей
        cur.execute("""
            SELECT user_id, username, first_name, created_at 
            FROM users 
            ORDER BY created_at DESC 
            LIMIT 5
        """)
        recent_users = cur.fetchall()
        
        # Проверяем общий баланс
        cur.execute("SELECT SUM(balance) FROM users WHERE balance > 0")
        total_balance = cur.fetchone()[0] or 0
        
        # Проверяем даты регистрации
        cur.execute("SELECT MIN(created_at), MAX(created_at) FROM users")
        date_range = cur.fetchone()
        
        conn.close()
        
        print(f"📊 СТАТИСТИКА ПОСЛЕ ДЕПЛОЯ:")
        print(f"   👥 Пользователей: {user_count}")
        print(f"   💰 Общий баланс: {total_balance / 100:.2f} ⭐")
        
        if date_range and date_range[0]:
            print(f"   📅 Первый пользователь: {date_range[0]}")
            print(f"   📅 Последний пользователь: {date_range[1]}")
        
        print()
        
        # Оценка результата
        if user_count == 0:
            print("❌ КРИТИЧЕСКАЯ ОШИБКА: База данных пустая!")
            print("🆘 ТРЕБУЕТСЯ НЕМЕДЛЕННОЕ ВОССТАНОВЛЕНИЕ!")
            return False
            
        elif user_count < 10:
            print(f"⚠️ ПОДОЗРИТЕЛЬНО: Мало пользователей ({user_count})")
            print("🔍 Возможно база была сброшена")
            return False
            
        elif user_count < 50:
            print(f"⚠️ ВНИМАНИЕ: Небольшое количество пользователей ({user_count})")
            print("🔍 Проверьте - возможно это новая база")
            return True
            
        else:
            print(f"✅ УСПЕХ: База данных в порядке ({user_count} пользователей)")
            
            if recent_users:
                print("\n👤 Последние пользователи:")
                for user in recent_users:
                    username = user[1] or "—"
                    name = user[2] or "—"
                    date = user[3]
                    print(f"   ID: {user[0]}, @{username}, {name}, {date}")
            
            return True
            
    except Exception as e:
        print(f"❌ ОШИБКА ПРОВЕРКИ: {e}")
        return False

def check_backups():
    """Проверяет наличие бэкапов"""
    
    backup_dir = "/data/backups"
    
    if os.path.exists(backup_dir):
        backup_files = []
        for file in os.listdir(backup_dir):
            if file.startswith("bot_backup_") and file.endswith(".db"):
                file_path = os.path.join(backup_dir, file)
                backup_files.append((file, os.path.getmtime(file_path)))
        
        if backup_files:
            # Сортируем по дате (новые первыми)
            backup_files.sort(key=lambda x: x[1], reverse=True)
            
            print(f"\n📦 ДОСТУПНЫЕ БЭКАПЫ ({len(backup_files)}):")
            for file, mtime in backup_files[:5]:  # Показываем 5 последних
                date_str = datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')
                print(f"   📁 {file} ({date_str})")
            
            if len(backup_files) > 5:
                print(f"   ... и еще {len(backup_files) - 5} бэкапов")
        else:
            print("\n⚠️ Бэкапы не найдены")
    else:
        print("\n⚠️ Папка бэкапов не найдена")

if __name__ == "__main__":
    print("🚀 Запуск проверки после деплоя...")
    print()
    
    # Проверяем базу данных
    success = check_database_after_deploy()
    
    # Проверяем бэкапы
    check_backups()
    
    print("\n" + "=" * 60)
    
    if success:
        print("✅ ПРОВЕРКА ЗАВЕРШЕНА УСПЕШНО!")
        print("🎉 База данных в порядке, бот готов к работе")
    else:
        print("❌ ПРОВЕРКА ВЫЯВИЛА ПРОБЛЕМЫ!")
        print("🆘 ТРЕБУЕТСЯ ВМЕШАТЕЛЬСТВО АДМИНИСТРАТОРА!")
        print("\n🔧 РЕКОМЕНДАЦИИ:")
        print("   1. Проверьте логи бота")
        print("   2. Восстановите базу из бэкапа")
        print("   3. Обратитесь в поддержку Amvera")
        
        # Выходим с ошибкой
        sys.exit(1)
    
    print("=" * 60)





