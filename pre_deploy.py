#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Автоматический бэкап базы данных перед деплоем"""

import os
import shutil
import sqlite3
from datetime import datetime

def create_backup():
    """Создает бэкап базы данных"""
    
    # Путь к базе на хостинге
    db_path = "/data/bot.db"
    backup_dir = "/data/backups"
    
    print("=" * 60)
    print("🛡️ АВТОМАТИЧЕСКИЙ БЭКАП ПЕРЕД ДЕПЛОЕМ")
    print("=" * 60)
    
    # Создаем папку для бэкапов
    try:
        os.makedirs(backup_dir, exist_ok=True)
        print(f"📁 Папка бэкапов: {backup_dir}")
    except Exception as e:
        print(f"❌ Ошибка создания папки: {e}")
        return None
    
    if os.path.exists(db_path):
        try:
            # Проверяем количество пользователей
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM users")
            user_count = cur.fetchone()[0]
            
            # Проверяем дату последнего пользователя
            cur.execute("SELECT MAX(created_at) FROM users")
            last_user_date = cur.fetchone()[0]
            
            conn.close()
            
            print(f"📊 Текущая база данных:")
            print(f"   👥 Пользователей: {user_count}")
            print(f"   📅 Последний пользователь: {last_user_date or '—'}")
            
            if user_count > 0:
                # Создаем бэкап с датой
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_path = f"{backup_dir}/bot_backup_{timestamp}.db"
                
                shutil.copy2(db_path, backup_path)
                
                print(f"✅ Бэкап создан: {backup_path}")
                print(f"📦 Размер бэкапа: {os.path.getsize(backup_path) / 1024:.2f} КБ")
                
                # Очищаем старые бэкапы (оставляем последние 5)
                try:
                    backup_files = []
                    for file in os.listdir(backup_dir):
                        if file.startswith("bot_backup_") and file.endswith(".db"):
                            file_path = os.path.join(backup_dir, file)
                            backup_files.append((file_path, os.path.getmtime(file_path)))
                    
                    # Сортируем по дате (новые первыми)
                    backup_files.sort(key=lambda x: x[1], reverse=True)
                    
                    # Удаляем старые (оставляем 5 последних)
                    for file_path, _ in backup_files[5:]:
                        os.remove(file_path)
                        print(f"🗑️ Удален старый бэкап: {os.path.basename(file_path)}")
                        
                except Exception as e:
                    print(f"⚠️ Ошибка очистки старых бэкапов: {e}")
                
                return backup_path
            else:
                print("⚠️ База данных пустая, бэкап не создан")
                return None
                
        except Exception as e:
            print(f"❌ Ошибка проверки базы: {e}")
            return None
    else:
        print("❌ База данных не найдена")
        return None

def check_database_integrity():
    """Проверяет целостность базы данных"""
    
    db_path = "/data/bot.db"
    
    if not os.path.exists(db_path):
        print("❌ База данных не найдена!")
        return False
    
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        
        # Проверяем количество пользователей
        cur.execute("SELECT COUNT(*) FROM users")
        user_count = cur.fetchone()[0]
        
        # Проверяем таблицы
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cur.fetchall()]
        
        conn.close()
        
        print(f"🔍 Проверка целостности:")
        print(f"   👥 Пользователей: {user_count}")
        print(f"   📋 Таблиц: {len(tables)}")
        
        if user_count == 0:
            print("❌ КРИТИЧЕСКАЯ ОШИБКА: База данных пустая!")
            return False
        elif user_count < 10:
            print(f"⚠️ ПОДОЗРИТЕЛЬНО: Мало пользователей ({user_count})")
            return False
        else:
            print(f"✅ База данных в порядке: {user_count} пользователей")
            return True
            
    except Exception as e:
        print(f"❌ Ошибка проверки базы: {e}")
        return False

if __name__ == "__main__":
    print("🚀 Запуск предварительной проверки...")
    
    # Проверяем целостность
    if check_database_integrity():
        # Создаем бэкап
        backup_path = create_backup()
        if backup_path:
            print("\n✅ ПРЕДВАРИТЕЛЬНАЯ ПРОВЕРКА ПРОЙДЕНА!")
            print("🛡️ База данных защищена бэкапом")
        else:
            print("\n⚠️ Бэкап не создан, но деплой продолжается")
    else:
        print("\n❌ ПРОБЛЕМЫ С БАЗОЙ ДАННЫХ!")
        print("🛑 Рекомендуется остановить деплой и проверить базу")
    
    print("=" * 60)





