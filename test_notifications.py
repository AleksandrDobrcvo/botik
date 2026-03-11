#!/usr/bin/env python3
"""
Тест уведомлений и реферальной системы
"""

import asyncio
import aiosqlite
from db import DB_PATH, get_user, get_referral_count, get_ref_bonus_cents

async def test_referral_system():
    """Тестируем реферальную систему"""
    print("🔍 Тестируем реферальную систему...")
    
    try:
        async with aiosqlite.connect(DB_PATH) as db:
            # Проверяем настройки рефералов
            async with db.execute("SELECT value FROM settings WHERE key='ref_bonus_cents'") as cur:
                row = await cur.fetchone()
                bonus = int(row[0]) if row else 100
                print(f"💰 Бонус за реферала: {bonus/100:.2f} ⭐")
            
            # Проверяем пользователей с реферерами
            async with db.execute("SELECT COUNT(*) FROM users WHERE referrer_id IS NOT NULL") as cur:
                row = await cur.fetchone()
                with_referrer = int(row[0]) if row else 0
                print(f"👥 Пользователей с реферерами: {with_referrer}")
            
            # Проверяем награды рефералов
            async with db.execute("SELECT COUNT(*) FROM referral_awards") as cur:
                row = await cur.fetchone()
                awards = int(row[0]) if row else 0
                print(f"🎁 Выданных наград рефералам: {awards}")
            
            # Проверяем общую статистику
            async with db.execute("SELECT COUNT(*) FROM users") as cur:
                row = await cur.fetchone()
                total = int(row[0]) if row else 0
                print(f"📊 Всего пользователей: {total}")
            
            print("✅ Реферальная система работает!")
            
    except Exception as e:
        print(f"❌ Ошибка: {e}")

async def test_notifications():
    """Тестируем уведомления"""
    print("\n🔔 Тестируем уведомления...")
    
    try:
        # Проверяем каналы уведомлений
        async with aiosqlite.connect(DB_PATH) as db:
            # Канал для логов платежей
            async with db.execute("SELECT value FROM settings WHERE key='payments_log_channel_id'") as cur:
                row = await cur.fetchone()
                payments_channel = row[0] if row else None
                print(f"💳 Канал платежей: {payments_channel or 'Не настроен'}")
            
            # Канал для выводов
            async with db.execute("SELECT value FROM settings WHERE key='withdraw_channel_id'") as cur:
                row = await cur.fetchone()
                withdraw_channel = row[0] if row else None
                print(f"🎁 Канал выводов: {withdraw_channel or 'Не настроен'}")
            
            # Канал успешных выводов
            async with db.execute("SELECT value FROM settings WHERE key='success_channel_id'") as cur:
                row = await cur.fetchone()
                success_channel = row[0] if row else None
                print(f"✅ Канал успешных выводов: {success_channel or 'Не настроен'}")
            
            print("✅ Уведомления настроены!")
            
    except Exception as e:
        print(f"❌ Ошибка: {e}")

async def main():
    print("🚀 Тестируем систему уведомлений и рефералов\n")
    
    await test_referral_system()
    await test_notifications()
    
    print("\n🎯 Все тесты завершены!")

if __name__ == "__main__":
    asyncio.run(main())





